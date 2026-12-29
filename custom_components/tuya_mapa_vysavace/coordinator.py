"""Reads the vacuum often while it works and rarely otherwise."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_CLIENT_ID, CONF_CLIENT_SECRET, CONF_DEVICE_ID
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
    UpdateFailed,
)

from .api import TuyaError, TuyaMapClient
from .const import (
    ACTIVE_STATES,
    ACTIVITIES,
    CONF_SERVER,
    CONF_VACUUM,
    DOMAIN,
    INTERVAL_ACTIVE,
    INTERVAL_IDLE,
    MAX_ROOMS,
)
from .vacuum_map import MapError, VacuumMap, decode, describe, draw, room_command, room_names

_LOGGER = logging.getLogger(__name__)


@dataclass
class MapData:
    """A drawn map."""

    key: tuple[Any, ...]
    vmap: VacuumMap
    png: bytes


@dataclass
class VacuumData:
    """Everything known about the vacuum. Either part can be missing."""

    map: MapData | None = None
    status: dict[str, Any] = field(default_factory=dict)

    @property
    def activity(self) -> str | None:
        """Return the state in Home Assistant's words."""
        return ACTIVITIES.get(self.status.get("robot_state", ""))


type MapConfigEntry = ConfigEntry[MapCoordinator]


def _build(
    source: tuple[bytes, bytes | None], names: dict[int, str], key: tuple[Any, ...]
) -> MapData:
    vmap = decode(*source)
    return MapData(key, vmap, draw(vmap, names))


class MapCoordinator(DataUpdateCoordinator[VacuumData]):
    """Keeps the newest map and state."""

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
        self.errors: dict[str, str] = {}
        self._store: Store[dict[str, str]] = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self._seen_names: dict[int, str] = {}
        self.selected: set[int] = set()

    async def load_names(self) -> None:
        """Load the room names that the vacuum sent earlier."""
        saved = await self._store.async_load() or {}
        self._seen_names = {int(room): name for room, name in saved.items()}

    @property
    def names(self) -> dict[int, str]:
        """Return room names. Names typed in Home Assistant win."""
        typed = {
            room: name
            for room in range(1, MAX_ROOMS + 1)
            if (name := self.config_entry.options.get(f"room_{room}"))
        }
        return self._seen_names | typed

    def follow_vacuum(self) -> None:
        """Refresh whenever the original vacuum entity changes."""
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

    @property
    def rooms(self) -> dict[int, str]:
        """Return the rooms of the current map with their names."""
        vmap = self.data.map.vmap if self.data and self.data.map else None
        names = self.names
        return {
            room: names.get(room) or f"Místnost {room}"
            for room in (vmap.rooms if vmap else [])
        }

    async def clean_rooms(self, rooms: list[int], fan_mode: str | None = None) -> None:
        """Clean the given rooms, optionally with another suction power."""
        known = self.rooms
        if not rooms or any(room not in known for room in rooms):
            raise ServiceValidationError("Vyber aspoň jednu místnost, která je v mapě.")
        map_id = self.data.map.vmap.map_id if self.data.map else None
        if map_id is None:
            raise HomeAssistantError("Vysavač nemá uloženou mapu.")
        if fan_mode:
            await self._write("fan_mode", fan_mode)
            await asyncio.sleep(1)
        await self.send(
            "comm_raw", room_command(map_id, rooms, int(time.time() * 1000))
        )

    async def _write(self, code: str, value: Any) -> None:
        try:
            await self.client.set_property(code, value)
        except TuyaError as err:
            raise HomeAssistantError(f"Vysavač příkaz nepřijal: {err}") from err

    async def send(self, code: str, value: Any) -> None:
        """Send one setting to the vacuum and read the result."""
        await self._write(code, value)
        # The cloud shows the new value only after the vacuum confirms it.
        await asyncio.sleep(2)
        await self.async_refresh()

    async def _async_update_data(self) -> VacuumData:
        old = self.data or VacuumData()
        status = await self._read_status(old.status)
        new = VacuumData(old.map, status)
        other = self.hass.states.get(self.vacuum) if self.vacuum else None
        active = new.activity in ACTIVE_STATES or (
            new.activity is None and other is not None and other.state in ACTIVE_STATES
        )
        self.update_interval = INTERVAL_ACTIVE if active else INTERVAL_IDLE
        try:
            new.map = await self._read_map(old.map)
            self.errors.pop("map", None)
        except (TuyaError, MapError) as err:
            self._report("map", err)
        if "map" in self.errors and "status" in self.errors:
            raise UpdateFailed(f"Tuya: {self.errors['map']}")
        return new

    def _report(self, part: str, err: Exception) -> None:
        if part not in self.errors:
            _LOGGER.warning("Reading the %s failed: %s", part, err)
        self.errors[part] = str(err)

    async def _read_status(self, old: dict[str, Any]) -> dict[str, Any]:
        try:
            status = await self.client.properties()
        except TuyaError as err:
            self._report("status", err)
            return old
        self.errors.pop("status", None)
        found = room_names(status.get("comm_raw"))
        if found and found != self._seen_names:
            self._seen_names = found
            await self._store.async_save({str(k): v for k, v in found.items()})
        return status

    async def _read_map(self, old: MapData | None) -> MapData:
        source = await self.client.fetch()
        names = self.names
        key = (source, tuple(sorted(names.items())))
        if old and old.key == key:
            return old
        self.file_info = {"layout": describe(source[0]), "path": describe(source[1])}
        return await self.hass.async_add_executor_job(_build, source, names, key)


class VacuumPart(CoordinatorEntity[MapCoordinator]):
    """Shared base of the entities."""

    _attr_has_entity_name = True

    def __init__(self, entry: MapConfigEntry, key: str) -> None:
        super().__init__(entry.runtime_data)
        device_id = entry.data[CONF_DEVICE_ID]
        self._attr_translation_key = key
        self._attr_unique_id = f"{device_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)}, name=entry.title
        )

    @property
    def status(self) -> dict[str, Any]:
        """Return the vacuum's properties."""
        return self.coordinator.data.status if self.coordinator.data else {}
