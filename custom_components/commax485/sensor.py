from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfPower, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import CommaxEntity, async_setup_discovery
from .hub import Commax485ConfigEntry, CommaxHub
from .protocol import DeviceKind, MeterState, ThermostatState
from .switch import OUTLET_DEVICE


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Commax485ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_setup_discovery(
        entry,
        async_add_entities,
        DeviceKind.METER,
        lambda hub, device_id: [CommaxOutletPower(hub, device_id)],
    )
    async_setup_discovery(
        entry,
        async_add_entities,
        DeviceKind.THERMOSTAT,
        lambda hub, device_id: [CommaxRoomTemperature(hub, device_id)],
    )


class CommaxOutletPower(CommaxEntity[MeterState], SensorEntity):
    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPower.WATT

    def __init__(self, hub: CommaxHub, device_id: int) -> None:
        super().__init__(hub, DeviceKind.METER, device_id)
        self._attr_device_info = self._own_device(*OUTLET_DEVICE)

    @property
    def native_value(self) -> int | None:
        return state.power if (state := self._state) else None


class CommaxRoomTemperature(CommaxEntity[ThermostatState], SensorEntity):
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS

    def __init__(self, hub: CommaxHub, device_id: int) -> None:
        super().__init__(hub, DeviceKind.THERMOSTAT, device_id, "_temperature")
        self._attr_device_info = self._own_device("Commax Thermostat", "Thermostat")

    @property
    def native_value(self) -> int | None:
        return state.current_temperature if (state := self._state) else None
