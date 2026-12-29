"""Decodes and draws the JSON map. No Home Assistant imports here."""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
import io
import json
import math
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

FONT = Path(__file__).parent / "DejaVuSans-Bold.ttf"
MAX_CELLS = 4_000_000
WALLS = {0, 255}
UNKNOWN = 127

BACKGROUND = (0, 0, 0, 0)
WALL = (96, 110, 130, 255)
FLOORS = (
    (168, 205, 240, 255),
    (246, 205, 170, 255),
    (180, 225, 190, 255),
    (225, 195, 235, 255),
    (250, 228, 160, 255),
    (170, 222, 222, 255),
    (240, 185, 190, 255),
    (205, 210, 225, 255),
)

Point = tuple[float, float]


class MapError(Exception):
    """The map file could not be read."""


@dataclass
class VacuumMap:
    """One decoded map. Points are in millimetres."""

    width: int
    height: int
    resolution: float
    x_min: float
    y_min: float
    cells: bytes
    map_id: int | None = None
    dock: Point | None = None
    path: list[Point] = field(default_factory=list)
    zones: list[tuple[bool, list[Point]]] = field(default_factory=list)

    @property
    def rooms(self) -> list[int]:
        """Return the room numbers used in the map."""
        return sorted(v for v in set(self.cells) if v not in WALLS and v != UNKNOWN)

    @property
    def floor_m2(self) -> float:
        """Return the mapped floor area."""
        count = len(self.cells) - sum(self.cells.count(v) for v in (*WALLS, UNKNOWN))
        return round(count * self.resolution**2, 1)


