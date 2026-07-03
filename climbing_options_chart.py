#!/usr/bin/env python3
"""Build an aligned difficulty-by-climbing-type chart from OpenBeta data.

The inner ring groups routes by YDS difficulty. The outer ring subdivides each
difficulty span by the route's exclusive type, using this precedence:
top rope, sport, trad. Every included route therefore occupies the same angular
amount in both rings.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import math
import sys
import time
import urllib.error
import urllib.request
import uuid as uuid_lib
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence

import duckdb

from openbeta_map.classification import (
    DIFFICULTY_COLORS,
    DIFFICULTY_ORDER,
    TYPE_COLORS,
    TYPE_ORDER,
    ClassifiedRoute,
    RouteRecord as CandidateRoute,
    classify_route,
    convert_french_to_yds,
    count_matrix,
    difficulty_group,
)


DEFAULT_PARQUET = "openbeta-climbs.parquet"
DEFAULT_ENDPOINT = "https://api.openbeta.io/graphql"
PATH_COLUMNS = ("country", "state_province", "region", "area", "crag")


@dataclass(frozen=True)
class AreaSelector:
    label: str
    path_tokens: tuple[str, ...]
    uuid: str | None = None


@dataclass(frozen=True)
class GraphQLSelection:
    all_ids: frozenset[str]
    mixed_ids: frozenset[str]
    boulder_ids: frozenset[str]


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Create an aligned difficulty/type ring chart from the OpenBeta "
            "Parquet export. Repeat --area-uuid or --path to combine areas."
        )
    )
    parser.add_argument(
        "--area-uuid",
        action="append",
        default=[],
        help="OpenBeta area UUID. May be repeated; descendants are included.",
    )
    parser.add_argument(
        "--path",
        action="append",
        default=[],
        help=(
            "OpenBeta hierarchy path separated by '>'. Example: "
            "'USA > Idaho > South Idaho > City of Rocks'. May be repeated."
        ),
    )
    parser.add_argument("--file", default=DEFAULT_PARQUET, help="OpenBeta Parquet file.")
    parser.add_argument(
        "--output", default="climbing-options.svg", help="Output SVG filename."
    )
    parser.add_argument("--title", help="Chart area/group title override.")
    parser.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    parser.add_argument(
        "--offline",
        action="store_true",
        help=(
            "Use --path without GraphQL. Mixed routes cannot be positively "
            "identified because the Parquet export omits is_mixed."
        ),
    )
    parser.add_argument(
        "--page-size",
        type=int,
        default=500,
        help="GraphQL leaf-area page size (default: 500).",
    )
    args = parser.parse_args(argv)

    if not args.area_uuid and not args.path:
        parser.error("provide at least one --area-uuid or --path")
    if args.offline and args.area_uuid:
        parser.error("--area-uuid requires GraphQL; use --path with --offline")
    if not 1 <= args.page_size <= 500:
        parser.error("--page-size must be between 1 and 500")
    return args


def graphql_request(
    endpoint: str,
    query: str,
    variables: dict[str, Any] | None = None,
    retries: int = 3,
) -> dict[str, Any]:
    body = json.dumps({"query": query, "variables": variables or {}}).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=body,
        headers={"Content-Type": "application/json", "User-Agent": "openbeta-options-chart/1"},
        method="POST",
    )

    for attempt in range(retries):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                payload = json.loads(response.read().decode("utf-8"))
            if payload.get("errors"):
                messages = "; ".join(error.get("message", str(error)) for error in payload["errors"])
                raise RuntimeError(f"OpenBeta GraphQL error: {messages}")
            return payload.get("data", {})
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            if attempt == retries - 1:
                raise RuntimeError(f"OpenBeta GraphQL request failed: {exc}") from exc
            time.sleep(2**attempt)
    raise AssertionError("unreachable")


def resolve_area_uuid(endpoint: str, area_uuid: str) -> AreaSelector:
    try:
        normalized_uuid = str(uuid_lib.UUID(area_uuid))
    except ValueError as exc:
        raise ValueError(f"Invalid area UUID: {area_uuid}") from exc

    query = f"""
        query ResolveArea {{
          area(uuid: \"{normalized_uuid}\") {{
            uuid
            area_name
            pathTokens
          }}
        }}
    """
    area = graphql_request(endpoint, query).get("area")
    if not area:
        raise RuntimeError(f"OpenBeta area not found: {normalized_uuid}")
    tokens = tuple(str(token).strip() for token in area.get("pathTokens", []) if str(token).strip())
    if not tokens:
        raise RuntimeError(f"OpenBeta area has no pathTokens: {normalized_uuid}")
    return AreaSelector(
        label=str(area.get("area_name") or tokens[-1]),
        path_tokens=tokens,
        uuid=normalized_uuid,
    )


def parse_path_selector(raw_path: str) -> AreaSelector:
    tokens = tuple(token.strip() for token in raw_path.split(">") if token.strip())
    if not tokens:
        raise ValueError(f"Empty area path: {raw_path!r}")
    if tokens[0].casefold() != "usa":
        raise ValueError(f"Only USA OpenBeta paths are in scope; got: {raw_path}")
    return AreaSelector(label=tokens[-1], path_tokens=tokens)


def fetch_selection_flags(
    endpoint: str, selector: AreaSelector, page_size: int = 500
) -> GraphQLSelection:
    query = """
        query SelectedClimbTypes($tokens: [String!]!, $limit: Int!, $offset: Int!) {
          areas(
            filter: {leaf_status: {isLeaf: true}, path_tokens: {tokens: $tokens}}
            limit: $limit
            offset: $offset
          ) {
            climbs {
              uuid
              type {
                mixed
                bouldering
              }
            }
          }
        }
    """
    all_ids: set[str] = set()
    mixed_ids: set[str] = set()
    boulder_ids: set[str] = set()
    offset = 0

    while True:
        data = graphql_request(
            endpoint,
            query,
            {
                "tokens": list(selector.path_tokens),
                "limit": page_size,
                "offset": offset,
            },
        )
        areas = data.get("areas", [])
        for area in areas:
            for climb in area.get("climbs") or []:
                climb_id = str(climb.get("uuid") or "").lower()
                if not climb_id:
                    continue
                all_ids.add(climb_id)
                climb_type = climb.get("type") or {}
                if climb_type.get("mixed") is True:
                    mixed_ids.add(climb_id)
                if climb_type.get("bouldering") is True:
                    boulder_ids.add(climb_id)
        if len(areas) < page_size:
            break
        offset += page_size

    return GraphQLSelection(
        all_ids=frozenset(all_ids),
        mixed_ids=frozenset(mixed_ids),
        boulder_ids=frozenset(boulder_ids),
    )


def fetch_selection_flags_by_uuid(
    endpoint: str, selector: AreaSelector, batch_size: int = 20
) -> GraphQLSelection:
    """Walk a UUID-rooted subtree without the API's expensive path filter."""
    if selector.uuid is None:
        raise ValueError("UUID tree traversal requires a selector UUID")

    pending = [selector.uuid]
    visited: set[str] = set()
    all_ids: set[str] = set()
    mixed_ids: set[str] = set()
    boulder_ids: set[str] = set()

    while pending:
        batch: list[str] = []
        while pending and len(batch) < batch_size:
            area_uuid = pending.pop(0).lower()
            if area_uuid not in visited:
                visited.add(area_uuid)
                batch.append(area_uuid)
        if not batch:
            continue

        selections = []
        for index, area_uuid in enumerate(batch):
            selections.append(
                f"""
                a{index}: area(uuid: \"{area_uuid}\") {{
                  uuid
                  children {{ uuid }}
                  climbs {{
                    uuid
                    type {{ mixed bouldering }}
                  }}
                }}
                """
            )
        data = graphql_request(endpoint, "query SelectedAreaTree {" + "".join(selections) + "}")

        for index in range(len(batch)):
            area = data.get(f"a{index}")
            if not area:
                continue
            for child in area.get("children") or []:
                child_uuid = str(child.get("uuid") or "").lower()
                if child_uuid and child_uuid not in visited:
                    pending.append(child_uuid)
            for climb in area.get("climbs") or []:
                climb_id = str(climb.get("uuid") or "").lower()
                if not climb_id:
                    continue
                all_ids.add(climb_id)
                climb_type = climb.get("type") or {}
                if climb_type.get("mixed") is True:
                    mixed_ids.add(climb_id)
                if climb_type.get("bouldering") is True:
                    boulder_ids.add(climb_id)

    return GraphQLSelection(
        all_ids=frozenset(all_ids),
        mixed_ids=frozenset(mixed_ids),
        boulder_ids=frozenset(boulder_ids),
    )


