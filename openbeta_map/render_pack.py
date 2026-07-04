"""Build hierarchy-correct, monotonic zoom data for an offline render pack."""

from __future__ import annotations

import hashlib
import json
import math
import shutil
import tempfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from .catalog import is_valid_coordinate, matrix_icon_id
from .classification import (
    DIFFICULTY_COLORS,
    DIFFICULTY_ORDER,
    TYPE_COLORS,
    TYPE_ORDER,
    Matrix,
    empty_matrix,
    matrix_add,
    matrix_total,
)
from .icons import compact_count


RENDER_DATA_SCHEMA_VERSION = 3
CHART_RENDERER_SCHEMA_VERSION = 1
MONOTONIC_TREE_SCHEMA_VERSION = 1
DIERKES_ROOT_UUID = "d6e7edcc-eb04-5ecb-bd8d-ac8766e916ea"
DIERKES_MIN_ZOOM = 11
DIERKES_CHILD_MIN_ZOOM = 14
DIERKES_MAX_ZOOM = 17
COLLISION_PIXELS = 54.0


@dataclass(frozen=True)
class RenderNode:
    node_id: str
    parent_id: str | None
    name: str
    kind: str
    child_ids: tuple[str, ...]
    matrix: Matrix
    candidate_count: int
    exclusions: dict[str, int]
    latitude: float | None
    longitude: float | None

    @property
    def included_count(self) -> int:
        return matrix_total(self.matrix)


@dataclass(frozen=True)
class RenderFeature:
    feature_id: str
    name: str
    kind: str
    member_node_ids: tuple[str, ...]
    latitude: float
    longitude: float
    bounds: tuple[float, float, float, float]
    matrix: Matrix
    candidate_count: int
    exclusions: dict[str, int]
    icon_id: str

    @property
    def included_count(self) -> int:
        return matrix_total(self.matrix)


def _normalize_matrix(value: Any) -> Matrix:
    if not isinstance(value, dict):
        raise ValueError("Matrix must be an object")
    matrix = empty_matrix()
    for difficulty in DIFFICULTY_ORDER:
        row = value.get(difficulty)
        if not isinstance(row, dict):
            raise ValueError(f"Matrix row is missing: {difficulty}")
        for climb_type in TYPE_ORDER:
            count = row.get(climb_type)
            if not isinstance(count, int) or isinstance(count, bool) or count < 0:
                raise ValueError(
                    f"Invalid matrix count for {difficulty}/{climb_type}: {count}"
                )
            matrix[difficulty][climb_type] = count
    return matrix


def _flatten_matrix(matrix: Matrix) -> list[int]:
    return [
        matrix[difficulty][climb_type]
        for difficulty in DIFFICULTY_ORDER
        for climb_type in TYPE_ORDER
    ]


def _mercator_pixel(latitude: float, longitude: float, zoom: int) -> tuple[float, float]:
    latitude = max(-85.05112878, min(85.05112878, latitude))
    scale = 256 * (2**zoom)
    x = (longitude + 180) / 360 * scale
    radians = math.radians(latitude)
    y = (1 - math.asinh(math.tan(radians)) / math.pi) / 2 * scale
    return x, y


def _combine_bounds(
    bounds_values: Iterable[tuple[float, float, float, float]],
) -> tuple[float, float, float, float]:
    values = list(bounds_values)
    if not values:
        raise ValueError("Cannot combine empty bounds")
    return (
        min(value[0] for value in values),
        min(value[1] for value in values),
        max(value[2] for value in values),
        max(value[3] for value in values),
    )


