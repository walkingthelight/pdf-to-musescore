"""scorekit/prep.py halftone cleanup: dither detection and dot filling on synthetic pages (numpy arrays; no PDFs needed).

Run:  python3 -m unittest tests.test_halftone -v     (from the repo root)
"""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scorekit import prep  # noqa: E402


def page(dither):
    """Five staff lines (3 px thick), a 40 x 120 px note head blob and a 14 px thick beam; the blob and beam are made of
    dots (checkerboard) when dither is True, solid otherwise."""
    g = np.full((600, 900), 255, np.uint8)
    for k in range(5):
        g[100 + 25 * k:103 + 25 * k, 50:850] = 0
    for (y0, y1, x0, x1) in ((300, 340, 100, 220), (420, 434, 100, 700)):
        if dither:
            yy, xx = np.mgrid[y0:y1, x0:x1]
            g[y0:y1, x0:x1] = np.where((yy + xx) % 3 == 0, 255, 0)
        else:
            g[y0:y1, x0:x1] = 0
    return g


class Halftone(unittest.TestCase):
    def test_detects_dither_not_clean(self):
        self.assertGreaterEqual(prep.pinhole_density(page(True)), prep.HALFTONE_PINHOLES)
        self.assertLess(prep.pinhole_density(page(False)), 1.0)
        self.assertTrue(prep.is_halftone(page(True)))
        self.assertFalse(prep.is_halftone(page(False)))

    def test_threshold_sits_between_a_normal_scan_and_real_dither(self):
        def with_pinholes(n):
            g = np.full((600, 900), 255, np.uint8)
            g[100:300, 100:400] = 0                          # 60,000 ink pixels
            for k in range(n):
                g[110 + (k // 20) * 6, 110 + (k % 20) * 12] = 255   # isolated one-pixel holes inside the ink
            return g
        self.assertFalse(prep.is_halftone(with_pinholes(160)))      # 2.7 per 1000 ink pixels (a normal 400 dpi print): not dither
        self.assertTrue(prep.is_halftone(with_pinholes(300)))       # 5.0: dither

    def test_blank_page_is_not_halftone(self):
        self.assertEqual(prep.pinhole_density(np.full((100, 100), 255, np.uint8)), 0.0)

    def test_declutter_fills_dots(self):
        out = prep.declutter(page(True))
        self.assertFalse(prep.is_halftone(out))
        self.assertTrue((out[305:335, 110:210] == 0).all())      # note head interior solid
        self.assertTrue((out[422:432, 120:680] == 0).all())      # beam interior solid

    def test_declutter_keeps_staff_lines_thin(self):
        out = prep.declutter(page(True))
        col = out[90:230, 400]
        self.assertEqual(int((col == 0).sum()), 5 * 3)           # still five 3-px lines: nothing merged or thickened

    def test_declutter_drops_specks_only(self):
        g = page(False)
        g[50, 50] = 0
        g[52:54, 60:62] = 0                                       # 4-px dust
        out = prep.declutter(g)
        self.assertEqual(int(out[40:60, 40:70].min()), 255)
        self.assertEqual(int(out[300:340, 100:220].max()), 0)

    def test_clean_page_unchanged(self):
        g = page(False)
        self.assertTrue(np.array_equal(prep.declutter(g), g))


class PickupBars(unittest.TestCase):
    """p2m.bar_length_ok: the partial-score path must not skip a pickup measure for being short."""

    @classmethod
    def setUpClass(cls):
        import importlib.util
        spec_ = importlib.util.spec_from_file_location("p2m_mod", Path(__file__).resolve().parents[1] / "p2m.py")
        cls.p2m = importlib.util.module_from_spec(spec_)
        spec_.loader.exec_module(cls.p2m)

    def test_pickup_and_full_bars(self):
        proj = {"time": [[1, [2, 2]]], "pickups": [1], "pickup_beats": 1.0}      # 2/2, U=12: full bar 48, pickup 1 half-note beat = 24
        ok = self.p2m.bar_length_ok
        self.assertTrue(ok(proj, 1, 24, 12))
        self.assertTrue(ok(proj, 2, 48, 12))
        self.assertFalse(ok(proj, 2, 24, 12))                  # a short bar that is not the pickup is still wrong
        self.assertFalse(ok(proj, 1, 36, 12))                  # the pickup has the wrong length
        proj2 = {"time": [[1, [3, 4]]], "pickups": [1]}        # pickup length not recorded: any shorter bar is accepted
        self.assertTrue(ok(proj2, 1, 12, 12))
        self.assertFalse(ok(proj2, 1, 0, 12))

    def test_final_bar_completes_pickup(self):
        ok = self.p2m.bar_length_ok
        proj = {"time": [[1, [4, 4]]], "pickups": [1], "pickup_beats": 1.0, "nmeas": 21}   # pickup 12, last bar 36 completes the 48 bar
        self.assertTrue(ok(proj, 21, 36, 12))
        self.assertFalse(ok(proj, 21, 24, 12))                 # wrong length
        self.assertFalse(ok(proj, 20, 36, 12))                 # only the last bar may be short
        self.assertFalse(ok({"time": [[1, [4, 4]]], "pickups": [], "nmeas": 21}, 21, 36, 12))   # no pickup: a short last bar is an error


    def test_pencils_down_deliverable(self):
        f = self.p2m.pencils_down_deliverable
        self.assertTrue(f("parked", True, True))
        self.assertFalse(f("parked", False, True))      # no score written yet
        self.assertFalse(f("parked", True, False))      # no change log yet
        self.assertFalse(f("skipped", True, True))      # triage skip keeps the gate
        self.assertFalse(f("active", True, True))
        self.assertFalse(f("done", True, True))


if __name__ == "__main__":
    unittest.main()
