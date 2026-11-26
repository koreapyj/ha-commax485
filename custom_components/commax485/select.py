from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import protocol
from .entity import CommaxEntity, async_setup_discovery
from .hub import Commax485ConfigEntry, CommaxHub
from .protocol import DeviceKind, OutletState
from .switch import OUTLET_DEVICE

MODE_AUTO = "auto"
MODE_MANUAL = "manual"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Commax485ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_setup_discovery(
        entry,
        async_add_entities,
        DeviceKind.OUTLET,
        lambda hub, device_id: [CommaxOutletMode(hub, device_id)],
    )


class CommaxOutletMode(CommaxEntity[OutletState], SelectEntity):
    _attr_translation_key = "outlet_mode"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = [MODE_AUTO, MODE_MANUAL]

    def __init__(self, hub: CommaxHub, device_id: int) -> None:
        super().__init__(hub, DeviceKind.OUTLET, device_id, "_mode")
        self._attr_device_info = self._own_device(*OUTLET_DEVICE)

    @property
    def current_option(self) -> str | None:
        if (state := self._state) is None:
            return None
        return MODE_AUTO if state.auto else MODE_MANUAL

    async def async_select_option(self, option: str) -> None:
        self._hub.send(protocol.outlet_set_auto(self._device_id, option == MODE_AUTO))