def combine_selections(selections: Iterable[GraphQLSelection]) -> GraphQLSelection:
    all_ids: set[str] = set()
    mixed_ids: set[str] = set()
    boulder_ids: set[str] = set()
    for selection in selections:
        all_ids.update(selection.all_ids)
        mixed_ids.update(selection.mixed_ids)
        boulder_ids.update(selection.boulder_ids)
    return GraphQLSelection(
        all_ids=frozenset(all_ids),
        mixed_ids=frozenset(mixed_ids),
        boulder_ids=frozenset(boulder_ids),
    )


def load_candidates(
    parquet_path: Path,
    selectors: Sequence[AreaSelector],
    online_selection: GraphQLSelection | None,
) -> list[CandidateRoute]:
    if not parquet_path.exists():
        raise FileNotFoundError(f"Parquet file not found: {parquet_path}")

    prefix_selectors = [selector for selector in selectors if len(selector.path_tokens) <= len(PATH_COLUMNS)]
    deep_selectors = [selector for selector in selectors if len(selector.path_tokens) > len(PATH_COLUMNS)]
    if deep_selectors and online_selection is None:
        paths = ", ".join(" > ".join(item.path_tokens) for item in deep_selectors)
        raise RuntimeError(
            "The flat Parquet hierarchy cannot select paths deeper than crag while offline: " + paths
        )

    clauses: list[str] = []
    params: list[Any] = [str(parquet_path)]
    for selector in prefix_selectors:
        pieces = []
        for column, token in zip(PATH_COLUMNS, selector.path_tokens):
            pieces.append(f"COALESCE({column}, '') = ?")
            params.append(token)
        clauses.append("(" + " AND ".join(pieces) + ")")

    con = duckdb.connect(database=":memory:")
    try:
        if deep_selectors:
            con.execute("CREATE TEMP TABLE exact_selected_ids (climb_id VARCHAR PRIMARY KEY)")
            con.executemany(
                "INSERT OR IGNORE INTO exact_selected_ids VALUES (?)",
                [(climb_id,) for climb_id in sorted(online_selection.all_ids)],
            )
            clauses.append(
                "CAST(climb_id AS VARCHAR) IN (SELECT climb_id FROM exact_selected_ids)"
            )

        if not clauses:
            return []

        query = f"""
            SELECT
                CAST(climb_id AS VARCHAR) AS climb_id,
                COALESCE(climb_name, ''),
                COALESCE(grade_yds, ''),
                COALESCE(grade_french, ''),
                COALESCE(is_top_rope, false),
                COALESCE(is_sport, false),
                COALESCE(is_trad, false),
                COALESCE(is_boulder, false),
                false AS is_mixed,
                '' AS area_uuid,
                COALESCE(country, ''),
                COALESCE(state_province, ''),
                COALESCE(region, ''),
                COALESCE(area, ''),
                COALESCE(crag, ''),
                latitude,
                longitude
            FROM read_parquet(?)
            WHERE {" OR ".join(clauses)}
            ORDER BY country, state_province, region, area, crag, climb_name, climb_id
        """
        rows = con.execute(query, params).fetchall()
    finally:
        con.close()

    unique: dict[str, CandidateRoute] = {}
    for row in rows:
        route = CandidateRoute(*row)
        unique[route.climb_id.lower()] = route
    return list(unique.values())


