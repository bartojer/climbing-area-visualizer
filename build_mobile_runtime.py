#!/usr/bin/env python3
"""Stage and verify the immutable runtime embedded by the iOS field shell."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
RENDER_ROOT = Path("data/dierkes_render/f0824c1430e62b6f-c2-dierkes-r3")
RENDER_MANIFEST = RENDER_ROOT / "manifest.json"
BASEMAP_PROVENANCE = Path("data/basemaps/dierkes/20260703/provenance.json")
WEB_ENTRY = Path("web/index.html")
WEB_FILES = (
    WEB_ENTRY,
    Path("web/styles.css"),
    Path("web/app.mjs"),
    Path("web/chart-renderer.mjs"),
    Path("web/area-label-renderer.mjs"),
    Path("web/runtime-environment.mjs"),
    Path("node_modules/maplibre-gl/dist/maplibre-gl.js"),
    Path("node_modules/maplibre-gl/dist/maplibre-gl.css"),
    Path("node_modules/pmtiles/dist/pmtiles.js"),
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as source:
        value = json.load(source)
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return value


def validated_relative_path(value: str | Path, description: str) -> Path:
    text = str(value)
    path = Path(text)
    if (
        not text
        or path.is_absolute()
        or path.drive
        or any(part in {"", ".", ".."} for part in path.parts)
        or (isinstance(value, str) and path.as_posix() != value)
    ):
        raise ValueError(f"{description} is not a normalized relative path: {text}")
    return path


def assert_source_file(root: Path, relative_path: Path) -> Path:
    relative_path = validated_relative_path(relative_path, "Runtime source path")
    path = (root / relative_path).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f"Runtime source path escapes the source root: {relative_path}")
    if not path.is_file():
        raise FileNotFoundError(f"Required mobile runtime file is missing: {relative_path}")
    return path


def collect_runtime_files(root: Path) -> tuple[list[Path], dict[str, Any], dict[str, Any]]:
    render_manifest = load_json(assert_source_file(root, RENDER_MANIFEST))
    provenance = load_json(assert_source_file(root, BASEMAP_PROVENANCE))
    output = provenance.get("output")
    if not isinstance(output, dict):
        raise ValueError("Basemap provenance has no output object")
    basemap_path_value = output.get("repo_relative_path")
    if not isinstance(basemap_path_value, str) or not basemap_path_value:
        raise ValueError("Basemap provenance has no output repo_relative_path")
    basemap_path = validated_relative_path(basemap_path_value, "Basemap path")

    render_files = render_manifest.get("files")
    if not isinstance(render_files, dict):
        raise ValueError("Render manifest has no files object")
    render_paths: list[Path] = []
    for value in render_files:
        if not isinstance(value, str):
            raise ValueError("Render manifest file paths must be strings")
        relative = validated_relative_path(value, "Render manifest path")
        render_paths.append(RENDER_ROOT / relative)
    files = [*WEB_FILES, RENDER_MANIFEST, basemap_path]
    files.extend(sorted(render_paths, key=lambda path: path.as_posix()))

    unique_files: list[Path] = []
    seen: set[str] = set()
    for relative_path in files:
        key = relative_path.as_posix()
        if key not in seen:
            assert_source_file(root, relative_path)
            unique_files.append(relative_path)
            seen.add(key)
    return unique_files, render_manifest, provenance


def verify_declared_sources(
    root: Path,
    render_manifest: dict[str, Any],
    provenance: dict[str, Any],
) -> None:
    render_files = render_manifest["files"]
    for relative, expected in render_files.items():
        path = root / RENDER_ROOT / relative
        actual_size = path.stat().st_size
        actual_hash = sha256_file(path)
        if actual_size != expected.get("bytes") or actual_hash != expected.get("sha256"):
            raise ValueError(f"Render pack file does not match its manifest: {relative}")

    output = provenance["output"]
    basemap = root / output["repo_relative_path"]
    if basemap.stat().st_size != output.get("bytes"):
        raise ValueError("Basemap size does not match provenance")
    if sha256_file(basemap) != output.get("sha256"):
        raise ValueError("Basemap SHA-256 does not match provenance")


def validate_output_path(root: Path, output: Path) -> None:
    generated_root = (root / "ios" / "Generated").resolve()
    if output == generated_root or not output.is_relative_to(generated_root):
        raise ValueError(
            "Mobile runtime output must be a child of ios/Generated: "
            f"{output}"
        )
    if not output.exists():
        return
    if not output.is_dir():
        raise ValueError(f"Mobile runtime output is not a directory: {output}")
    marker = output / "runtime-manifest.json"
    try:
        existing_manifest = load_json(marker)
    except (FileNotFoundError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError(
            f"Refusing to replace unrecognized output directory: {output}"
        ) from exc
    if existing_manifest.get("schema_version") != 1:
        raise ValueError(
            f"Refusing to replace output with an unsupported manifest: {output}"
        )


def build_mobile_runtime(root: Path, output: Path) -> dict[str, Any]:
    root = root.resolve()
    output = output.resolve()
    validate_output_path(root, output)
    runtime_files, render_manifest, provenance = collect_runtime_files(root)
    verify_declared_sources(root, render_manifest, provenance)

    output_parent = output.parent
    output_parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{output.name}-", dir=output_parent))
    try:
        entries: list[dict[str, Any]] = []
        for relative_path in runtime_files:
            source = root / relative_path
            destination = staging / relative_path
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
            entries.append(
                {
                    "path": relative_path.as_posix(),
                    "bytes": destination.stat().st_size,
                    "sha256": sha256_file(destination),
                }
            )

        basemap_output = provenance["output"]
        manifest = {
            "schema_version": 1,
            "pack_id": render_manifest["build_id"],
            "entry_path": WEB_ENTRY.as_posix(),
            "basemap_path": Path(basemap_output["repo_relative_path"]).as_posix(),
            "basemap_sha256": basemap_output["sha256"],
            "included_route_count": render_manifest["included_route_count"],
            "files": sorted(entries, key=lambda item: item["path"]),
        }
        with (staging / "runtime-manifest.json").open("w", encoding="utf-8", newline="\n") as target:
            json.dump(manifest, target, indent=2, sort_keys=True)
            target.write("\n")

        if output.exists():
            shutil.rmtree(output)
        staging.replace(output)
        return manifest
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=ROOT)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "ios" / "Generated" / "Runtime",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    manifest = build_mobile_runtime(args.source_root, args.output)
    print(
        f"Staged {len(manifest['files'])} verified files for "
        f"{manifest['pack_id']} at {args.output.resolve()}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
