"""ReportLab renderer for print-map scenes."""

from __future__ import annotations

import math
from pathlib import Path

from reportlab.lib import colors
from reportlab.pdfgen.canvas import Canvas

from .classification import (
    DIFFICULTY_COLORS,
    DIFFICULTY_ORDER,
    TYPE_COLORS,
    TYPE_ORDER,
    Matrix,
)
from .icons import compact_count
from .print_scene import PositionedChart, PrintScene, SceneBasemapPath


def _hex_color(value: str) -> colors.Color:
    return colors.HexColor(value)


def _sector_path(
    canvas: Canvas,
    cx: float,
    cy: float,
    inner_radius: float,
    outer_radius: float,
    start_angle: float,
    end_angle: float,
) -> None:
    if end_angle - start_angle >= 360:
        end_angle = start_angle + 359.9999
    path = canvas.beginPath()
    path.moveTo(
        cx + outer_radius * math.cos(math.radians(start_angle)),
        cy + outer_radius * math.sin(math.radians(start_angle)),
    )
    path.arc(
        cx - outer_radius,
        cy - outer_radius,
        cx + outer_radius,
        cy + outer_radius,
        start_angle,
        end_angle - start_angle,
    )
    path.lineTo(
        cx + inner_radius * math.cos(math.radians(end_angle)),
        cy + inner_radius * math.sin(math.radians(end_angle)),
    )
    path.arc(
        cx - inner_radius,
        cy - inner_radius,
        cx + inner_radius,
        cy + inner_radius,
        end_angle,
        start_angle - end_angle,
    )
    path.close()
    canvas.drawPath(path, stroke=1, fill=1)


def _matrix_total(matrix: Matrix) -> int:
    return sum(matrix[difficulty][climb_type] for difficulty in DIFFICULTY_ORDER for climb_type in TYPE_ORDER)


def _draw_chart(canvas: Canvas, chart: PositionedChart, radius: float) -> None:
    total = _matrix_total(chart.matrix)
    if total <= 0:
        return
    center_radius = radius * 0.42
    inner_outer = radius * 0.70
    outer_inner = radius * 0.74
    angle = 90.0
    canvas.setStrokeColor(colors.white)
    canvas.setLineWidth(0.45)
    canvas.setFillColor(colors.Color(1, 1, 1, alpha=0.96))
    canvas.circle(chart.x, chart.y, radius, fill=1, stroke=0)

    for difficulty in DIFFICULTY_ORDER:
        difficulty_count = sum(chart.matrix[difficulty].values())
        if not difficulty_count:
            continue
        span = -360 * difficulty_count / total
        end = angle + span
        canvas.setFillColor(_hex_color(DIFFICULTY_COLORS[difficulty]))
        _sector_path(canvas, chart.x, chart.y, center_radius, inner_outer, end, angle)

        type_angle = angle
        for climb_type in TYPE_ORDER:
            count = chart.matrix[difficulty][climb_type]
            if not count:
                continue
            type_span = -360 * count / total
            type_end = type_angle + type_span
            canvas.setFillColor(_hex_color(TYPE_COLORS[climb_type]))
            _sector_path(canvas, chart.x, chart.y, outer_inner, radius, type_end, type_angle)
            type_angle = type_end
        angle = end

    canvas.setFillColor(colors.HexColor("#fffdf7"))
    canvas.circle(chart.x, chart.y, center_radius - 0.6, fill=1, stroke=0)
    canvas.setFillColor(colors.HexColor("#17231f"))
    canvas.setFont("Helvetica-Bold", 6.8 if total < 100 else 5.9)
    canvas.drawCentredString(chart.x, chart.y - 2.1, compact_count(total))


def _draw_text(
    canvas: Canvas, text: str, x: float, y: float, *, anchor: str = "start"
) -> None:
    if anchor == "end":
        canvas.drawRightString(x, y, text)
    elif anchor == "middle":
        canvas.drawCentredString(x, y, text)
    else:
        canvas.drawString(x, y, text)


def _draw_grid(canvas: Canvas, scene: PrintScene) -> None:
    frame = scene.map_frame
    canvas.setStrokeColor(colors.HexColor("#d9ded6"))
    canvas.setLineWidth(0.35)
    for index in range(1, 4):
        x = frame.left + frame.width * index / 4
        y = frame.bottom + frame.height * index / 4
        canvas.line(x, frame.bottom, x, frame.top)
        canvas.line(frame.left, y, frame.right, y)


