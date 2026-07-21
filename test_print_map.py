from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from openbeta_map.catalog import matrix_icon_id
from openbeta_map.classification import empty_matrix, matrix_add, matrix_total
from openbeta_map.print_features import (
    DIERKES_ROOT_UUID,
    DEFAULT_CATALOG_PATH,
    select_print_features,
)
from openbeta_map.print_layout import PAGE_PRESETS, build_print_scene
from openbeta_map.print_pdf import render_pdf


ROOT_ID = "root"
LEAF_A = "leaf-a"
LEAF_B = "leaf-b"


def matrix(*, easy_trad: int = 0, moderate_sport: int = 0) -> dict:
    value = empty_matrix()
    value["5.9 and lower"]["Trad"] = easy_trad
    value["5.10-5.12"]["Sport"] = moderate_sport
    return value


def node(
    node_id: str,
    name: str,
    value: dict,
    *,
    parent_id: str | None,
    child_ids: list[str],
    latitude: float,
    longitude: float,
    synthetic: bool = False,
    kind: str = "area",
) -> dict:
    return {
        "node_id": node_id,
        "source_area_uuid": node_id,
        "parent_id": parent_id,
        "name": name,
        "kind": kind,
        "synthetic": synthetic,
        "path_tokens": ["USA", "Idaho", name],
        "child_ids": child_ids,
        "runtime_child_ids": [],
        "direct_matrix": value,
        "matrix": value,
        "direct_candidate_count": matrix_total(value),
        "candidate_count": matrix_total(value),
        "included_count": matrix_total(value),
        "direct_exclusions": {},
        "exclusions": {},
        "latitude": latitude,
        "longitude": longitude,
        "coordinate_source": "openbeta",
        "bounds": [longitude, latitude, longitude, latitude],
        "depth": 1,
        "display": True,
        "min_zoom": 1,
        "max_zoom": 17,
        "icon_id": matrix_icon_id(value),
    }


def sample_catalog(*, synthetic_leaf: bool = False) -> dict:
    leaf_a = matrix(easy_trad=2)
    leaf_b = matrix(moderate_sport=3)
    root = matrix_add(leaf_a, leaf_b)
    return {
        "schema_version": 2,
        "build_id": "sample-c2",
        "capture_id": "sample-capture",
        "root_node_id": ROOT_ID,
        "nodes": [
            node(
                ROOT_ID,
                "Root",
                root,
                parent_id=None,
                child_ids=[LEAF_A, LEAF_B],
                latitude=42.596,
                longitude=-114.389,
            ),
            node(
                LEAF_A,
                "North Wall",
                leaf_a,
                parent_id=ROOT_ID,
                child_ids=[],
                latitude=42.598,
                longitude=-114.392,
            ),
            node(
                LEAF_B,
                "South Wall",
                leaf_b,
                parent_id=ROOT_ID,
                child_ids=[],
                latitude=42.592,
                longitude=-114.384,
                synthetic=synthetic_leaf,
                kind="direct_routes" if synthetic_leaf else "area",
            ),
        ],
    }


class PrintMapTests(unittest.TestCase):
    def test_dierkes_print_selection_conserves_expected_routes(self) -> None:
        selection = select_print_features(DEFAULT_CATALOG_PATH, DIERKES_ROOT_UUID)

        self.assertEqual(selection.root.name, "Dierkes Lake")
        self.assertEqual(selection.included_count, 109)
        self.assertEqual(selection.candidate_count, 109)
        self.assertEqual(len(selection.features), 10)
        self.assertEqual(
            matrix_add(*(feature.matrix for feature in selection.features)),
            selection.root.matrix,
        )

    def test_print_scene_uses_stable_presets_and_places_charts_in_frame(self) -> None:
        selection = select_print_features(DEFAULT_CATALOG_PATH, DIERKES_ROOT_UUID)
        scene = build_print_scene(selection, "field-letter", "2026-07-21T00:00:00+00:00")

        self.assertEqual(scene.preset, PAGE_PRESETS["field-letter"])
        for chart in scene.charts:
            self.assertGreaterEqual(chart.x, scene.map_frame.left)
            self.assertLessEqual(chart.x, scene.map_frame.right)
            self.assertGreaterEqual(chart.y, scene.map_frame.bottom)
            self.assertLessEqual(chart.y, scene.map_frame.top)

    def test_pdf_generation_creates_parseable_single_page_pdf(self) -> None:
        selection = select_print_features(DEFAULT_CATALOG_PATH, DIERKES_ROOT_UUID)
        scene = build_print_scene(selection, "field-letter", "2026-07-21T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "dierkes.pdf"
            render_pdf(scene, output)

            self.assertGreater(output.stat().st_size, 1000)
            from pypdf import PdfReader

            reader = PdfReader(output)
            self.assertEqual(len(reader.pages), 1)
            text = reader.pages[0].extract_text()
            self.assertIn("Dierkes Lake Climbing Map", text)
            self.assertIn("OpenBeta", text)

    def test_synthetic_direct_route_leaf_fails_clearly(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            catalog_path = Path(temporary) / "catalog.json"
            catalog_path.write_text(json.dumps(sample_catalog(synthetic_leaf=True)), encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "Synthetic direct-route"):
                select_print_features(catalog_path, ROOT_ID)


if __name__ == "__main__":
    unittest.main()
