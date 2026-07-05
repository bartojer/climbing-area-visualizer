from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from build_mobile_runtime import (
    BASEMAP_PROVENANCE,
    RENDER_MANIFEST,
    RENDER_ROOT,
    WEB_FILES,
    build_mobile_runtime,
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class MobileRuntimeBuildTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

        for relative in WEB_FILES:
            path = self.root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(f"fixture:{relative.as_posix()}".encode())

        render_file = RENDER_ROOT / "climbing/charts.json"
        render_bytes = b'{"charts": []}\n'
        render_path = self.root / render_file
        render_path.parent.mkdir(parents=True, exist_ok=True)
        render_path.write_bytes(render_bytes)
        self.write_json(
            RENDER_MANIFEST,
            {
                "build_id": "test-dierkes-r1",
                "included_route_count": 109,
                "files": {
                    "climbing/charts.json": {
                        "bytes": len(render_bytes),
                        "sha256": sha256(render_bytes),
                    }
                },
            },
        )

        self.basemap_relative = Path("data/basemaps/dierkes/test/map.pmtiles")
        basemap_bytes = b"PMTiles\x03fixture"
        basemap = self.root / self.basemap_relative
        basemap.parent.mkdir(parents=True, exist_ok=True)
        basemap.write_bytes(basemap_bytes)
        self.write_json(
            BASEMAP_PROVENANCE,
            {
                "output": {
                    "repo_relative_path": self.basemap_relative.as_posix(),
                    "bytes": len(basemap_bytes),
                    "sha256": sha256(basemap_bytes),
                }
            },
        )

    def write_json(self, relative: Path, value: object) -> None:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")

    def output_path(self, name: str = "Runtime") -> Path:
        return self.root / "ios" / "Generated" / name

    def test_stages_only_manifest_owned_verified_files(self) -> None:
        output = self.output_path()
        manifest = build_mobile_runtime(self.root, output)

        self.assertEqual(manifest["pack_id"], "test-dierkes-r1")
        self.assertEqual(manifest["included_route_count"], 109)
        self.assertEqual(manifest["basemap_path"], self.basemap_relative.as_posix())
        self.assertTrue((output / "web/index.html").is_file())
        self.assertTrue((output / self.basemap_relative).is_file())
        on_disk = json.loads((output / "runtime-manifest.json").read_text("utf-8"))
        self.assertEqual(on_disk, manifest)

    def test_rejects_a_basemap_that_no_longer_matches_provenance(self) -> None:
        (self.root / self.basemap_relative).write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError, "Basemap size"):
            build_mobile_runtime(self.root, self.output_path())

    def test_rejects_a_render_file_that_no_longer_matches_manifest(self) -> None:
        (self.root / RENDER_ROOT / "climbing/charts.json").write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError, "Render pack file"):
            build_mobile_runtime(self.root, self.output_path())

    def test_rejects_output_that_could_delete_source_content(self) -> None:
        with self.assertRaisesRegex(ValueError, "child of ios/Generated"):
            build_mobile_runtime(self.root, self.root)
        with self.assertRaisesRegex(ValueError, "child of ios/Generated"):
            build_mobile_runtime(self.root, self.root / "ios")

    def test_rejects_replacing_an_unrecognized_directory(self) -> None:
        output = self.output_path("NotARuntime")
        output.mkdir(parents=True)
        (output / "keep.txt").write_text("do not delete", encoding="utf-8")

        with self.assertRaisesRegex(ValueError, "unrecognized output directory"):
            build_mobile_runtime(self.root, output)

        self.assertEqual((output / "keep.txt").read_text("utf-8"), "do not delete")

    def test_rejects_manifest_paths_that_escape_the_source_root(self) -> None:
        render_bytes = b"outside"
        self.write_json(
            RENDER_MANIFEST,
            {
                "build_id": "unsafe",
                "included_route_count": 109,
                "files": {
                    "../../../../outside.json": {
                        "bytes": len(render_bytes),
                        "sha256": sha256(render_bytes),
                    }
                },
            },
        )

        with self.assertRaisesRegex(ValueError, "normalized relative path"):
            build_mobile_runtime(self.root, self.output_path())

    def test_rejects_absolute_basemap_paths(self) -> None:
        self.write_json(
            BASEMAP_PROVENANCE,
            {
                "output": {
                    "repo_relative_path": str((self.root / "map.pmtiles").resolve()),
                    "bytes": 0,
                    "sha256": sha256(b""),
                }
            },
        )

        with self.assertRaisesRegex(ValueError, "normalized relative path"):
            build_mobile_runtime(self.root, self.output_path())


if __name__ == "__main__":
    unittest.main()