def classify_routes(
    candidates: Iterable[CandidateRoute], selection: GraphQLSelection | None
) -> list[ClassifiedRoute]:
    mixed_ids = selection.mixed_ids if selection else frozenset()
    boulder_ids = selection.boulder_ids if selection else frozenset()
    return [classify_route(route, mixed_ids, boulder_ids) for route in candidates]


def polar_point(cx: float, cy: float, radius: float, angle_degrees: float) -> tuple[float, float]:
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
        f"A {outer_radius} {outer_radius} 0 {large_arc} 1 {outer_end[0]:.3f} {outer_end[1]:.3f} "
        f"L {inner_end[0]:.3f} {inner_end[1]:.3f} "
        f"A {inner_radius} {inner_radius} 0 {large_arc} 0 {inner_start[0]:.3f} {inner_start[1]:.3f} Z"
    )


def svg_text(
    x: float,
    y: float,
    text: str,
    *,
    size: int,
    weight: int = 400,
    anchor: str = "start",
    fill: str = "#1E2926",
    family: str = "Trebuchet MS, Segoe UI, sans-serif",
) -> str:
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-family="{family}" font-size="{size}" '
        f'font-weight="{weight}" text-anchor="{anchor}" fill="{fill}">'
        f"{html.escape(str(text))}</text>"
    )


