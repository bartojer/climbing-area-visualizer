from __future__ import annotations

import unittest
from collections import Counter

from climbing_options_chart import (
    CandidateRoute,
    DIFFICULTY_ORDER,
    TYPE_ORDER,
    classify_route,
    convert_french_to_yds,
    count_matrix,
    difficulty_group,
    render_svg,
)


def route(**overrides) -> CandidateRoute:
    values = {
        "climb_id": "11111111-1111-1111-1111-111111111111",
        "climb_name": "Test Route",
        "grade_yds": "5.10a",
        "grade_french": "",
        "is_top_rope": False,
        "is_sport": False,
        "is_trad": True,
        "is_boulder": False,
        "is_mixed": False,
        "country": "USA",
        "state_province": "Idaho",
        "region": "South Idaho",
        "area": "City of Rocks",
        "crag": "Elephant Rock",
        "latitude": 42.0,
        "longitude": -113.0,
    }
    values.update(overrides)
    return CandidateRoute(**values)


class GradeTests(unittest.TestCase):
    def test_yds_buckets(self) -> None:
        self.assertEqual(difficulty_group("5.9+"), "5.9 and lower")
        self.assertEqual(difficulty_group("5.10a/b"), "5.10-5.12")
        self.assertEqual(difficulty_group("5.12d"), "5.10-5.12")
        self.assertEqual(difficulty_group("5.13a"), "5.13+")
        self.assertEqual(difficulty_group("4th"), "5.9 and lower")

    def test_french_conversion_uses_openbeta_sandbag_mapping(self) -> None:
        self.assertEqual(convert_french_to_yds("5c"), "5.9/5.10a")
        self.assertEqual(convert_french_to_yds("7c+"), "5.13a")
        self.assertEqual(convert_french_to_yds("7c+/8a"), "5.13a/5.13b")
        self.assertIsNone(convert_french_to_yds("3+"))

    def test_cross_boundary_conversion_uses_harder_bucket(self) -> None:
        item = classify_route(route(grade_yds="", grade_french="5c"))
        self.assertTrue(item.included)
        self.assertEqual(item.effective_yds, "5.9/5.10a")
        self.assertEqual(item.difficulty_group, "5.10-5.12")
        self.assertEqual(item.grade_source, "french_conversion")


class TypeTests(unittest.TestCase):
    def test_lowest_flag_precedence(self) -> None:
        top_rope = classify_route(
            route(is_top_rope=True, is_sport=True, is_trad=True)
        )
        sport = classify_route(route(is_sport=True, is_trad=True))
        self.assertEqual(top_rope.climbing_type, "Top rope")
        self.assertEqual(sport.climbing_type, "Sport")

    def test_bouldering_and_mixed_are_excluded(self) -> None:
        boulder = classify_route(route(is_boulder=True))
        mixed = classify_route(
            route(), mixed_ids=frozenset({"11111111-1111-1111-1111-111111111111"})
        )
        self.assertEqual(boulder.exclusion_reason, "bouldering")
        self.assertEqual(mixed.exclusion_reason, "mixed")


class ChartTests(unittest.TestCase):
    def test_matrix_and_svg_use_the_same_route_total(self) -> None:
        records = [
            classify_route(route(climb_id="1", grade_yds="5.8", is_trad=True)),
            classify_route(route(climb_id="2", grade_yds="5.11a", is_sport=True, is_trad=False)),
            classify_route(route(climb_id="3", grade_yds="5.13a", is_top_rope=True, is_trad=False)),
        ]
        matrix = count_matrix(records)
        self.assertEqual(sum(sum(row.values()) for row in matrix.values()), 3)
        svg = render_svg(matrix, "Test Area", Counter(), offline=False)
        self.assertIn(">3</text>", svg)
        self.assertIn("5.9 and lower / Trad: 1", svg)
        self.assertIn("5.10-5.12 / Sport: 1", svg)
        self.assertIn("5.13+ / Top rope: 1", svg)

    def test_matrix_has_all_nine_cells(self) -> None:
        matrix = count_matrix([])
        self.assertEqual(tuple(matrix), DIFFICULTY_ORDER)
        for row in matrix.values():
            self.assertEqual(tuple(row), TYPE_ORDER)


if __name__ == "__main__":
    unittest.main()
