"""Suction power and water level."""

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import FAN_MODES, WATER_MODES
from .coordinator import MapConfigEntry, VacuumPart


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MapConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the settings."""
    async_add_entities(
        [
            VacuumSelect(entry, "fan_mode", FAN_MODES),
            VacuumSelect(entry, "water_mode", WATER_MODES),
        ]
    )


class VacuumSelect(VacuumPart, SelectEntity):
    """One setting of the vacuum."""

    def __init__(self, entry: MapConfigEntry, code: str, options: list[str]) -> None:
        super().__init__(entry, code)
        self._code = code
        self._attr_options = options

    @property
    def available(self) -> bool:
        """Return whether the vacuum reports this setting."""
        return super().available and self._code in self.status

    @property
    def current_option(self) -> str | None:
        """Return the current level."""
        value = self.status.get(self._code)
        return value if value in self.options else None

    async def async_select_option(self, option: str) -> None:
        """Change the level."""
        await self.coordinator.send(self._code, option)