def render_svg(
    matrix: dict[str, dict[str, int]],
    title: str,
    exclusion_counts: Counter[str],
    offline: bool,
) -> str:
    total = sum(matrix[difficulty][climb_type] for difficulty in DIFFICULTY_ORDER for climb_type in TYPE_ORDER)
    if total == 0:
        raise RuntimeError("No qualifying top-rope, sport, or trad routes with usable grades were found.")

    width, height = 1240, 820
    cx, cy = 400, 445
    inner_r1, inner_r2 = 98, 205
    outer_r1, outer_r2 = 212, 305
    angle = -90.0
    elements = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        "<defs>",
        '<filter id="shadow" x="-20%" y="-20%" width="140%" height="140%">',
        '<feDropShadow dx="0" dy="6" stdDeviation="8" flood-color="#24332E" flood-opacity="0.16"/>',
        "</filter>",
        '<pattern id="grain" width="36" height="36" patternUnits="userSpaceOnUse">',
        '<path d="M-6 30 Q12 16 42 25" fill="none" stroke="#31564D" stroke-opacity="0.055" stroke-width="1"/>',
        "</pattern>",
        "</defs>",
        '<rect width="1240" height="820" fill="#F7F2E8"/>',
        '<rect width="1240" height="820" fill="url(#grain)"/>',
        svg_text(52, 65, "CLIMBING OPTIONS", size=18, weight=700, fill="#0B8F87"),
        svg_text(52, 105, title, size=32, weight=700, family="Georgia, serif"),
        '<g filter="url(#shadow)">',
    ]

    for difficulty in DIFFICULTY_ORDER:
        difficulty_count = sum(matrix[difficulty].values())
        if not difficulty_count:
            continue
        span = 360.0 * difficulty_count / total
        end = angle + span
        elements.append(
            f'<path d="{annular_sector_path(cx, cy, inner_r1, inner_r2, angle, end)}" '
            f'fill="{DIFFICULTY_COLORS[difficulty]}" stroke="#F7F2E8" stroke-width="5">'
            f"<title>{html.escape(difficulty)}: {difficulty_count}</title></path>"
        )

        type_angle = angle
        for climb_type in TYPE_ORDER:
            count = matrix[difficulty][climb_type]
            if not count:
                continue
            type_span = 360.0 * count / total
            type_end = type_angle + type_span
            elements.append(
                f'<path d="{annular_sector_path(cx, cy, outer_r1, outer_r2, type_angle, type_end)}" '
                f'fill="{TYPE_COLORS[climb_type]}" stroke="#F7F2E8" stroke-width="3">'
                f"<title>{html.escape(difficulty)} / {html.escape(climb_type)}: {count}</title></path>"
            )
            if type_span >= 13:
                label_x, label_y = polar_point(cx, cy, (outer_r1 + outer_r2) / 2, type_angle + type_span / 2)
                elements.append(svg_text(label_x, label_y - 2, climb_type, size=13, weight=700, anchor="middle", fill="#FFFDF7"))
                elements.append(svg_text(label_x, label_y + 17, str(count), size=13, weight=700, anchor="middle", fill="#FFFDF7"))
            type_angle = type_end

        if span >= 19:
            label_x, label_y = polar_point(cx, cy, (inner_r1 + inner_r2) / 2, angle + span / 2)
            short_label = difficulty.replace(" and lower", " & lower")
            elements.append(svg_text(label_x, label_y - 3, short_label, size=14, weight=700, anchor="middle", fill="#FFFDF7"))
            elements.append(svg_text(label_x, label_y + 17, str(difficulty_count), size=14, weight=700, anchor="middle", fill="#FFFDF7"))
        angle = end

    elements.extend(
        [
            "</g>",
            f'<circle cx="{cx}" cy="{cy}" r="86" fill="#FFFDF7" stroke="#DED6C7" stroke-width="2"/>',
            svg_text(cx, cy - 7, f"{total:,}", size=48, weight=700, anchor="middle", family="Georgia, serif"),
            svg_text(cx, cy + 26, "ROUTES", size=14, weight=700, anchor="middle", fill="#5F6A65"),
            svg_text(820, 115, "HOW TO READ IT", size=15, weight=700, fill="#0B8F87"),
            svg_text(820, 145, "Inner ring: difficulty", size=15, weight=700),
            svg_text(820, 170, "Outer ring: route type within that difficulty", size=15),
        ]
    )

    legend_y = 212
    for difficulty in DIFFICULTY_ORDER:
        count = sum(matrix[difficulty].values())
        elements.append(f'<rect x="820" y="{legend_y - 15}" width="17" height="17" rx="3" fill="{DIFFICULTY_COLORS[difficulty]}"/>')
        elements.append(svg_text(850, legend_y, f"{difficulty}: {count}", size=15))
        legend_y += 30

    legend_y += 10
    for climb_type in TYPE_ORDER:
        count = sum(matrix[difficulty][climb_type] for difficulty in DIFFICULTY_ORDER)
        elements.append(f'<rect x="820" y="{legend_y - 15}" width="17" height="17" rx="3" fill="{TYPE_COLORS[climb_type]}"/>')
        elements.append(svg_text(850, legend_y, f"{climb_type}: {count}", size=15))
        legend_y += 30

    table_y = 448
    elements.append(svg_text(820, table_y, "ROUTE MATRIX", size=15, weight=700, fill="#0B8F87"))
    table_y += 34
    headers = (("Difficulty", 820), ("TR", 1010), ("Sport", 1060), ("Trad", 1130))
    for label, x in headers:
        elements.append(svg_text(x, table_y, label, size=13, weight=700, anchor="middle" if x > 900 else "start"))
    elements.append(f'<line x1="820" y1="{table_y + 10}" x2="1180" y2="{table_y + 10}" stroke="#C9C0B1"/>')
    for difficulty in DIFFICULTY_ORDER:
        table_y += 34
        elements.append(svg_text(820, table_y, difficulty, size=14))
        for climb_type, x in zip(TYPE_ORDER, (1010, 1068, 1135)):
            elements.append(svg_text(x, table_y, str(matrix[difficulty][climb_type]), size=14, weight=700, anchor="middle"))

    excluded_total = sum(exclusion_counts.values())
    note_y = 650
    elements.append(svg_text(820, note_y, f"Excluded candidates: {excluded_total:,}", size=14, weight=700))
    if exclusion_counts:
        reasons = ", ".join(f"{reason} {count}" for reason, count in exclusion_counts.most_common())
        elements.append(svg_text(820, note_y + 24, reasons, size=12, fill="#5F6A65"))
    precedence = "Overlaps assigned by: top rope < sport < trad"
    elements.append(svg_text(820, note_y + 53, precedence, size=12, fill="#5F6A65"))
    if offline:
        elements.append(svg_text(820, note_y + 77, "Offline mode: mixed exclusion not verified", size=12, weight=700, fill="#983B5B"))

    source_note = (
        "Source: OpenBeta Parquet route export; hierarchy path supplied offline"
        if offline
        else "Source: OpenBeta GraphQL hierarchy + OpenBeta Parquet route export"
    )
    elements.append(svg_text(52, 790, source_note, size=12, fill="#66716C"))
    elements.append("</svg>")
    return "\n".join(elements)


