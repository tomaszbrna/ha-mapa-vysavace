"""Diagnostics without keys, links, names or the map itself."""

from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import MapConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: MapConfigEntry
) -> dict[str, Any]:
    """Return what is needed to repair the decoder."""
    coordinator = entry.runtime_data
    error = coordinator.last_exception
    return {
        "ok": coordinator.last_update_success,
        "error": str(error) if error else None,
        "api_calls_since_start": coordinator.client.api_calls,
        "files": coordinator.file_info,
    }
