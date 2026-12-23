"""Unit tests for Runtime risk-condition priority (no Flask request needed)."""
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "world"))

from runtime import Runtime


class RuntimeRulesTest(unittest.TestCase):
    def make_runtime(self):
        r = Runtime.__new__(Runtime)
        r.route = [(0, 0)]
        r.pos = 0
        r.N = 1
        r.slope = np.array([0.0])
        r.wind_speed = np.array([0.0])
        r.wind_var = 1.0
        r.visibility = 20000
        r.slow_walk = False
        r.hour = 12.0
        r.storm_risk = False
        r.rain_rest = False
        r.avalanche = None
        r.quake = None
        r.volcano_event = None
        r.slippery_cooldown = 0
        r.fatigue = 0
        r.hr = 70
        r.feels = 20
        r.hydration = 80
        r.energy = 80
        r.emergency_wake = lambda: False
        r.beast_threat = lambda: False
        r.rain_rate = lambda: 0.0
        return r

    def test_visibility_hard_stop(self):
        r = self.make_runtime(); r.visibility = 10
        self.assertEqual(r.env_condition(), (True, False, "visibility", 0))

    def test_avalanche_precedes_generic_rest(self):
        r = self.make_runtime(); r.avalanche = {"distance_m": 100, "snow_depth": 30}
        self.assertEqual(r.env_condition(), (True, False, "avalanche", 0))

    def test_quake_hard_stop(self):
        r = self.make_runtime(); r.quake = {"mag": 5.5}
        self.assertEqual(r.env_condition(), (True, False, "quake", 0))

    def test_beast_or_volcano_suppresses_normal_rest(self):
        r = self.make_runtime(); r.beast_threat = lambda: True
        self.assertEqual(r.env_condition(), (False, False, None, 0))
        r = self.make_runtime(); r.volcano_event = {"so2": 3.0}
        self.assertEqual(r.env_condition(), (False, False, None, 0))

    def test_wind_soft_limit(self):
        r = self.make_runtime(); r.wind_speed = np.array([11.0])
        self.assertEqual(r.env_condition(), (False, True, "wind", 3))

    def test_visibility_soft_limit(self):
        r = self.make_runtime(); r.visibility = 200
        self.assertEqual(r.env_condition(), (False, True, "visibility", 6))

    def test_night_and_weather_hard_stops(self):
        r = self.make_runtime(); r.hour = 23
        self.assertEqual(r.env_condition(), (True, False, "night", 0))
        r = self.make_runtime(); r.storm_risk = True
        self.assertEqual(r.env_condition(), (True, False, "thunder", 0))
        r = self.make_runtime(); r.rain_rest = True
        self.assertEqual(r.env_condition(), (True, False, "rain", 0))

    def test_soft_limits(self):
        r = self.make_runtime(); r.slope = np.array([12.0]); r.rain_rate = lambda: 3.0
        self.assertEqual(r.env_condition(), (False, True, "slippery", 1))
        for attr, value, reason in (("fatigue", 80, "fatigue"), ("hr", 160, "hr"),
                                    ("feels", 35, "heat"), ("hydration", 20, "dehydration"),
                                    ("energy", 10, "energy")):
            r = self.make_runtime(); setattr(r, attr, value)
            self.assertEqual(r.env_condition(), (False, True, reason, {"heat": 6, "dehydration": 3}.get(reason, 3)))


if __name__ == "__main__":
    unittest.main()
