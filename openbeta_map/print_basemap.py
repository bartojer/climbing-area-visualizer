"""Decode local PMTiles/MVT basemap geometry for print maps.

The print pipeline needs offline basemap geometry but the PMTiles CLI binary is
not a tracked project dependency. This module implements the small PMTiles v3
and Mapbox Vector Tile subset needed by the Dierkes print archive so PDF builds
stay reproducible from repository data plus the local PMTiles artifact verified
by provenance.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator


WORKSPACE = Path(__file__).resolve().parent.parent
DEFAULT_BASEMAP_PROVENANCE = Path("data/basemaps/dierkes/20260703/provenance.json")
PRINT_BASEMAP_ZOOM = 15
PRINT_BASEMAP_LAYERS = frozenset(
    ("earth", "landuse", "water", "roads", "boundaries", "buildings", "pois")
)


@dataclass(frozen=True)
class BasemapGeometry:
    layer: str
    geometry_type: str
    paths: tuple[tuple[tuple[float, float], ...], ...]
    properties: dict[str, Any]


@dataclass(frozen=True)
class PMTilesHeader:
    spec_version: int
    root_directory_offset: int
    root_directory_length: int
    leaf_directory_offset: int
    tile_data_offset: int
    internal_compression: int
    tile_compression: int
    tile_type: int
    max_zoom: int


@dataclass(frozen=True)
class TileEntry:
    tile_id: int
    offset: int
    length: int
    run_length: int


@dataclass(frozen=True)
class PrintBasemap:
    bounds: tuple[float, float, float, float]
    attribution: str
    source_version: str
    source_date: str
    geometries: tuple[BasemapGeometry, ...]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _varint(data: bytes, offset: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while True:
        if offset >= len(data):
            raise ValueError("Truncated protobuf varint")
        byte = data[offset]
        offset += 1
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            return value, offset
        shift += 7
        if shift > 63:
            raise ValueError("Invalid protobuf varint")


def _protobuf_fields(data: bytes) -> Iterator[tuple[int, int, bytes | int]]:
    offset = 0
    while offset < len(data):
        tag, offset = _varint(data, offset)
        field_number, wire_type = tag >> 3, tag & 7
        if wire_type == 0:
            value, offset = _varint(data, offset)
        elif wire_type == 1:
            value, offset = data[offset : offset + 8], offset + 8
        elif wire_type == 2:
            length, offset = _varint(data, offset)
            value, offset = data[offset : offset + length], offset + length
        elif wire_type == 5:
            value, offset = data[offset : offset + 4], offset + 4
        else:
            raise ValueError(f"Unsupported protobuf wire type: {wire_type}")
        yield field_number, wire_type, value


def _packed_varints(data: bytes) -> tuple[int, ...]:
    values: list[int] = []
    offset = 0
    while offset < len(data):
        value, offset = _varint(data, offset)
        values.append(value)
    return tuple(values)


def _decompress(data: bytes, compression: int) -> bytes:
    if compression in (0, 1):
        return data
    if compression == 2:
        return gzip.decompress(data)
    raise ValueError(f"Unsupported PMTiles compression: {compression}")


def _uint64(data: bytes, offset: int) -> int:
    return int.from_bytes(data[offset : offset + 8], "little", signed=False)


def _read_pmtiles_header(archive: Path) -> PMTilesHeader:
    data = archive.read_bytes()[:127]
    if len(data) < 127 or data[:7] != b"PMTiles":
        raise ValueError("Basemap archive is not a PMTiles file")
    spec_version = data[7]
    if spec_version != 3:
        raise ValueError(f"Unsupported PMTiles spec version: {spec_version}")
    return PMTilesHeader(
        spec_version=spec_version,
        root_directory_offset=_uint64(data, 8),
        root_directory_length=_uint64(data, 16),
        leaf_directory_offset=_uint64(data, 40),
        tile_data_offset=_uint64(data, 56),
        internal_compression=data[97],
        tile_compression=data[98],
        tile_type=data[99],
        max_zoom=data[101],
    )


def _read_range(archive: Path, offset: int, length: int) -> bytes:
    with archive.open("rb") as handle:
        handle.seek(offset)
        data = handle.read(length)
    if len(data) != length:
        raise ValueError("PMTiles range read returned fewer bytes than expected")
    return data


def _deserialize_directory(data: bytes) -> list[TileEntry]:
    state = {"data": data, "offset": 0}

    def read() -> int:
        value, offset = _varint(state["data"], state["offset"])
        state["offset"] = offset
        return value

    count = read()
    entries: list[TileEntry] = []
    last_id = 0
    for _ in range(count):
        delta = read()
        entries.append(TileEntry(last_id + delta, 0, 0, 1))
        last_id += delta
    run_lengths = [read() for _ in range(count)]
    lengths = [read() for _ in range(count)]
    offsets: list[int] = []
    for index in range(count):
        encoded_offset = read()
        if encoded_offset == 0 and index > 0:
            offsets.append(offsets[index - 1] + lengths[index - 1])
        else:
            offsets.append(encoded_offset - 1)
    return [
        TileEntry(
            tile_id=entry.tile_id,
            offset=offsets[index],
            length=lengths[index],
            run_length=run_lengths[index],
        )
        for index, entry in enumerate(entries)
    ]


def _rotate(n: int, x: int, y: int, rx: int, ry: int) -> tuple[int, int]:
    if ry == 0:
        if rx != 0:
            return n - 1 - y, n - 1 - x
        return y, x
    return x, y


def _zxy_to_tile_id(z: int, x: int, y: int) -> int:
    """Return the PMTiles v3 Hilbert tile id for a z/x/y coordinate."""
    if z > 26:
        raise ValueError("Tile zoom level exceeds PMTiles safe integer limit")
    if x >= 1 << z or y >= 1 << z:
        raise ValueError("Tile x/y outside zoom level bounds")
    tile_id = ((1 << z) * (1 << z) - 1) // 3
    step_index = z - 1
    current_x, current_y = x, y
    step = 1 << step_index
    while step > 0:
        rx = current_x & step
        ry = current_y & step
        tile_id += (3 * rx ^ ry) * (1 << step_index)
        current_x, current_y = _rotate(step, current_x, current_y, rx, ry)
        step >>= 1
        step_index -= 1
    return tile_id


def _find_tile(entries: list[TileEntry], tile_id: int) -> TileEntry | None:
    left = 0
    right = len(entries) - 1
    while left <= right:
        index = (left + right) >> 1
        comparison = tile_id - entries[index].tile_id
        if comparison > 0:
            left = index + 1
        elif comparison < 0:
            right = index - 1
        else:
            return entries[index]
    if right >= 0:
        entry = entries[right]
        if entry.run_length == 0 or tile_id - entry.tile_id < entry.run_length:
            return entry
    return None


def _root_directory(archive: Path, header: PMTilesHeader) -> list[TileEntry]:
    data = _read_range(
        archive,
        header.root_directory_offset,
        header.root_directory_length,
    )
    return _deserialize_directory(_decompress(data, header.internal_compression))


def _directory(
    archive: Path, header: PMTilesHeader, offset: int, length: int
) -> list[TileEntry]:
    data = _read_range(archive, offset, length)
    return _deserialize_directory(_decompress(data, header.internal_compression))


def _fetch_tile(
    archive: Path,
    header: PMTilesHeader,
    root_directory: list[TileEntry],
    z: int,
    x: int,
    y: int,
) -> bytes | None:
    tile_id = _zxy_to_tile_id(z, x, y)
    directory_offset = header.root_directory_offset
    directory_length = header.root_directory_length
    directory = root_directory
    for depth in range(4):
        entry = _find_tile(directory, tile_id)
        if entry is None:
            return None
        if entry.run_length > 0:
            data = _read_range(
                archive,
                header.tile_data_offset + entry.offset,
                entry.length,
            )
            return _decompress(data, header.tile_compression)
        directory_offset = header.leaf_directory_offset + entry.offset
        directory_length = entry.length
        directory = _directory(archive, header, directory_offset, directory_length)
    raise ValueError("Maximum PMTiles directory depth exceeded")


def _zigzag(value: int) -> int:
    return (value >> 1) ^ (-(value & 1))


def _decode_value(data: bytes) -> Any:
    result: Any = None
    for field_number, wire_type, value in _protobuf_fields(data):
        if field_number == 1 and wire_type == 2 and isinstance(value, bytes):
            result = value.decode("utf-8")
        elif field_number in (4, 5) and wire_type == 0 and isinstance(value, int):
            result = value
        elif field_number == 6 and wire_type == 0 and isinstance(value, int):
            result = _zigzag(value)
        elif field_number == 7 and wire_type == 0 and isinstance(value, int):
            result = bool(value)
    return result


def _decode_geometry(
    commands: tuple[int, ...], declared_type: int
) -> tuple[str, tuple[tuple[tuple[int, int], ...], ...]]:
    paths: list[list[tuple[int, int]]] = []
    current: list[tuple[int, int]] = []
    x = 0
    y = 0
    offset = 0
    while offset < len(commands):
        command_integer = commands[offset]
        offset += 1
        command = command_integer & 0x7
        count = command_integer >> 3
        if command in (1, 2):
            if command == 1 and current:
                paths.append(current)
                current = []
            for _ in range(count):
                if offset + 1 >= len(commands):
                    raise ValueError("Truncated MVT geometry command")
                x += _zigzag(commands[offset])
                y += _zigzag(commands[offset + 1])
                offset += 2
                current.append((x, y))
        elif command == 7:
            if current and current[0] != current[-1]:
                current.append(current[0])
        else:
            raise ValueError(f"Unsupported MVT geometry command: {command}")
    if current:
        paths.append(current)
    if declared_type == 1:
        geometry_type = "point"
        minimum_points = 1
    elif declared_type == 3:
        geometry_type = "polygon"
        minimum_points = 2
    else:
        geometry_type = "line"
        minimum_points = 2
    return geometry_type, tuple(tuple(path) for path in paths if len(path) >= minimum_points)


def _decode_feature(
    data: bytes,
    layer_name: str,
    keys: list[str],
    values: list[Any],
    extent: int,
    z: int,
    x: int,
    y: int,
) -> BasemapGeometry | None:
    tags: tuple[int, ...] = ()
    geometry_type = 0
    commands: tuple[int, ...] = ()
    for field_number, wire_type, value in _protobuf_fields(data):
        if field_number == 2 and wire_type == 2 and isinstance(value, bytes):
            tags = _packed_varints(value)
        elif field_number == 3 and wire_type == 0 and isinstance(value, int):
            geometry_type = value
        elif field_number == 4 and wire_type == 2 and isinstance(value, bytes):
            commands = _packed_varints(value)
    if geometry_type not in (1, 2, 3) or not commands:
        return None
    properties: dict[str, Any] = {}
    for index in range(0, len(tags) - 1, 2):
        key_index = tags[index]
        value_index = tags[index + 1]
        if key_index < len(keys) and value_index < len(values):
            properties[keys[key_index]] = values[value_index]
    decoded_type, integer_paths = _decode_geometry(commands, geometry_type)
    if not integer_paths:
        return None
    paths = tuple(
        tuple(_tile_point_to_lonlat(z, x, y, px, py, extent) for px, py in path)
        for path in integer_paths
    )
    return BasemapGeometry(layer_name, decoded_type, paths, properties)


def _decode_layer(data: bytes, z: int, x: int, y: int) -> list[BasemapGeometry]:
    name = ""
    extent = 4096
    keys: list[str] = []
    values: list[Any] = []
    feature_messages: list[bytes] = []
    for field_number, wire_type, value in _protobuf_fields(data):
        if field_number == 1 and wire_type == 2 and isinstance(value, bytes):
            name = value.decode("utf-8")
        elif field_number == 2 and wire_type == 2 and isinstance(value, bytes):
            feature_messages.append(value)
        elif field_number == 3 and wire_type == 2 and isinstance(value, bytes):
            keys.append(value.decode("utf-8"))
        elif field_number == 4 and wire_type == 2 and isinstance(value, bytes):
            values.append(_decode_value(value))
        elif field_number == 5 and wire_type == 0 and isinstance(value, int):
            extent = value
    if name not in PRINT_BASEMAP_LAYERS:
        return []
    geometries: list[BasemapGeometry] = []
    for feature_message in feature_messages:
        feature = _decode_feature(feature_message, name, keys, values, extent, z, x, y)
        if feature is not None:
            geometries.append(feature)
    return geometries


def _decode_mvt(tile: bytes, z: int, x: int, y: int) -> list[BasemapGeometry]:
    geometries: list[BasemapGeometry] = []
    for field_number, wire_type, value in _protobuf_fields(tile):
        if field_number == 3 and wire_type == 2 and isinstance(value, bytes):
            geometries.extend(_decode_layer(value, z, x, y))
    return geometries


def _tile_point_to_lonlat(
    z: int, tile_x: int, tile_y: int, point_x: int, point_y: int, extent: int
) -> tuple[float, float]:
    scale = 2**z
    global_x = (tile_x + point_x / extent) / scale
    global_y = (tile_y + point_y / extent) / scale
    longitude = global_x * 360.0 - 180.0
    latitude = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * global_y))))
    return longitude, latitude


def _tile_range(bounds: tuple[float, float, float, float], zoom: int) -> tuple[range, range]:
    west, south, east, north = bounds
    scale = 2**zoom

    def tile_x(longitude: float) -> int:
        return int((longitude + 180.0) / 360.0 * scale)

    def tile_y(latitude: float) -> int:
        radians = math.radians(latitude)
        return int((1 - math.asinh(math.tan(radians)) / math.pi) / 2 * scale)

    min_x = max(0, tile_x(west))
    max_x = min(scale - 1, tile_x(east))
    min_y = max(0, tile_y(north))
    max_y = min(scale - 1, tile_y(south))
    return range(min_x, max_x + 1), range(min_y, max_y + 1)


def _bounds_intersect(
    geometry: BasemapGeometry, bounds: tuple[float, float, float, float]
) -> bool:
    west, south, east, north = bounds
    for path in geometry.paths:
        for longitude, latitude in path:
            if west <= longitude <= east and south <= latitude <= north:
                return True
    return False


def load_print_basemap(
    provenance_path: Path = DEFAULT_BASEMAP_PROVENANCE,
    *,
    zoom: int = PRINT_BASEMAP_ZOOM,
) -> PrintBasemap:
    """Load and decode printable basemap geometry from a verified PMTiles file."""
    resolved_provenance = provenance_path.resolve()
    provenance = json.loads(resolved_provenance.read_text(encoding="utf-8"))
    output = provenance["output"]
    source = provenance["source"]
    archive = WORKSPACE / output["repo_relative_path"]
    if not archive.is_file():
        raise FileNotFoundError(f"Basemap archive not found: {archive}")
    if archive.stat().st_size != output["bytes"] or _sha256(archive) != output["sha256"]:
        raise ValueError("Basemap archive no longer matches provenance")
    header = _read_pmtiles_header(archive)
    if header.tile_type != 1:
        raise ValueError(f"Basemap archive is not MVT: {header.tile_type}")
    if zoom > header.max_zoom or zoom > int(output["maxzoom"]):
        raise ValueError(f"Basemap zoom {zoom} exceeds archive maxzoom {output['maxzoom']}")
    bounds = tuple(float(value) for value in output["bounds"])
    tile_x_values, tile_y_values = _tile_range(bounds, zoom)
    root_directory = _root_directory(archive, header)
    geometries: list[BasemapGeometry] = []
    for tile_x in tile_x_values:
        for tile_y in tile_y_values:
            tile = _fetch_tile(archive, header, root_directory, zoom, tile_x, tile_y)
            if tile is None:
                continue
            geometries.extend(
                geometry
                for geometry in _decode_mvt(tile, zoom, tile_x, tile_y)
                if _bounds_intersect(geometry, bounds)
            )
    if not geometries:
        raise ValueError("No printable basemap geometry decoded from PMTiles archive")
    return PrintBasemap(
        bounds=bounds,
        attribution=str(source["attribution"]),
        source_version=str(source["version"]),
        source_date=str(source["osm_replication_time"]),
        geometries=tuple(geometries),
    )
