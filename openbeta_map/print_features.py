"""Select conserved OpenBeta catalog features for print-map output."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .catalog import is_valid_coordinate, matrix_icon_id
from .classification import (
    DIFFICULTY_ORDER,
    TYPE_ORDER,
    Matrix,
    empty_matrix,
    matrix_add,
    matrix_total,
)


DIERKES_ROOT_UUID = "d6e7edcc-eb04-5ecb-bd8d-ac8766e916ea"
DEFAULT_CATALOG_PATH = Path(
    "data/idaho_catalog/f0824c1430e62b6f-c2/runtime/catalog.json"
)


@dataclass(frozen=True)
class PrintNode:
    node_id: str
    parent_id: str | None
    name: str
    kind: str
    synthetic: bool
    child_ids: tuple[str, ...]
    path_tokens: tuple[str, ...]
    matrix: Matrix
    candidate_count: int
    exclusions: dict[str, int]
    latitude: float | None
    longitude: float | None
    bounds: tuple[float, float, float, float] | None

    @property
    def included_count(self) -> int:
        return matrix_total(self.matrix)


@dataclass(frozen=True)
class PrintFeature:
    feature_id: str
    name: str
    kind: str
    latitude: float
    longitude: float
    matrix: Matrix
    candidate_count: int
    exclusions: dict[str, int]
    icon_id: str

    @property
    def included_count(self) -> int:
        return matrix_total(self.matrix)


@dataclass(frozen=True)
class PrintSelection:
    catalog_path: Path
    catalog_build_id: str
    capture_id: str
    root: PrintNode
    features: tuple[PrintFeature, ...]

    @property
    def included_count(self) -> int:
        return self.root.included_count

    @property
    def candidate_count(self) -> int:
        return self.root.candidate_count


def normalize_matrix(value: Any) -> Matrix:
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


def _normalize_bounds(value: Any) -> tuple[float, float, float, float] | None:
    if value is None:
        return None
    if (
        not isinstance(value, list)
        or len(value) != 4
        or any(not isinstance(item, (int, float)) for item in value)
    ):
        raise ValueError(f"Invalid bounds value: {value}")
    west, south, east, north = (float(item) for item in value)
    return west, south, east, north


def load_print_nodes(catalog_path: Path) -> tuple[dict[str, PrintNode], str, str]:
    if not catalog_path.exists():
        raise FileNotFoundError(f"Runtime catalog not found: {catalog_path}")
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    build_id = str(catalog.get("build_id", "")).strip()
    if not build_id:
        raise ValueError("Runtime catalog is missing build_id")
    capture_id = str(catalog.get("capture_id", "")).strip()
    nodes: dict[str, PrintNode] = {}
    for raw in catalog.get("nodes", []):
        node_id = str(raw.get("node_id", "")).lower()
        if not node_id or node_id in nodes:
            raise ValueError(f"Invalid or duplicate catalog node: {node_id}")
        matrix = normalize_matrix(raw.get("matrix"))
        included_count = raw.get("included_count")
        if included_count != matrix_total(matrix):
            raise ValueError(f"Catalog node total mismatch: {node_id}")
        exclusions = raw.get("exclusions") or {}
        if not isinstance(exclusions, dict) or any(
            not isinstance(count, int) or count < 0 for count in exclusions.values()
        ):
            raise ValueError(f"Invalid exclusions for catalog node: {node_id}")
        nodes[node_id] = PrintNode(
            node_id=node_id,
            parent_id=str(raw["parent_id"]).lower() if raw.get("parent_id") else None,
            name=str(raw.get("name", "")),
            kind=str(raw.get("kind", "area")),
            synthetic=raw.get("synthetic") is True,
            child_ids=tuple(
                str(child_id).lower() for child_id in raw.get("child_ids", [])
            ),
            path_tokens=tuple(str(token) for token in raw.get("path_tokens", [])),
            matrix=matrix,
            candidate_count=int(raw.get("candidate_count", included_count)),
            exclusions={str(key): int(value) for key, value in exclusions.items()},
            latitude=raw.get("latitude"),
            longitude=raw.get("longitude"),
            bounds=_normalize_bounds(raw.get("bounds")),
        )
    return nodes, build_id, capture_id


def select_print_features(
    catalog_path: Path = DEFAULT_CATALOG_PATH,
    root_uuid: str = DIERKES_ROOT_UUID,
) -> PrintSelection:
    resolved_catalog_path = catalog_path.resolve()
    root_id = root_uuid.lower()
    nodes, build_id, capture_id = load_print_nodes(resolved_catalog_path)
    if root_id not in nodes:
        raise ValueError(f"Print root is missing from catalog: {root_id}")
    root = nodes[root_id]
    leaves: list[PrintNode] = []
    visited: set[str] = set()

    def collect(node: PrintNode) -> None:
        if node.node_id in visited:
            raise ValueError(f"Cycle or duplicate path below print root: {node.node_id}")
        visited.add(node.node_id)
        positive_children: list[PrintNode] = []
        for child_id in node.child_ids:
            child = nodes.get(child_id)
            if child is None:
                raise ValueError(f"Catalog node {node.node_id} has missing child {child_id}")
            if child.parent_id != node.node_id:
                raise ValueError(f"Catalog parent mismatch: {node.node_id} -> {child_id}")
            if child.included_count > 0:
                positive_children.append(child)

        if node.node_id != root_id and not positive_children:
            if node.synthetic or node.kind == "direct_routes":
                raise ValueError(
                    "Synthetic direct-route print behavior is not defined for MVP"
                )
            if not is_valid_coordinate(node.latitude, node.longitude):
                raise ValueError(f"Positive print leaf has no coordinate: {node.node_id}")
            leaves.append(node)
            return
        for child in positive_children:
            collect(child)

    collect(root)
    if not leaves:
        raise ValueError("Selected subtree contains no positive terminal nodes")
    combined = matrix_add(*(leaf.matrix for leaf in leaves))
    if combined != root.matrix:
        raise ValueError("Print terminal matrices do not equal the root matrix")
    if sum(leaf.candidate_count for leaf in leaves) != root.candidate_count:
        raise ValueError("Print terminal candidate counts do not equal the root")

    features = tuple(
        PrintFeature(
            feature_id=leaf.node_id,
            name=leaf.name,
            kind=leaf.kind,
            latitude=float(leaf.latitude),
            longitude=float(leaf.longitude),
            matrix=leaf.matrix,
            candidate_count=leaf.candidate_count,
            exclusions=leaf.exclusions,
            icon_id=matrix_icon_id(leaf.matrix),
        )
        for leaf in sorted(leaves, key=lambda item: item.node_id)
    )
    return PrintSelection(resolved_catalog_path, build_id, capture_id, root, features)
