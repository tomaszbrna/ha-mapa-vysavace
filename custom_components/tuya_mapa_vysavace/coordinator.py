"""Reads the vacuum often while it works and rarely otherwise."""

from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass, field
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
    JOB_LIFETIME,
    LAST_ROOM_DONE,
    MAX_ROOMS,
    ROOM_DONE,
)
from .vacuum_map import (
    MapError,
    VacuumMap,
    coverage,
    decode,
    describe,
    draw,
    new_part,
    room_at,
    room_command,
    room_names,
)

_LOGGER = logging.getLogger(__name__)


@dataclass
class MapData:
    """A drawn map."""

    key: tuple[Any, ...]
    vmap: VacuumMap
    png: bytes
    # Share of each room cleaned since the current job began, and the last room.
    cleaned: dict[int, float] = field(default_factory=dict)
    last_room: int | None = None


@dataclass
class Job:
    """The cleaning that runs now, kept so that it can be finished later."""

    rooms: list[int]
    started: float
    old_path: list[tuple[float, float]] = field(default_factory=list)
    interrupted: bool = False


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
    source: tuple[bytes, bytes | None],
    names: dict[int, str],
    key: tuple[Any, ...],
    old_path: list[tuple[float, float]],
) -> MapData:
    vmap = decode(*source)
    path = new_part(vmap.path, old_path)
    return MapData(
        key,
        vmap,
        draw(vmap, names),
        coverage(vmap, path),
        room_at(vmap, path[-1]) if path else None,
    )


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
        self.job: Job | None = None
        self._job_store: Store[dict[str, Any]] = Store(
            hass, 1, f"{DOMAIN}.{entry.entry_id}.job"
        )

    async def load_saved(self) -> None:
        """Load the room names that the vacuum sent earlier and the last job."""
        if job := await self._job_store.async_load():
            job["old_path"] = [(x, y) for x, y in job["old_path"]]
            self.job = Job(**job)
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
        await self._write(
            "comm_raw", room_command(map_id, rooms, int(time.time() * 1000))
        )
        await self._begin(rooms)
        await asyncio.sleep(2)
        await self.async_refresh()

    async def clean_all(self) -> None:
        """Clean everything."""
        await self._write("clean_switch", True)
        await self._begin(list(self.rooms))
        await asyncio.sleep(2)
        await self.async_refresh()

    async def _begin(self, rooms: list[int]) -> None:
        path = list(self.data.map.vmap.path) if self.data and self.data.map else []
        self.job = Job(list(rooms), time.time(), path)
        await self._save_job()

    async def _save_job(self) -> None:
        if self.job:
            await self._job_store.async_save(asdict(self.job))

    @property
    def remaining(self) -> list[int]:
        """Return the rooms of the current job that are not cleaned yet."""
        if self.job is None:
            return []
        done = self.data.map if self.data else None
        return [
            room
            for room in self.job.rooms
            if done is None
            or done.cleaned.get(room, 0)
            < (LAST_ROOM_DONE if room == done.last_room else ROOM_DONE)
        ]

    @property
    def can_resume(self) -> bool:
        """Return whether a cleaning was interrupted and something is left."""
        if self.data and self.data.activity == "paused":
            return True
        return bool(
            self.job
            and self.job.interrupted
            and time.time() - self.job.started < JOB_LIFETIME
            and self.remaining
        )

    async def resume(self) -> None:
        """Go on with an interrupted cleaning.

        The vacuum is asked to go on by itself first, because only it knows the
        exact spot. When it forgot the job, only the unfinished rooms are cleaned.
        """
        if not self.can_resume:
            raise ServiceValidationError("Není v čem pokračovat, úklid nebyl přerušený.")
        await self.send("pause_switch", False)
        for _ in range(4):
            if self.data.activity == "cleaning":
                return
            await asyncio.sleep(3)
            await self.async_refresh()
        if self.data.activity == "cleaning":
            return
        rooms = [room for room in self.remaining if room in self.rooms]
        if not rooms:
            raise ServiceValidationError("Vysavač nepokračuje a nevím, co zbývá uklidit.")
        await self.clean_rooms(rooms)

    async def _watch_job(self, activity: str | None) -> None:
        """Notice a cleaning started elsewhere, and one that was interrupted."""
        job = self.job
        if activity == "cleaning":
            fresh = job and time.time() - job.started < JOB_LIFETIME
            if not fresh or (not job.interrupted and not self.remaining):
                if self.rooms:
                    await self._begin(list(self.rooms))
            elif job.interrupted:
                job.interrupted = False
                await self._save_job()
        elif activity in ("error", "paused") and job and not job.interrupted:
            job.interrupted = True
            await self._save_job()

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
        if self.data and new.activity != old.activity:
            await self._watch_job(new.activity)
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
        job = self.job
        key = (source, tuple(sorted(names.items())), job.started if job else None)
        if old and old.key == key:
            return old
        self.file_info = {"layout": describe(source[0]), "path": describe(source[1])}
        return await self.hass.async_add_executor_job(
            _build, source, names, key, job.old_path if job else []
        )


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
