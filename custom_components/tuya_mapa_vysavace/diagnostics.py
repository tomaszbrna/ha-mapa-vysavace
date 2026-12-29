"""Diagnostics without keys, links, names or the map itself."""

import base64
from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import MapConfigEntry
from .vacuum_map import describe


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: MapConfigEntry
) -> dict[str, Any]:
    """Return what is needed to repair the decoder."""
    coordinator = entry.runtime_data
    error = coordinator.last_exception
    try:
        raw = base64.b64decode(coordinator.data.status["comm_raw"])
    except (AttributeError, KeyError, TypeError, ValueError):
        raw = None
    return {
        "ok": coordinator.last_update_success,
        "error": str(error) if error else None,
        "api_calls_since_start": coordinator.client.api_calls,
        "part_errors": coordinator.errors,
        "properties": sorted(coordinator.data.status) if coordinator.data else [],
        "robot_state": coordinator.data.status.get("robot_state")
        if coordinator.data
        else None,
        "cleaned": coordinator.data.map.cleaned
        if coordinator.data and coordinator.data.map
        else {},
        "remaining": coordinator.remaining,
        "message": describe(raw),
        "files": coordinator.file_info,
    }
