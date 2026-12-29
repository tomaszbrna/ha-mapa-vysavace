"""The map as an image entity."""

from typing import Any

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import MapConfigEntry, MapData, VacuumPart


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MapConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the map."""
    async_add_entities([MapImage(hass, entry)])


class MapImage(VacuumPart, ImageEntity):
    """Map of the flat."""

    _attr_content_type = "image/png"

    def __init__(self, hass: HomeAssistant, entry: MapConfigEntry) -> None:
        VacuumPart.__init__(self, entry, "map")
        ImageEntity.__init__(self, hass)
        self._shown: MapData | None = None
        self._take()

    @callback
    def _take(self) -> None:
        data = self.coordinator.data.map if self.coordinator.data else None
        if data is not None and data is not self._shown:
            self._shown = data
            self._attr_image_last_updated = dt_util.utcnow()

    @callback
    def _handle_coordinator_update(self) -> None:
        self._take()
        super()._handle_coordinator_update()

    async def async_image(self) -> bytes | None:
        """Return the picture."""
        return self._shown.png if self._shown else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return a few facts about the map."""
        if not self._shown:
            return {}
        vmap, names = self._shown.vmap, self.coordinator.names
        return {
            "pocet_mistnosti": len(vmap.rooms),
            "plocha_m2": vmap.floor_m2,
            "mistnosti": {
                str(room): {
                    "nazev": names.get(room),
                    "m2": round(vmap.cells.count(room) * vmap.resolution**2, 1),
                }
                for room in vmap.rooms
            },
        }
