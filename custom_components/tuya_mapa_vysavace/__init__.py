"""Tuya vacuum map."""

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import MapConfigEntry, MapCoordinator

PLATFORMS = [Platform.IMAGE]


async def async_setup_entry(hass: HomeAssistant, entry: MapConfigEntry) -> bool:
    """Set up one vacuum."""
    coordinator = MapCoordinator(hass, entry)
    entry.runtime_data = coordinator
    # A map that cannot be read must not block setup, so diagnostics stay available.
    await coordinator.async_refresh()
    coordinator.follow_vacuum()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: MapConfigEntry) -> bool:
    """Unload one vacuum."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