def _draw_polygon_path(canvas: Canvas, shape: SceneBasemapPath, *, fill: bool, stroke: bool) -> None:
    path = canvas.beginPath()
    for ring in shape.paths:
        if not ring:
            continue
        path.moveTo(ring[0][0], ring[0][1])
        for x, y in ring[1:]:
            path.lineTo(x, y)
        if shape.geometry_type == "polygon":
            path.close()
    canvas.drawPath(path, stroke=1 if stroke else 0, fill=1 if fill else 0)


def _draw_line_path(canvas: Canvas, shape: SceneBasemapPath) -> None:
    for line in shape.paths:
        if len(line) < 2:
            continue
        path = canvas.beginPath()
        path.moveTo(line[0][0], line[0][1])
        for x, y in line[1:]:
            path.lineTo(x, y)
        canvas.drawPath(path, stroke=1, fill=0)


def _draw_basemap_geometry(canvas: Canvas, scene: PrintScene) -> None:
    if scene.basemap is None:
        return
    frame = scene.map_frame
    canvas.saveState()
    clip = canvas.beginPath()
    clip.rect(frame.x, frame.y, frame.width, frame.height)
    canvas.clipPath(clip, stroke=0, fill=0)

    for shape in scene.basemap.paths:
        if shape.geometry_type != "polygon":
            continue
        fill_color = None
        stroke_color = None
        if shape.layer == "earth" and shape.properties.get("kind") == "cliff":
            fill_color = "#d9d0be"
            stroke_color = "#bfb49f"
        elif shape.layer == "earth":
            fill_color = "#ebe6d8"
        elif shape.layer == "landuse" and shape.properties.get("kind") == "bare_rock":
            fill_color = "#ddd8ca"
            stroke_color = "#c7bfae"
        elif shape.layer == "landuse" and shape.properties.get("kind") == "park":
            fill_color = "#d2dcc0"
        elif shape.layer == "landuse":
            fill_color = "#ded8c7"
        elif shape.layer == "buildings":
            fill_color = "#d0c4b4"
            stroke_color = "#b9ad9d"
        if fill_color is None:
            continue
        canvas.setFillColor(colors.HexColor(fill_color))
        canvas.setStrokeColor(colors.HexColor(stroke_color or fill_color))
        canvas.setLineWidth(0.25)
        _draw_polygon_path(canvas, shape, fill=True, stroke=stroke_color is not None)

    canvas.setFillColor(colors.HexColor("#b9d8df"))
    canvas.setStrokeColor(colors.HexColor("#a8c9d1"))
    canvas.setLineWidth(0.25)
    for shape in scene.basemap.paths:
        if shape.layer == "water" and shape.geometry_type == "polygon":
            _draw_polygon_path(canvas, shape, fill=True, stroke=True)

    for shape in scene.basemap.paths:
        if shape.layer == "water" and shape.geometry_type == "line":
            canvas.setStrokeColor(colors.HexColor("#9ac5cd"))
            canvas.setLineWidth(0.8)
            _draw_line_path(canvas, shape)

    for shape in scene.basemap.paths:
        if shape.layer != "roads" or shape.geometry_type != "line":
            continue
        kind = shape.properties.get("kind")
        if kind == "major_road":
            casing_width = 1.8
            road_width = 1.1
            dash = None
        elif kind == "path":
            casing_width = 0.0
            road_width = 0.45
            dash = (2, 1.7)
        else:
            casing_width = 1.05
            road_width = 0.6
            dash = None
        if casing_width:
            canvas.setStrokeColor(colors.HexColor("#b7ab99"))
            canvas.setLineWidth(casing_width)
            _draw_line_path(canvas, shape)
        canvas.setStrokeColor(colors.HexColor("#fffaf0" if kind != "path" else "#c7baa6"))
        canvas.setLineWidth(road_width)
        if dash:
            canvas.setDash(*dash)
        _draw_line_path(canvas, shape)
        if dash:
            canvas.setDash()

    canvas.setStrokeColor(colors.HexColor("#9c917d"))
    canvas.setLineWidth(0.45)
    canvas.setDash(3, 2)
    for shape in scene.basemap.paths:
        if shape.layer == "boundaries" and shape.geometry_type == "line":
            _draw_line_path(canvas, shape)
    canvas.setDash()
    canvas.restoreState()


