"""Bus participation logic: listening, and slotting commands into gaps.

The caller feeds received bytes in and supplies a write function.

We are not the bus master. The wallpad polls on a fixed timing grid and
ignores collisions, so a command may only be sent where there is room for
the whole exchange. Those places are learned by watching how long the bus
stays quiet after each kind of frame.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
import logging
from statistics import median
import time

from .const import (
    ACK_TIMEOUT,
    FALLBACK_AFTER,
    MAX_ATTEMPTS,
    POLL_INTERVAL,
    QUEUE_LIMIT,
    SILENT_BUS_AFTER,
    WINDOW_MAX_GAP,
    WINDOW_MIN_GAP,
    WINDOW_MIN_SAMPLES,
    WINDOW_SAMPLES,
)
from .protocol import Command, FrameSync, Update, decode, frame_key, is_ack, is_reply

_LOGGER = logging.getLogger(__name__)

type FrameKey = tuple[int, int]


class GapTracker:
    def __init__(self) -> None:
        self._samples: dict[FrameKey, deque[float]] = {}
        self._previous: tuple[FrameKey, float] | None = None

    def observe(self, key: FrameKey, now: float) -> None:
        if self._previous is not None:
            previous_key, previous_at = self._previous
            gap = now - previous_at
            if 0 <= gap <= WINDOW_MAX_GAP:
                self._samples.setdefault(
                    previous_key, deque(maxlen=WINDOW_SAMPLES)
                ).append(gap)
        self._previous = (key, now)

    def forget_previous(self) -> None:
        self._previous = None

    def gap_after(self, key: FrameKey) -> float | None:
        samples = self._samples.get(key)
        if samples is None or len(samples) < WINDOW_MIN_SAMPLES:
            return None
        return median(samples)

    def is_window(self, key: FrameKey) -> bool:
        gap = self.gap_after(key)
        return gap is not None and gap >= WINDOW_MIN_GAP

    @property
    def has_windows(self) -> bool:
        return any(self.is_window(key) for key in self._samples)

    def windows(self) -> dict[FrameKey, float]:
        return {
            key: gap
            for key in self._samples
            if (gap := self.gap_after(key)) is not None and gap >= WINDOW_MIN_GAP
        }


@dataclass(slots=True)
class _Pending:
    command: Command
    queued_at: float
    attempts_left: int = MAX_ATTEMPTS
    sent_at: float = 0.0
    poll: bool = False


@dataclass(slots=True)
class _Poll:
    frame: bytes
    due: float = 0.0


class CommaxBus:
    def __init__(
        self,
        write: Callable[[bytes], None],
        on_update: Callable[[Update], None],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._write = write
        self._on_update = on_update
        self._clock = clock
        self._sync = FrameSync()
        self.tracker = GapTracker()
        self._queue: deque[_Pending] = deque()
        self._in_flight: _Pending | None = None
        self._polls: list[_Poll] = []
        self._last_rx: float | None = None
        self.stats: dict[str, int] = {
            "frames": 0,
            "dropped_bytes": 0,
            "commands_sent": 0,
            "commands_acked": 0,
            "retries": 0,
            "commands_failed": 0,
            "fallback_sends": 0,
            "commands_dropped": 0,
            "polls_sent": 0,
            "polls_answered": 0,
        }

    @property
    def busy(self) -> bool:
        return self._in_flight is not None or bool(self._queue) or bool(self._polls)

    def set_polls(self, frames: list[bytes]) -> None:
        self._polls = [_Poll(frame) for frame in frames]

    def reset(self) -> None:
        # Dropped, not replayed: once the port is back they may no longer be
        # what the user wants.
        dropped = len(self._queue) + (
            self._in_flight is not None and not self._in_flight.poll
        )
        if dropped:
            _LOGGER.warning("Dropping %d pending command(s)", dropped)
            self.stats["commands_dropped"] += dropped
        self._queue.clear()
        self._in_flight = None
        self._sync.reset()
        self.tracker.forget_previous()
        self._last_rx = None

    def enqueue(self, command: Command) -> None:
        now = self._clock()
        for index, pending in enumerate(self._queue):
            if pending.command.key == command.key:
                self._queue[index] = _Pending(command, pending.queued_at)
                return
        if len(self._queue) >= QUEUE_LIMIT:
            self.stats["commands_dropped"] += 1
            _LOGGER.warning(
                "Command queue is full, dropping %s", command.frame.hex(" ")
            )
            return
        self._queue.append(_Pending(command, now))

    def data_received(self, data: bytes) -> None:
        now = self._clock()
        self._last_rx = now
        dropped_before = self._sync.dropped
        frames = self._sync.feed(data)
        if self._sync.dropped != dropped_before:
            # Lost alignment, usually a collision. Whatever gap we were
            # timing is not a clean one.
            self.stats["dropped_bytes"] += self._sync.dropped - dropped_before
            self.tracker.forget_previous()

        key: FrameKey | None = None
        for frame in frames:
            key = self._handle_frame(frame, now)

        self._expire_in_flight(now)
        # Only transmit on a frame boundary: with a partial frame buffered,
        # something is still being sent.
        if key is not None and self._sync.pending == 0:
            self._send_after(key, is_reply(frames[-1]), now)

    def tick(self) -> None:
        now = self._clock()
        self._expire_in_flight(now)
        if self._in_flight is None and (
            self._last_rx is None or now - self._last_rx >= SILENT_BUS_AFTER
        ):
            # Nobody is polling, so there is nothing to collide with.
            self._transmit_next(now)

    def _handle_frame(self, frame: bytes, now: float) -> FrameKey | None:
        self.stats["frames"] += 1
        if _LOGGER.isEnabledFor(logging.DEBUG):
            _LOGGER.debug("rx %s", frame.hex(" "))
        in_flight = self._in_flight
        if in_flight is not None and frame == in_flight.command.frame:
            # Our own transmission read back from the adapter.
            self.tracker.forget_previous()
            return None

        key = frame_key(frame)
        self.tracker.observe(key, now)

        if in_flight is not None and is_ack(frame, in_flight.command.frame):
            self.stats["polls_answered" if in_flight.poll else "commands_acked"] += 1
            self._in_flight = None

        if (update := decode(frame)) is not None:
            self._on_update(update)
        return key

    def _expire_in_flight(self, now: float) -> None:
        in_flight = self._in_flight
        if in_flight is None or now - in_flight.sent_at < ACK_TIMEOUT:
            return
        self._in_flight = None
        if in_flight.poll:
            return
        frame = in_flight.command.frame
        if any(p.command.key == in_flight.command.key for p in self._queue):
            # A newer value for the same setting is already waiting.
            return
        if in_flight.attempts_left <= 0:
            self.stats["commands_failed"] += 1
            _LOGGER.warning(
                "No acknowledgement for %s after %d attempts, giving up",
                frame.hex(" "),
                MAX_ATTEMPTS,
            )
            return
        self.stats["retries"] += 1
        _LOGGER.debug(
            "No acknowledgement for %s, %d attempt(s) left",
            frame.hex(" "),
            in_flight.attempts_left,
        )
        self._queue.appendleft(in_flight)

    def _send_after(self, key: FrameKey, after_reply: bool, now: float) -> None:
        if self._in_flight is not None:
            return
        if self.tracker.is_window(key):
            self._transmit_next(now)
            return
        if not self._queue:
            return
        waited = now - self._queue[0].queued_at
        if after_reply and (not self.tracker.has_windows or waited >= FALLBACK_AFTER):
            self.stats["fallback_sends"] += 1
            self._transmit_next(now)

    def _transmit_next(self, now: float) -> None:
        if self._queue:
            pending = self._queue.popleft()
        elif due := [poll for poll in self._polls if poll.due <= now]:
            poll = min(due, key=lambda poll: poll.due)
            poll.due = now + POLL_INTERVAL
            pending = _Pending(Command(poll.frame, ()), now, poll=True)
        else:
            return
        try:
            self._write(pending.command.frame)
        except Exception:
            _LOGGER.exception("Failed to write to the serial port")
            if not pending.poll:
                self.stats["commands_dropped"] += 1
            return
        if _LOGGER.isEnabledFor(logging.DEBUG):
            _LOGGER.debug("tx %s", pending.command.frame.hex(" "))
        pending.attempts_left -= 1
        pending.sent_at = now
        self._in_flight = pending
        self.stats["polls_sent" if pending.poll else "commands_sent"] += 1
        # The silence we just used is no longer a natural gap to learn from.
        self.tracker.forget_previous()
