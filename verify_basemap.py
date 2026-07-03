#!/usr/bin/env python3
"""Verify a pinned local PMTiles extract against its provenance manifest."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Iterator


WORKSPACE = Path(__file__).resolve().parent


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provenance", type=Path)
    return parser.parse_args()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run_cli(cli: Path, *arguments: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [str(cli), *arguments],
        cwd=WORKSPACE,
        check=False,
        capture_output=True,
    )


def varint(data: bytes, offset: int) -> tuple[int, int]:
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


def protobuf_fields(data: bytes) -> Iterator[tuple[int, int, bytes | int]]:
    offset = 0
    while offset < len(data):
        tag, offset = varint(data, offset)
        field_number, wire_type = tag >> 3, tag & 7
        if wire_type == 0:
            value, offset = varint(data, offset)
        elif wire_type == 1:
            value, offset = data[offset : offset + 8], offset + 8
        elif wire_type == 2:
            length, offset = varint(data, offset)
            value, offset = data[offset : offset + length], offset + length
        elif wire_type == 5:
            value, offset = data[offset : offset + 4], offset + 4
        else:
            raise ValueError(f"Unsupported protobuf wire type: {wire_type}")
        yield field_number, wire_type, value


def mvt_layer_names(tile: bytes) -> list[str]:
    names: list[str] = []
    for field_number, wire_type, value in protobuf_fields(tile):
        if field_number != 3 or wire_type != 2 or not isinstance(value, bytes):
            continue
        for layer_field, layer_wire, layer_value in protobuf_fields(value):
            if layer_field == 1 and layer_wire == 2 and isinstance(layer_value, bytes):
                names.append(layer_value.decode("utf-8"))
                break
    return names


def main() -> int:
    args = parse_args()
    provenance_path = args.provenance.resolve()
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    archive = WORKSPACE / provenance["output"]["repo_relative_path"]
    cli = WORKSPACE / provenance["tool"]["repo_relative_executable"]
    checks: dict[str, bool] = {}
    details: dict[str, Any] = {}

    checks["archive_exists"] = archive.is_file()
    checks["cli_exists"] = cli.is_file()
    if not all(checks.values()):
        print(json.dumps({"passed": False, "checks": checks}, indent=2))
        return 1

    archive_hash = sha256(archive)
    cli_hash = sha256(cli)
    checks["archive_sha256"] = archive_hash == provenance["output"]["sha256"]
    checks["archive_size"] = archive.stat().st_size == provenance["output"]["bytes"]
    checks["cli_sha256"] = cli_hash == provenance["tool"]["executable_sha256"]
    details["archive_sha256"] = archive_hash
    details["cli_sha256"] = cli_hash

    version = run_cli(cli, "version")
    version_text = version.stdout.decode("utf-8", errors="replace").strip()
    checks["cli_version"] = (
        version.returncode == 0
        and provenance["tool"]["version"] in version_text
        and provenance["tool"]["commit"] in version_text
    )
    details["cli_version"] = version_text

    verify = run_cli(cli, "verify", str(archive))
    checks["pmtiles_verify"] = verify.returncode == 0

    header_result = run_cli(cli, "show", str(archive), "--header-json")
    metadata_result = run_cli(cli, "show", str(archive), "--metadata")
    if header_result.returncode or metadata_result.returncode:
        checks["pmtiles_inspection"] = False
    else:
        checks["pmtiles_inspection"] = True
        header = json.loads(header_result.stdout)
        metadata = json.loads(metadata_result.stdout)
        expected = provenance["output"]
        checks["header_bounds"] = header["bounds"] == expected["bounds"]
        checks["header_zooms"] = (
            header["minzoom"] == expected["minzoom"]
            and header["maxzoom"] == expected["maxzoom"]
        )
        checks["header_tile_format"] = (
            header["tile_type"] == expected["tile_type"]
            and header["tile_compression"] == expected["tile_compression"]
        )
        checks["metadata_version"] = metadata["version"] == provenance["source"]["version"]
        checks["metadata_osm_time"] = (
            metadata["planetiler:osm:osmosisreplicationtime"]
            == provenance["source"]["osm_replication_time"]
        )
        checks["metadata_attribution"] = "OpenStreetMap" in metadata["attribution"]

    probe = provenance["output"]["probe"]
    z, x, y = (str(value) for value in probe["zxy"])
    tile_result = run_cli(cli, "tile", str(archive), z, x, y)
    checks["probe_fetch"] = tile_result.returncode == 0 and bool(tile_result.stdout)
    if checks["probe_fetch"]:
        compressed = tile_result.stdout
        decoded = gzip.decompress(compressed)
        layers = mvt_layer_names(decoded)
        checks["probe_hash"] = hashlib.sha256(compressed).hexdigest() == probe["sha256"]
        checks["probe_layers"] = sorted(layers) == sorted(probe["layers"])
        details["probe_layers"] = layers

    passed = all(checks.values())
    print(
        json.dumps(
            {"passed": passed, "checks": checks, "details": details},
            indent=2,
        )
    )
    return 0 if passed else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1)