def write_route_csv(records: Sequence[ClassifiedRoute], path: Path) -> None:
    fields = [
        "climb_id",
        "climb_name",
        "included",
        "exclusion_reason",
        "original_yds",
        "original_french",
        "effective_yds",
        "grade_source",
        "difficulty_group",
        "climbing_type",
        "original_type_flags",
        "country",
        "state_province",
        "region",
        "area",
        "crag",
        "latitude",
        "longitude",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for item in records:
            route = item.route
            writer.writerow(
                {
                    "climb_id": route.climb_id,
                    "climb_name": route.climb_name,
                    "included": item.included,
                    "exclusion_reason": item.exclusion_reason,
                    "original_yds": route.grade_yds,
                    "original_french": route.grade_french,
                    "effective_yds": item.effective_yds,
                    "grade_source": item.grade_source,
                    "difficulty_group": item.difficulty_group,
                    "climbing_type": item.climbing_type,
                    "original_type_flags": item.original_type_flags,
                    "country": route.country,
                    "state_province": route.state_province,
                    "region": route.region,
                    "area": route.area,
                    "crag": route.crag,
                    "latitude": route.latitude,
                    "longitude": route.longitude,
                }
            )


def output_paths(svg_path: Path) -> tuple[Path, Path, Path]:
    svg_path = svg_path.with_suffix(".svg")
    return (
        svg_path,
        svg_path.with_name(svg_path.stem + "-routes.csv"),
        svg_path.with_name(svg_path.stem + "-summary.json"),
    )


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    selectors = [parse_path_selector(raw_path) for raw_path in args.path]
    selectors.extend(resolve_area_uuid(args.endpoint, area_uuid) for area_uuid in args.area_uuid)

    graphql_selection = None
    if not args.offline:
        graphql_selection = combine_selections(
            (
                fetch_selection_flags_by_uuid(args.endpoint, selector)
                if selector.uuid
                else fetch_selection_flags(args.endpoint, selector, args.page_size)
            )
            for selector in selectors
        )

    candidates = load_candidates(Path(args.file).resolve(), selectors, graphql_selection)
    classified = classify_routes(candidates, graphql_selection)
    matrix = count_matrix(classified)
    included_count = sum(sum(row.values()) for row in matrix.values())
    exclusion_counts = Counter(
        item.exclusion_reason for item in classified if not item.included
    )

    title = args.title
    if not title:
        title = selectors[0].label if len(selectors) == 1 else f"{len(selectors)} selected areas"

    svg_path, csv_path, summary_path = output_paths(Path(args.output).resolve())
    svg_path.parent.mkdir(parents=True, exist_ok=True)
    svg_path.write_text(
        render_svg(matrix, title, exclusion_counts, args.offline), encoding="utf-8"
    )
    write_route_csv(classified, csv_path)

    overlap_count = sum(
        1 for item in classified if item.included and "+" in item.original_type_flags
    )
    french_conversion_count = sum(
        1 for item in classified if item.included and item.grade_source == "french_conversion"
    )
    summary = {
        "title": title,
        "selectors": [asdict(selector) for selector in selectors],
        "parquet_file": str(Path(args.file).resolve()),
        "graphql_endpoint": None if args.offline else args.endpoint,
        "mixed_exclusion_verified": not args.offline,
        "candidate_routes": len(classified),
        "included_routes": included_count,
        "excluded_routes": sum(exclusion_counts.values()),
        "exclusions": dict(exclusion_counts),
        "overlapping_type_routes_assigned_by_precedence": overlap_count,
        "french_grades_converted": french_conversion_count,
        "type_precedence": ["top rope", "sport", "trad"],
        "matrix": matrix,
        "outputs": {"svg": str(svg_path), "routes_csv": str(csv_path)},
    }
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(f"Created {svg_path}")
    print(f"Included {included_count:,} routes; excluded {sum(exclusion_counts.values()):,} candidates")
    print(f"Audit rows: {csv_path}")
    print(f"Summary: {summary_path}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
    except (FileNotFoundError, RuntimeError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1)
