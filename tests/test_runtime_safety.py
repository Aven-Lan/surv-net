"""Tests for emergency wake-up, collapse causes and beast threat boundaries."""
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "world"))

from runtime import Runtime


class RuntimeSafetyTest(unittest.TestCase):
    def wake_runtime(self):
        r = Runtime.__new__(Runtime)
        r.route = [(0, 0)]
        r.pos = 0
        r.N = 1
        r.final_goal = [1, 1]
        r.elapsed_min = 100
        r.volcano_evac_until = 0
        r.volcano_event = None
        r.water_detour = False
        r.hydration = 80
        r.rain_accum = 0
        r.river = np.array([False])
        r.lake = np.array([False])
        r.sea = np.array([False])
        r.hazard_risk = np.array([0.0])
        r.collapsed = None
        r.camping = False
        r.waiting = False
        r.descending = False
        r.beast_threat = lambda: False
        r.elapsed_min = 100
        r.at_final_destination = lambda: False
        return r

    def test_emergency_wake_cases(self):
        r = self.wake_runtime()
        self.assertFalse(r.emergency_wake())
        r.beast_threat = lambda: True
        self.assertTrue(r.emergency_wake())
        r = self.wake_runtime(); r.volcano_event = {"so2": 2.0}
        self.assertTrue(r.emergency_wake())
        r = self.wake_runtime(); r.volcano_evac_until = 120
        self.assertTrue(r.emergency_wake())
        r = self.wake_runtime(); r.water_detour = True; r.hydration = 50
        self.assertTrue(r.emergency_wake())
        r = self.wake_runtime(); r.rain_accum = 60; r.river = np.array([True])
        self.assertTrue(r.emergency_wake())
        r = self.wake_runtime(); r.hazard_risk = np.array([80.0])
        self.assertTrue(r.emergency_wake())

    def test_collapse_causes(self):
        cases = [
            ({"body_temp": 34.0}, "失温"),
            ({"body_temp": 41.0}, "热射病"),
            ({"hydration": 4}, "严重脱水"),
            ({"fatigue": 99, "energy": 2}, "力竭"),
            ({"beasts": [{"seen": True, "distance_m": 20}]}, "猛兽袭击"),
            ({"sos": True, "fall_ttl": 1}, "跌倒失能"),
        ]
        for patch, expected in cases:
            with self.subTest(cause=expected):
                r = Runtime.__new__(Runtime)
                r.collapsed = None
                r.elapsed_min = 0
                r.body_temp = 36.8
                r.hydration = 80
                r.fatigue = 0
                r.energy = 80
                r.spo2 = 98
                r.height = np.array([0.0])
                r.route = [(0, 0)]
                r.pos = 0
                r.N = 1
                r.beasts = []
                r.sos = False
                r.fall_ttl = 0
                r.resting = False
                r.rest_reason = None
                r.rest_guaranteed = False
                for k, v in patch.items():
                    setattr(r, k, v)
                r.check_collapse()
                self.assertEqual(r.collapsed["cause"], expected)
                self.assertTrue(r.sos)

    def test_beast_threat_boundary(self):
        r = Runtime.__new__(Runtime)
        r.beasts = [{"seen": True, "distance_m": 600}]
        self.assertTrue(r.beast_threat())
        r.beasts = [{"seen": True, "distance_m": 601}]
        self.assertFalse(r.beast_threat())


if __name__ == "__main__":
    unittest.main()
