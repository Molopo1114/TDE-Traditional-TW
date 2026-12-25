"""Regression tests for unified early-match owned-unit counts."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from tft_assistant.overlay_model import _opener_owned_counts
from tft_assistant.qt_ui.app import QtApp


class OwnedUnitCountTests(unittest.TestCase):
    def test_two_shop_trackers_merge_without_double_counting(self):
        counts = _opener_owned_counts({
            "stage1_owned_counts": {"Jax": 2, "Lillia": 1},
            "match_bought_counts": {"Jax": 2, "Lillia": 2, "Olaf": 1},
        })
        self.assertEqual(counts, {"Jax": 2, "Lillia": 2, "Olaf": 1})

    def test_explicit_bench_and_board_units_contribute_minimum_owned_copies(self):
        counts = _opener_owned_counts({
            "stage1_owned_counts": {"Jax": 1},
            "bench_units": [{"id": "Jax"}, {"id": "Lillia", "stars": 2}, None, {"id": "Olaf", "count": 2}],
            "board_units": [{"id": "Sett", "stars": 3}],
            "unit_stars": {"Taric": 2},
        })
        self.assertEqual(counts, {
            "Jax": 1,
            "Lillia": 3,
            "Olaf": 2,
            "Sett": 9,
            "Taric": 3,
        })

    def test_manual_sale_updates_both_trackers_and_removes_stale_star_inference(self):
        app = SimpleNamespace(
            stage1_bought_counts={"Jax": 2},
            match_bought_counts={"Jax": 2},
            inferred_unit_stars={"Jax": 2},
            external_unit_copies={},
            last_board_scan={"stage1_owned_counts": {"Jax": 2}, "match_bought_counts": {"Jax": 2}, "unit_stars": {"Jax": 2}},
            last_direction_sig=("old",),
            update_overlay=Mock(),
            ranking_catalog=SimpleNamespace(name=lambda uid: uid),
            catalog=None,
            set_status=Mock(),
        )
        QtApp.adjust_stage1_bought(app, "Jax", -1)
        self.assertEqual(app.stage1_bought_counts, {"Jax": 1})
        self.assertEqual(app.match_bought_counts, {"Jax": 1})
        self.assertNotIn("Jax", app.inferred_unit_stars)
        self.assertNotIn("Jax", app.last_board_scan.get("unit_stars", {}))
        self.assertEqual(app.last_board_scan["stage1_owned_counts"], {"Jax": 1})
        self.assertEqual(app.last_board_scan["match_bought_counts"], {"Jax": 1})
        self.assertIsNone(app.last_direction_sig)
        app.update_overlay.assert_called_once()
        app.set_status.assert_called_once()

    def test_manual_sale_to_zero_removes_counts_from_both_trackers(self):
        app = SimpleNamespace(
            stage1_bought_counts={"Jax": 1},
            match_bought_counts={"Jax": 1},
            inferred_unit_stars={},
            external_unit_copies={},
            last_board_scan={},
            last_direction_sig=None,
            update_overlay=Mock(),
            ranking_catalog=SimpleNamespace(name=lambda uid: uid),
            catalog=None,
            set_status=Mock(),
        )
        QtApp.adjust_stage1_bought(app, "Jax", -1)
        self.assertEqual(app.stage1_bought_counts, {})
        self.assertEqual(app.match_bought_counts, {})
        self.assertEqual(app.last_board_scan["stage1_owned_counts"], {})
        self.assertEqual(app.last_board_scan["match_bought_counts"], {})


if __name__ == "__main__":
    unittest.main()
