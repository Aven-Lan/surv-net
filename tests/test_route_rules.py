"""Unit tests for pure route helpers and their boundary behavior."""
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "world"))

from runtime import Runtime


class RouteRulesTest(unittest.TestCase):
    def runtime(self):
        r = Runtime.__new__(Runtime)
        r.route = [(0, 0)]
        r.pos = 0
        r.N = 1
        r.dryness = np.array([0.5])
        r.final_goal = [0, 0]
        r.collapsed = None
        r.camping = False
        r.waiting = False
        r.descending = False
        return r

    def test_heading_cardinal(self):
        r = self.runtime()
        self.assertEqual(r._heading(0, -1)[0], "北")
        self.assertEqual(r._heading(1, 0)[0], "东")
        self.assertEqual(r._heading(0, 1)[0], "南")
        self.assertEqual(r._heading(-1, 0)[0], "西")

    def test_water_trigger_threshold(self):
        r = self.runtime()
        for value, expected in ((0.80, 45.0), (0.50, 35.0), (0.20, 25.0)):
            r.dryness = np.array([value])
            self.assertEqual(r.water_trigger_threshold(), expected)

    def test_at_goal_and_final_destination(self):
        r = self.runtime()
        r.final_goal = [3, 4]
        r.route = [(0, 0), (3, 4)]
        r.pos = 0
        self.assertFalse(r.at_goal_cell())
        r.pos = 1
        self.assertTrue(r.at_goal_cell())
        self.assertTrue(r.at_final_destination())
        r.camping = True
        self.assertFalse(r.at_final_destination())


if __name__ == "__main__":
    unittest.main()