def _bounds_midpoint(bounds: tuple[float, float, float, float]) -> tuple[float, float]:
    return (bounds[1] + bounds[3]) / 2, (bounds[0] + bounds[2]) / 2


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class DierkesRenderDataBuilder:
    def __init__(
        self,
        catalog_path: Path,
        output_root: Path,
        root_uuid: str = DIERKES_ROOT_UUID,
        collision_pixels: float = COLLISION_PIXELS,
    ) -> None:
        self.catalog_path = catalog_path.resolve()
        self.output_root = output_root.resolve()
        self.root_uuid = root_uuid.lower()
        self.collision_pixels = collision_pixels
        self.catalog: dict[str, Any] = {}
        self.nodes: dict[str, RenderNode] = {}
        self.root: RenderNode | None = None
        self.leaves: list[RenderNode] = []
        self.bands: dict[int, list[RenderFeature]] = {}
        self.edges: dict[str, set[str]] = defaultdict(set)
        self.validation: dict[str, Any] = {}
        self.build_id = ""
        self.output_dir = self.output_root

    def load_catalog(self) -> None:
        if not self.catalog_path.exists():
            raise FileNotFoundError(f"Runtime catalog not found: {self.catalog_path}")
        self.nodes = {}
        self.root = None
        self.leaves = []
        self.bands = {}
        self.edges = defaultdict(set)
        self.validation = {}
        self.catalog = json.loads(self.catalog_path.read_text(encoding="utf-8"))
        build_id = str(self.catalog.get("build_id", "")).strip()
        if not build_id:
            raise ValueError("Runtime catalog is missing build_id")
        self.build_id = f"{build_id}-dierkes-r{RENDER_DATA_SCHEMA_VERSION}"
        self.output_dir = self.output_root / self.build_id

        for raw in self.catalog.get("nodes", []):
            node_id = str(raw.get("node_id", "")).lower()
            if not node_id or node_id in self.nodes:
                raise ValueError(f"Invalid or duplicate catalog node: {node_id}")
            matrix = _normalize_matrix(raw.get("matrix"))
            included_count = raw.get("included_count")
            if included_count != matrix_total(matrix):
                raise ValueError(f"Catalog node total mismatch: {node_id}")
            exclusions = raw.get("exclusions") or {}
            if not isinstance(exclusions, dict) or any(
                not isinstance(count, int) or count < 0
                for count in exclusions.values()
            ):
                raise ValueError(f"Invalid exclusions for catalog node: {node_id}")
            self.nodes[node_id] = RenderNode(
                node_id=node_id,
                parent_id=(
                    str(raw["parent_id"]).lower() if raw.get("parent_id") else None
                ),
                name=str(raw.get("name", "")),
                kind=str(raw.get("kind", "area")),
                child_ids=tuple(
                    str(child_id).lower() for child_id in raw.get("child_ids", [])
                ),
                matrix=matrix,
                candidate_count=int(raw.get("candidate_count", included_count)),
                exclusions={str(key): int(value) for key, value in exclusions.items()},
                latitude=raw.get("latitude"),
                longitude=raw.get("longitude"),
            )

        if self.root_uuid not in self.nodes:
            raise ValueError(f"Dierkes root is missing from catalog: {self.root_uuid}")
        self.root = self.nodes[self.root_uuid]

    def select_subtree(self) -> None:
        if self.root is None:
            raise RuntimeError("Catalog must be loaded before subtree selection")
        leaves: list[RenderNode] = []
        visited: set[str] = set()

        def collect(node: RenderNode) -> None:
            if node.node_id in visited:
                raise ValueError(f"Cycle or duplicate path below Dierkes: {node.node_id}")
            visited.add(node.node_id)
            positive_children: list[RenderNode] = []
            for child_id in node.child_ids:
                child = self.nodes.get(child_id)
                if child is None:
                    raise ValueError(
                        f"Catalog node {node.node_id} has missing child {child_id}"
                    )
                if child.parent_id != node.node_id:
                    raise ValueError(
                        f"Catalog parent mismatch: {node.node_id} -> {child_id}"
                    )
                if child.included_count > 0:
                    positive_children.append(child)

            if node.node_id != self.root_uuid and not positive_children:
                if not is_valid_coordinate(node.latitude, node.longitude):
                    raise ValueError(f"Positive Dierkes leaf has no coordinate: {node.node_id}")
                leaves.append(node)
                return
            for child in positive_children:
                collect(child)

        collect(self.root)
        if not leaves:
            raise ValueError("Dierkes subtree contains no positive terminal nodes")
        combined = matrix_add(*(leaf.matrix for leaf in leaves))
        if combined != self.root.matrix:
            raise ValueError("Dierkes terminal matrices do not equal the root matrix")
        if sum(leaf.candidate_count for leaf in leaves) != self.root.candidate_count:
            raise ValueError("Dierkes terminal candidate counts do not equal the root")
        self.leaves = sorted(leaves, key=lambda node: node.node_id)

    @staticmethod
    def _leaf_feature(node: RenderNode) -> RenderFeature:
        if node.latitude is None or node.longitude is None:
            raise ValueError(f"Leaf coordinate is missing: {node.node_id}")
        latitude = float(node.latitude)
        longitude = float(node.longitude)
        return RenderFeature(
            feature_id=node.node_id,
            name=node.name,
            kind=node.kind,
            member_node_ids=(node.node_id,),
            latitude=latitude,
            longitude=longitude,
            bounds=(longitude, latitude, longitude, latitude),
            matrix=node.matrix,
            candidate_count=node.candidate_count,
            exclusions=node.exclusions,
            icon_id=matrix_icon_id(node.matrix),
        )

    @staticmethod
    def _root_feature(root: RenderNode, leaves: list[RenderNode]) -> RenderFeature:
        if not is_valid_coordinate(root.latitude, root.longitude):
            raise ValueError("Dierkes root has no valid coordinate")
        leaf_bounds = [
            (float(leaf.longitude), float(leaf.latitude), float(leaf.longitude), float(leaf.latitude))
            for leaf in leaves
            if leaf.latitude is not None and leaf.longitude is not None
        ]
        return RenderFeature(
            feature_id=root.node_id,
            name=root.name,
            kind=root.kind,
            member_node_ids=tuple(sorted(leaf.node_id for leaf in leaves)),
            latitude=float(root.latitude),
            longitude=float(root.longitude),
            bounds=_combine_bounds(leaf_bounds),
            matrix=root.matrix,
            candidate_count=root.candidate_count,
            exclusions=root.exclusions,
            icon_id=matrix_icon_id(root.matrix),
        )

    @classmethod
    def _merge_features(cls, features: list[RenderFeature], zoom: int) -> RenderFeature:
        member_ids = tuple(
            sorted(
                member_id
                for feature in features
                for member_id in feature.member_node_ids
            )
        )
        if len(member_ids) != len(set(member_ids)):
            raise ValueError(f"Cluster duplicates members at zoom {zoom}")
        bounds = _combine_bounds(feature.bounds for feature in features)
        latitude, longitude = _bounds_midpoint(bounds)
        matrix = matrix_add(*(feature.matrix for feature in features))
        exclusions: Counter[str] = Counter()
        for feature in features:
            exclusions.update(feature.exclusions)
        digest = hashlib.sha256(
            f"{zoom}:".encode("ascii") + ":".join(member_ids).encode("ascii")
        ).hexdigest()[:16]
        return RenderFeature(
            feature_id=f"cluster-z{zoom:02d}-{digest}",
            name=f"{len(member_ids)} nearby crags",
            kind="cluster",
            member_node_ids=member_ids,
            latitude=latitude,
            longitude=longitude,
            bounds=bounds,
            matrix=matrix,
            candidate_count=sum(feature.candidate_count for feature in features),
            exclusions=dict(exclusions),
            icon_id=matrix_icon_id(matrix),
        )

    def _cluster_finer_band(
        self, finer: list[RenderFeature], zoom: int
    ) -> tuple[list[RenderFeature], dict[str, set[str]]]:
        working: list[tuple[RenderFeature, set[str]]] = [
            (feature, {feature.feature_id}) for feature in finer
        ]
        for _ in range(20):
            parents = list(range(len(working)))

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
                _mercator_pixel(feature.latitude, feature.longitude, zoom)
                for feature, _ in working
            ]
            for left in range(len(working)):
                for right in range(left + 1, len(working)):
                    if math.dist(projected[left], projected[right]) < self.collision_pixels:
                        union(left, right)

            components: dict[int, list[int]] = defaultdict(list)
            for index in range(len(working)):
                components[find(index)].append(index)
            if all(len(component) == 1 for component in components.values()):
                edges = {
                    feature.feature_id: set(origin_ids)
                    for feature, origin_ids in working
                    if origin_ids != {feature.feature_id}
                }
                return (
                    sorted((feature for feature, _ in working), key=lambda item: item.feature_id),
                    edges,
                )

            merged: list[tuple[RenderFeature, set[str]]] = []
            for indices in components.values():
                if len(indices) == 1:
                    merged.append(working[indices[0]])
                    continue
                component_features = [working[index][0] for index in indices]
                origin_ids = set().union(
                    *(working[index][1] for index in indices)
                )
                merged.append((self._merge_features(component_features, zoom), origin_ids))
            working = merged
        raise RuntimeError(f"Dierkes monotonic clustering did not converge at zoom {zoom}")

    def build_bands(self) -> None:
        if self.root is None or not self.leaves:
            raise RuntimeError("Dierkes subtree must be selected before building bands")
        root_feature = self._root_feature(self.root, self.leaves)
        self.bands = {
            zoom: [root_feature]
            for zoom in range(DIERKES_MIN_ZOOM, DIERKES_CHILD_MIN_ZOOM)
        }
        self.bands[DIERKES_MAX_ZOOM] = [
            self._leaf_feature(node) for node in self.leaves
        ]

        for zoom in range(DIERKES_MAX_ZOOM - 1, DIERKES_CHILD_MIN_ZOOM - 1, -1):
            coarse, edges = self._cluster_finer_band(self.bands[zoom + 1], zoom)
            self.bands[zoom] = coarse
            for parent_id, child_ids in edges.items():
                self.edges[parent_id].update(child_ids)
        self.edges[root_feature.feature_id].update(
            feature.feature_id for feature in self.bands[DIERKES_CHILD_MIN_ZOOM]
        )

    @staticmethod
    def _minimum_distance(features: list[RenderFeature], zoom: int) -> float | None:
        points = [
            _mercator_pixel(feature.latitude, feature.longitude, zoom)
            for feature in features
        ]
        distances = [
            math.dist(points[left], points[right])
            for left in range(len(points))
            for right in range(left + 1, len(points))
        ]
        return min(distances) if distances else None

    def validate_bands(self) -> dict[str, Any]:
        if self.root is None or not self.bands:
            raise RuntimeError("Bands must be built before validation")
        expected_members = {leaf.node_id for leaf in self.leaves}
        zoom_counts: dict[str, int] = {}
        minimum_distances: dict[str, float | None] = {}

        for zoom in range(DIERKES_MIN_ZOOM, DIERKES_MAX_ZOOM + 1):
            features = self.bands[zoom]
            all_members = [
                member_id
                for feature in features
                for member_id in feature.member_node_ids
            ]
            if len(all_members) != len(set(all_members)):
                raise ValueError(f"Dierkes members are duplicated at zoom {zoom}")
            if set(all_members) != expected_members:
                raise ValueError(f"Dierkes members are missing at zoom {zoom}")
            if matrix_add(*(feature.matrix for feature in features)) != self.root.matrix:
                raise ValueError(f"Dierkes matrix is not conserved at zoom {zoom}")
            if sum(feature.candidate_count for feature in features) != self.root.candidate_count:
                raise ValueError(f"Dierkes candidates are not conserved at zoom {zoom}")
            minimum = self._minimum_distance(features, zoom)
            if minimum is not None and minimum < self.collision_pixels:
                raise ValueError(f"Dierkes charts collide at zoom {zoom}: {minimum}")
            zoom_counts[str(zoom)] = len(features)
            minimum_distances[str(zoom)] = round(minimum, 3) if minimum else None

        for zoom in range(DIERKES_MIN_ZOOM, DIERKES_MAX_ZOOM):
            coarse = self.bands[zoom]
            finer = self.bands[zoom + 1]
            assignments: dict[str, list[RenderFeature]] = defaultdict(list)
            for fine_feature in finer:
                fine_members = set(fine_feature.member_node_ids)
                matches = [
                    feature
                    for feature in coarse
                    if fine_members <= set(feature.member_node_ids)
                ]
                if len(matches) != 1:
                    raise ValueError(
                        f"Feature {fine_feature.feature_id} has {len(matches)} parents "
                        f"between zoom {zoom} and {zoom + 1}"
                    )
                assignments[matches[0].feature_id].append(fine_feature)
            for coarse_feature in coarse:
                children = assignments[coarse_feature.feature_id]
                if not children:
                    raise ValueError(
                        f"Feature {coarse_feature.feature_id} has no finer representation"
                    )
                if matrix_add(*(child.matrix for child in children)) != coarse_feature.matrix:
                    raise ValueError(
                        f"Feature {coarse_feature.feature_id} does not equal its finer children"
                    )

        self.validation = {
            "root_included_count": self.root.included_count,
            "root_candidate_count": self.root.candidate_count,
            "leaf_count": len(self.leaves),
            "matrix_conservation": True,
            "candidate_conservation": True,
            "monotonic_membership": True,
            "collision_threshold_pixels": self.collision_pixels,
            "zoom_feature_counts": zoom_counts,
            "minimum_distance_pixels": minimum_distances,
        }
        return self.validation

    @staticmethod
    def _feature_json(feature: RenderFeature) -> dict[str, Any]:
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

    def _feature_tree(self) -> dict[str, Any]:
        feature_by_id: dict[str, RenderFeature] = {}
        appearances: dict[str, set[int]] = defaultdict(set)
        for zoom, features in self.bands.items():
            for feature in features:
                prior = feature_by_id.get(feature.feature_id)
                if prior is not None and prior != feature:
                    raise ValueError(f"Feature changes while retaining ID: {feature.feature_id}")
                feature_by_id[feature.feature_id] = feature
                appearances[feature.feature_id].add(zoom)

        parent_by_child: dict[str, str] = {}
        for parent_id, child_ids in self.edges.items():
            for child_id in child_ids:
                if child_id == parent_id:
                    continue
                prior_parent = parent_by_child.get(child_id)
                if prior_parent is not None and prior_parent != parent_id:
                    raise ValueError(f"Feature has multiple tree parents: {child_id}")
                parent_by_child[child_id] = parent_id

        records = []
        for feature_id in sorted(feature_by_id):
            feature = feature_by_id[feature_id]
            zooms = sorted(appearances[feature_id])
            if zooms != list(range(zooms[0], zooms[-1] + 1)):
                raise ValueError(f"Feature has non-contiguous zooms: {feature_id}")
            records.append(
                {
                    "feature_id": feature_id,
                    "name": feature.name,
                    "kind": feature.kind,
                    "member_node_ids": list(feature.member_node_ids),
                    "parent_feature_id": parent_by_child.get(feature_id),
                    "child_feature_ids": sorted(self.edges.get(feature_id, set())),
                    "min_zoom": zooms[0],
                    "max_zoom": zooms[-1] + 1,
                    "coordinates": [feature.longitude, feature.latitude],
                    "bounds": list(feature.bounds),
                    "icon_id": feature.icon_id,
                    "matrix": feature.matrix,
                    "included_count": feature.included_count,
                }
            )
        return {
            "schema_version": MONOTONIC_TREE_SCHEMA_VERSION,
            "root_feature_id": self.root_uuid,
            "features": records,
        }

    def _chart_registry(self) -> dict[str, Any]:
        charts: dict[str, Matrix] = {}
        for features in self.bands.values():
            for feature in features:
                existing = charts.get(feature.icon_id)
                if existing is not None and existing != feature.matrix:
                    raise ValueError(f"Icon ID collision: {feature.icon_id}")
                charts[feature.icon_id] = feature.matrix
        return {
            "schema_version": CHART_RENDERER_SCHEMA_VERSION,
            "pixel_size": 96,
            "pixel_ratio": 2,
            "display_size_css_pixels": 48,
            "matrix_order": {
                "difficulties": list(DIFFICULTY_ORDER),
                "types": list(TYPE_ORDER),
            },
            "palette": {
                "difficulties": DIFFICULTY_COLORS,
                "types": TYPE_COLORS,
            },
            "charts": [
                {
                    "icon_id": icon_id,
                    "counts": _flatten_matrix(charts[icon_id]),
                    "total": matrix_total(charts[icon_id]),
                    "compact_count": compact_count(matrix_total(charts[icon_id])),
                }
                for icon_id in sorted(charts)
            ],
        }

    def write_outputs(self) -> dict[str, Any]:
        if self.root is None or not self.validation:
            raise RuntimeError("Validated bands are required before writing outputs")
        climbing_dir = self.output_dir / "climbing"
        zoom_dir = climbing_dir / "zoom"
        zoom_dir.mkdir(parents=True, exist_ok=True)

        output_paths: list[Path] = []
        charts_path = climbing_dir / "charts.json"
        charts_path.write_text(
            json.dumps(self._chart_registry(), indent=2), encoding="utf-8"
        )
        output_paths.append(charts_path)

        tree_path = climbing_dir / "feature-tree.json"
        tree_path.write_text(
            json.dumps(self._feature_tree(), indent=2), encoding="utf-8"
        )
        output_paths.append(tree_path)

        zoom_files: dict[str, str] = {}
        for zoom in range(DIERKES_MIN_ZOOM, DIERKES_MAX_ZOOM + 1):
            zoom_path = zoom_dir / f"z{zoom:02d}.geojson"
            collection = {
                "type": "FeatureCollection",
                "features": [
                    self._feature_json(feature) for feature in self.bands[zoom]
                ],
            }
            zoom_path.write_text(
                json.dumps(collection, separators=(",", ":")), encoding="utf-8"
            )
            output_paths.append(zoom_path)
            zoom_files[str(zoom)] = str(
                zoom_path.relative_to(self.output_dir)
            ).replace("\\", "/")

        files = {
            str(path.relative_to(self.output_dir)).replace("\\", "/"): {
                "bytes": path.stat().st_size,
                "sha256": _sha256_file(path),
            }
            for path in sorted(output_paths)
        }
        manifest = {
            "schema_version": RENDER_DATA_SCHEMA_VERSION,
            "build_id": self.build_id,
            "source_catalog_build_id": self.catalog["build_id"],
            "root_node_id": self.root_uuid,
            "root_name": self.root.name,
            "min_zoom": DIERKES_MIN_ZOOM,
            "max_zoom": DIERKES_MAX_ZOOM,
            "root_matrix": self.root.matrix,
            "included_route_count": self.root.included_count,
            "chart_registry": "climbing/charts.json",
            "feature_tree": "climbing/feature-tree.json",
            "zoom_files": zoom_files,
            "files": files,
            "validation": self.validation,
        }
        manifest_path = self.output_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        return manifest

    def run(self) -> dict[str, Any]:
        self.load_catalog()
        self.select_subtree()
        self.build_bands()
        self.validate_bands()
        final_output_dir = self.output_dir
        self.output_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(
            dir=self.output_root, prefix=f".{self.build_id}-"
        ) as temporary:
            self.output_dir = Path(temporary) / self.build_id
            manifest = self.write_outputs()
            staged_files = {
                path.relative_to(self.output_dir): path
                for path in self.output_dir.rglob("*")
                if path.is_file()
            }
            if final_output_dir.exists():
                existing_files = {
                    path.relative_to(final_output_dir): path
                    for path in final_output_dir.rglob("*")
                    if path.is_file()
                }
                if staged_files.keys() != existing_files.keys() or any(
                    staged_files[relative].read_bytes()
                    != existing_files[relative].read_bytes()
                    for relative in staged_files.keys() & existing_files.keys()
                ):
                    raise ValueError(
                        f"Immutable render pack conflicts with existing build: "
                        f"{final_output_dir}"
                    )
            else:
                # Copying creates the final directory beneath output_root so it
                # inherits the correct Windows ACL instead of the temp ACL.
                shutil.copytree(self.output_dir, final_output_dir)
        self.output_dir = final_output_dir
        return manifest
