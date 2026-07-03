#!/usr/bin/env python3
"""Build offline hierarchy and runtime indexes from an Idaho snapshot."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from openbeta_map.catalog import CatalogBuilder


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build an Idaho semantic-zoom catalog from normalized OpenBeta Parquets."
    )
    parser.add_argument("--snapshot-dir", default="data/idaho_snapshot")
    parser.add_argument("--output-root", default="data/idaho_catalog")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    manifest = CatalogBuilder(
        Path(args.snapshot_dir), Path(args.output_root)
    ).run()
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
    except (FileNotFoundError, OSError, RuntimeError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1)
