"""Tuya vacuum map and controls."""

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import MapConfigEntry, MapCoordinator

PLATFORMS = [
    Platform.BUTTON,
    Platform.IMAGE,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.VACUUM,
]


async def async_setup_entry(hass: HomeAssistant, entry: MapConfigEntry) -> bool:
    """Set up one vacuum."""
    coordinator = MapCoordinator(hass, entry)
    entry.runtime_data = coordinator
    await coordinator.load_names()
    # A map that cannot be read must not block setup, so diagnostics stay available.
    await coordinator.async_refresh()
    coordinator.follow_vacuum()
    entry.async_on_unload(entry.add_update_listener(_options_changed))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _options_changed(hass: HomeAssistant, entry: MapConfigEntry) -> None:
    await entry.runtime_data.async_refresh()


async def async_unload_entry(hass: HomeAssistant, entry: MapConfigEntry) -> bool:
    """Unload one vacuum."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
