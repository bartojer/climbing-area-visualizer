#!/usr/bin/env python3
"""
Inspect the OpenBeta Parquet export with DuckDB.

Examples:
  python inspect_openbeta_duckdb.py schema
  python inspect_openbeta_duckdb.py summary
  python inspect_openbeta_duckdb.py sample --limit 10
  python inspect_openbeta_duckdb.py distinct --column state_province
  python inspect_openbeta_duckdb.py routes --state Idaho --region "South Idaho"
  python inspect_openbeta_duckdb.py routes --state Idaho --region "South Idaho" --area "City of Rocks"
  python inspect_openbeta_duckdb.py routes --state Idaho --climb-type boulder
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Iterable

import duckdb


DEFAULT_PARQUET = "openbeta-climbs.parquet"

CLIMB_TYPE_COLUMNS = {
    "sport": "is_sport",
    "trad": "is_trad",
    "boulder": "is_boulder",
    "bouldering": "is_boulder",
    "alpine": "is_alpine",
    "toprope": "is_top_rope",
    "tr": "is_top_rope",
    "mixed": "is_mixed",
    "ice": "is_ice",
    "snow": "is_snow",
    "aid": "is_aid",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Inspect OpenBeta Parquet data with DuckDB."
    )
    parser.add_argument(
        "--file",
        default=DEFAULT_PARQUET,
        help=f"Path to parquet file (default: {DEFAULT_PARQUET})",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("schema", help="Show schema for the parquet file.")
    subparsers.add_parser("summary", help="Show high-level counts and coverage.")

    sample_parser = subparsers.add_parser("sample", help="Show sample route rows.")
    sample_parser.add_argument("--limit", type=int, default=10)

    distinct_parser = subparsers.add_parser(
        "distinct", help="Show distinct values and counts for a column."
    )
    distinct_parser.add_argument("--column", required=True)
    distinct_parser.add_argument("--limit", type=int, default=25)

    routes_parser = subparsers.add_parser(
        "routes", help="Show filtered route rows with optional geographic filters."
    )
    routes_parser.add_argument("--country", default="USA")
    routes_parser.add_argument("--state")
    routes_parser.add_argument("--region")
    routes_parser.add_argument("--area")
    routes_parser.add_argument("--crag")
    routes_parser.add_argument("--grade")
    routes_parser.add_argument("--climb-type", choices=sorted(CLIMB_TYPE_COLUMNS))
    routes_parser.add_argument("--limit", type=int, default=25)

    return parser.parse_args()


def ensure_file_exists(path: Path) -> None:
    if not path.exists():
        raise SystemExit(f"Parquet file not found: {path}")


def connect() -> duckdb.DuckDBPyConnection:
    return duckdb.connect(database=":memory:")


def base_relation(con: duckdb.DuckDBPyConnection, parquet_path: str) -> duckdb.DuckDBPyRelation:
    return con.from_parquet(parquet_path)


def print_rows(columns: Iterable[str], rows: list[tuple]) -> None:
    columns = list(columns)
    widths = [len(col) for col in columns]

    string_rows: list[list[str]] = []
    for row in rows:
        rendered = []
        for value in row:
            if value is None:
                text = ""
            else:
                text = str(value)
            rendered.append(text)
        string_rows.append(rendered)
        for i, text in enumerate(rendered):
            widths[i] = min(max(widths[i], len(text)), 60)

    def clip(text: str, width: int) -> str:
        return text if len(text) <= width else text[: width - 3] + "..."

    header = " | ".join(clip(col, widths[i]).ljust(widths[i]) for i, col in enumerate(columns))
    divider = "-+-".join("-" * widths[i] for i in range(len(columns)))
    print(header)
    print(divider)
    for row in string_rows:
        print(" | ".join(clip(text, widths[i]).ljust(widths[i]) for i, text in enumerate(row)))


def run_schema(con: duckdb.DuckDBPyConnection, parquet_path: str) -> None:
    rows = con.execute(
        "DESCRIBE SELECT * FROM read_parquet(?)", [parquet_path]
    ).fetchall()
    print_rows(["column_name", "column_type", "null", "key", "default", "extra"], rows)


def run_summary(con: duckdb.DuckDBPyConnection, parquet_path: str) -> None:
    query = """
        SELECT
            COUNT(*) AS total_routes,
            COUNT(*) FILTER (WHERE country = 'USA') AS usa_routes,
            COUNT(*) FILTER (WHERE state_province = 'Idaho') AS idaho_routes,
            COUNT(*) FILTER (WHERE state_province = 'Idaho' AND region = 'South Idaho') AS south_idaho_routes,
            COUNT(*) FILTER (WHERE state_province = 'Idaho' AND region = 'South Idaho' AND area = 'City of Rocks') AS city_of_rocks_routes,
            COUNT(*) FILTER (WHERE latitude IS NOT NULL AND longitude IS NOT NULL) AS routes_with_coordinates,
            COUNT(DISTINCT state_province) FILTER (WHERE country = 'USA') AS usa_states,
            COUNT(DISTINCT region) FILTER (WHERE state_province = 'Idaho') AS idaho_regions
        FROM read_parquet(?)
    """
    rows = con.execute(query, [parquet_path]).fetchall()
    print_rows(
        [
            "total_routes",
            "usa_routes",
            "idaho_routes",
            "south_idaho_routes",
            "city_of_rocks_routes",
            "routes_with_coordinates",
            "usa_states",
            "idaho_regions",
        ],
        rows,
    )

    state_rows = con.execute(
        """
        SELECT state_province, COUNT(*) AS route_count
        FROM read_parquet(?)
        WHERE country = 'USA'
        GROUP BY state_province
        ORDER BY route_count DESC, state_province
        LIMIT 15
        """,
        [parquet_path],
    ).fetchall()
    print("\nTop USA states by route count:")
    print_rows(["state_province", "route_count"], state_rows)


def run_sample(con: duckdb.DuckDBPyConnection, parquet_path: str, limit: int) -> None:
    rows = con.execute(
        """
        SELECT
            climb_name,
            grade_yds,
            grade_vscale,
            state_province,
            region,
            area,
            crag,
            latitude,
            longitude
        FROM read_parquet(?)
        LIMIT ?
        """,
        [parquet_path, limit],
    ).fetchall()
    print_rows(
        [
            "climb_name",
            "grade_yds",
            "grade_vscale",
            "state_province",
            "region",
            "area",
            "crag",
            "latitude",
            "longitude",
        ],
        rows,
    )


def run_distinct(
    con: duckdb.DuckDBPyConnection, parquet_path: str, column: str, limit: int
) -> None:
    valid_columns = {
        row[0]
        for row in con.execute("DESCRIBE SELECT * FROM read_parquet(?)", [parquet_path]).fetchall()
    }
    if column not in valid_columns:
        choices = ", ".join(sorted(valid_columns))
        raise SystemExit(f"Unknown column: {column}\nAvailable columns: {choices}")

    query = f"""
        SELECT {column} AS value, COUNT(*) AS route_count
        FROM read_parquet(?)
        GROUP BY {column}
        ORDER BY route_count DESC, value
        LIMIT ?
    """
    rows = con.execute(query, [parquet_path, limit]).fetchall()
    print_rows(["value", "route_count"], rows)


def run_routes(con: duckdb.DuckDBPyConnection, parquet_path: str, args: argparse.Namespace) -> None:
    where_clauses = []
    params: list[object] = [parquet_path]

    if args.country:
        where_clauses.append("country = ?")
        params.append(args.country)
    if args.state:
        where_clauses.append("state_province = ?")
        params.append(args.state)
    if args.region:
        where_clauses.append("region = ?")
        params.append(args.region)
    if args.area:
        where_clauses.append("area = ?")
        params.append(args.area)
    if args.crag:
        where_clauses.append("crag = ?")
        params.append(args.crag)
    if args.grade:
        where_clauses.append("(grade_yds = ? OR grade_vscale = ?)")
        params.extend([args.grade, args.grade])
    if args.climb_type:
        where_clauses.append(f"COALESCE({CLIMB_TYPE_COLUMNS[args.climb_type]}, false) = true")

    where_sql = ""
    if where_clauses:
        where_sql = "WHERE " + " AND ".join(where_clauses)

    query = f"""
        SELECT
            climb_name,
            grade_yds,
            grade_vscale,
            state_province,
            region,
            area,
            crag,
            is_trad,
            is_sport,
            is_boulder,
            latitude,
            longitude
        FROM read_parquet(?)
        {where_sql}
        ORDER BY state_province, region, area, crag, climb_name
        LIMIT ?
    """
    params.append(args.limit)
    rows = con.execute(query, params).fetchall()
    print_rows(
        [
            "climb_name",
            "grade_yds",
            "grade_vscale",
            "state_province",
            "region",
            "area",
            "crag",
            "is_trad",
            "is_sport",
            "is_boulder",
            "latitude",
            "longitude",
        ],
        rows,
    )


def main() -> None:
    args = parse_args()
    parquet_path = Path(args.file).resolve()
    ensure_file_exists(parquet_path)

    con = connect()

    try:
        if args.command == "schema":
            run_schema(con, str(parquet_path))
        elif args.command == "summary":
            run_summary(con, str(parquet_path))
        elif args.command == "sample":
            run_sample(con, str(parquet_path), args.limit)
        elif args.command == "distinct":
            run_distinct(con, str(parquet_path), args.column, args.limit)
        elif args.command == "routes":
            run_routes(con, str(parquet_path), args)
        else:
            raise SystemExit(f"Unknown command: {args.command}")
    finally:
        con.close()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
