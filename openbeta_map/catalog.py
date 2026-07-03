"""Project a normalized OpenBeta snapshot into offline map catalog assets."""

from __future__ import annotations

import hashlib
import json
import math
import uuid as uuid_lib
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import duckdb

from .classification import (
    ClassifiedRoute,
    Matrix,
    RouteRecord,
    classify_route,
    count_matrix,
    empty_matrix,
    matrix_add,
    matrix_total,
)
from .icons import render_compact_icon_svg


CATALOG_SCHEMA_VERSION = 2
DIRECT_ROUTES_NAMESPACE = uuid_lib.UUID("5ab68d6e-918e-5b4e-b8b7-b40f783ac1a2")


@dataclass(frozen=True)
class AreaRecord:
    area_uuid: str
    parent_uuid: str | None
    area_name: str
    path_tokens: tuple[str, ...]
    latitude: float | None
    longitude: float | None
    child_uuids: tuple[str, ...]


@dataclass
class CatalogNode:
    node_id: str
    source_area_uuid: str
    parent_id: str | None
    name: str
    kind: str
    synthetic: bool
    path_tokens: tuple[str, ...]
    source_latitude: float | None
    source_longitude: float | None
    child_ids: list[str] = field(default_factory=list)
    direct_routes: list[ClassifiedRoute] = field(default_factory=list, repr=False)
    direct_matrix: Matrix = field(default_factory=empty_matrix)
    matrix: Matrix = field(default_factory=empty_matrix)
    direct_candidate_count: int = 0
    candidate_count: int = 0
    direct_exclusions: dict[str, int] = field(default_factory=dict)
    exclusions: dict[str, int] = field(default_factory=dict)
    latitude: float | None = None
    longitude: float | None = None
    coordinate_source: str = "missing"
    bounds: tuple[float, float, float, float] | None = None
    depth: int = 0
    display: bool = False
    min_zoom: int = 4
    max_zoom: int = 17
    runtime_child_ids: list[str] = field(default_factory=list)
    icon_id: str | None = None

    @property
    def included_count(self) -> int:
        return matrix_total(self.matrix)


@dataclass
class RuntimeFeature:
    feature_id: str
    name: str
    kind: str
    member_node_ids: tuple[str, ...]
    latitude: float
    longitude: float
    matrix: Matrix
    candidate_count: int
    exclusions: dict[str, int]
    icon_id: str

    @property
    def included_count(self) -> int:
        return matrix_total(self.matrix)


def is_valid_coordinate(latitude: Any, longitude: Any) -> bool:
    return (
        isinstance(latitude, (int, float))
        and not isinstance(latitude, bool)
        and isinstance(longitude, (int, float))
        and not isinstance(longitude, bool)
        and math.isfinite(latitude)
        and math.isfinite(longitude)
        and -90 <= latitude <= 90
        and -180 <= longitude <= 180
    )


def midpoint(points: Iterable[tuple[float, float]]) -> tuple[float, float] | None:
    materialized = list(points)
    if not materialized:
        return None
    latitudes = [point[0] for point in materialized]
    longitudes = [point[1] for point in materialized]
    return (
        (min(latitudes) + max(latitudes)) / 2,
        (min(longitudes) + max(longitudes)) / 2,
    )


def point_bounds(points: Iterable[tuple[float, float]]) -> tuple[float, float, float, float] | None:
    materialized = list(points)
    if not materialized:
        return None
    latitudes = [point[0] for point in materialized]
    longitudes = [point[1] for point in materialized]
    return min(longitudes), min(latitudes), max(longitudes), max(latitudes)


def folder_segment(node: CatalogNode) -> str:
    prefix = "s" if node.synthetic else "a"
    return f"{prefix}-{node.node_id.replace('-', '')[:12]}"


