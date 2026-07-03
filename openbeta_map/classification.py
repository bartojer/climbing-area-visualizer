"""Single source of truth for route classification and aggregate matrices."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable


DIFFICULTY_ORDER = ("5.9 and lower", "5.10-5.12", "5.13+")
TYPE_ORDER = ("Top rope", "Sport", "Trad")

DIFFICULTY_COLORS = {
    "5.9 and lower": "#A8C85A",
    "5.10-5.12": "#E17854",
    "5.13+": "#983B5B",
}
TYPE_COLORS = {
    "Top rope": "#0B8F87",
    "Sport": "#173F73",
    "Trad": "#E2B33D",
}

# Derived from OpenBeta/sandbag src/data/routes.json. When a French grade spans
# two YDS grades, the harder endpoint determines the difficulty bucket.
FRENCH_TO_YDS = {
    "1a": "5.0",
    "1a+": "5.0",
    "1b": "5.0",
    "1b+": "5.0",
    "1c": "5.0",
    "1c+": "5.0",
    "2a": "5.1",
    "2a+": "5.1",
    "2b": "5.1",
    "2b+": "5.2",
    "2c": "5.2",
    "2c+": "5.3",
    "3a": "5.3",
    "3a+": "5.4",
    "3b": "5.4",
    "3b+": "5.4/5.5",
    "3c": "5.5",
    "3c+": "5.5",
    "4a": "5.6",
    "4a+": "5.6",
    "4b": "5.6/5.7",
    "4b+": "5.7",
    "4c": "5.7",
    "4c+": "5.8",
    "5a": "5.8",
    "5a+": "5.8",
    "5b": "5.9",
    "5b+": "5.9",
    "5c": "5.9/5.10a",
    "5c+": "5.10a",
    "6a": "5.10a",
    "6a+": "5.10b",
    "6b": "5.10c",
    "6b+": "5.10d/5.11a",
    "6c": "5.11a/b",
    "6c+": "5.11b/c",
    "7a": "5.11c/d",
    "7a+": "5.11d/5.12a",
    "7b": "5.12b",
    "7b+": "5.12c",
    "7c": "5.12d",
    "7c+": "5.13a",
    "8a": "5.13b",
    "8a+": "5.13c",
    "8b": "5.13d",
    "8b+": "5.14a",
    "8c": "5.14b",
    "8c+": "5.14c",
    "9a": "5.14d",
    "9a+": "5.15a",
    "9b": "5.15b",
    "9b+": "5.15c",
    "9c": "5.15d",
    "9c+": "5.16a",
}


@dataclass(frozen=True)
class RouteRecord:
    climb_id: str
    climb_name: str
    grade_yds: str
    grade_french: str
    is_top_rope: bool
    is_sport: bool
    is_trad: bool
    is_boulder: bool
    is_mixed: bool
    area_uuid: str = ""
    country: str = ""
    state_province: str = ""
    region: str = ""
    area: str = ""
    crag: str = ""
    latitude: float | None = None
    longitude: float | None = None


@dataclass(frozen=True)
class ClassifiedRoute:
    route: RouteRecord
    included: bool
    exclusion_reason: str
    effective_yds: str
    grade_source: str
    difficulty_group: str
    climbing_type: str
    original_type_flags: str


Matrix = dict[str, dict[str, int]]


def empty_matrix() -> Matrix:
    return {
        difficulty: {climb_type: 0 for climb_type in TYPE_ORDER}
        for difficulty in DIFFICULTY_ORDER
    }


def matrix_total(matrix: Matrix) -> int:
    return sum(
        matrix[difficulty][climb_type]
        for difficulty in DIFFICULTY_ORDER
        for climb_type in TYPE_ORDER
    )


def matrix_add(*matrices: Matrix) -> Matrix:
    result = empty_matrix()
    for matrix in matrices:
        for difficulty in DIFFICULTY_ORDER:
            for climb_type in TYPE_ORDER:
                result[difficulty][climb_type] += matrix[difficulty][climb_type]
    return result


def convert_french_to_yds(grade: str) -> str | None:
    normalized = grade.strip().lower().replace(" ", "")
    if not normalized:
        return None
    parts = normalized.split("/")
    converted = [FRENCH_TO_YDS.get(part) for part in parts]
    if any(value is None for value in converted):
        return None
    return "/".join(value for value in converted if value)


def difficulty_group(yds_grade: str) -> str | None:
    normalized = yds_grade.strip().lower().replace("\u2013", "-").replace("\u2014", "-")
    if not normalized:
        return None
    if re.match(r"^(class\s*)?[1-4](st|nd|rd|th)?\b", normalized):
        return DIFFICULTY_ORDER[0]
    if normalized.startswith(("easy 5th", "low 5th", "5th class")):
        return DIFFICULTY_ORDER[0]

    numbers = [int(value) for value in re.findall(r"5\.(\d{1,2})", normalized)]
    if not numbers:
        return None
    hardest = max(numbers)
    if hardest <= 9:
        return DIFFICULTY_ORDER[0]
    if hardest <= 12:
        return DIFFICULTY_ORDER[1]
    return DIFFICULTY_ORDER[2]


def choose_climbing_type(route: RouteRecord) -> tuple[str | None, str]:
    flags = []
    if route.is_top_rope:
        flags.append("top_rope")
    if route.is_sport:
        flags.append("sport")
    if route.is_trad:
        flags.append("trad")

    assigned = None
    if route.is_top_rope:
        assigned = "Top rope"
    elif route.is_sport:
        assigned = "Sport"
    elif route.is_trad:
        assigned = "Trad"
    return assigned, "+".join(flags)


def classify_route(
    route: RouteRecord,
    mixed_ids: frozenset[str] = frozenset(),
    graphql_boulder_ids: frozenset[str] = frozenset(),
) -> ClassifiedRoute:
    route_id = route.climb_id.lower()
    climbing_type, original_flags = choose_climbing_type(route)

    if route.is_boulder or route_id in graphql_boulder_ids:
        return ClassifiedRoute(route, False, "bouldering", "", "", "", "", original_flags)
    if route.is_mixed or route_id in mixed_ids:
        return ClassifiedRoute(route, False, "mixed", "", "", "", "", original_flags)
    if climbing_type is None:
        return ClassifiedRoute(
            route,
            False,
            "not top rope, sport, or trad",
            "",
            "",
            "",
            "",
            original_flags,
        )

    effective_yds = route.grade_yds.strip()
    group = difficulty_group(effective_yds)
    grade_source = "yds"
    if group is None:
        converted = convert_french_to_yds(route.grade_french)
        if converted:
            effective_yds = converted
            group = difficulty_group(converted)
            grade_source = "french_conversion"

    if group is None:
        reason = (
            "missing grade"
            if not route.grade_yds.strip() and not route.grade_french.strip()
            else "unparseable grade"
        )
        return ClassifiedRoute(
            route,
            False,
            reason,
            effective_yds,
            grade_source,
            "",
            climbing_type,
            original_flags,
        )

    return ClassifiedRoute(
        route,
        True,
        "",
        effective_yds,
        grade_source,
        group,
        climbing_type,
        original_flags,
    )


def classify_routes(routes: Iterable[RouteRecord]) -> list[ClassifiedRoute]:
    return [classify_route(route) for route in routes]


def count_matrix(routes: Iterable[ClassifiedRoute]) -> Matrix:
    matrix = empty_matrix()
    for item in routes:
        if item.included:
            matrix[item.difficulty_group][item.climbing_type] += 1
    return matrix
