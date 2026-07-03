from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

import duckdb

from openbeta_map.classification import (
    RouteRecord,
    classify_route,
    empty_matrix,
    matrix_add,
    matrix_total,
)
from openbeta_map.catalog import (
    CatalogBuilder,
    DIRECT_ROUTES_NAMESPACE,
    RuntimeFeature,
)
from openbeta_map.icons import compact_count, render_compact_icon_svg
from openbeta_map.snapshot import IdahoSnapshotBuilder
from validate_idaho_build import inspect_catalog_assets


ROOT_UUID = "11111111-1111-1111-1111-111111111111"
CHILD_UUID = "22222222-2222-2222-2222-222222222222"
CLIMB_ONE = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
CLIMB_TWO = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"


def climb(
    climb_uuid: str,
    name: str,
    yds: str,
    *,
    sport: bool = False,
    trad: bool = False,
    top_rope: bool = False,
    mixed: bool = False,
) -> dict:
    return {
        "uuid": climb_uuid,
        "name": name,
        "grades": {"yds": yds, "french": ""},
        "type": {
            "trad": trad,
            "sport": sport,
            "bouldering": False,
            "mixed": mixed,
            "tr": top_rope,
        },
        "metadata": {"lat": 44.0, "lng": -114.0},
    }


class FakeGraphQLClient:
    def __init__(self, areas: dict[str, dict]) -> None:
        self.areas = areas
        self.requested: list[list[str]] = []

    def request(self, query: str, variables=None) -> dict:
        uuids = re.findall(r'area\(uuid: "([0-9a-f-]+)"\)', query)
        self.requested.append(uuids)
        return {f"a{index}": self.areas[area_uuid] for index, area_uuid in enumerate(uuids)}


def sample_areas() -> dict[str, dict]:
    return {
        ROOT_UUID: {
            "uuid": ROOT_UUID,
            "area_name": "Root Area",
            "pathTokens": ["USA", "Idaho", "Root Area"],
            "metadata": {"lat": None, "lng": None},
            "children": [{"uuid": CHILD_UUID, "area_name": "Child Crag"}],
            "climbs": [climb(CLIMB_ONE, "Direct Sport", "5.10a", sport=True)],
        },
        CHILD_UUID: {
            "uuid": CHILD_UUID,
            "area_name": "Child Crag",
            "pathTokens": ["USA", "Idaho", "Root Area", "Child Crag"],
            "metadata": {"lat": 44.1, "lng": -114.1},
            "children": [],
            "climbs": [climb(CLIMB_TWO, "Trad Route", "5.8", trad=True)],
        },
    }


class ClassificationCoreTests(unittest.TestCase):
    def test_native_mixed_flag_is_excluded(self) -> None:
        route = RouteRecord(
            climb_id=CLIMB_ONE,
            climb_name="Mixed",
            grade_yds="5.10a",
            grade_french="",
            is_top_rope=False,
            is_sport=False,
            is_trad=True,
            is_boulder=False,
            is_mixed=True,
        )
        self.assertEqual(classify_route(route).exclusion_reason, "mixed")

    def test_matrix_add_is_exact(self) -> None:
        first = empty_matrix()
        second = empty_matrix()
        first["5.9 and lower"]["Trad"] = 2
        second["5.10-5.12"]["Sport"] = 3
        combined = matrix_add(first, second)
        self.assertEqual(matrix_total(combined), 5)
        self.assertEqual(combined["5.9 and lower"]["Trad"], 2)
        self.assertEqual(combined["5.10-5.12"]["Sport"], 3)


class CompactIconTests(unittest.TestCase):
    def test_compact_count(self) -> None:
        self.assertEqual(compact_count(999), "999")
        self.assertEqual(compact_count(1_200), "1.2k")
        self.assertEqual(compact_count(15_600), "16k")

    def test_svg_contains_aligned_count(self) -> None:
        matrix = empty_matrix()
        matrix["5.9 and lower"]["Trad"] = 2
        matrix["5.10-5.12"]["Sport"] = 3
        svg = render_compact_icon_svg(matrix)
        self.assertIn(">5</text>", svg)
        self.assertEqual(svg.count("<path"), 4)


class RuntimeClusterTests(unittest.TestCase):
    def test_close_features_merge_and_conserve_matrix(self) -> None:
        first_matrix = empty_matrix()
        second_matrix = empty_matrix()
        first_matrix["5.9 and lower"]["Trad"] = 2
        second_matrix["5.10-5.12"]["Sport"] = 3
        features = [
            RuntimeFeature(
                feature_id="one",
                name="One",
                kind="area",
                member_node_ids=("one",),
                latitude=44.0,
                longitude=-114.0,
                matrix=first_matrix,
                candidate_count=2,
                exclusions={},
                icon_id="one-icon",
            ),
            RuntimeFeature(
                feature_id="two",
                name="Two",
                kind="area",
                member_node_ids=("two",),
                latitude=44.00001,
                longitude=-114.00001,
                matrix=second_matrix,
                candidate_count=3,
                exclusions={},
                icon_id="two-icon",
            ),
        ]
        clustered = CatalogBuilder._cluster_runtime_features(features, zoom=12)
        self.assertEqual(len(clustered), 1)
        self.assertEqual(clustered[0].kind, "cluster")
        self.assertEqual(clustered[0].member_node_ids, ("one", "two"))
        self.assertEqual(clustered[0].included_count, 5)


