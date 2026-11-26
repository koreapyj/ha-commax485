"""Commax RS485 wire protocol.

Every frame is 8 bytes; byte 7 is the low byte of the sum of bytes 0..6.
The wallpad is the only bus master. It polls each device with a request
frame and the device answers with a reply whose first byte is the request
type with bit 7 set. In replies the device id is byte 2.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

FRAME_LEN = 8

REQ_THERMOSTAT_QUERY = 0x02
REQ_THERMOSTAT_SET = 0x04
REQ_THERMOSTAT_AWAY = 0x05
REQ_LIGHT_QUERY = 0x30
REQ_LIGHT_SET = 0x31
REQ_FAN_QUERY = 0x76
REQ_FAN_SET = 0x78
REQ_OUTLET_QUERY = 0x79
REQ_OUTLET_SET = 0x7A
REQ_TIME = 0x7F

REPLY_FLAG = 0x80

OUTLET_REPORT_POWER = 0x10
OUTLET_REPORT_STATE = 0x20

THERMOSTAT_OFF = 0x80
THERMOSTAT_HEAT = 0x81
THERMOSTAT_AWAY = 0x84

FAN_MODE_OFF = 0x00
# There is no separate "on" command; selecting this mode starts it.
FAN_MODE_ON_DEFAULT = 0x02
FAN_MODES: dict[int, str] = {
    0x02: "auto",
    0x04: "manual",
    0x06: "sleep",
    0x07: "bypass",
    0x08: "heat",
}
FAN_MODE_BY_NAME: dict[str, int] = {name: raw for raw, name in FAN_MODES.items()}
FAN_SPEED_MAX = 3

OUTLET_THRESHOLD_MAX = 3000


class DeviceKind(StrEnum):
    LIGHT = "light"
    THERMOSTAT = "thermostat"
    FAN = "fan"
    OUTLET = "outlet"
    METER = "meter"


@dataclass(frozen=True, slots=True)
class LightState:
    on: bool


@dataclass(frozen=True, slots=True)
class ThermostatState:
    heating: bool
    away: bool
    current_temperature: int | None
    target_temperature: int | None


@dataclass(frozen=True, slots=True)
class FanState:
    mode: str | None
    speed: int


@dataclass(frozen=True, slots=True)
class OutletState:
    on: bool
    auto: bool
    threshold: int | None


@dataclass(frozen=True, slots=True)
class MeterState:
    power: int | None


type DeviceState = LightState | ThermostatState | FanState | OutletState | MeterState


@dataclass(frozen=True, slots=True)
class Update:
    kind: DeviceKind
    device_id: int
    state: DeviceState


@dataclass(frozen=True, slots=True)
class Command:
    frame: bytes
    key: tuple[int, ...]


def checksum(data: bytes) -> int:
    return sum(data[:7]) & 0xFF


def is_valid(frame: bytes) -> bool:
    # An all-zero frame also sums to zero; without this an idle line reading
    # as zeros would pass for traffic.
    return len(frame) == FRAME_LEN and frame[7] == checksum(frame) and any(frame)


def make_frame(*payload: int) -> bytes:
    if len(payload) > 7:
        raise ValueError("a frame carries at most seven payload bytes")
    body = bytes(payload) + bytes(7 - len(payload))
    return body + bytes((checksum(body),))


def is_reply(frame: bytes) -> bool:
    return bool(frame[0] & REPLY_FLAG)


def bcd_decode(value: int) -> int | None:
    high, low = value >> 4, value & 0x0F
    if high > 9 or low > 9:
        return None
    return high * 10 + low


def bcd_encode(value: int) -> int:
    if not 0 <= value <= 99:
        raise ValueError(f"{value} does not fit in one BCD byte")
    return (value // 10) << 4 | value % 10


def _bcd_decode16(high: int, low: int) -> int | None:
    hi, lo = bcd_decode(high), bcd_decode(low)
    if hi is None or lo is None:
        return None
    return hi * 100 + lo


class FrameSync:
    # Frames have no start marker, so alignment is found by checksum: bytes
    # are dropped one at a time until the first eight form a valid frame.

    def __init__(self) -> None:
        self._buffer = bytearray()
        self.dropped = 0

    @property
    def pending(self) -> int:
        return len(self._buffer)

    def reset(self) -> None:
        self._buffer.clear()

    def feed(self, data: bytes) -> list[bytes]:
        self._buffer += data
        frames: list[bytes] = []
        while len(self._buffer) >= FRAME_LEN:
            candidate = bytes(self._buffer[:FRAME_LEN])
            if is_valid(candidate):
                frames.append(candidate)
                del self._buffer[:FRAME_LEN]
            else:
                del self._buffer[0]
                self.dropped += 1
        return frames


def frame_key(frame: bytes) -> tuple[int, int]:
    if frame[0] == REQ_TIME:
        return (REQ_TIME, 0)
    if is_reply(frame):
        return (frame[0], frame[2])
    return (frame[0], frame[1])


def decode(frame: bytes) -> Update | None:
    if not is_reply(frame):
        return None
    base = frame[0] & ~REPLY_FLAG
    device_id = frame[2]

    if base in (REQ_LIGHT_QUERY, REQ_LIGHT_SET):
        return Update(DeviceKind.LIGHT, device_id, LightState(on=bool(frame[1] & 0x0F)))

    if base in (REQ_THERMOSTAT_QUERY, REQ_THERMOSTAT_SET):
        status = frame[1]
        return Update(
            DeviceKind.THERMOSTAT,
            device_id,
            ThermostatState(
                # Anything other than "off" counts as heating, including
                # status values we do not recognise.
                heating=status != THERMOSTAT_OFF,
                away=status == THERMOSTAT_AWAY,
                current_temperature=bcd_decode(frame[3]),
                target_temperature=bcd_decode(frame[4]),
            ),
        )

    if base in (REQ_FAN_QUERY, REQ_FAN_SET):
        return Update(
            DeviceKind.FAN,
            device_id,
            FanState(mode=FAN_MODES.get(frame[1]), speed=min(frame[3], FAN_SPEED_MAX)),
        )

    if base in (REQ_OUTLET_QUERY, REQ_OUTLET_SET):
        if frame[3] == OUTLET_REPORT_POWER:
            return Update(
                DeviceKind.METER,
                device_id,
                MeterState(power=_bcd_decode16(frame[5], frame[6])),
            )
        if frame[3] == OUTLET_REPORT_STATE:
            return Update(
                DeviceKind.OUTLET,
                device_id,
                OutletState(
                    on=bool(frame[1] & 0x0F),
                    auto=bool(frame[1] & 0x10),
                    threshold=_bcd_decode16(frame[5], frame[6]),
                ),
            )

    return None


def is_ack(reply: bytes, request: bytes) -> bool:
    if not is_reply(reply) or reply[0] & ~REPLY_FLAG != request[0]:
        return False
    if request[0] == REQ_THERMOSTAT_AWAY:
        # The away reply echoes the requested value in byte 1, not the id.
        return request[2] == reply[1] & ~REPLY_FLAG
    return reply[2] == request[1]


def poll_frames(kind: DeviceKind, device_id: int) -> list[bytes]:
    if kind is DeviceKind.LIGHT:
        return [make_frame(REQ_LIGHT_QUERY, device_id)]
    if kind is DeviceKind.THERMOSTAT:
        return [make_frame(REQ_THERMOSTAT_QUERY, device_id)]
    if kind is DeviceKind.FAN:
        return [make_frame(REQ_FAN_QUERY, device_id)]
    if kind is DeviceKind.OUTLET:
        return [
            make_frame(REQ_OUTLET_QUERY, device_id, 0x01),
            make_frame(REQ_OUTLET_QUERY, device_id, 0x02),
        ]
    raise ValueError(f"{kind} cannot be polled")


def _command(*payload: int, key_len: int) -> Command:
    frame = make_frame(*payload)
    return Command(frame=frame, key=tuple(frame[:key_len]))


def light_set(device_id: int, on: bool) -> Command:
    return _command(REQ_LIGHT_SET, device_id, int(on), key_len=2)


def thermostat_set_heating(device_id: int, heating: bool) -> Command:
    return _command(
        REQ_THERMOSTAT_SET,
        device_id,
        0x04,
        THERMOSTAT_HEAT if heating else 0x00,
        key_len=3,
    )


def thermostat_set_temperature(device_id: int, temperature: int) -> Command:
    return _command(
        REQ_THERMOSTAT_SET, device_id, 0x03, bcd_encode(temperature), key_len=3
    )


def thermostat_set_away(device_id: int, away: bool) -> Command:
    return _command(REQ_THERMOSTAT_AWAY, device_id, 0x01 if away else 0x02, key_len=2)


def fan_set_mode(device_id: int, mode: int) -> Command:
    return _command(REQ_FAN_SET, device_id, 0x01, mode, key_len=3)


def fan_set_speed(device_id: int, speed: int) -> Command:
    if not 0 <= speed <= FAN_SPEED_MAX:
        raise ValueError(f"fan speed {speed} is out of range")
    return _command(REQ_FAN_SET, device_id, 0x02, speed, key_len=3)


def outlet_set(device_id: int, on: bool) -> Command:
    return _command(REQ_OUTLET_SET, device_id, 0x01, int(on), key_len=3)


def outlet_set_auto(device_id: int, auto: bool) -> Command:
    return _command(REQ_OUTLET_SET, device_id, 0x02, int(auto), key_len=3)


def outlet_set_threshold(device_id: int, watts: int) -> Command:
    if not 0 <= watts <= 9999:
        raise ValueError(f"threshold {watts} is out of range")
    return _command(
        REQ_OUTLET_SET,
        device_id,
        0x03,
        bcd_encode(watts // 100),
        bcd_encode(watts % 100),
        key_len=3,
    )
