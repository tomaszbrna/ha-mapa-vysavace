"""The map as an image entity."""

from typing import Any

from homeassistant.components.image import ImageEntity
from homeassistant.const import CONF_DEVICE_ID
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import MapConfigEntry, MapCoordinator, MapData


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MapConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the map."""
    async_add_entities([MapImage(hass, entry)])


class MapImage(CoordinatorEntity[MapCoordinator], ImageEntity):
    """Map of the flat."""

    _attr_has_entity_name = True
    _attr_translation_key = "map"
    _attr_content_type = "image/png"

    def __init__(self, hass: HomeAssistant, entry: MapConfigEntry) -> None:
        CoordinatorEntity.__init__(self, entry.runtime_data)
        ImageEntity.__init__(self, hass)
        device_id = entry.data[CONF_DEVICE_ID]
        self._attr_unique_id = f"{device_id}_map"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)}, name=entry.title
        )
        self._shown: MapData | None = None
        self._take()

    @callback
    def _take(self) -> None:
        data = self.coordinator.data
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
        """Return a few numbers about the map."""
        if not self._shown:
            return {}
        vmap = self._shown.vmap
        return {"pocet_mistnosti": len(vmap.rooms), "plocha_m2": vmap.floor_m2}
