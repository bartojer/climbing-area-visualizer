"""Resumable OpenBeta area-tree capture and normalized Parquet export."""

from __future__ import annotations

import hashlib
import json
import os
import uuid as uuid_lib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

import duckdb

from .graphql import GraphQLClient


IDAHO_UUID = "f4466c3f-1d59-56da-9fa9-8ef51d12d53e"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def atomic_write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(temporary, path)


def validate_uuid(value: str) -> str:
    try:
        return str(uuid_lib.UUID(value))
    except ValueError as exc:
        raise ValueError(f"Invalid OpenBeta area UUID: {value}") from exc


@dataclass(frozen=True)
class SnapshotPaths:
    root: Path

    @property
    def raw_areas(self) -> Path:
        return self.root / "raw" / "areas"

    @property
    def state(self) -> Path:
        return self.root / "state.json"

    @property
    def areas_jsonl(self) -> Path:
        return self.root / "normalized" / "areas.jsonl"

    @property
    def climbs_jsonl(self) -> Path:
        return self.root / "normalized" / "climbs.jsonl"

    @property
    def areas_parquet(self) -> Path:
        return self.root / "areas.parquet"

    @property
    def climbs_parquet(self) -> Path:
        return self.root / "climbs.parquet"

    @property
    def manifest(self) -> Path:
        return self.root / "manifest.json"

    def area_cache(self, area_uuid: str) -> Path:
        return self.raw_areas / f"{area_uuid}.json"


