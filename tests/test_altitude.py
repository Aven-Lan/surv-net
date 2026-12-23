"""Tests for the high-altitude SpO2 policy: slow walking, short rest, descent."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "world"))

import worldgen
from runtime import Runtime


class AltitudePolicyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data, preset, seed = worldgen.generate(14, 20261225, save=False, verbose=False)
        cls.data = data

    def runtime(self):
        r = Runtime(self.data)
        r.hour = 10.0
        r.collapsed = None
        r.beast_threat = lambda: False
        r.volcano_event = None
        return r

    def test_mild_hypoxia_walks_slowly_instead_of_resting(self):
        r = self.runtime(); r.spo2 = 79.0
        before = r.pos
        r.advance(steps=8, minutes=10)
        self.assertGreater(r.pos, before)
        self.assertFalse(r.resting)

    def test_severe_hypoxia_short_rest(self):
        r = self.runtime(); r.spo2 = 74.0
        before = r.pos
        r.advance(steps=8, minutes=10)
        self.assertEqual(r.pos, before)
        self.assertTrue(r.resting)
        self.assertEqual(r.rest_reason, "spo2")

    def test_two_rest_rounds_trigger_descent(self):
        r = self.runtime(); r.spo2 = 74.0; r.resting = True
        r.rest_reason = "spo2"; r.spo2_rest_count = 1
        r.advance(steps=8, minutes=10)
        self.assertTrue(r.descending)

    def test_descending_keeps_moving_at_moderate_low_spo2(self):
        r = self.runtime(); r.descending = True; r.spo2 = 75.0
        before = r.pos
        r.advance(steps=8, minutes=10)
        self.assertGreater(r.pos, before)
        self.assertFalse(r.resting)

    def test_read_state_does_not_accumulate_rain_or_record(self):
        r = self.runtime(); r.rain_accum = 0.0; r.rain_rate = lambda: 10.0
        before = len(r.history)
        r.env_state(accumulate_rain=False, record=False)
        self.assertEqual(r.rain_accum, 0.0)
        self.assertEqual(len(r.history), before)

    def test_slow_walk_recovery_is_probabilistic_and_bounded(self):
        class FakeArng:
            def __init__(self, roll):
                self.roll = roll
            def random(self):
                return self.roll
            def uniform(self, a, b):
                return b
        r = Runtime.__new__(Runtime)
        r.spo2 = 78.0; r.descending = False
        r.arng = FakeArng(0.0)
        self.assertGreater(r.slow_walk_spo2_recovery(5500), 0)
        r.arng = FakeArng(1.0)
        self.assertEqual(r.slow_walk_spo2_recovery(5500), 0.0)
        r.arng = FakeArng(0.0); r.descending = True
        self.assertEqual(r.slow_walk_spo2_recovery(5500), 0.0)
        r.descending = False
        self.assertEqual(r.slow_walk_spo2_recovery(2500), 0.0)


if __name__ == "__main__":
    unittest.main()
