from __future__ import annotations

from typing import Any

from homeassistant.components.climate import (
    ATTR_HVAC_MODE,
    PRESET_AWAY,
    PRESET_NONE,
    ClimateEntity,
    ClimateEntityFeature,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, PRECISION_WHOLE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import protocol
from .const import CLIMATE_MAX_TEMP, CLIMATE_MIN_TEMP
from .entity import CommaxEntity, async_setup_discovery
from .hub import Commax485ConfigEntry, CommaxHub
from .protocol import DeviceKind, ThermostatState


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Commax485ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_setup_discovery(
        entry,
        async_add_entities,
        DeviceKind.THERMOSTAT,
        lambda hub, device_id: [CommaxClimate(hub, device_id)],
    )


class CommaxClimate(CommaxEntity[ThermostatState], ClimateEntity):
    _attr_name = None
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.HEAT]
    _attr_preset_modes = [PRESET_NONE, PRESET_AWAY]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.PRESET_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_precision = PRECISION_WHOLE
    _attr_target_temperature_step = 1
    _attr_min_temp = CLIMATE_MIN_TEMP
    _attr_max_temp = CLIMATE_MAX_TEMP

    def __init__(self, hub: CommaxHub, device_id: int) -> None:
        super().__init__(hub, DeviceKind.THERMOSTAT, device_id)
        self._attr_device_info = self._own_device("Commax Thermostat", "Thermostat")

    @property
    def hvac_mode(self) -> HVACMode | None:
        if (state := self._state) is None:
            return None
        return HVACMode.HEAT if state.heating else HVACMode.OFF

    @property
    def preset_mode(self) -> str | None:
        if (state := self._state) is None:
            return None
        return PRESET_AWAY if state.away else PRESET_NONE

    @property
    def current_temperature(self) -> float | None:
        return state.current_temperature if (state := self._state) else None

    @property
    def target_temperature(self) -> float | None:
        return state.target_temperature if (state := self._state) else None

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        self._hub.send(
            protocol.thermostat_set_heating(self._device_id, hvac_mode == HVACMode.HEAT)
        )

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        self._hub.send(
            protocol.thermostat_set_away(self._device_id, preset_mode == PRESET_AWAY)
        )

    async def async_set_temperature(self, **kwargs: Any) -> None:
        if (hvac_mode := kwargs.get(ATTR_HVAC_MODE)) is not None:
            await self.async_set_hvac_mode(hvac_mode)
        if (temperature := kwargs.get(ATTR_TEMPERATURE)) is not None:
            self._hub.send(
                protocol.thermostat_set_temperature(self._device_id, round(temperature))
            )