class IdahoSnapshotBuilder:
    def __init__(
        self,
        output_dir: Path,
        client: GraphQLClient | None = None,
        root_uuid: str = IDAHO_UUID,
        batch_size: int = 10,
        progress: Callable[[str], None] | None = None,
    ) -> None:
        if batch_size < 1 or batch_size > 25:
            raise ValueError("batch_size must be between 1 and 25")
        self.paths = SnapshotPaths(output_dir.resolve())
        self.client = client or GraphQLClient()
        self.root_uuid = validate_uuid(root_uuid)
        self.batch_size = batch_size
        self.progress = progress

    def _initial_state(self) -> dict[str, Any]:
        return {
            "root_uuid": self.root_uuid,
            "capture_started_at": utc_now(),
            "pending": [self.root_uuid],
            "parents": {self.root_uuid: None},
            "visited": [],
            "complete": False,
        }

    def load_state(self) -> dict[str, Any]:
        if not self.paths.state.exists():
            state = self._initial_state()
            atomic_write_json(self.paths.state, state)
            return state
        state = json.loads(self.paths.state.read_text(encoding="utf-8"))
        if state.get("root_uuid") != self.root_uuid:
            raise RuntimeError(
                f"Existing state root {state.get('root_uuid')} does not match {self.root_uuid}"
            )
        return state

    @staticmethod
    def _area_query(area_uuids: list[str]) -> str:
        aliases = []
        for index, area_uuid in enumerate(area_uuids):
            aliases.append(
                f"""
                a{index}: area(uuid: \"{area_uuid}\") {{
                  uuid
                  area_name
                  pathTokens
                  metadata {{ lat lng }}
                  children {{ uuid area_name }}
                  climbs {{
                    uuid
                    name
                    grades {{ yds french }}
                    type {{ trad sport bouldering mixed tr }}
                    metadata {{ lat lng }}
                  }}
                }}
                """
            )
        return "query IdahoSnapshot {" + "".join(aliases) + "}"

    def _fetch_uncached(self, area_uuids: list[str], parents: dict[str, str | None]) -> None:
        if not area_uuids:
            return
        data = self.client.request(self._area_query(area_uuids))
        fetched_at = utc_now()
        for index, area_uuid in enumerate(area_uuids):
            area = data.get(f"a{index}")
            if not area:
                raise RuntimeError(f"OpenBeta returned no area for UUID {area_uuid}")
            actual_uuid = str(area.get("uuid") or "").lower()
            if actual_uuid != area_uuid:
                raise RuntimeError(
                    f"OpenBeta UUID mismatch: requested {area_uuid}, received {actual_uuid}"
                )
            atomic_write_json(
                self.paths.area_cache(area_uuid),
                {
                    "parent_uuid": parents.get(area_uuid),
                    "fetched_at": fetched_at,
                    "area": area,
                },
            )

    def capture(self, max_areas: int | None = None) -> dict[str, Any]:
        state = self.load_state()
        if state.get("complete"):
            return state

        pending = list(state.get("pending", []))
        visited = set(state.get("visited", []))
        parents: dict[str, str | None] = dict(state.get("parents", {}))

        while pending:
            if max_areas is not None and len(visited) >= max_areas:
                break

            batch: list[str] = []
            while pending and len(batch) < self.batch_size:
                area_uuid = validate_uuid(pending.pop(0)).lower()
                if area_uuid not in visited and area_uuid not in batch:
                    batch.append(area_uuid)
            if max_areas is not None:
                remaining = max_areas - len(visited)
                keep = max(0, remaining)
                overflow = batch[keep:]
                batch = batch[:keep]
                pending = overflow + pending
            if not batch:
                continue

            uncached = [
                area_uuid
                for area_uuid in batch
                if not self.paths.area_cache(area_uuid).exists()
            ]
            self._fetch_uncached(uncached, parents)

            for area_uuid in batch:
                cache = json.loads(
                    self.paths.area_cache(area_uuid).read_text(encoding="utf-8")
                )
                cached_parent = cache.get("parent_uuid")
                if parents.get(area_uuid) != cached_parent:
                    raise RuntimeError(
                        f"Cached parent mismatch for {area_uuid}: "
                        f"{cached_parent} vs {parents.get(area_uuid)}"
                    )
                area = cache["area"]
                for child in area.get("children") or []:
                    child_uuid = validate_uuid(str(child.get("uuid"))).lower()
                    known_parent = parents.get(child_uuid)
                    if known_parent is not None and known_parent != area_uuid:
                        raise RuntimeError(
                            f"Area {child_uuid} has multiple parents: {known_parent}, {area_uuid}"
                        )
                    parents[child_uuid] = area_uuid
                    if child_uuid not in visited and child_uuid not in pending:
                        pending.append(child_uuid)
                visited.add(area_uuid)

            state.update(
                {
                    "pending": pending,
                    "parents": parents,
                    "visited": sorted(visited),
                    "complete": not pending,
                }
            )
            if not pending:
                state["capture_completed_at"] = utc_now()
            atomic_write_json(self.paths.state, state)
            if self.progress:
                self.progress(
                    f"Cached {len(visited):,} areas; {len(pending):,} pending"
                )

        return state

    def _load_cached_areas(self, visited: Iterable[str]) -> list[dict[str, Any]]:
        records = []
        for area_uuid in sorted(visited):
            path = self.paths.area_cache(area_uuid)
            if not path.exists():
                raise RuntimeError(f"Missing cached area response: {path}")
            records.append(json.loads(path.read_text(encoding="utf-8")))
        return records

    @staticmethod
    def _capture_id(records: Iterable[dict[str, Any]]) -> str:
        digest = hashlib.sha256()
        for record in records:
            area = record["area"]
            digest.update(str(area.get("uuid") or "").encode("ascii"))
            digest.update(json.dumps(record, sort_keys=True).encode("utf-8"))
        return digest.hexdigest()[:16]

    @staticmethod
    def _write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> int:
        path.parent.mkdir(parents=True, exist_ok=True)
        count = 0
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            for row in rows:
                handle.write(json.dumps(row, sort_keys=True, separators=(",", ":")))
                handle.write("\n")
                count += 1
        return count

    @staticmethod
    def _copy_jsonl_to_parquet(jsonl: Path, parquet: Path) -> None:
        parquet.parent.mkdir(parents=True, exist_ok=True)
        jsonl_sql = str(jsonl).replace("'", "''")
        parquet_sql = str(parquet).replace("'", "''")
        con = duckdb.connect(database=":memory:")
        try:
            con.execute(
                f"COPY (SELECT * FROM read_json_auto('{jsonl_sql}', "
                "format='newline_delimited')) "
                f"TO '{parquet_sql}' (FORMAT PARQUET, COMPRESSION ZSTD)"
            )
        finally:
            con.close()

    def normalize(self) -> dict[str, Any]:
        state = self.load_state()
        if not state.get("complete"):
            raise RuntimeError("Snapshot capture is incomplete; resume it before normalization")
        records = self._load_cached_areas(state["visited"])
        capture_id = self._capture_id(records)

        area_rows: list[dict[str, Any]] = []
        climb_rows_by_id: dict[str, dict[str, Any]] = {}
        for record in records:
            area = record["area"]
            area_uuid = str(area["uuid"]).lower()
            metadata = area.get("metadata") or {}
            children = area.get("children") or []
            climbs = area.get("climbs") or []
            area_rows.append(
                {
                    "area_uuid": area_uuid,
                    "parent_uuid": record.get("parent_uuid"),
                    "area_name": str(area.get("area_name") or ""),
                    "path_tokens": [str(token) for token in area.get("pathTokens") or []],
                    "latitude": metadata.get("lat"),
                    "longitude": metadata.get("lng"),
                    "child_uuids": [str(child["uuid"]).lower() for child in children],
                    "direct_climb_count": len(climbs),
                    "capture_id": capture_id,
                }
            )

            for climb in climbs:
                climb_uuid = str(climb.get("uuid") or "").lower()
                if not climb_uuid:
                    raise RuntimeError(f"Area {area_uuid} contains a climb without a UUID")
                existing = climb_rows_by_id.get(climb_uuid)
                if existing and existing["area_uuid"] != area_uuid:
                    raise RuntimeError(
                        f"Climb {climb_uuid} has multiple owners: "
                        f"{existing['area_uuid']}, {area_uuid}"
                    )
                grades = climb.get("grades") or {}
                climb_type = climb.get("type") or {}
                climb_metadata = climb.get("metadata") or {}
                climb_rows_by_id[climb_uuid] = {
                    "climb_uuid": climb_uuid,
                    "area_uuid": area_uuid,
                    "climb_name": str(climb.get("name") or ""),
                    "grade_yds": str(grades.get("yds") or ""),
                    "grade_french": str(grades.get("french") or ""),
                    "is_top_rope": climb_type.get("tr") is True,
                    "is_sport": climb_type.get("sport") is True,
                    "is_trad": climb_type.get("trad") is True,
                    "is_boulder": climb_type.get("bouldering") is True,
                    "is_mixed": climb_type.get("mixed") is True,
                    "latitude": climb_metadata.get("lat"),
                    "longitude": climb_metadata.get("lng"),
                    "capture_id": capture_id,
                }

        area_rows.sort(key=lambda row: row["area_uuid"])
        climb_rows = sorted(climb_rows_by_id.values(), key=lambda row: row["climb_uuid"])
        self._write_jsonl(self.paths.areas_jsonl, area_rows)
        self._write_jsonl(self.paths.climbs_jsonl, climb_rows)
        self._copy_jsonl_to_parquet(self.paths.areas_jsonl, self.paths.areas_parquet)
        self._copy_jsonl_to_parquet(self.paths.climbs_jsonl, self.paths.climbs_parquet)

        fetched_times = [record["fetched_at"] for record in records]
        manifest = {
            "schema_version": 1,
            "capture_id": capture_id,
            "root_area_uuid": self.root_uuid,
            "capture_started_at": state.get("capture_started_at"),
            "capture_completed_at": state.get("capture_completed_at"),
            "first_response_at": min(fetched_times) if fetched_times else None,
            "last_response_at": max(fetched_times) if fetched_times else None,
            "atomic_snapshot": False,
            "area_count": len(area_rows),
            "climb_count": len(climb_rows),
            "files": {
                "areas_parquet": self.paths.areas_parquet.name,
                "climbs_parquet": self.paths.climbs_parquet.name,
            },
        }
        atomic_write_json(self.paths.manifest, manifest)
        return manifest

    def run(self, max_areas: int | None = None) -> dict[str, Any] | None:
        state = self.capture(max_areas=max_areas)
        if not state.get("complete"):
            return None
        return self.normalize()
