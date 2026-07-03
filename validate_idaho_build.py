#!/usr/bin/env python3
"""Cross-check the normalized Idaho capture against the flat OpenBeta export."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import duckdb


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-dir", default="data/idaho_snapshot")
    parser.add_argument("--flat-parquet", default="openbeta-climbs.parquet")
    parser.add_argument("--catalog-manifest")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    snapshot_dir = Path(args.snapshot_dir).resolve()
    flat_path = Path(args.flat_parquet).resolve()
    manifest_path = snapshot_dir / "manifest.json"
    if not manifest_path.exists() or not flat_path.exists():
        raise FileNotFoundError("Snapshot manifest or flat Parquet is missing")
    snapshot_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    climbs_path = snapshot_dir / snapshot_manifest["files"]["climbs_parquet"]
    climbs_sql = str(climbs_path).replace("'", "''")
    flat_sql = str(flat_path).replace("'", "''")

    con = duckdb.connect(database=":memory:")
    try:
        con.execute(
            f"""
            CREATE TEMP VIEW normalized AS
            SELECT
                CAST(climb_uuid AS VARCHAR) AS climb_id,
                climb_name,
                grade_yds,
                grade_french,
                is_top_rope,
                is_sport,
                is_trad,
                is_boulder,
                latitude,
                longitude
            FROM read_parquet('{climbs_sql}')
            """,
        )
        con.execute(
            f"""
            CREATE TEMP VIEW flat AS
            SELECT
                CAST(climb_id AS VARCHAR) AS climb_id,
                climb_name,
                COALESCE(grade_yds, '') AS grade_yds,
                COALESCE(grade_french, '') AS grade_french,
                COALESCE(is_top_rope, false) AS is_top_rope,
                COALESCE(is_sport, false) AS is_sport,
                COALESCE(is_trad, false) AS is_trad,
                COALESCE(is_boulder, false) AS is_boulder,
                latitude,
                longitude
            FROM read_parquet('{flat_sql}')
            WHERE country = 'USA' AND state_province = 'Idaho'
            """,
        )
        counts = con.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM normalized),
                (SELECT COUNT(*) FROM flat),
                (SELECT COUNT(*) - COUNT(DISTINCT climb_id) FROM normalized),
                (SELECT COUNT(*) - COUNT(DISTINCT climb_id) FROM flat),
                (SELECT COUNT(*) FROM normalized n ANTI JOIN flat f USING (climb_id)),
                (SELECT COUNT(*) FROM flat f ANTI JOIN normalized n USING (climb_id))
            """
        ).fetchone()
        mismatch_count = con.execute(
            """
            SELECT COUNT(*)
            FROM normalized n
            JOIN flat f USING (climb_id)
            WHERE
                n.climb_name IS DISTINCT FROM f.climb_name OR
                n.grade_yds IS DISTINCT FROM f.grade_yds OR
                n.grade_french IS DISTINCT FROM f.grade_french OR
                n.is_top_rope IS DISTINCT FROM f.is_top_rope OR
                n.is_sport IS DISTINCT FROM f.is_sport OR
                n.is_trad IS DISTINCT FROM f.is_trad OR
                n.is_boulder IS DISTINCT FROM f.is_boulder OR
                n.latitude IS DISTINCT FROM f.latitude OR
                n.longitude IS DISTINCT FROM f.longitude
            """
        ).fetchone()[0]
    finally:
        con.close()

    report = {
        "snapshot_capture_id": snapshot_manifest["capture_id"],
        "normalized_climb_count": counts[0],
        "flat_idaho_climb_count": counts[1],
        "normalized_duplicate_ids": counts[2],
        "flat_duplicate_ids": counts[3],
        "missing_from_flat": counts[4],
        "missing_from_normalized": counts[5],
        "shared_field_mismatches": mismatch_count,
    }
    if args.catalog_manifest:
        catalog = json.loads(Path(args.catalog_manifest).read_text(encoding="utf-8"))
        report["catalog_build_id"] = catalog["build_id"]
        report["catalog_candidate_route_count"] = catalog["candidate_route_count"]
        report["catalog_zoom_conservation"] = catalog["validation"][
            "zoom_conservation"
        ]

    failures = {
        key: value
        for key, value in report.items()
        if key
        in {
            "normalized_duplicate_ids",
            "flat_duplicate_ids",
            "missing_from_flat",
            "missing_from_normalized",
            "shared_field_mismatches",
        }
        and value != 0
    }
    report["passed"] = not failures
    report["failures"] = failures
    output = snapshot_dir / "crosscheck.json"
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (FileNotFoundError, OSError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1)
