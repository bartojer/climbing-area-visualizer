"""Reusable data-build components for the offline OpenBeta map."""

from .classification import (
    DIFFICULTY_COLORS,
    DIFFICULTY_ORDER,
    TYPE_COLORS,
    TYPE_ORDER,
    ClassifiedRoute,
    RouteRecord,
    classify_route,
    classify_routes,
    convert_french_to_yds,
    count_matrix,
    difficulty_group,
    empty_matrix,
    matrix_add,
    matrix_total,
)
from .icons import compact_count, render_compact_icon_svg

__all__ = [
    "DIFFICULTY_COLORS",
    "DIFFICULTY_ORDER",
    "TYPE_COLORS",
    "TYPE_ORDER",
    "ClassifiedRoute",
    "RouteRecord",
    "classify_route",
    "classify_routes",
    "compact_count",
    "convert_french_to_yds",
    "count_matrix",
    "difficulty_group",
    "empty_matrix",
    "matrix_add",
    "matrix_total",
    "render_compact_icon_svg",
]
