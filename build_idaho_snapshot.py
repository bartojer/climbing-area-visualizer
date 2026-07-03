#!/usr/bin/env python3
"""Capture the OpenBeta Idaho tree and write normalized local Parquets."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from openbeta_map.graphql import DEFAULT_ENDPOINT, GraphQLClient
from openbeta_map.snapshot import IDAHO_UUID, IdahoSnapshotBuilder


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build a cached, resumable OpenBeta snapshot for Idaho."
    )
    parser.add_argument("--output-dir", default="data/idaho_snapshot")
    parser.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    parser.add_argument("--root-uuid", default=IDAHO_UUID)
    parser.add_argument("--batch-size", type=int, default=10)
    parser.add_argument(
        "--max-areas",
        type=int,
        help="Stop after this many areas; useful for testing resume behavior.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    builder = IdahoSnapshotBuilder(
        Path(args.output_dir),
        client=GraphQLClient(endpoint=args.endpoint),
        root_uuid=args.root_uuid,
        batch_size=args.batch_size,
        progress=lambda message: print(message, flush=True),
    )
    manifest = builder.run(max_areas=args.max_areas)
    if manifest is None:
        state = builder.load_state()
        print(
            f"Capture paused: {len(state['visited']):,} areas cached, "
            f"{len(state['pending']):,} pending"
        )
        return 0
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1)
