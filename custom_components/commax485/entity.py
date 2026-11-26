from __future__ import annotations

from collections.abc import Callable, Iterable

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .hub import Commax485ConfigEntry, CommaxHub, DeviceKey
from .protocol import DeviceKind, DeviceState

MANUFACTURER = "Commax"


class CommaxEntity[StateT: DeviceState](Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self, hub: CommaxHub, kind: DeviceKind, device_id: int, suffix: str = ""
    ) -> None:
        self._hub = hub
        self._key: DeviceKey = (kind, device_id)
        self._device_id = device_id
        entry_id = hub.entry.entry_id
        self._attr_unique_id = f"{entry_id}_{kind}_{device_id}{suffix}"
        self._attr_translation_placeholders = {"device_id": str(device_id)}

    def _shared_device(self, name: str, model: str) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, f"{self._hub.entry.entry_id}_{model}")},
            name=name,
            manufacturer=MANUFACTURER,
            model=model,
        )

    def _own_device(self, name: str, model: str) -> DeviceInfo:
        return DeviceInfo(
            identifiers={
                (DOMAIN, f"{self._hub.entry.entry_id}_{model}_{self._device_id}")
            },
            name=f"{name} {self._device_id}",
            manufacturer=MANUFACTURER,
            model=model,
        )

    @property
    def _state(self) -> StateT | None:
        return self._hub.states.get(self._key)  # type: ignore[return-value]

    @property
    def available(self) -> bool:
        return self._hub.is_available(self._key)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            self._hub.async_listen(self._key, self.async_write_ha_state)
        )


@callback
def async_setup_discovery(
    entry: Commax485ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    kind: DeviceKind,
    factory: Callable[[CommaxHub, int], Iterable[Entity]],
) -> None:
    hub = entry.runtime_data

    @callback
    def add(key: DeviceKey) -> None:
        if key[0] == kind:
            async_add_entities(factory(hub, key[1]))

    for key in sorted(hub.known):
        add(key)
    entry.async_on_unload(hub.async_listen_new_devices(add))
