"""Choice of rooms for the next cleaning."""

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import MapConfigEntry, VacuumPart


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MapConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a switch for every room, also for rooms that appear later."""
    coordinator = entry.runtime_data
    added: set[int] = set()

    @callback
    def add_new() -> None:
        new = [room for room in coordinator.rooms if room not in added]
        added.update(new)
        if new:
            async_add_entities(RoomSwitch(entry, room) for room in new)

    add_new()
    entry.async_on_unload(coordinator.async_add_listener(add_new))


class RoomSwitch(VacuumPart, SwitchEntity):
    """Whether a room is chosen."""

    _attr_icon = "mdi:floor-plan"

    def __init__(self, entry: MapConfigEntry, room: int) -> None:
        super().__init__(entry, f"room_{room}")
        self._attr_translation_key = None
        self._room = room

    @property
    def name(self) -> str:
        """Return the room name."""
        return self.coordinator.names.get(self._room) or f"Místnost {self._room}"

    @property
    def available(self) -> bool:
        """Return whether the room is in the map."""
        return super().available and self._room in self.coordinator.rooms

    @property
    def is_on(self) -> bool:
        """Return whether the room is chosen."""
        return self._room in self.coordinator.selected

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Choose the room."""
        self.coordinator.selected.add(self._room)
        self.coordinator.async_update_listeners()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Leave the room out."""
        self.coordinator.selected.discard(self._room)
        self.coordinator.async_update_listeners()
