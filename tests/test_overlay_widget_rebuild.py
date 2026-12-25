"""Regression test for repeated structured advice-overlay refreshes."""
import os
import sys
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from tft_assistant.overlay_model import DEFAULT_OVERLAY_PREFS
from tft_assistant.qt_ui.overlay import QtAdviceOverlay
from tft_assistant.qt_ui.theme import APP_QSS


class StructuredOverlayReplacementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv[:1])
        cls.app.setStyleSheet(APP_QSS)

    def setUp(self):
        self.prefs_patch = patch(
            "tft_assistant.qt_ui.overlay.load_overlay_prefs",
            return_value=dict(DEFAULT_OVERLAY_PREFS),
        )
        self.save_patch = patch("tft_assistant.qt_ui.overlay.save_overlay_prefs")
        self.show_patch = patch(
            "tft_assistant.qt_ui.overlay.show_overlay_noactivate",
            side_effect=lambda widget: widget.show(),
        )
        self.prefs_patch.start()
        self.save_patch.start()
        self.show_patch.start()
        self.addCleanup(self.prefs_patch.stop)
        self.addCleanup(self.save_patch.stop)
        self.addCleanup(self.show_patch.stop)
        self.overlay = QtAdviceOverlay(on_close=lambda: None)
        self.addCleanup(self.overlay.close_overlay)
        self.addCleanup(self.overlay.deleteLater)

    def test_repeated_refresh_replaces_previous_structured_container(self):
        payload = {"mode": "comps", "items": [], "signature": "refresh-0"}
        self.overlay.update_structured(payload, True)
        self.app.processEvents()

        expected_layout_count = self.overlay.shell_layout.count()
        previous_container = self.overlay.structured_container

        for index in range(1, 6):
            self.overlay.update_structured(
                {**payload, "signature": f"refresh-{index}"},
                True,
            )
            self.app.processEvents()

            self.assertEqual(
                self.overlay.shell_layout.count(),
                expected_layout_count,
                "Structured overlay refreshes must replace the old page, not stack another copy.",
            )
            self.assertIsNot(
                self.overlay.structured_container,
                previous_container,
                "The active structured-container reference must follow each replacement.",
            )
            self.assertIs(
                self.overlay.structured_layout,
                self.overlay.structured_container.layout(),
                "The layout reference must belong to the active content container.",
            )
            direct_widgets = [
                self.overlay.shell_layout.itemAt(i).widget()
                for i in range(self.overlay.shell_layout.count())
                if self.overlay.shell_layout.itemAt(i).widget() is not None
            ]
            self.assertEqual(
                sum(widget is self.overlay.structured_container for widget in direct_widgets),
                1,
            )
            previous_container = self.overlay.structured_container


if __name__ == "__main__":
    unittest.main()
