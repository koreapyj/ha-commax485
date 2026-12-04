from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta
import logging
import time

from serialx import SerialException, create_serial_connection

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_DEVICE
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_time_interval

from .bus import CommaxBus
from .const import (
    BAUDRATE,
    CONF_DEVICES,
    CONF_POLL,
    DOMAIN,
    RECONNECT_DELAY,
    RECONNECT_MIN_INTERVAL,
    RECONNECT_UNAVAILABLE_RATIO,
    STALE_CHECK_INTERVAL,
    STALE_TIMEOUT,
    TICK_INTERVAL,
)
from .protocol import Command, DeviceKind, DeviceState, Update, poll_frames

_LOGGER = logging.getLogger(__name__)

type DeviceKey = tuple[DeviceKind, int]
type Commax485ConfigEntry = ConfigEntry[CommaxHub]


class _SerialProtocol(asyncio.Protocol):
    def __init__(self, hub: CommaxHub) -> None:
        self._hub = hub

    def data_received(self, data: bytes) -> None:
        self._hub.data_received(data)

    def connection_lost(self, exc: Exception | None) -> None:
        self._hub.connection_lost(exc)


class CommaxHub:
    def __init__(self, hass: HomeAssistant, entry: Commax485ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.port: str = entry.data[CONF_DEVICE]
        self._clock = time.monotonic
        self.bus = CommaxBus(self._write, self._handle_update)
        self.bus.set_polls(
            [
                frame
                for kind, device_ids in entry.options.get(CONF_POLL, {}).items()
                for device_id in device_ids
                for frame in poll_frames(DeviceKind(kind), device_id)
            ]
        )
        self.known: set[DeviceKey] = {
            (DeviceKind(kind), device_id)
            for kind, device_id in entry.data.get(CONF_DEVICES, [])
        }
        self.states: dict[DeviceKey, DeviceState] = {}
        self._last_seen: dict[DeviceKey, float] = {}
        self._available: set[DeviceKey] = set()
        self._listeners: dict[DeviceKey, list[Callable[[], None]]] = {}
        self._new_device_listeners: list[Callable[[DeviceKey], None]] = []
        self._transport: asyncio.BaseTransport | None = None
        self._connected_at = 0.0
        self._stopping = False
        self._reopen_now = False
        self._reconnect_task: asyncio.Task[None] | None = None
        self._tick_handle: asyncio.TimerHandle | None = None
        self._unsub_stale_check: CALLBACK_TYPE | None = None

    @property
    def connected(self) -> bool:
        return self._transport is not None

    async def async_start(self) -> None:
        await self._async_connect()
        self._unsub_stale_check = async_track_time_interval(
            self.hass,
            self._async_check_stale,
            timedelta(seconds=STALE_CHECK_INTERVAL),
        )

    async def async_stop(self) -> None:
        self._stopping = True
        if self._unsub_stale_check is not None:
            self._unsub_stale_check()
            self._unsub_stale_check = None
        if self._tick_handle is not None:
            self._tick_handle.cancel()
            self._tick_handle = None
        if self._reconnect_task is not None:
            self._reconnect_task.cancel()
            self._reconnect_task = None
        if self._transport is not None:
            self._transport.close()
            self._transport = None

    async def _async_connect(self) -> None:
        transport, _ = await create_serial_connection(
            self.hass.loop, lambda: _SerialProtocol(self), self.port, BAUDRATE
        )
        if self._stopping:
            transport.close()
            return
        self.bus.reset()
        self._transport = transport
        self._connected_at = self._clock()
        self._schedule_tick()
        _LOGGER.debug("Opened %s", self.port)

    @callback
    def data_received(self, data: bytes) -> None:
        self.bus.data_received(data)
        self._schedule_tick()

    @callback
    def connection_lost(self, exc: Exception | None) -> None:
        self._transport = None
        if self._stopping:
            return
        delay = 0.0 if self._reopen_now else RECONNECT_DELAY
        self._reopen_now = False
        if exc is not None or delay:
            _LOGGER.warning(
                "Lost connection to %s (%s), retrying in %d seconds",
                self.port,
                exc or "closed",
                delay,
            )
        self._set_available(set())
        if self._reconnect_task is None or self._reconnect_task.done():
            self._reconnect_task = self.entry.async_create_background_task(
                self.hass, self._async_reconnect(delay), f"{DOMAIN} reconnect"
            )

    async def _async_reconnect(self, delay: float) -> None:
        while not self._stopping:
            if delay:
                await asyncio.sleep(delay)
            try:
                await self._async_connect()
            except (OSError, SerialException, TimeoutError) as err:
                _LOGGER.debug("Could not reopen %s: %s", self.port, err)
                delay = RECONNECT_DELAY
            else:
                _LOGGER.info("Reconnected to %s", self.port)
                return

    def _write(self, frame: bytes) -> None:
        if self._transport is None:
            raise ConnectionError("serial port is closed")
        self._transport.write(frame)  # type: ignore[attr-defined]

    @callback
    def send(self, command: Command) -> None:
        if self._transport is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="not_connected"
            )
        self.bus.enqueue(command)
        self._schedule_tick()

    def _schedule_tick(self) -> None:
        if self._tick_handle is None and self.bus.busy and not self._stopping:
            self._tick_handle = self.hass.loop.call_later(TICK_INTERVAL, self._tick)

    def _tick(self) -> None:
        self._tick_handle = None
        self.bus.tick()
        self._schedule_tick()

    def _handle_update(self, update: Update) -> None:
        key: DeviceKey = (update.kind, update.device_id)
        self._last_seen[key] = self._clock()
        changed = self.states.get(key) != update.state
        self.states[key] = update.state
        became_available = key not in self._available
        self._available.add(key)

        if key not in self.known:
            self.known.add(key)
            _LOGGER.info("Discovered %s %d", update.kind, update.device_id)
            self.hass.config_entries.async_update_entry(
                self.entry,
                data={
                    **self.entry.data,
                    CONF_DEVICES: sorted([kind.value, i] for kind, i in self.known),
                },
            )
            for listener in list(self._new_device_listeners):
                listener(key)
        elif changed or became_available:
            self._notify(key)

    def _notify(self, key: DeviceKey) -> None:
        for listener in list(self._listeners.get(key, ())):
            listener()

    def is_available(self, key: DeviceKey) -> bool:
        return key in self._available

    def seconds_since_seen(self, key: DeviceKey) -> float | None:
        if (seen := self._last_seen.get(key)) is None:
            return None
        return self._clock() - seen

    def _set_available(self, available: set[DeviceKey]) -> None:
        changed = self._available ^ available
        self._available = available
        for key in changed:
            self._notify(key)

    @callback
    def _async_check_stale(self, _now: datetime) -> None:
        if self._transport is None:
            return
        now = self._clock()
        if not self.known or now - self._connected_at < max(
            STALE_TIMEOUT, RECONNECT_MIN_INTERVAL
        ):
            return
        stale = sum(
            now - self._last_seen.get(key, float("-inf")) >= STALE_TIMEOUT
            for key in self.known
        )
        if stale / len(self.known) > RECONNECT_UNAVAILABLE_RATIO:
            _LOGGER.warning(
                "%d of %d devices stopped responding, reopening %s",
                stale,
                len(self.known),
                self.port,
            )
            self._reopen_now = True
            self._transport.close()

    @callback
    def async_listen(self, key: DeviceKey, listener: Callable[[], None]) -> CALLBACK_TYPE:
        listeners = self._listeners.setdefault(key, [])
        listeners.append(listener)

        @callback
        def remove() -> None:
            listeners.remove(listener)

        return remove

    @callback
    def async_listen_new_devices(
        self, listener: Callable[[DeviceKey], None]
    ) -> CALLBACK_TYPE:
        self._new_device_listeners.append(listener)

        @callback
        def remove() -> None:
            self._new_device_listeners.remove(listener)

        return remove