class SnapshotTests(unittest.TestCase):
    def test_capture_resumes_and_writes_normalized_parquets(self) -> None:
        areas = sample_areas()
        client = FakeGraphQLClient(areas)
        with tempfile.TemporaryDirectory() as temporary:
            builder = IdahoSnapshotBuilder(
                Path(temporary), client=client, root_uuid=ROOT_UUID, batch_size=10
            )
            paused = builder.run(max_areas=1)
            self.assertIsNone(paused)
            state = builder.load_state()
            self.assertEqual(state["visited"], [ROOT_UUID])
            self.assertEqual(state["pending"], [CHILD_UUID])

            manifest = builder.run()
            self.assertIsNotNone(manifest)
            self.assertEqual(manifest["area_count"], 2)
            self.assertEqual(manifest["climb_count"], 2)
            self.assertFalse(manifest["atomic_snapshot"])

            con = duckdb.connect(database=":memory:")
            try:
                area_rows = con.execute(
                    "SELECT area_uuid, parent_uuid, direct_climb_count "
                    "FROM read_parquet(?) ORDER BY area_uuid",
                    [str(builder.paths.areas_parquet)],
                ).fetchall()
                climb_rows = con.execute(
                    "SELECT climb_uuid, area_uuid, is_sport, is_trad "
                    "FROM read_parquet(?) ORDER BY climb_uuid",
                    [str(builder.paths.climbs_parquet)],
                ).fetchall()
            finally:
                con.close()

            self.assertEqual((str(area_rows[0][0]), area_rows[0][1], area_rows[0][2]), (ROOT_UUID, None, 1))
            self.assertEqual(
                (str(area_rows[1][0]), str(area_rows[1][1]), area_rows[1][2]),
                (CHILD_UUID, ROOT_UUID, 1),
            )
            self.assertEqual(
                (str(climb_rows[0][0]), str(climb_rows[0][1]), *climb_rows[0][2:]),
                (CLIMB_ONE, ROOT_UUID, True, False),
            )
            self.assertEqual(
                (str(climb_rows[1][0]), str(climb_rows[1][1]), *climb_rows[1][2:]),
                (CLIMB_TWO, CHILD_UUID, False, True),
            )
            self.assertEqual(len(client.requested), 2)

            # A completed capture rebuilds from cache without another API call.
            builder.run()
            self.assertEqual(len(client.requested), 2)

            catalog = CatalogBuilder(
                Path(temporary), Path(temporary) / "catalog"
            )
            catalog_manifest = catalog.run()
            self.assertEqual(catalog_manifest["area_node_count"], 2)
            self.assertEqual(catalog_manifest["synthetic_node_count"], 1)
            self.assertEqual(catalog_manifest["included_route_count"], 2)
            self.assertEqual(catalog_manifest["excluded_route_count"], 0)
            self.assertTrue(catalog_manifest["validation"]["zoom_conservation"])
            self.assertEqual(list((catalog.output_dir / "hierarchy").rglob("*.svg")), [])

            asset_report = inspect_catalog_assets(catalog.output_dir / "manifest.json")
            self.assertEqual(asset_report["catalog_missing_icon_count"], 0)
            self.assertEqual(asset_report["catalog_orphan_icon_count"], 0)
            self.assertEqual(asset_report["catalog_unexpected_visual_asset_count"], 0)
            self.assertEqual(
                asset_report["catalog_manifest_icon_count"],
                asset_report["catalog_circle_chart_file_count"],
            )

            expected_synthetic_id = str(
                __import__("uuid").uuid5(
                    DIRECT_ROUTES_NAMESPACE, f"openbeta-direct:{ROOT_UUID}"
                )
            )
            synthetic = catalog.nodes[expected_synthetic_id]
            self.assertEqual(synthetic.parent_id, ROOT_UUID)
            self.assertEqual(synthetic.name, "Direct Routes")
            self.assertEqual(synthetic.included_count, 1)
            self.assertEqual(synthetic.coordinate_source, "direct_route_midpoint")

            root = catalog.nodes[ROOT_UUID]
            self.assertAlmostEqual(root.latitude, 44.05)
            self.assertAlmostEqual(root.longitude, -114.05)
            self.assertEqual(root.coordinate_source, "descendant_midpoint")
            self.assertEqual(root.included_count, 2)

            zoom_four = json.loads(
                (
                    catalog.output_dir / "runtime" / "zoom" / "z04.geojson"
                ).read_text(encoding="utf-8")
            )
            self.assertEqual(len(zoom_four["features"]), 1)
            self.assertEqual(zoom_four["features"][0]["id"], ROOT_UUID)

    def test_duplicate_climb_owners_fail_normalization(self) -> None:
        areas = sample_areas()
        areas[CHILD_UUID]["climbs"].append(
            climb(CLIMB_ONE, "Duplicate", "5.10a", sport=True)
        )
        with tempfile.TemporaryDirectory() as temporary:
            builder = IdahoSnapshotBuilder(
                Path(temporary),
                client=FakeGraphQLClient(areas),
                root_uuid=ROOT_UUID,
            )
            with self.assertRaisesRegex(RuntimeError, "multiple owners"):
                builder.run()


if __name__ == "__main__":
    unittest.main()
