from __future__ import annotations

from typing import Any

from homeassistant.components.light import ColorMode, LightEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import protocol
from .entity import CommaxEntity, async_setup_discovery
from .hub import Commax485ConfigEntry, CommaxHub
from .protocol import DeviceKind, LightState


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Commax485ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_setup_discovery(
        entry,
        async_add_entities,
        DeviceKind.LIGHT,
        lambda hub, device_id: [CommaxLight(hub, device_id)],
    )


class CommaxLight(CommaxEntity[LightState], LightEntity):
    _attr_translation_key = "light"
    _attr_color_mode = ColorMode.ONOFF
    _attr_supported_color_modes = {ColorMode.ONOFF}

    def __init__(self, hub: CommaxHub, device_id: int) -> None:
        super().__init__(hub, DeviceKind.LIGHT, device_id)
        self._attr_device_info = self._shared_device("Commax Lights", "Light Controller")

    @property
    def is_on(self) -> bool | None:
        return state.on if (state := self._state) else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._hub.send(protocol.light_set(self._device_id, True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._hub.send(protocol.light_set(self._device_id, False))
