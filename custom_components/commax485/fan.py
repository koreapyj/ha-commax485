from __future__ import annotations

import math
from typing import Any

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util.percentage import (
    percentage_to_ranged_value,
    ranged_value_to_percentage,
)

from . import protocol
from .entity import CommaxEntity, async_setup_discovery
from .hub import Commax485ConfigEntry, CommaxHub
from .protocol import FAN_MODE_BY_NAME, FAN_SPEED_MAX, DeviceKind, FanState

SPEED_RANGE = (1, FAN_SPEED_MAX)
PRESET_MODE_OFF = "manual"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Commax485ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_setup_discovery(
        entry,
        async_add_entities,
        DeviceKind.FAN,
        lambda hub, device_id: [CommaxFan(hub, device_id)],
    )


class CommaxFan(CommaxEntity[FanState], FanEntity):
    _attr_name = None
    _attr_translation_key = "ventilator"
    _attr_speed_count = FAN_SPEED_MAX
    _attr_preset_modes = list(FAN_MODE_BY_NAME)
    _attr_supported_features = (
        FanEntityFeature.SET_SPEED
        | FanEntityFeature.PRESET_MODE
        | FanEntityFeature.TURN_ON
        | FanEntityFeature.TURN_OFF
    )

    def __init__(self, hub: CommaxHub, device_id: int) -> None:
        super().__init__(hub, DeviceKind.FAN, device_id)
        self._attr_device_info = self._own_device("Commax Ventilator", "Ventilator")

    @property
    def is_on(self) -> bool | None:
        return state.speed > 0 if (state := self._state) else None

    @property
    def percentage(self) -> int | None:
        if (state := self._state) is None:
            return None
        if state.speed == 0:
            return 0
        return ranged_value_to_percentage(SPEED_RANGE, state.speed)

    @property
    def preset_mode(self) -> str | None:
        if (state := self._state) is None:
            return None
        if state.speed == 0:
            # The device reports no mode while off; show manual instead of unknown.
            return PRESET_MODE_OFF
        return state.mode

    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **kwargs: Any,
    ) -> None:
        if preset_mode is not None:
            await self.async_set_preset_mode(preset_mode)
        elif percentage is not None:
            await self.async_set_percentage(percentage)
        else:
            self._hub.send(
                protocol.fan_set_mode(self._device_id, protocol.FAN_MODE_ON_DEFAULT)
            )

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._hub.send(protocol.fan_set_mode(self._device_id, protocol.FAN_MODE_OFF))

    async def async_set_percentage(self, percentage: int) -> None:
        if percentage == 0:
            await self.async_turn_off()
            return
        speed = math.ceil(percentage_to_ranged_value(SPEED_RANGE, percentage))
        self._hub.send(protocol.fan_set_speed(self._device_id, speed))

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        self._hub.send(
            protocol.fan_set_mode(self._device_id, FAN_MODE_BY_NAME[preset_mode])
        )
