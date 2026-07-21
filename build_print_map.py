"""Generate a printer-ready OpenBeta climbing map PDF."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from openbeta_map.print_basemap import DEFAULT_BASEMAP_PROVENANCE, load_print_basemap
from openbeta_map.print_features import (
    DEFAULT_CATALOG_PATH,
    DIERKES_ROOT_UUID,
    select_print_features,
)
from openbeta_map.print_layout import build_print_scene
from openbeta_map.print_pdf import render_pdf


def parse_generated_at(value: str | None) -> str:
    if value is None:
        return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    normalized = value.strip()
    if not normalized:
        raise ValueError("--generated-at must not be blank")
    if normalized.endswith("Z"):
        normalized = f"{normalized[:-1]}+00:00"
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate an offline, printer-ready climbing map PDF."
    )
    parser.add_argument(
        "--catalog",
        type=Path,
        default=DEFAULT_CATALOG_PATH,
        help=f"Runtime catalog JSON path (default: {DEFAULT_CATALOG_PATH})",
    )
    parser.add_argument(
        "--root-uuid",
        default=DIERKES_ROOT_UUID,
        help=f"OpenBeta catalog node UUID to print (default: {DIERKES_ROOT_UUID})",
    )
    parser.add_argument(
        "--preset",
        choices=("field-letter", "poster-11x17"),
        default="field-letter",
        help="Page preset to render (default: field-letter)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Output PDF path. Parent directories are created when needed.",
    )
    parser.add_argument(
        "--basemap-provenance",
        type=Path,
        default=DEFAULT_BASEMAP_PROVENANCE,
        help=(
            "Local PMTiles provenance JSON used for print basemap geometry "
            f"(default: {DEFAULT_BASEMAP_PROVENANCE})"
        ),
    )
    parser.add_argument(
        "--no-basemap",
        action="store_true",
        help="Render only the climbing overlay, frame, legend, and provenance.",
    )
    parser.add_argument(
        "--generated-at",
        help="UTC ISO-8601 timestamp override for deterministic output.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        generated_at = parse_generated_at(args.generated_at)
        selection = select_print_features(args.catalog, args.root_uuid)
        basemap = None if args.no_basemap else load_print_basemap(args.basemap_provenance)
        scene = build_print_scene(selection, args.preset, generated_at, basemap)
        render_pdf(scene, args.output)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Created {args.output}")
    print(
        f"Included {selection.included_count:,} routes across "
        f"{len(selection.features)} print areas"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
