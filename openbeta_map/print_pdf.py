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
from .print_scene import PositionedChart, PrintScene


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


def _draw_base_map(canvas: Canvas, scene: PrintScene) -> None:
    frame = scene.map_frame
    canvas.setFillColor(colors.HexColor("#f4f1e8"))
    canvas.setStrokeColor(colors.HexColor("#8b9288"))
    canvas.setLineWidth(0.8)
    canvas.rect(frame.x, frame.y, frame.width, frame.height, stroke=1, fill=1)
    _draw_grid(canvas, scene)
    canvas.setFillColor(colors.HexColor("#e7f0ee"))
    canvas.setStrokeColor(colors.HexColor("#c8d8d5"))
    canvas.setLineWidth(0.45)
    water_width = frame.width * 0.28
    canvas.roundRect(
        frame.right - water_width - 12.0,
        frame.bottom + 18.0,
        water_width,
        frame.height - 36.0,
        16.0,
        stroke=1,
        fill=1,
    )
    canvas.setStrokeColor(colors.HexColor("#b8aca0"))
    canvas.setLineWidth(0.6)
    canvas.line(frame.left + 18.0, frame.bottom + frame.height * 0.36, frame.right - 18.0, frame.bottom + frame.height * 0.61)
    canvas.line(frame.left + 22.0, frame.bottom + frame.height * 0.66, frame.right - 28.0, frame.bottom + frame.height * 0.42)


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
    y = preset.height - preset.margin - 10.0
    canvas.setFillColor(colors.HexColor("#17231f"))
    canvas.setFont("Helvetica-Bold", preset.title_size)
    canvas.drawString(preset.margin, y, scene.title)
    canvas.setFont("Helvetica", 9.0)
    canvas.drawString(preset.margin, y - 15.0, scene.subtitle)
    canvas.drawRightString(
        preset.width - preset.margin,
        y - 15.0,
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
    canvas.setFillColor(colors.HexColor("#17231f"))
    canvas.setFont("Helvetica-Bold", 10.0)
    canvas.drawString(frame.left, frame.top - 12.0, "Legend")
    y = frame.top - 31.0
    canvas.setFont("Helvetica-Bold", scene.preset.body_size)
    canvas.drawString(frame.left, y, "Difficulty")
    y -= 12.0
    canvas.setFont("Helvetica", scene.preset.body_size)
    for label in DIFFICULTY_ORDER:
        canvas.setFillColor(_hex_color(DIFFICULTY_COLORS[label]))
        canvas.rect(frame.left, y - 2.5, 8.0, 8.0, stroke=0, fill=1)
        canvas.setFillColor(colors.HexColor("#17231f"))
        canvas.drawString(frame.left + 13.0, y - 1.5, label)
        y -= 12.0
    y -= 5.0
    canvas.setFont("Helvetica-Bold", scene.preset.body_size)
    canvas.drawString(frame.left, y, "Route Type")
    y -= 12.0
    canvas.setFont("Helvetica", scene.preset.body_size)
    for label in TYPE_ORDER:
        canvas.setFillColor(_hex_color(TYPE_COLORS[label]))
        canvas.rect(frame.left, y - 2.5, 8.0, 8.0, stroke=0, fill=1)
        canvas.setFillColor(colors.HexColor("#17231f"))
        canvas.drawString(frame.left + 13.0, y - 1.5, label)
        y -= 12.0
    y -= 8.0
    canvas.setFont("Helvetica-Bold", scene.preset.body_size)
    canvas.drawString(frame.left, y, "Counts")
    y -= 12.0
    canvas.setFont("Helvetica", scene.preset.body_size)
    canvas.drawString(frame.left, y, "Center labels show route totals.")


def _draw_footer(canvas: Canvas, scene: PrintScene) -> None:
    preset = scene.preset
    x = preset.margin
    y = preset.margin + 19.0
    canvas.setFillColor(colors.HexColor("#3e4741"))
    canvas.setFont("Helvetica", preset.body_size)
    footer = (
        f"Generated {scene.generated_at} | Root {scene.root_name} "
        f"({scene.root_uuid}) | Catalog {scene.catalog_build_id}"
    )
    canvas.drawString(x, y, footer)
    canvas.drawString(
        x,
        y - 10.0,
        "Data: OpenBeta. Roped routes only; bouldering and mixed excluded; "
        "type precedence top rope, sport, trad; buckets 5.9 and lower, 5.10-5.12, 5.13+.",
    )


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
