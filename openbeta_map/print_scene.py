"""Plain print-scene primitives shared by PDF and future debug renderers."""

from __future__ import annotations

from dataclasses import dataclass

from .classification import Matrix


@dataclass(frozen=True)
class PagePreset:
    name: str
    width: float
    height: float
    margin: float
    header_height: float
    footer_height: float
    legend_width: float
    chart_radius: float
    label_size: float
    body_size: float
    title_size: float


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    width: float
    height: float

    @property
    def left(self) -> float:
        return self.x

    @property
    def right(self) -> float:
        return self.x + self.width

    @property
    def bottom(self) -> float:
        return self.y

    @property
    def top(self) -> float:
        return self.y + self.height


@dataclass(frozen=True)
class MapTransform:
    west: float
    south: float
    east: float
    north: float
    meters_per_point: float
    center_latitude: float


@dataclass(frozen=True)
class PositionedChart:
    feature_id: str
    name: str
    x: float
    y: float
    label_x: float
    label_y: float
    label_anchor: str
    matrix: Matrix
    included_count: int
    candidate_count: int


@dataclass(frozen=True)
class SceneBasemapPath:
    layer: str
    geometry_type: str
    paths: tuple[tuple[tuple[float, float], ...], ...]
    properties: dict[str, object]


@dataclass(frozen=True)
class SceneBasemap:
    attribution: str
    source_version: str
    source_date: str
    paths: tuple[SceneBasemapPath, ...]


@dataclass(frozen=True)
class PrintScene:
    preset: PagePreset
    title: str
    subtitle: str
    generated_at: str
    catalog_build_id: str
    capture_id: str
    root_uuid: str
    root_name: str
    root_matrix: Matrix
    included_count: int
    candidate_count: int
    map_frame: Rect
    legend_frame: Rect
    transform: MapTransform
    basemap: SceneBasemap | None
    charts: tuple[PositionedChart, ...]
