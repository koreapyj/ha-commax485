from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.const import EntityCategory, UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import protocol
from .entity import CommaxEntity, async_setup_discovery
from .hub import Commax485ConfigEntry, CommaxHub
from .protocol import OUTLET_THRESHOLD_MAX, DeviceKind, OutletState
from .switch import OUTLET_DEVICE


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Commax485ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_setup_discovery(
        entry,
        async_add_entities,
        DeviceKind.OUTLET,
        lambda hub, device_id: [CommaxOutletThreshold(hub, device_id)],
    )


class CommaxOutletThreshold(CommaxEntity[OutletState], NumberEntity):
    _attr_translation_key = "outlet_threshold"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_device_class = NumberDeviceClass.POWER
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_native_min_value = 0
    _attr_native_max_value = OUTLET_THRESHOLD_MAX
    _attr_native_step = 1
    _attr_mode = NumberMode.BOX

    def __init__(self, hub: CommaxHub, device_id: int) -> None:
        super().__init__(hub, DeviceKind.OUTLET, device_id, "_threshold")
        self._attr_device_info = self._own_device(*OUTLET_DEVICE)

    @property
    def native_value(self) -> float | None:
        return state.threshold if (state := self._state) else None

    async def async_set_native_value(self, value: float) -> None:
        self._hub.send(protocol.outlet_set_threshold(self._device_id, round(value)))
