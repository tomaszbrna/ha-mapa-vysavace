"""Downloads the map often while cleaning and rarely otherwise."""

from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_CLIENT_ID, CONF_CLIENT_SECRET, CONF_DEVICE_ID
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import TuyaError, TuyaMapClient
from .const import (
    ACTIVE_STATES,
    CONF_SERVER,
    CONF_VACUUM,
    DOMAIN,
    INTERVAL_ACTIVE,
    INTERVAL_IDLE,
)
from .vacuum_map import MapError, VacuumMap, decode, describe, draw

_LOGGER = logging.getLogger(__name__)


@dataclass
class MapData:
    """A drawn map."""

    source: tuple[bytes, bytes | None]
    vmap: VacuumMap
    png: bytes


type MapConfigEntry = ConfigEntry[MapCoordinator]


def _build(source: tuple[bytes, bytes | None]) -> MapData:
    vmap = decode(*source)
    return MapData(source, vmap, draw(vmap))


class MapCoordinator(DataUpdateCoordinator[MapData]):
    """Keeps the newest map."""

    config_entry: MapConfigEntry

    def __init__(self, hass: HomeAssistant, entry: MapConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=INTERVAL_IDLE,
        )
        self.client = TuyaMapClient(
            async_get_clientsession(hass),
            entry.data[CONF_SERVER],
            entry.data[CONF_CLIENT_ID],
            entry.data[CONF_CLIENT_SECRET],
            entry.data[CONF_DEVICE_ID],
        )
        self.vacuum: str | None = entry.data.get(CONF_VACUUM)
        self.file_info: dict[str, Any] = {}

    def follow_vacuum(self) -> None:
        """Refresh whenever the vacuum starts or stops working."""
        if self.vacuum:
            self.config_entry.async_on_unload(
                async_track_state_change_event(
                    self.hass, [self.vacuum], self._vacuum_changed
                )
            )

    @callback
    def _vacuum_changed(self, event: Event[EventStateChangedData]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        if new and (old is None or old.state != new.state):
            self.hass.async_create_task(self.async_request_refresh())

    async def _async_update_data(self) -> MapData:
        state = self.hass.states.get(self.vacuum) if self.vacuum else None
        active = state is not None and state.state in ACTIVE_STATES
        self.update_interval = INTERVAL_ACTIVE if active else INTERVAL_IDLE
        try:
            source = await self.client.fetch()
        except TuyaError as err:
            raise UpdateFailed(f"Tuya: {err}") from err
        if self.data and self.data.source == source:
            return self.data
        self.file_info = {"layout": describe(source[0]), "path": describe(source[1])}
        try:
            return await self.hass.async_add_executor_job(_build, source)
        except MapError as err:
            # Structure only: no map, names, positions or links.
            _LOGGER.debug("Unreadable map structure: %s", self.file_info)
            raise UpdateFailed(f"Mapu nejde přečíst: {err}") from err
