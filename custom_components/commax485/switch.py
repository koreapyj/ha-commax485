from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import protocol
from .entity import CommaxEntity, async_setup_discovery
from .hub import Commax485ConfigEntry, CommaxHub
from .protocol import DeviceKind, OutletState

OUTLET_DEVICE = ("Commax Outlet", "Outlet")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Commax485ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_setup_discovery(
        entry,
        async_add_entities,
        DeviceKind.OUTLET,
        lambda hub, device_id: [CommaxOutlet(hub, device_id)],
    )


class CommaxOutlet(CommaxEntity[OutletState], SwitchEntity):
    _attr_name = None
    _attr_device_class = SwitchDeviceClass.OUTLET

    def __init__(self, hub: CommaxHub, device_id: int) -> None:
        super().__init__(hub, DeviceKind.OUTLET, device_id)
        self._attr_device_info = self._own_device(*OUTLET_DEVICE)

    @property
    def is_on(self) -> bool | None:
        return state.on if (state := self._state) else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._hub.send(protocol.outlet_set(self._device_id, True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._hub.send(protocol.outlet_set(self._device_id, False))
