"""Project print features into deterministic page coordinates."""

from __future__ import annotations

import math

from .classification import matrix_total
from .print_basemap import PrintBasemap
from .print_features import PrintFeature, PrintSelection
from .print_scene import (
    MapTransform,
    PagePreset,
    PositionedChart,
    PrintScene,
    Rect,
    SceneBasemap,
    SceneBasemapPath,
)


PAGE_PRESETS = {
    "field-letter": PagePreset(
        name="field-letter",
        width=792.0,
        height=612.0,
        margin=14.0,
        header_height=28.0,
        footer_height=22.0,
        legend_width=128.0,
        chart_radius=12.0,
        label_size=7.8,
        body_size=5.8,
        title_size=12.5,
    ),
    "poster-11x17": PagePreset(
        name="poster-11x17",
        width=1224.0,
        height=792.0,
        margin=16.0,
        header_height=30.0,
        footer_height=24.0,
        legend_width=136.0,
        chart_radius=13.0,
        label_size=7.2,
        body_size=5.8,
        title_size=14.0,
    ),
}

MERCATOR_MAX_LATITUDE = 85.05112878


def mercator_meters(latitude: float, longitude: float) -> tuple[float, float]:
    latitude = max(-MERCATOR_MAX_LATITUDE, min(MERCATOR_MAX_LATITUDE, latitude))
    radius = 6378137.0
    x = radius * math.radians(longitude)
    y = radius * math.log(math.tan(math.pi / 4 + math.radians(latitude) / 2))
    return x, y


def _lonlat_bounds(points: list[tuple[float, float]]) -> tuple[float, float, float, float]:
    longitudes = [point[1] for point in points]
    latitudes = [point[0] for point in points]
    return min(longitudes), min(latitudes), max(longitudes), max(latitudes)


def _expanded_bounds(
    points: list[tuple[float, float]], min_span_degrees: float = 0.008
) -> tuple[float, float, float, float]:
    west, south, east, north = _lonlat_bounds(points)
    lon_span = max(east - west, min_span_degrees)
    lat_span = max(north - south, min_span_degrees)
    center_lon = (west + east) / 2
    center_lat = (south + north) / 2
    return (
        center_lon - lon_span / 2,
        center_lat - lat_span / 2,
        center_lon + lon_span / 2,
        center_lat + lat_span / 2,
    )


def _map_frame(preset: PagePreset) -> Rect:
    left = preset.margin
    bottom = preset.margin + preset.footer_height
    top = preset.height - preset.margin - preset.header_height
    right = preset.width - preset.margin
    return Rect(left, bottom, right - left, top - bottom)


def _legend_frame(preset: PagePreset, map_frame: Rect) -> Rect:
    height = 115.0
    inset = 8.0
    return Rect(
        map_frame.left + inset,
        map_frame.top - height - inset,
        preset.legend_width,
        height,
    )


def _fit_transform(
    bounds: tuple[float, float, float, float], map_frame: Rect, padding: float
) -> tuple[MapTransform, float, float, float]:
    west, south, east, north = bounds
    min_x, min_y = mercator_meters(south, west)
    max_x, max_y = mercator_meters(north, east)
    if min_x == max_x or min_y == max_y:
        raise ValueError("Print bounds collapsed to a line")
    usable_width = map_frame.width - padding * 2
    usable_height = map_frame.height - padding * 2
    scale = min(usable_width / (max_x - min_x), usable_height / (max_y - min_y))
    fitted_width = (max_x - min_x) * scale
    fitted_height = (max_y - min_y) * scale
    offset_x = map_frame.x + padding + (usable_width - fitted_width) / 2
    offset_y = map_frame.y + padding + (usable_height - fitted_height) / 2
    transform = MapTransform(
        west=west,
        south=south,
        east=east,
        north=north,
        meters_per_point=1 / scale,
        center_latitude=(south + north) / 2,
    )
    return transform, min_x, min_y, scale, offset_x, offset_y


