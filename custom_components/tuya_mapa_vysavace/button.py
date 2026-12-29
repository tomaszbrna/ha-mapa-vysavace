"""Starts cleaning of the chosen rooms and goes on after an interruption."""

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import MapConfigEntry, VacuumPart


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MapConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the buttons."""
    async_add_entities([CleanSelected(entry, "clean_selected"), Resume(entry, "resume")])


class CleanSelected(VacuumPart, ButtonEntity):
    """Cleans the chosen rooms with the current suction power."""

    async def async_press(self) -> None:
        """Start, then clear the choice."""
        rooms = self.coordinator.rooms
        chosen = [room for room in rooms if room in self.coordinator.selected]
        await self.coordinator.clean_rooms(chosen)
        self.coordinator.selected.clear()
        self.coordinator.async_update_listeners()


class Resume(VacuumPart, ButtonEntity):
    """Goes on with an interrupted cleaning. Available only when there is one."""

    @property
    def available(self) -> bool:
        """Return whether there is something to finish."""
        return super().available and self.coordinator.can_resume

    @property
    def extra_state_attributes(self) -> dict[str, list[str]]:
        """Return the names of the rooms that are left."""
        rooms = self.coordinator.rooms
        return {"zbyva": [rooms[r] for r in self.coordinator.remaining if r in rooms]}

    async def async_press(self) -> None:
        """Go on."""
        await self.coordinator.resume()
