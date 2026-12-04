from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from .hub import Commax485ConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: Commax485ConfigEntry
) -> dict[str, Any]:
    hub = entry.runtime_data
    return {
        "port": hub.port,
        "connected": hub.connected,
        "stats": dict(hub.bus.stats),
        "transmit_windows_ms": {
            f"{frame_type:02x}.{device_id:02x}": round(gap * 1000)
            for (frame_type, device_id), gap in sorted(hub.bus.tracker.windows().items())
        },
        "devices": {
            f"{kind}.{device_id}": {
                "available": hub.is_available((kind, device_id)),
                "seconds_since_seen": round(age, 1)
                if (age := hub.seconds_since_seen((kind, device_id))) is not None
                else None,
                "state": asdict(state)
                if (state := hub.states.get((kind, device_id)))
                else None,
            }
            for kind, device_id in sorted(hub.known)
        },
    }