def matrix_icon_id(matrix: Matrix) -> str:
    encoded = json.dumps(matrix, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "chart-" + hashlib.sha256(encoded).hexdigest()[:16]


class CatalogBuilder:
    def __init__(self, snapshot_dir: Path, output_root: Path) -> None:
        self.snapshot_dir = snapshot_dir.resolve()
        self.output_root = output_root.resolve()
        manifest_path = self.snapshot_dir / "manifest.json"
        if not manifest_path.exists():
            raise FileNotFoundError(f"Snapshot manifest not found: {manifest_path}")
        self.snapshot_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.capture_id = str(self.snapshot_manifest["capture_id"])
        self.build_id = f"{self.capture_id}-c{CATALOG_SCHEMA_VERSION}"
        self.output_dir = self.output_root / self.build_id
        self.areas: dict[str, AreaRecord] = {}
        self.routes: list[RouteRecord] = []
        self.nodes: dict[str, CatalogNode] = {}
        self.root_id = str(self.snapshot_manifest["root_area_uuid"]).lower()

    def load_snapshot(self) -> None:
        areas_path = self.snapshot_dir / str(
            self.snapshot_manifest["files"]["areas_parquet"]
        )
        climbs_path = self.snapshot_dir / str(
            self.snapshot_manifest["files"]["climbs_parquet"]
        )
        if not areas_path.exists() or not climbs_path.exists():
            raise FileNotFoundError("Snapshot Parquet files are missing")

        con = duckdb.connect(database=":memory:")
        try:
            area_rows = con.execute(
                """
                SELECT
                    CAST(area_uuid AS VARCHAR),
                    CAST(parent_uuid AS VARCHAR),
                    area_name,
                    path_tokens,
                    latitude,
                    longitude,
                    child_uuids
                FROM read_parquet(?)
                """,
                [str(areas_path)],
            ).fetchall()
            climb_rows = con.execute(
                """
                SELECT
                    CAST(climb_uuid AS VARCHAR),
                    CAST(area_uuid AS VARCHAR),
                    climb_name,
                    grade_yds,
                    grade_french,
                    is_top_rope,
                    is_sport,
                    is_trad,
                    is_boulder,
                    is_mixed,
                    latitude,
                    longitude
                FROM read_parquet(?)
                """,
                [str(climbs_path)],
            ).fetchall()
        finally:
            con.close()

        self.areas = {
            row[0].lower(): AreaRecord(
                area_uuid=row[0].lower(),
                parent_uuid=row[1].lower() if row[1] else None,
                area_name=row[2] or "",
                path_tokens=tuple(row[3] or []),
                latitude=row[4],
                longitude=row[5],
                child_uuids=tuple(str(value).lower() for value in (row[6] or [])),
            )
            for row in area_rows
        }
        self.routes = [
            RouteRecord(
                climb_id=row[0].lower(),
                area_uuid=row[1].lower(),
                climb_name=row[2] or "",
                grade_yds=row[3] or "",
                grade_french=row[4] or "",
                is_top_rope=row[5] is True,
                is_sport=row[6] is True,
                is_trad=row[7] is True,
                is_boulder=row[8] is True,
                is_mixed=row[9] is True,
                latitude=row[10],
                longitude=row[11],
            )
            for row in climb_rows
        ]

    def validate_tree(self) -> None:
        if self.root_id not in self.areas:
            raise RuntimeError(f"Snapshot root is missing from areas: {self.root_id}")
        for area in self.areas.values():
            if area.area_uuid == self.root_id:
                if area.parent_uuid is not None:
                    raise RuntimeError("Snapshot root must not have a parent within the capture")
            elif area.parent_uuid not in self.areas:
                raise RuntimeError(
                    f"Area {area.area_uuid} references missing parent {area.parent_uuid}"
                )
            for child_uuid in area.child_uuids:
                child = self.areas.get(child_uuid)
                if child is None:
                    raise RuntimeError(
                        f"Area {area.area_uuid} references missing child {child_uuid}"
                    )
                if child.parent_uuid != area.area_uuid:
                    raise RuntimeError(
                        f"Parent/child mismatch: {area.area_uuid} -> {child_uuid}"
                    )
        for route in self.routes:
            if route.area_uuid not in self.areas:
                raise RuntimeError(
                    f"Climb {route.climb_id} references missing area {route.area_uuid}"
                )

    def project_nodes(self) -> None:
        classified_by_area: dict[str, list[ClassifiedRoute]] = defaultdict(list)
        for route in self.routes:
            classified_by_area[route.area_uuid].append(classify_route(route))

        for area in self.areas.values():
            self.nodes[area.area_uuid] = CatalogNode(
                node_id=area.area_uuid,
                source_area_uuid=area.area_uuid,
                parent_id=area.parent_uuid,
                name=area.area_name,
                kind="area",
                synthetic=False,
                path_tokens=area.path_tokens,
                source_latitude=area.latitude,
                source_longitude=area.longitude,
                child_ids=list(area.child_uuids),
            )

        for area in self.areas.values():
            direct_routes = classified_by_area.get(area.area_uuid, [])
            node = self.nodes[area.area_uuid]
            if node.child_ids and direct_routes:
                synthetic_id = str(
                    uuid_lib.uuid5(
                        DIRECT_ROUTES_NAMESPACE, f"openbeta-direct:{area.area_uuid}"
                    )
                )
                synthetic = CatalogNode(
                    node_id=synthetic_id,
                    source_area_uuid=area.area_uuid,
                    parent_id=area.area_uuid,
                    name="Direct Routes",
                    kind="direct_routes",
                    synthetic=True,
                    path_tokens=area.path_tokens + ("Direct Routes",),
                    source_latitude=None,
                    source_longitude=None,
                    direct_routes=direct_routes,
                )
                self.nodes[synthetic_id] = synthetic
                node.child_ids.append(synthetic_id)
            else:
                node.direct_routes = direct_routes

    def aggregate(self) -> None:
        visiting: set[str] = set()
        complete: set[str] = set()

        def visit(node_id: str, depth: int) -> None:
            if node_id in visiting:
                raise RuntimeError(f"Cycle detected at catalog node {node_id}")
            if node_id in complete:
                return
            visiting.add(node_id)
            node = self.nodes[node_id]
            node.depth = depth
            node.direct_matrix = count_matrix(node.direct_routes)
            node.direct_candidate_count = len(node.direct_routes)
            node.direct_exclusions = dict(
                Counter(
                    item.exclusion_reason
                    for item in node.direct_routes
                    if not item.included
                )
            )

            child_matrices = []
            child_exclusions: Counter[str] = Counter()
            child_candidates = 0
            for child_id in node.child_ids:
                visit(child_id, depth + 1)
                child = self.nodes[child_id]
                child_matrices.append(child.matrix)
                child_exclusions.update(child.exclusions)
                child_candidates += child.candidate_count

            node.matrix = matrix_add(node.direct_matrix, *child_matrices)
            node.exclusions = dict(Counter(node.direct_exclusions) + child_exclusions)
            node.candidate_count = node.direct_candidate_count + child_candidates
            if matrix_total(node.matrix) + sum(node.exclusions.values()) != node.candidate_count:
                raise RuntimeError(f"Candidate accounting mismatch at {node.node_id}")
            visiting.remove(node_id)
            complete.add(node_id)

        visit(self.root_id, 0)
        if len(complete) != len(self.nodes):
            missing = sorted(set(self.nodes) - complete)
            raise RuntimeError(f"Catalog contains disconnected nodes: {missing[:5]}")

        included_routes = sum(1 for route in self.routes if classify_route(route).included)
        if self.nodes[self.root_id].included_count != included_routes:
            raise RuntimeError("Root matrix does not equal the number of included routes")

    def resolve_coordinates(self) -> None:
        leaf_points_by_node: dict[str, list[tuple[float, float]]] = {}

        def resolve(node_id: str) -> list[tuple[float, float]]:
            node = self.nodes[node_id]
            child_leaf_points: list[tuple[float, float]] = []
            for child_id in node.child_ids:
                child_leaf_points.extend(resolve(child_id))

            source_valid = is_valid_coordinate(
                node.source_latitude, node.source_longitude
            )
            route_points = [
                (item.route.latitude, item.route.longitude)
                for item in node.direct_routes
                if is_valid_coordinate(item.route.latitude, item.route.longitude)
            ]
            if source_valid:
                node.latitude = float(node.source_latitude)
                node.longitude = float(node.source_longitude)
                node.coordinate_source = "openbeta"
            elif route_points:
                node.latitude, node.longitude = midpoint(route_points) or (None, None)
                node.coordinate_source = "direct_route_midpoint"
            elif child_leaf_points:
                node.latitude, node.longitude = midpoint(child_leaf_points) or (None, None)
                node.coordinate_source = "descendant_midpoint"

            if child_leaf_points:
                leaf_points = child_leaf_points
            elif is_valid_coordinate(node.latitude, node.longitude):
                leaf_points = [(float(node.latitude), float(node.longitude))]
            else:
                leaf_points = []
            node.bounds = point_bounds(leaf_points or route_points)
            leaf_points_by_node[node_id] = leaf_points
            return leaf_points

        resolve(self.root_id)

        def fill_from_ancestor(
            node_id: str, ancestor_coordinate: tuple[float, float] | None
        ) -> None:
            node = self.nodes[node_id]
            current = (
                (float(node.latitude), float(node.longitude))
                if is_valid_coordinate(node.latitude, node.longitude)
                else None
            )
            if current is None and ancestor_coordinate is not None and node.included_count:
                node.latitude, node.longitude = ancestor_coordinate
                node.coordinate_source = "ancestor_fallback"
                current = ancestor_coordinate
                if node.bounds is None:
                    node.bounds = point_bounds([ancestor_coordinate])
            for child_id in node.child_ids:
                fill_from_ancestor(child_id, current or ancestor_coordinate)

        root = self.nodes[self.root_id]
        if not is_valid_coordinate(root.latitude, root.longitude) and root.included_count:
            raise RuntimeError("No usable coordinate exists anywhere in the snapshot")
        fill_from_ancestor(self.root_id, None)

    def select_display_nodes(self) -> None:
        for node in self.nodes.values():
            positive_children = [
                child_id
                for child_id in node.child_ids
                if self.nodes[child_id].included_count > 0
            ]
            node.display = node.included_count > 0 and (
                node.node_id == self.root_id
                or node.direct_candidate_count > 0
                or len(positive_children) != 1
                or not positive_children
            )

        def nearest_display_descendants(node_id: str) -> list[str]:
            result = []
            for child_id in self.nodes[node_id].child_ids:
                child = self.nodes[child_id]
                if child.included_count <= 0:
                    continue
                if child.display:
                    result.append(child_id)
                else:
                    result.extend(nearest_display_descendants(child_id))
            return result

        for node in self.nodes.values():
            if node.display:
                node.runtime_child_ids = nearest_display_descendants(node.node_id)

    @staticmethod
    def _mercator_pixel(latitude: float, longitude: float) -> tuple[float, float]:
        latitude = max(-85.05112878, min(85.05112878, latitude))
        x = (longitude + 180) / 360 * 256
        radians = math.radians(latitude)
        y = (
            1
            - math.asinh(math.tan(radians)) / math.pi
        ) / 2 * 256
        return x, y

    @classmethod
    def _reveal_zoom(
        cls, points: Iterable[tuple[float, float]], target_pixels: float = 96
    ) -> int:
        projected = [cls._mercator_pixel(lat, lng) for lat, lng in points]
        if len(projected) < 2:
            return 16
        span = max(
            max(point[0] for point in projected) - min(point[0] for point in projected),
            max(point[1] for point in projected) - min(point[1] for point in projected),
        )
        if span <= 0:
            return 16
        return max(4, min(16, math.ceil(math.log2(target_pixels / span))))

    def assign_semantic_zoom(self) -> None:
        def assign(node_id: str, min_zoom: int) -> None:
            node = self.nodes[node_id]
            node.min_zoom = min_zoom
            children = [
                self.nodes[child_id]
                for child_id in node.runtime_child_ids
                if is_valid_coordinate(
                    self.nodes[child_id].latitude,
                    self.nodes[child_id].longitude,
                )
            ]
            if not children:
                node.max_zoom = 17
                return
            reveal = max(
                min_zoom + 1,
                self._reveal_zoom(
                    [(float(child.latitude), float(child.longitude)) for child in children]
                ),
            )
            reveal = min(16, reveal)
            node.max_zoom = reveal
            for child in children:
                assign(child.node_id, reveal)

        assign(self.root_id, 4)

    def assign_icons(self) -> dict[str, str]:
        icons: dict[str, str] = {}
        for node in self.nodes.values():
            if node.included_count <= 0:
                continue
            node.icon_id = matrix_icon_id(node.matrix)
            icons.setdefault(node.icon_id, render_compact_icon_svg(node.matrix, size=64))
        return icons

    @staticmethod
    def _runtime_feature_for_node(node: CatalogNode) -> RuntimeFeature:
        if node.icon_id is None or node.latitude is None or node.longitude is None:
            raise RuntimeError(f"Node {node.node_id} is not ready for runtime output")
        return RuntimeFeature(
            feature_id=node.node_id,
            name=node.name,
            kind=node.kind,
            member_node_ids=(node.node_id,),
            latitude=float(node.latitude),
            longitude=float(node.longitude),
            matrix=node.matrix,
            candidate_count=node.candidate_count,
            exclusions=node.exclusions,
            icon_id=node.icon_id,
        )

    @classmethod
    def _cluster_runtime_features(
        cls,
        features: list[RuntimeFeature],
        zoom: int,
        collision_pixels: float = 36,
    ) -> list[RuntimeFeature]:
        current = features
        for _ in range(20):
            parents = list(range(len(current)))

            def find(index: int) -> int:
                while parents[index] != index:
                    parents[index] = parents[parents[index]]
                    index = parents[index]
                return index

            def union(left: int, right: int) -> None:
                left_root = find(left)
                right_root = find(right)
                if left_root != right_root:
                    parents[right_root] = left_root

            projected = [
                tuple(value * (2**zoom) for value in cls._mercator_pixel(
                    feature.latitude, feature.longitude
                ))
                for feature in current
            ]
            for left in range(len(current)):
                for right in range(left + 1, len(current)):
                    if math.dist(projected[left], projected[right]) < collision_pixels:
                        union(left, right)

            components: dict[int, list[RuntimeFeature]] = defaultdict(list)
            for index, feature in enumerate(current):
                components[find(index)].append(feature)
            if all(len(component) == 1 for component in components.values()):
                return current

            merged: list[RuntimeFeature] = []
            for component in components.values():
                if len(component) == 1:
                    merged.append(component[0])
                    continue
                member_ids = tuple(
                    sorted(
                        member_id
                        for feature in component
                        for member_id in feature.member_node_ids
                    )
                )
                center = midpoint(
                    (feature.latitude, feature.longitude) for feature in component
                )
                if center is None:
                    raise AssertionError("Cluster component has no coordinates")
                matrix = matrix_add(*(feature.matrix for feature in component))
                exclusions: Counter[str] = Counter()
                for feature in component:
                    exclusions.update(feature.exclusions)
                digest = hashlib.sha256(
                    f"{zoom}:".encode("ascii") + ":".join(member_ids).encode("ascii")
                ).hexdigest()[:16]
                merged.append(
                    RuntimeFeature(
                        feature_id=f"cluster-z{zoom:02d}-{digest}",
                        name=f"{len(member_ids)} nearby areas",
                        kind="cluster",
                        member_node_ids=member_ids,
                        latitude=center[0],
                        longitude=center[1],
                        matrix=matrix,
                        candidate_count=sum(
                            feature.candidate_count for feature in component
                        ),
                        exclusions=dict(exclusions),
                        icon_id=matrix_icon_id(matrix),
                    )
                )
            current = merged
        raise RuntimeError(f"Spatial clustering did not converge at zoom {zoom}")

    def build_runtime_features(
        self, icons: dict[str, str]
    ) -> dict[int, list[RuntimeFeature]]:
        runtime: dict[int, list[RuntimeFeature]] = {}
        for zoom in range(4, 17):
            semantic_nodes = self._active_nodes_at_zoom(zoom)
            features = [
                self._runtime_feature_for_node(node) for node in semantic_nodes
            ]
            clustered = self._cluster_runtime_features(features, zoom)
            for feature in clustered:
                icons.setdefault(
                    feature.icon_id,
                    render_compact_icon_svg(feature.matrix, size=64),
                )
            runtime[zoom] = sorted(
                clustered, key=lambda feature: feature.feature_id
            )
        return runtime

    @classmethod
    def _collision_stats(
        cls, nodes: list[CatalogNode] | list[RuntimeFeature], zoom: int, icon_pixels: float = 32
    ) -> dict[str, Any]:
        projected = [
            (
                getattr(node, "node_id", getattr(node, "feature_id", "")),
                *(value * (2**zoom) for value in cls._mercator_pixel(
                    float(node.latitude), float(node.longitude)
                )),
            )
            for node in nodes
        ]
        close_nodes: set[str] = set()
        coincident_nodes: set[str] = set()
        close_pairs = 0
        minimum_distance: float | None = None
        for index, (left_id, left_x, left_y) in enumerate(projected):
            for right_id, right_x, right_y in projected[index + 1 :]:
                distance = math.hypot(left_x - right_x, left_y - right_y)
                minimum_distance = (
                    distance
                    if minimum_distance is None
                    else min(minimum_distance, distance)
                )
                if distance < icon_pixels:
                    close_pairs += 1
                    close_nodes.update((left_id, right_id))
                if distance < 0.01:
                    coincident_nodes.update((left_id, right_id))
        return {
            "close_pair_count": close_pairs,
            "nodes_with_neighbor_within_32px": len(close_nodes),
            "coincident_node_count": len(coincident_nodes),
            "minimum_distance_pixels": (
                round(minimum_distance, 3) if minimum_distance is not None else None
            ),
        }

    def validate_runtime(
        self, runtime: dict[int, list[RuntimeFeature]]
    ) -> dict[str, Any]:
        root = self.nodes[self.root_id]
        positive_nodes = [node for node in self.nodes.values() if node.included_count]
        unmappable = [
            node.node_id
            for node in positive_nodes
            if not is_valid_coordinate(node.latitude, node.longitude)
        ]
        if unmappable:
            raise RuntimeError(
                f"Positive-count catalog nodes are unmappable: {unmappable[:5]}"
            )
        missing_icons = [node.node_id for node in positive_nodes if not node.icon_id]
        if missing_icons:
            raise RuntimeError(
                f"Positive-count catalog nodes are missing icons: {missing_icons[:5]}"
            )

        zoom_counts: dict[str, int] = {}
        audit_only_omissions: dict[str, dict[str, Any]] = {}
        collision_stats: dict[str, dict[str, Any]] = {}
        for zoom in range(4, 17):
            active = runtime[zoom]
            active_ids = [feature.feature_id for feature in active]
            if len(active_ids) != len(set(active_ids)):
                raise RuntimeError(f"Duplicate active nodes at zoom {zoom}")
            combined_matrix = matrix_add(*(feature.matrix for feature in active))
            if combined_matrix != root.matrix:
                raise RuntimeError(f"Route matrix is not conserved at zoom {zoom}")
            active_candidates = sum(feature.candidate_count for feature in active)
            if active_candidates > root.candidate_count:
                raise RuntimeError(f"Candidate routes are duplicated at zoom {zoom}")
            combined_exclusions: Counter[str] = Counter()
            for feature in active:
                combined_exclusions.update(feature.exclusions)
            omitted_exclusions = Counter(root.exclusions)
            omitted_exclusions.subtract(combined_exclusions)
            if any(value < 0 for value in omitted_exclusions.values()):
                raise RuntimeError(f"Excluded routes are duplicated at zoom {zoom}")
            zoom_counts[str(zoom)] = len(active)
            collision_stats[str(zoom)] = self._collision_stats(active, zoom)
            audit_only_omissions[str(zoom)] = {
                "candidate_routes": root.candidate_count - active_candidates,
                "exclusions": {
                    reason: count
                    for reason, count in omitted_exclusions.items()
                    if count
                },
            }

        return {
            "zoom_conservation": True,
            "unmappable_positive_nodes": 0,
            "maximum_tree_depth": max(node.depth for node in self.nodes.values()),
            "collapsed_unary_nodes": sum(
                node.included_count > 0 and not node.display
                for node in self.nodes.values()
            ),
            "coordinate_sources": dict(
                Counter(node.coordinate_source for node in positive_nodes)
            ),
            "zoom_feature_counts": zoom_counts,
            "projected_icon_collisions": collision_stats,
            "audit_only_omissions": audit_only_omissions,
        }

    def _active_nodes_at_zoom(self, zoom: int) -> list[CatalogNode]:
        active: list[CatalogNode] = []

        def collect(node_id: str) -> None:
            node = self.nodes[node_id]
            if node.runtime_child_ids and zoom >= node.max_zoom:
                for child_id in node.runtime_child_ids:
                    collect(child_id)
            else:
                active.append(node)

        collect(self.root_id)
        return [
            node
            for node in active
            if node.display
            and node.included_count > 0
            and is_valid_coordinate(node.latitude, node.longitude)
        ]

    @staticmethod
    def _node_json(node: CatalogNode) -> dict[str, Any]:
        return {
            "node_id": node.node_id,
            "source_area_uuid": node.source_area_uuid,
            "parent_id": node.parent_id,
            "name": node.name,
            "kind": node.kind,
            "synthetic": node.synthetic,
            "path_tokens": list(node.path_tokens),
            "child_ids": node.child_ids,
            "runtime_child_ids": node.runtime_child_ids,
            "direct_matrix": node.direct_matrix,
            "matrix": node.matrix,
            "direct_candidate_count": node.direct_candidate_count,
            "candidate_count": node.candidate_count,
            "included_count": node.included_count,
            "direct_exclusions": node.direct_exclusions,
            "exclusions": node.exclusions,
            "latitude": node.latitude,
            "longitude": node.longitude,
            "coordinate_source": node.coordinate_source,
            "bounds": list(node.bounds) if node.bounds else None,
            "depth": node.depth,
            "display": node.display,
            "min_zoom": node.min_zoom,
            "max_zoom": node.max_zoom,
            "icon_id": node.icon_id,
        }

    def _feature(self, feature: RuntimeFeature) -> dict[str, Any]:
        return {
            "type": "Feature",
            "id": feature.feature_id,
            "geometry": {
                "type": "Point",
                "coordinates": [feature.longitude, feature.latitude],
            },
            "properties": {
                "feature_id": feature.feature_id,
                "name": feature.name,
                "kind": feature.kind,
                "member_node_ids": list(feature.member_node_ids),
                "member_count": len(feature.member_node_ids),
                "icon_id": feature.icon_id,
                "included_count": feature.included_count,
            },
        }

    def write_outputs(
        self,
        icons: dict[str, str],
        runtime: dict[int, list[RuntimeFeature]],
        validation: dict[str, Any],
    ) -> dict[str, Any]:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        runtime_dir = self.output_dir / "runtime"
        hierarchy_dir = self.output_dir / "hierarchy"
        icon_dir = runtime_dir / "icons"
        zoom_dir = runtime_dir / "zoom"
        icon_dir.mkdir(parents=True, exist_ok=True)
        zoom_dir.mkdir(parents=True, exist_ok=True)

        for icon_id, svg in icons.items():
            (icon_dir / f"{icon_id}.svg").write_text(svg, encoding="utf-8")

        folder_by_node: dict[str, Path] = {}
        segment_owners: dict[str, str] = {}

        def write_hierarchy(node_id: str, parent_folder: Path) -> None:
            node = self.nodes[node_id]
            segment = folder_segment(node)
            owner = segment_owners.get(segment)
            if owner is not None and owner != node.node_id:
                raise RuntimeError(
                    f"Hierarchy folder collision: {segment} for {owner} and {node.node_id}"
                )
            segment_owners[segment] = node.node_id
            folder = parent_folder / segment
            folder.mkdir(parents=True, exist_ok=True)
            folder_by_node[node_id] = folder
            (folder / "node.json").write_text(
                json.dumps(self._node_json(node), indent=2), encoding="utf-8"
            )
            if node.icon_id:
                (folder / "icon.svg").write_text(icons[node.icon_id], encoding="utf-8")
            for child_id in node.child_ids:
                write_hierarchy(child_id, folder)

        write_hierarchy(self.root_id, hierarchy_dir)
        (hierarchy_dir / "index.json").write_text(
            json.dumps(
                {
                    "root_node_id": self.root_id,
                    "nodes": {
                        node_id: {
                            "name": self.nodes[node_id].name,
                            "relative_path": str(
                                folder.relative_to(hierarchy_dir)
                            ).replace("\\", "/"),
                        }
                        for node_id, folder in sorted(folder_by_node.items())
                    },
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        catalog = {
            "schema_version": CATALOG_SCHEMA_VERSION,
            "build_id": self.build_id,
            "capture_id": self.capture_id,
            "root_node_id": self.root_id,
            "nodes": [
                self._node_json(node)
                for node in sorted(self.nodes.values(), key=lambda value: value.node_id)
            ],
        }
        (runtime_dir / "catalog.json").write_text(
            json.dumps(catalog, indent=2), encoding="utf-8"
        )

        zoom_counts = {}
        for zoom in range(4, 17):
            active = runtime[zoom]
            collection = {
                "type": "FeatureCollection",
                "features": [self._feature(node) for node in active],
            }
            (zoom_dir / f"z{zoom:02d}.geojson").write_text(
                json.dumps(collection, separators=(",", ":")), encoding="utf-8"
            )
            zoom_counts[str(zoom)] = len(active)

        manifest = {
            "schema_version": CATALOG_SCHEMA_VERSION,
            "build_id": self.build_id,
            "capture_id": self.capture_id,
            "root_node_id": self.root_id,
            "area_node_count": len(self.areas),
            "synthetic_node_count": sum(node.synthetic for node in self.nodes.values()),
            "display_node_count": sum(node.display for node in self.nodes.values()),
            "unique_icon_count": len(icons),
            "candidate_route_count": len(self.routes),
            "included_route_count": self.nodes[self.root_id].included_count,
            "excluded_route_count": sum(self.nodes[self.root_id].exclusions.values()),
            "root_matrix": self.nodes[self.root_id].matrix,
            "root_exclusions": self.nodes[self.root_id].exclusions,
            "zoom_feature_counts": zoom_counts,
            "validation": validation,
            "runtime_catalog": "runtime/catalog.json",
            "runtime_zoom_dir": "runtime/zoom",
            "runtime_icon_dir": "runtime/icons",
            "hierarchy_dir": "hierarchy",
        }
        (self.output_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )
        return manifest

    def run(self) -> dict[str, Any]:
        self.load_snapshot()
        self.validate_tree()
        self.project_nodes()
        self.aggregate()
        self.resolve_coordinates()
        self.select_display_nodes()
        self.assign_semantic_zoom()
        icons = self.assign_icons()
        runtime = self.build_runtime_features(icons)
        validation = self.validate_runtime(runtime)
        return self.write_outputs(icons, runtime, validation)
