"""The vacuum with its real state."""

from typing import Any

import voluptuous as vol

from homeassistant.components.vacuum import (
    Segment,
    StateVacuumEntity,
    VacuumActivity,
    VacuumEntityFeature,
)
from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.helpers import config_validation as cv, entity_platform
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import FAN_MODES
from .coordinator import MapConfigEntry, VacuumPart
from .czech import understand


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MapConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the vacuum."""
    async_add_entities([Vacuum(entry, "vacuum")])
    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service(
        "clean_rooms",
        {
            vol.Required("rooms"): vol.All(cv.ensure_list, [vol.Coerce(int)]),
            vol.Optional("fan_mode"): vol.In(FAN_MODES),
        },
        "async_clean_rooms",
    )
    platform.async_register_entity_service(
        "czech_command",
        {vol.Required("text"): cv.string},
        "async_czech_command",
        supports_response=SupportsResponse.OPTIONAL,
    )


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
        | VacuumEntityFeature.CLEAN_AREA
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

    async def async_get_segments(self) -> list[Segment]:
        """Return the rooms, so that they can be matched to areas."""
        return [
            Segment(id=str(room), name=name)
            for room, name in self.coordinator.rooms.items()
        ]

    async def async_clean_segments(self, segment_ids: list[str], **kwargs: Any) -> None:
        """Clean the rooms matched to the requested areas."""
        await self.coordinator.clean_rooms([int(room) for room in segment_ids])

    async def async_clean_rooms(
        self, rooms: list[int], fan_mode: str | None = None
    ) -> None:
        """Clean rooms by their number in the map."""
        await self.coordinator.clean_rooms(rooms, fan_mode)

    async def async_czech_command(self, text: str) -> dict[str, str]:
        """Do what a Czech sentence says and return a spoken answer."""
        plan = understand(text, self.coordinator.rooms)
        if not plan.everything and not plan.rooms:
            return {"odpoved": "Nerozuměl jsem, kterou místnost mám uklidit."}
        if plan.everything:
            if plan.fan_mode:
                await self.coordinator.send("fan_mode", plan.fan_mode)
            await self.coordinator.send("clean_switch", True)
        else:
            await self.coordinator.clean_rooms(plan.rooms, plan.fan_mode)
        return {"odpoved": plan.answer(self.coordinator.rooms)}
