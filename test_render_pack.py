from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from openbeta_map.catalog import matrix_icon_id
from openbeta_map.classification import empty_matrix, matrix_add, matrix_total
from openbeta_map.render_pack import DierkesRenderDataBuilder


ROOT_ID = "root"
LEAF_A = "leaf-a"
LEAF_B = "leaf-b"
LEAF_C = "leaf-c"
OUTSIDE = "outside"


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
) -> dict:
    return {
        "node_id": node_id,
        "parent_id": parent_id,
        "name": name,
        "kind": "area",
        "child_ids": child_ids,
        "matrix": value,
        "candidate_count": matrix_total(value),
        "included_count": matrix_total(value),
        "exclusions": {},
        "latitude": latitude,
        "longitude": longitude,
        "icon_id": matrix_icon_id(value),
    }


def sample_catalog() -> dict:
    leaf_a_matrix = matrix(easy_trad=1)
    leaf_b_matrix = matrix(moderate_sport=2)
    leaf_c_matrix = matrix(easy_trad=3)
    root_matrix = matrix_add(leaf_a_matrix, leaf_b_matrix, leaf_c_matrix)
    return {
        "schema_version": 2,
        "build_id": "sample-c2",
        "root_node_id": "state-root",
        "nodes": [
            node(
                ROOT_ID,
                "Dierkes",
                root_matrix,
                parent_id="state-root",
                child_ids=[LEAF_A, LEAF_B, LEAF_C],
                latitude=42.596,
                longitude=-114.389,
            ),
            node(
                LEAF_A,
                "A",
                leaf_a_matrix,
                parent_id=ROOT_ID,
                child_ids=[],
                latitude=42.596,
                longitude=-114.390,
            ),
            node(
                LEAF_B,
                "B",
                leaf_b_matrix,
                parent_id=ROOT_ID,
                child_ids=[],
                latitude=42.596,
                longitude=-114.388,
            ),
            node(
                LEAF_C,
                "C",
                leaf_c_matrix,
                parent_id=ROOT_ID,
                child_ids=[],
                latitude=42.596,
                longitude=-114.375,
            ),
            node(
                OUTSIDE,
                "Outside",
                matrix(easy_trad=100),
                parent_id="state-root",
                child_ids=[],
                latitude=42.6,
                longitude=-114.4,
            ),
        ],
    }


class DierkesRenderDataTests(unittest.TestCase):
    def test_monotonic_pack_excludes_outside_nodes_and_conserves_matrix(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            catalog_path = root / "catalog.json"
            catalog_path.write_text(json.dumps(sample_catalog()), encoding="utf-8")
            builder = DierkesRenderDataBuilder(
                catalog_path,
                root / "output",
                root_uuid=ROOT_ID,
            )
            manifest = builder.run()

            self.assertEqual(manifest["included_route_count"], 6)
            self.assertEqual(manifest["validation"]["leaf_count"], 3)
            self.assertEqual(manifest["validation"]["zoom_feature_counts"]["17"], 3)
            self.assertEqual(manifest["validation"]["zoom_feature_counts"]["16"], 3)
            self.assertEqual(manifest["validation"]["zoom_feature_counts"]["15"], 2)
            self.assertEqual(manifest["validation"]["zoom_feature_counts"]["14"], 2)

            for features in builder.bands.values():
                members = {
                    member
                    for feature in features
                    for member in feature.member_node_ids
                }
                self.assertEqual(members, {LEAF_A, LEAF_B, LEAF_C})
                self.assertNotIn(OUTSIDE, members)

            cluster = next(
                feature
                for feature in builder.bands[14]
                if set(feature.member_node_ids) == {LEAF_A, LEAF_B}
            )
            self.assertEqual(builder.edges[cluster.feature_id], {LEAF_A, LEAF_B})

            tree = json.loads(
                (builder.output_dir / "climbing" / "feature-tree.json").read_text(
                    encoding="utf-8"
                )
            )
            tree_by_id = {feature["feature_id"]: feature for feature in tree["features"]}
            self.assertEqual(
                set(tree_by_id[cluster.feature_id]["child_feature_ids"]),
                {LEAF_A, LEAF_B},
            )
            self.assertEqual(tree_by_id[cluster.feature_id]["parent_feature_id"], ROOT_ID)

            charts = json.loads(
                (builder.output_dir / "climbing" / "charts.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertTrue(charts["charts"])
            self.assertEqual(
                list(builder.output_dir.rglob("*.svg"))
                + list(builder.output_dir.rglob("*.png")),
                [],
            )

            first_manifest = (builder.output_dir / "manifest.json").read_bytes()
            self.assertEqual(builder.run(), manifest)
            self.assertEqual(
                (builder.output_dir / "manifest.json").read_bytes(), first_manifest
            )

            charts_path = builder.output_dir / "climbing" / "charts.json"
            charts_path.write_text("tampered", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Immutable render pack conflicts"):
                builder.run()
            self.assertEqual(charts_path.read_text(encoding="utf-8"), "tampered")

    def test_subtree_matrix_mismatch_fails(self) -> None:
        catalog = sample_catalog()
        catalog["nodes"][0]["matrix"]["5.13+"]["Sport"] = 1
        catalog["nodes"][0]["included_count"] += 1
        catalog["nodes"][0]["candidate_count"] += 1
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            catalog_path = root / "catalog.json"
            catalog_path.write_text(json.dumps(catalog), encoding="utf-8")
            builder = DierkesRenderDataBuilder(
                catalog_path,
                root / "output",
                root_uuid=ROOT_ID,
            )
            builder.load_catalog()
            with self.assertRaisesRegex(ValueError, "terminal matrices"):
                builder.select_subtree()


if __name__ == "__main__":
    unittest.main()