def _project(
    latitude: float,
    longitude: float,
    min_x: float,
    min_y: float,
    scale: float,
    offset_x: float,
    offset_y: float,
) -> tuple[float, float]:
    x, y = mercator_meters(latitude, longitude)
    return offset_x + (x - min_x) * scale, offset_y + (y - min_y) * scale


def _project_basemap(
    basemap: PrintBasemap | None,
    min_x: float,
    min_y: float,
    scale: float,
    offset_x: float,
    offset_y: float,
) -> SceneBasemap | None:
    if basemap is None:
        return None
    paths: list[SceneBasemapPath] = []
    for geometry in basemap.geometries:
        projected_paths: list[tuple[tuple[float, float], ...]] = []
        for path in geometry.paths:
            projected = tuple(
                _project(latitude, longitude, min_x, min_y, scale, offset_x, offset_y)
                for longitude, latitude in path
            )
            if len(projected) >= 1:
                projected_paths.append(projected)
        if projected_paths:
            paths.append(
                SceneBasemapPath(
                    layer=geometry.layer,
                    geometry_type=geometry.geometry_type,
                    paths=tuple(projected_paths),
                    properties=geometry.properties,
                )
            )
    return SceneBasemap(
        attribution=basemap.attribution,
        source_version=basemap.source_version,
        source_date=basemap.source_date,
        paths=tuple(paths),
    )


def _assert_chart_spacing(charts: list[PositionedChart], radius: float) -> None:
    minimum = radius * 2 + 3.0
    for left in range(len(charts)):
        for right in range(left + 1, len(charts)):
            distance = math.dist(
                (charts[left].x, charts[left].y), (charts[right].x, charts[right].y)
            )
            if distance < minimum:
                raise ValueError(
                    "Print charts collide in this preset; reduce chart size or add "
                    "aggregation before rendering"
                )


def _estimate_text_width(text: str, font_size: float) -> float:
    return max(18.0, len(text) * font_size * 0.47)


def _candidate_label_rect(
    name: str,
    x: float,
    y: float,
    font_size: float,
    anchor: str,
    dx: float,
    dy: float,
) -> tuple[float, float, str, tuple[float, float, float, float]]:
    label_x = x + dx
    label_y = y + dy
    width = _estimate_text_width(name, font_size)
    height = font_size + 2.0
    if anchor == "end":
        left = label_x - width
        right = label_x
    elif anchor == "middle":
        left = label_x - width / 2
        right = label_x + width / 2
    else:
        left = label_x
        right = label_x + width
    bottom = label_y - 2.0
    top = bottom + height
    return label_x, label_y, anchor, (left, bottom, right, top)


def _rects_overlap(
    left: tuple[float, float, float, float],
    right: tuple[float, float, float, float],
    padding: float = 2.0,
) -> bool:
    return not (
        left[2] + padding < right[0]
        or right[2] + padding < left[0]
        or left[3] + padding < right[1]
        or right[3] + padding < left[1]
    )


def _rect_intersects_circle(
    rect: tuple[float, float, float, float],
    cx: float,
    cy: float,
    radius: float,
) -> bool:
    closest_x = min(max(cx, rect[0]), rect[2])
    closest_y = min(max(cy, rect[1]), rect[3])
    return math.dist((closest_x, closest_y), (cx, cy)) < radius + 1.5


def _inside_frame(rect: tuple[float, float, float, float], frame: Rect) -> bool:
    return (
        rect[0] >= frame.left + 4.0
        and rect[2] <= frame.right - 4.0
        and rect[1] >= frame.bottom + 4.0
        and rect[3] <= frame.top - 4.0
    )


