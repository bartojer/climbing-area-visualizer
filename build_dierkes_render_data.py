#!/usr/bin/env python3
"""Build V1.5 monotonic Dierkes climbing render data from the Idaho catalog."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from openbeta_map.render_pack import DIERKES_ROOT_UUID, DierkesRenderDataBuilder


DEFAULT_CATALOG = (
    "data/idaho_catalog/f0824c1430e62b6f-c2/runtime/catalog.json"
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", default=DEFAULT_CATALOG)
    parser.add_argument("--output-root", default="data/dierkes_render")
    parser.add_argument("--root-uuid", default=DIERKES_ROOT_UUID)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    manifest = DierkesRenderDataBuilder(
        Path(args.catalog),
        Path(args.output_root),
        root_uuid=args.root_uuid,
    ).run()
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (FileNotFoundError, OSError, RuntimeError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1)
