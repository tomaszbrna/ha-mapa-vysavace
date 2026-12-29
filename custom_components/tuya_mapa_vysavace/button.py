"""Starts cleaning of the chosen rooms."""

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import MapConfigEntry, VacuumPart


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MapConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the button."""
    async_add_entities([CleanSelected(entry, "clean_selected")])


class CleanSelected(VacuumPart, ButtonEntity):
    """Cleans the chosen rooms with the current suction power."""

    async def async_press(self) -> None:
        """Start, then clear the choice."""
        rooms = self.coordinator.rooms
        chosen = [room for room in rooms if room in self.coordinator.selected]
        await self.coordinator.clean_rooms(chosen)
        self.coordinator.selected.clear()
        self.coordinator.async_update_listeners()
