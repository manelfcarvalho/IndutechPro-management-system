"""Test actual table layout instead of the AST of the previous Tk grid."""

import unittest

from ui.grid import COLUMNS, columns


class HistoryLayoutTests(unittest.TestCase):
    def test_cells_fit_and_never_overlap(self):
        for section in COLUMNS:
            for width in (510, 560, 640, 739, 740, 920, 1200, 1600):
                with self.subTest(section=section, width=width):
                    previous = 0
                    for _, _, x, w in columns(section, width):
                        self.assertGreaterEqual(x, previous)
                        self.assertGreater(w, 45)
                        self.assertLess(x + w, width)
                        previous = x + w

    def test_compact_history_keeps_payment_and_amount(self):
        compact = [key for key, *_ in columns("clients", 540)]
        self.assertEqual(compact, ["id", "client", "payment_status", "total"])
        for section in ("clients", "history"):
            for width in (540, 950, 1600):
                keys = [key for key, *_ in columns(section, width)]
                self.assertIn("payment_status", keys)
                self.assertNotIn("repair_status", keys)
