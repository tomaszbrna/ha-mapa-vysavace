"""The vacuum with its real state."""

from typing import Any

from homeassistant.components.vacuum import (
    StateVacuumEntity,
    VacuumActivity,
    VacuumEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import FAN_MODES
from .coordinator import MapConfigEntry, VacuumPart


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MapConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the vacuum."""
    async_add_entities([Vacuum(entry, "vacuum")])


class Vacuum(VacuumPart, StateVacuumEntity):
    """Vacuum controlled through the Tuya cloud project."""

    _attr_fan_speed_list = FAN_MODES
    _attr_supported_features = (
        VacuumEntityFeature.STATE
        | VacuumEntityFeature.START
        | VacuumEntityFeature.PAUSE
        | VacuumEntityFeature.STOP
        | VacuumEntityFeature.RETURN_HOME
        | VacuumEntityFeature.LOCATE
        | VacuumEntityFeature.FAN_SPEED
    )

    @property
    def activity(self) -> VacuumActivity | None:
        """Return what the vacuum does."""
        data = self.coordinator.data
        return VacuumActivity(data.activity) if data and data.activity else None

    @property
    def fan_speed(self) -> str | None:
        """Return the suction power."""
        return self.status.get("fan_mode")

    async def async_start(self) -> None:
        """Start cleaning, or go on after a pause."""
        if self.activity == VacuumActivity.PAUSED:
            await self.coordinator.send("pause_switch", False)
        else:
            await self.coordinator.send("clean_switch", True)

    async def async_pause(self) -> None:
        """Pause."""
        await self.coordinator.send("pause_switch", True)

    async def async_stop(self, **kwargs: Any) -> None:
        """End the cleaning."""
        await self.coordinator.send("clean_switch", False)

    async def async_return_to_base(self, **kwargs: Any) -> None:
        """Go to the dock."""
        await self.coordinator.send("charge_switch", True)

    async def async_locate(self, **kwargs: Any) -> None:
        """Make a sound."""
        await self.coordinator.send("seek_robot", True)

    async def async_set_fan_speed(self, fan_speed: str, **kwargs: Any) -> None:
        """Change the suction power."""
        await self.coordinator.send("fan_mode", fan_speed)