def _place_labels(
    items: list[tuple[PrintFeature, float, float]],
    preset: PagePreset,
    map_frame: Rect,
) -> list[PositionedChart]:
    placed_rects: list[tuple[float, float, float, float]] = []
    circles = [(x, y) for _, x, y in items]
    distance = preset.chart_radius + 5.5
    candidate_offsets = (
        ("start", distance, -preset.label_size / 2),
        ("end", -distance, -preset.label_size / 2),
        ("middle", 0.0, preset.chart_radius + preset.label_size + 3.0),
        ("middle", 0.0, -preset.chart_radius - 7.0),
        ("start", distance, preset.chart_radius * 0.85),
        ("end", -distance, preset.chart_radius * 0.85),
        ("start", distance, -preset.chart_radius * 1.25),
        ("end", -distance, -preset.chart_radius * 1.25),
    )
    charts: list[PositionedChart] = []
    ordered_items = sorted(items, key=lambda item: (-item[2], item[1]))
    for feature, x, y in ordered_items:
        chosen: tuple[float, float, str, tuple[float, float, float, float]] | None = None
        for anchor, dx, dy in candidate_offsets:
            candidate = _candidate_label_rect(
                feature.name,
                x,
                y,
                preset.label_size,
                anchor,
                dx,
                dy,
            )
            rect = candidate[3]
            if not _inside_frame(rect, map_frame):
                continue
            if any(_rects_overlap(rect, placed) for placed in placed_rects):
                continue
            if any(
                _rect_intersects_circle(rect, circle_x, circle_y, preset.chart_radius)
                for circle_x, circle_y in circles
            ):
                continue
            chosen = candidate
            break
        if chosen is None:
            chosen = _candidate_label_rect(
                feature.name,
                x,
                y,
                preset.label_size,
                "end" if x > map_frame.left + map_frame.width / 2 else "start",
                -distance if x > map_frame.left + map_frame.width / 2 else distance,
                -preset.label_size / 2,
            )
        label_x, label_y, anchor, rect = chosen
        placed_rects.append(rect)
        charts.append(
            PositionedChart(
                feature_id=feature.feature_id,
                name=feature.name,
                x=x,
                y=y,
                label_x=label_x,
                label_y=label_y,
                label_anchor=anchor,
                matrix=feature.matrix,
                included_count=matrix_total(feature.matrix),
                candidate_count=feature.candidate_count,
            )
        )
    return sorted(charts, key=lambda item: item.feature_id)


def build_print_scene(
    selection: PrintSelection,
    preset_name: str,
    generated_at: str,
    basemap: PrintBasemap | None = None,
) -> PrintScene:
    if preset_name not in PAGE_PRESETS:
        raise ValueError(f"Unknown print preset: {preset_name}")
    preset = PAGE_PRESETS[preset_name]
    map_frame = _map_frame(preset)
    legend_frame = _legend_frame(preset, map_frame)
    points = [(feature.latitude, feature.longitude) for feature in selection.features]
    if selection.root.latitude is not None and selection.root.longitude is not None:
        points.append((float(selection.root.latitude), float(selection.root.longitude)))
    bounds = _expanded_bounds(points)
    fit = _fit_transform(bounds, map_frame, preset.chart_radius + 12.0)
    transform, min_x, min_y, scale, offset_x, offset_y = fit
    scene_basemap = _project_basemap(basemap, min_x, min_y, scale, offset_x, offset_y)

    positioned: list[tuple[PrintFeature, float, float]] = []
    for feature in selection.features:
        x, y = _project(
            feature.latitude,
            feature.longitude,
            min_x,
            min_y,
            scale,
            offset_x,
            offset_y,
        )
        positioned.append((feature, x, y))
    charts = _place_labels(positioned, preset, map_frame)
    _assert_chart_spacing(charts, preset.chart_radius)
    return PrintScene(
        preset=preset,
        title=f"{selection.root.name} Climbing Map",
        subtitle="OpenBeta roped-route options by area",
        generated_at=generated_at,
        catalog_build_id=selection.catalog_build_id,
        capture_id=selection.capture_id,
        root_uuid=selection.root.node_id,
        root_name=selection.root.name,
        root_matrix=selection.root.matrix,
        included_count=selection.included_count,
        candidate_count=selection.candidate_count,
        map_frame=map_frame,
        legend_frame=legend_frame,
        transform=transform,
        basemap=scene_basemap,
        charts=tuple(charts),
    )
