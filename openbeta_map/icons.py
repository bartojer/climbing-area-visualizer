"""Compact label-free chart icons for map sprites and hierarchy previews."""

from __future__ import annotations

import html
import math

from .classification import (
    DIFFICULTY_COLORS,
    DIFFICULTY_ORDER,
    TYPE_COLORS,
    TYPE_ORDER,
    Matrix,
    matrix_total,
)


def compact_count(count: int) -> str:
    if count < 1_000:
        return str(count)
    if count < 10_000:
        value = f"{count / 1_000:.1f}".rstrip("0").rstrip(".")
        return f"{value}k"
    if count < 1_000_000:
        return f"{round(count / 1_000):d}k"
    value = f"{count / 1_000_000:.1f}".rstrip("0").rstrip(".")
    return f"{value}m"


def polar_point(
    cx: float, cy: float, radius: float, angle_degrees: float
) -> tuple[float, float]:
    radians = math.radians(angle_degrees)
    return cx + radius * math.cos(radians), cy + radius * math.sin(radians)


def annular_sector_path(
    cx: float,
    cy: float,
    inner_radius: float,
    outer_radius: float,
    start_angle: float,
    end_angle: float,
) -> str:
    if end_angle - start_angle >= 360:
        end_angle = start_angle + 359.9999
    outer_start = polar_point(cx, cy, outer_radius, start_angle)
    outer_end = polar_point(cx, cy, outer_radius, end_angle)
    inner_end = polar_point(cx, cy, inner_radius, end_angle)
    inner_start = polar_point(cx, cy, inner_radius, start_angle)
    large_arc = 1 if end_angle - start_angle > 180 else 0
    return (
        f"M {outer_start[0]:.3f} {outer_start[1]:.3f} "
        f"A {outer_radius} {outer_radius} 0 {large_arc} 1 "
        f"{outer_end[0]:.3f} {outer_end[1]:.3f} "
        f"L {inner_end[0]:.3f} {inner_end[1]:.3f} "
        f"A {inner_radius} {inner_radius} 0 {large_arc} 0 "
        f"{inner_start[0]:.3f} {inner_start[1]:.3f} Z"
    )


def render_compact_icon_svg(matrix: Matrix, size: int = 64) -> str:
    total = matrix_total(matrix)
    if total <= 0:
        raise ValueError("A compact icon requires at least one included route")

    center = size / 2
    outer_radius = size * 0.485
    outer_inner = size * 0.365
    inner_outer = size * 0.345
    inner_inner = size * 0.205
    stroke = max(0.7, size / 80)
    angle = -90.0
    paths: list[str] = []

    for difficulty in DIFFICULTY_ORDER:
        difficulty_count = sum(matrix[difficulty].values())
        if not difficulty_count:
            continue
        span = 360 * difficulty_count / total
        end = angle + span
        paths.append(
            f'<path d="{annular_sector_path(center, center, inner_inner, inner_outer, angle, end)}" '
            f'fill="{DIFFICULTY_COLORS[difficulty]}" stroke="#fff" stroke-width="{stroke:.2f}"/>'
        )

        type_angle = angle
        for climb_type in TYPE_ORDER:
            count = matrix[difficulty][climb_type]
            if not count:
                continue
            type_span = 360 * count / total
            type_end = type_angle + type_span
            paths.append(
                f'<path d="{annular_sector_path(center, center, outer_inner, outer_radius, type_angle, type_end)}" '
                f'fill="{TYPE_COLORS[climb_type]}" stroke="#fff" stroke-width="{stroke:.2f}"/>'
            )
            type_angle = type_end
        angle = end

    font_size = size * (0.24 if len(compact_count(total)) <= 3 else 0.19)
    label = html.escape(compact_count(total))
    return "\n".join(
        [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}">',
            f'<circle cx="{center}" cy="{center}" r="{outer_radius}" fill="#fff" fill-opacity="0.94"/>',
            *paths,
            f'<circle cx="{center}" cy="{center}" r="{inner_inner - stroke}" fill="#fffdf7"/>',
            (
                f'<text x="{center}" y="{center + font_size * 0.34:.2f}" '
                f'font-family="Trebuchet MS,Segoe UI,sans-serif" font-size="{font_size:.2f}" '
                f'font-weight="700" text-anchor="middle" fill="#17231f">{label}</text>'
            ),
            "</svg>",
        ]
    )