def lz4_block(data: bytes, size: int) -> bytes:
    """Decompress a raw LZ4 block that expands to exactly `size` bytes."""
    out = bytearray()
    pos, end = 0, len(data)

    def length(value: int) -> int:
        nonlocal pos
        if value == 15:
            while True:
                extra = data[pos]
                pos += 1
                value += extra
                if extra != 255:
                    break
        return value

    try:
        while pos < end:
            token = data[pos]
            pos += 1
            count = length(token >> 4)
            if pos + count > end:
                raise MapError("compressed map is cut short")
            out += data[pos : pos + count]
            pos += count
            if pos >= end:
                break
            offset = data[pos] | data[pos + 1] << 8
            pos += 2
            count = length(token & 15) + 4
            if not 0 < offset <= len(out) or len(out) + count > size:
                raise MapError("compressed map is damaged")
            start = len(out) - offset
            if offset >= count:
                out += out[start : start + count]
            else:
                piece = bytes(out[start:])
                out += (piece * (count // offset + 1))[:count]
    except IndexError as err:
        raise MapError("compressed map is cut short") from err
    if len(out) != size:
        raise MapError(f"map has {len(out)} cells, expected {size}")
    return bytes(out)


def _json(raw: bytes) -> dict[str, Any]:
    try:
        body = json.loads(raw)
    except ValueError as err:
        raise MapError(f"map is not JSON, it starts with {raw[:4].hex()}") from err
    data = body.get("data", body) if isinstance(body, dict) else None
    if not isinstance(data, dict):
        raise MapError("map JSON has no data object")
    return data


def _number(data: dict[str, Any], key: str) -> float:
    try:
        value = float(data[key])
    except (KeyError, TypeError, ValueError) as err:
        raise MapError(f"map field {key} is missing or not a number") from err
    if not math.isfinite(value):
        raise MapError(f"map field {key} is not finite")
    return value


def _points(value: Any) -> list[Point]:
    points = []
    for item in value if isinstance(value, list) else []:
        try:
            point = (float(item[0]), float(item[1]))
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        if all(map(math.isfinite, point)):
            points.append(point)
    return points


def decode(layout: bytes, path: bytes | None = None) -> VacuumMap:
    """Decode the layout file and the optional path file."""
    data = _json(layout)
    width, height = int(_number(data, "width")), int(_number(data, "height"))
    if width <= 0 or height <= 0 or width * height > MAX_CELLS:
        raise MapError(f"map size {width}x{height} is not valid")
    resolution = _number(data, "resolution")
    if resolution <= 0:
        raise MapError("map resolution is not positive")
    if not isinstance(data.get("map"), str):
        raise MapError("map field map is missing")
    try:
        packed = base64.b64decode(data["map"])
    except ValueError as err:
        raise MapError("map cells are not base64") from err
    size = width * height
    result = VacuumMap(
        width,
        height,
        resolution,
        _number(data, "x_min"),
        _number(data, "y_min"),
        packed if len(packed) == size else lz4_block(packed, size),
    )
    map_id = data.get("mapId")
    result.map_id = map_id if isinstance(map_id, int) else None
    dock = _points([data.get("chargeHandlePos")])
    result.dock = dock[0] if dock else None
    areas = data.get("area")
    for area in areas if isinstance(areas, list) else []:
        if isinstance(area, dict) and len(corners := _points(area.get("vertexs"))) > 1:
            result.zones.append((area.get("active") == "forbid", corners))
    if path:
        try:
            result.path = _points(_json(path).get("posArray"))
        except MapError:
            result.path = []
    return result


def describe(raw: bytes | None) -> dict[str, Any]:
    """Describe a file's structure without the map, names or positions."""
    if not raw:
        return {"bytes": 0}
    info: dict[str, Any] = {"bytes": len(raw), "starts_with": raw[:1].hex()}
    try:
        body = json.loads(raw)
    except ValueError:
        info["json"] = False
        return info

    def shape(value: Any, depth: int = 0) -> Any:
        if isinstance(value, dict) and depth < 4:
            return {str(k): shape(v, depth + 1) for k, v in value.items()}
        if isinstance(value, list):
            return [len(value), shape(value[0], depth + 1) if value else None]
        if isinstance(value, str):
            return f"str({len(value)})"
        return type(value).__name__

    info["json"] = shape(body)
    return info


def _name(code: Any) -> str:
    """Decode a name written as base-36 character codes joined with +."""
    if not isinstance(code, str) or not code:
        return ""
    try:
        return "".join(chr(int(part, 36)) for part in code.split("+")).strip()
    except (ValueError, OverflowError):
        return ""


def room_names(raw: Any) -> dict[int, str]:
    """Return the room names from the vacuum's own message, when it has them."""
    try:
        message = json.loads(base64.b64decode(raw))
    except (TypeError, ValueError):
        return {}
    names: dict[int, str] = {}

    def look(value: Any) -> None:
        if isinstance(value, list):
            for item in value:
                look(item)
        elif isinstance(value, dict):
            rooms = value.get("autoAreaValue")
            for room in rooms if isinstance(rooms, list) else []:
                if isinstance(room, dict) and isinstance(room.get("id"), int):
                    if name := _name(room.get("name")):
                        names[room["id"]] = name
            for item in value.values():
                look(item)

    look(message)
    return names


def coverage(vmap: VacuumMap, path: list[Point], radius: float = 0.17) -> dict[int, float]:
    """Return which share of each room's floor the vacuum drove over."""
    width, height = vmap.width, vmap.height
    reach = max(1, round(radius / vmap.resolution))
    disc = [
        (dx, dy)
        for dy in range(-reach, reach + 1)
        for dx in range(-reach, reach + 1)
        if dx * dx + dy * dy <= reach * reach
    ]
    centres: set[tuple[int, int]] = set()
    before: Point | None = None
    for point in path:
        here = _cell(vmap, point)
        start = before or here
        steps = max(1, math.ceil(math.dist(start, here)))
        if steps > width + height:
            before = here
            continue
        for step in range(steps + 1):
            part = step / steps
            centres.add(
                (
                    math.floor(start[0] + (here[0] - start[0]) * part),
                    math.floor(start[1] + (here[1] - start[1]) * part),
                )
            )
        before = here
    driven = {
        (y + dy) * width + x + dx
        for x, y in centres
        for dx, dy in disc
        if 0 <= x + dx < width and 0 <= y + dy < height
    }
    counts: dict[int, int] = {}
    for index in driven:
        counts[vmap.cells[index]] = counts.get(vmap.cells[index], 0) + 1
    return {room: counts.get(room, 0) / vmap.cells.count(room) for room in vmap.rooms}


def _cell(vmap: VacuumMap, point: Point) -> Point:
    """Return the map column and row of a point."""
    return (
        (point[0] / 1000 - vmap.x_min) / vmap.resolution,
        (point[1] / 1000 - vmap.y_min) / vmap.resolution,
    )


def room_at(vmap: VacuumMap, point: Point) -> int | None:
    """Return the room at a point."""
    col, row = map(math.floor, _cell(vmap, point))
    if not (0 <= col < vmap.width and 0 <= row < vmap.height):
        return None
    cell = vmap.cells[row * vmap.width + col]
    return None if cell in WALLS or cell == UNKNOWN else cell


def new_part(path: list[Point], old: list[Point]) -> list[Point]:
    """Return what was driven since `old`, whether the path went on or began anew."""
    return path[len(old) :] if path[: len(old)] == old else path


def room_command(map_id: int, rooms: list[int], now_ms: int) -> str:
    """Return the command that the phone app sends to clean chosen rooms."""
    command = {
        "dInfo": {"ts": str(now_ms), "userId": "0"},
        "data": {
            "cmds": [
                {
                    "data": {
                        "cleanId": [-3],
                        "extraAreas": [],
                        "mapId": map_id,
                        "segmentId": rooms,
                    },
                    "infoType": 21023,
                },
                {"data": {"mode": "reAppointClean"}, "infoType": 21005},
            ],
            "mainCmds": [21005],
        },
        "infoType": 30000,
    }
    return base64.b64encode(json.dumps(command, separators=(",", ":")).encode()).decode()


def _label_spot(
    vmap: VacuumMap, room: int, half_width: float, half_height: float
) -> tuple[Point, float] | None:
    """Return the spot nearest to the room's centre where a label fits inside.

    Sizes and the result are in cells. In a room too small for the label, the
    label sticks out as little as possible. The second value rates the spot: it is
    higher when the label lies on the floor, crosses no wall and is near the centre.
    """
    width = vmap.width
    spots = [divmod(i, width) for i, cell in enumerate(vmap.cells) if cell == room]
    if not spots:
        return None
    rows = [row for row, _ in spots]
    cols = [col for _, col in spots]
    top, left = min(rows), min(cols)
    high, wide = max(rows) - top + 1, max(cols) - left + 1
    # Halfway between the middle of the outline and the average of the floor.
    mid_row = (top + max(rows) + sum(rows) * 2 / len(rows)) / 4
    mid_col = (left + max(cols) + sum(cols) * 2 / len(cols)) / 4

    # Running totals give the floor under any rectangle in four lookups.
    total = [[0] * (wide + 1) for _ in range(high + 1)]
    for row in range(high):
        start = (row + top) * width + left
        for col, cell in enumerate(vmap.cells[start : start + wide]):
            if cell == room:
                total[row + 1][col + 1] = 1
            elif cell in WALLS:
                total[row + 1][col + 1] = -3
    for row in range(1, high + 1):
        line, above, run = total[row], total[row - 1], 0
        for col in range(1, wide + 1):
            run += line[col]
            line[col] = above[col] + run

    half_w, half_h = max(1, int(half_width)), max(1, int(half_height))
    area = (2 * half_w + 1) * (2 * half_h + 1)
    size = math.hypot(high, wide)

    def inside(r: int, c: int) -> float:
        """Return the share of the label that lies on the room's floor."""
        r0, r1 = max(0, r - half_h), min(high, r + half_h + 1)
        c0, c1 = max(0, c - half_w), min(wide, c + half_w + 1)
        if r0 >= r1 or c0 >= c1:
            return 0
        return (total[r1][c1] - total[r0][c1] - total[r1][c0] + total[r0][c0]) / area

    def cost(spot: tuple[int, int]) -> float:
        row, col = spot
        away = math.hypot(row - mid_row, col - mid_col) / size
        return 4 * (1 - inside(row - top, col - left)) + away

    row, col = min(spots, key=cost)
    r, c = row - top, col - left

    def even(at: Any, start: int, reach: int) -> float:
        """Move halfway between the walls, by no more than `reach`."""
        limit = at(start) - 0.01
        low = high_end = start
        while start - low < 2 * reach and at(low - 1) >= limit:
            low -= 1
        while high_end - start < 2 * reach and at(high_end + 1) >= limit:
            high_end += 1
        return (low + high_end) / 2

    c_even = even(lambda x: inside(r, x), c, half_w)
    r_even = even(lambda y: inside(y, round(c_even)), r, half_h)
    spot = (c_even + left + 0.5, r_even + top + 0.5)
    share = min(0.95, inside(round(r_even), round(c_even)))
    away = math.hypot(spot[1] - mid_row, spot[0] - mid_col) / size
    return spot, 4 * share - away


def draw(
    vmap: VacuumMap, names: dict[int, str] | None = None, target: int = 1000
) -> bytes:
    """Draw the map as a transparent PNG, cropped to the flat."""
    colors = {v: WALL for v in WALLS} | {UNKNOWN: BACKGROUND}
    colors |= {room: FLOORS[(room - 1) % len(FLOORS)] for room in vmap.rooms}
    grid = Image.frombytes("L", (vmap.width, vmap.height), vmap.cells)
    channels = [
        grid.point([colors.get(v, BACKGROUND)[i] for v in range(256)]) for i in range(4)
    ]
    image = Image.merge("RGBA", channels)
    box = channels[3].getbbox()
    if box is None:
        raise MapError("map is empty")
    left, top = max(0, box[0] - 3), max(0, box[1] - 3)
    right, bottom = min(vmap.width, box[2] + 3), min(vmap.height, box[3] + 3)
    image = image.crop((left, top, right, bottom))
    scale = max(1, min(12, target // max(image.size)))
    image = image.resize(
        (image.width * scale, image.height * scale), Image.Resampling.NEAREST
    ).transpose(Image.Transpose.FLIP_TOP_BOTTOM)

    def at(point: Point) -> Point:
        x = ((point[0] / 1000 - vmap.x_min) / vmap.resolution - left) * scale
        y = ((point[1] / 1000 - vmap.y_min) / vmap.resolution - top) * scale
        return x, image.height - y

    overlay = Image.new("RGBA", image.size)
    pen = ImageDraw.Draw(overlay)
    for forbidden, corners in vmap.zones:
        shape = [at(corner) for corner in corners]
        if not forbidden:
            continue
        if len(shape) > 2:
            pen.polygon(shape, fill=(220, 50, 50, 80), outline=(220, 50, 50, 255))
        else:
            pen.line(shape, fill=(220, 50, 50, 255), width=max(2, scale // 2))
    if len(vmap.path) > 1:
        pen.line(
            [at(p) for p in vmap.path],
            fill=(255, 255, 255, 220),
            width=max(1, scale // 3),
            joint="curve",
        )

    def dot(point: Point, color: tuple[int, int, int, int]) -> None:
        x, y = at(point)
        r = max(5, scale * 2)
        pen.ellipse((x - r, y - r, x + r, y + r), fill=color, outline="white", width=2)

    if vmap.dock:
        dot(vmap.dock, (60, 170, 90, 255))
    if vmap.path:
        dot(vmap.path[-1], (45, 110, 220, 255))
    base = max(20, image.width // 34)
    fonts = [ImageFont.truetype(str(FONT), round(base * k)) for k in (1, 0.88, 0.76)]
    for room in vmap.rooms:
        # Slivers are left without a label.
        if vmap.cells.count(room) * vmap.resolution**2 < 0.7:
            continue
        text = (names or {}).get(room) or str(room)
        options = []
        for step, font in enumerate(fonts):
            x0, y0, x1, y1 = font.getbbox(text, anchor="mm")
            found = _label_spot(
                vmap, room, (x1 - x0) / 2 / scale, (y1 - y0) / 2 / scale
            )
            if found:
                options.append((found[1] - 0.08 * step, found[0], font))
        if not options:
            continue
        # Smaller letters only where they bring the label nearer to the centre.
        _, spot, font = max(options, key=lambda option: option[0])
        pen.text(
            ((spot[0] - left) * scale, image.height - (spot[1] - top) * scale),
            text,
            font=font,
            anchor="mm",
            fill=(25, 30, 40, 255),
            stroke_width=3,
            stroke_fill=(255, 255, 255, 230),
        )
    image = Image.alpha_composite(image, overlay)
    buffer = io.BytesIO()
    image.save(buffer, "PNG", optimize=True)
    return buffer.getvalue()