def _path_label_point(shape: SceneBasemapPath) -> tuple[float, float] | None:
    longest: tuple[tuple[float, float], ...] | None = None
    for path in shape.paths:
        if longest is None or len(path) > len(longest):
            longest = path
    if not longest:
        return None
    if shape.geometry_type == "point":
        return longest[0]
    if shape.geometry_type == "polygon":
        xs = [point[0] for point in longest]
        ys = [point[1] for point in longest]
        return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    distances = [
        math.dist(longest[index], longest[index + 1])
        for index in range(len(longest) - 1)
    ]
    total = sum(distances)
    if total <= 0:
        return longest[len(longest) // 2]
    halfway = total / 2
    walked = 0.0
    for index, distance in enumerate(distances):
        if walked + distance >= halfway:
            ratio = (halfway - walked) / distance
            left = longest[index]
            right = longest[index + 1]
            return (
                left[0] + (right[0] - left[0]) * ratio,
                left[1] + (right[1] - left[1]) * ratio,
            )
        walked += distance
    return longest[-1]


def _label_box(text: str, x: float, y: float, size: float) -> tuple[float, float, float, float]:
    width = max(18.0, len(text) * size * 0.46)
    return x - width / 2, y - size / 2, x + width / 2, y + size / 2


def _box_intersects(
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


def _draw_basemap_labels(canvas: Canvas, scene: PrintScene) -> None:
    if scene.basemap is None:
        return
    frame = scene.map_frame
    occupied = [
        (
            scene.legend_frame.left,
            scene.legend_frame.bottom,
            scene.legend_frame.right,
            scene.legend_frame.top,
        )
    ]
    drawn: set[str] = set()
    candidates: list[tuple[int, SceneBasemapPath, str, str, float]] = []
    for shape in scene.basemap.paths:
        name = shape.properties.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        kind = str(shape.properties.get("kind", ""))
        if shape.layer == "water":
            candidates.append((0, shape, name, "#4c7880", 6.4))
        elif shape.layer == "roads" and kind in ("major_road", "minor_road", "path"):
            candidates.append((1 if kind != "path" else 2, shape, name, "#7d7569", 5.7))
        elif shape.layer == "pois" and kind in ("park", "water", "picnic_site"):
            candidates.append((3, shape, name, "#536050", 5.7))
    for _, shape, name, color, size in sorted(candidates, key=lambda item: (item[0], item[2])):
        if name in drawn:
            continue
        point = _path_label_point(shape)
        if point is None:
            continue
        x, y = point
        if not (frame.left + 8 <= x <= frame.right - 8 and frame.bottom + 8 <= y <= frame.top - 8):
            continue
        box = _label_box(name, x, y, size)
        if any(_box_intersects(box, item) for item in occupied):
            continue
        canvas.setFillColor(colors.HexColor(color))
        canvas.setFont("Helvetica-Oblique" if shape.layer in ("water", "pois") else "Helvetica", size)
        canvas.drawCentredString(x, y - size / 3, name)
        occupied.append(box)
        drawn.add(name)


def _draw_base_map(canvas: Canvas, scene: PrintScene) -> None:
    frame = scene.map_frame
    canvas.setFillColor(colors.HexColor("#f4f1e8"))
    canvas.setStrokeColor(colors.HexColor("#8b9288"))
    canvas.setLineWidth(0.8)
    canvas.rect(frame.x, frame.y, frame.width, frame.height, stroke=1, fill=1)
    _draw_basemap_geometry(canvas, scene)
    _draw_grid(canvas, scene)
    _draw_basemap_labels(canvas, scene)


def _draw_scale_bar(canvas: Canvas, scene: PrintScene) -> None:
    frame = scene.map_frame
    meters_per_point = scene.transform.meters_per_point
    target_points = 84.0
    raw_meters = target_points * meters_per_point
    nice_meters = min((50, 100, 200, 500, 1000, 2000), key=lambda item: abs(item - raw_meters))
    length = nice_meters / meters_per_point
    x = frame.left + 18.0
    y = frame.bottom + 16.0
    canvas.setStrokeColor(colors.HexColor("#17231f"))
    canvas.setLineWidth(1.2)
    canvas.line(x, y, x + length, y)
    canvas.line(x, y - 3, x, y + 3)
    canvas.line(x + length, y - 3, x + length, y + 3)
    canvas.setFillColor(colors.HexColor("#17231f"))
    canvas.setFont("Helvetica", scene.preset.body_size)
    label = f"{nice_meters} m" if nice_meters < 1000 else f"{nice_meters / 1000:g} km"
    canvas.drawString(x, y + 5.5, label)


def _draw_header(canvas: Canvas, scene: PrintScene) -> None:
    preset = scene.preset
    y = preset.height - preset.margin - 5.0
    canvas.setFillColor(colors.HexColor("#17231f"))
    canvas.setFont("Helvetica-Bold", preset.title_size)
    canvas.drawString(preset.margin, y, scene.title)
    canvas.setFont("Helvetica", 7.0)
    canvas.drawString(preset.margin, y - 10.0, scene.subtitle)
    canvas.drawRightString(
        preset.width - preset.margin,
        y - 10.0,
        f"{scene.included_count} routes | {len(scene.charts)} areas",
    )


def _draw_labels(canvas: Canvas, scene: PrintScene) -> None:
    canvas.setStrokeColor(colors.HexColor("#6d746a"))
    canvas.setLineWidth(0.35)
    canvas.setFillColor(colors.HexColor("#17231f"))
    canvas.setFont("Helvetica", scene.preset.label_size)
    for chart in scene.charts:
        canvas.line(chart.x, chart.y, chart.label_x, chart.label_y - 1.0)
        _draw_text(canvas, chart.name, chart.label_x, chart.label_y, anchor=chart.label_anchor)


def _draw_legend(canvas: Canvas, scene: PrintScene) -> None:
    frame = scene.legend_frame
    canvas.setFillColor(colors.Color(1, 1, 1, alpha=0.82))
    canvas.setStrokeColor(colors.HexColor("#c9cdc5"))
    canvas.setLineWidth(0.35)
    canvas.roundRect(frame.left, frame.bottom, frame.width, frame.height, 3.0, stroke=1, fill=1)
    canvas.setFillColor(colors.HexColor("#17231f"))
    canvas.setFont("Helvetica-Bold", 7.2)
    canvas.drawString(frame.left + 7.0, frame.top - 9.5, "Legend")
    y = frame.top - 22.0
    canvas.setFont("Helvetica-Bold", scene.preset.body_size)
    canvas.drawString(frame.left + 7.0, y, "Difficulty")
    y -= 9.0
    canvas.setFont("Helvetica", scene.preset.body_size)
    for label in DIFFICULTY_ORDER:
        canvas.setFillColor(_hex_color(DIFFICULTY_COLORS[label]))
        canvas.rect(frame.left + 7.0, y - 2.0, 6.0, 6.0, stroke=0, fill=1)
        canvas.setFillColor(colors.HexColor("#17231f"))
        canvas.drawString(frame.left + 17.0, y - 1.2, label)
        y -= 8.5
    y -= 2.5
    canvas.setFont("Helvetica-Bold", scene.preset.body_size)
    canvas.drawString(frame.left + 7.0, y, "Route Type")
    y -= 9.0
    canvas.setFont("Helvetica", scene.preset.body_size)
    for label in TYPE_ORDER:
        canvas.setFillColor(_hex_color(TYPE_COLORS[label]))
        canvas.rect(frame.left + 7.0, y - 2.0, 6.0, 6.0, stroke=0, fill=1)
        canvas.setFillColor(colors.HexColor("#17231f"))
        canvas.drawString(frame.left + 17.0, y - 1.2, label)
        y -= 8.5
    y -= 3.0
    canvas.setFont("Helvetica-Bold", scene.preset.body_size)
    canvas.drawString(frame.left + 7.0, y, "Counts")
    y -= 9.0
    canvas.setFont("Helvetica", scene.preset.body_size)
    canvas.drawString(frame.left + 7.0, y, "Center labels show totals.")


def _draw_footer(canvas: Canvas, scene: PrintScene) -> None:
    preset = scene.preset
    x = preset.margin
    y = preset.margin + 10.5
    canvas.setFillColor(colors.HexColor("#3e4741"))
    canvas.setFont("Helvetica", preset.body_size)
    footer = (
        f"Generated {scene.generated_at} | Root {scene.root_name} "
        f"({scene.root_uuid}) | Catalog {scene.catalog_build_id}"
    )
    if scene.basemap is not None:
        footer += (
            f" | Basemap Protomaps {scene.basemap.source_version} "
            f"({scene.basemap.source_date})"
        )
    canvas.drawString(x, y, footer)
    attribution = "Data: OpenBeta"
    if scene.basemap is not None:
        attribution += f" and {scene.basemap.attribution}"
    attribution += (
        ". Roped routes only; bouldering and mixed excluded; type precedence "
        "top rope, sport, trad; buckets 5.9 and lower, 5.10-5.12, 5.13+."
    )
    canvas.drawString(x, y - 10.0, attribution)


def render_pdf(scene: PrintScene, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas = Canvas(str(output_path), pagesize=(scene.preset.width, scene.preset.height), pageCompression=0)
    canvas.setTitle(scene.title)
    _draw_header(canvas, scene)
    _draw_base_map(canvas, scene)
    _draw_scale_bar(canvas, scene)
    for chart in scene.charts:
        _draw_chart(canvas, chart, scene.preset.chart_radius)
    _draw_labels(canvas, scene)
    _draw_legend(canvas, scene)
    _draw_footer(canvas, scene)
    canvas.showPage()
    canvas.save()
