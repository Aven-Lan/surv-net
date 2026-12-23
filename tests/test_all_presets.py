"""Regression over all 35 geographic presets: world, route modes and rule priority.

This test intentionally exercises every preset with a fixed seed. It takes a few
minutes because the 384x384 world generator is run once per preset; it does not
use the network, Flask, or ThingsBoard.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "world"))

import worldgen
from runtime import Runtime

MODES = ("water", "camp", "settlement", "exit")


class AllPresetsTest(unittest.TestCase):
    def test_35_presets_world_routes_and_rule_priority(self):
        self.assertEqual(len(worldgen.PRESETS), 35)
        for preset in worldgen.PRESETS:
            with self.subTest(preset=preset["id"], name=preset["name"]):
                data, used_preset, seed = worldgen.generate(
                    preset["id"], 20261225, save=False, verbose=False
                )
                self.assertEqual(used_preset["id"], preset["id"])
                self.assertEqual(data["meta"]["size"], 384)
                self.assertGreaterEqual(len(data.get("route", [])), 2)

                r = Runtime(data)
                try:
                    self.assertIn("hour", r.env_state())
                    for mode in MODES:
                        res = r.select_route(mode)
                        if res.get("error"):
                            # 无人烟、无可用水源或目标被地形完全阻隔时，路由返回明确错误而不是崩溃；
                            # 界面会显示错误并保持当前路线，三种失败都是允许的业务结果。
                            self.assertTrue(any(txt in res["error"] for txt in
                                                ("聚落", "取水点", "找不到可行路线")), res["error"])
                        else:
                            self.assertGreaterEqual(len(res.get("route", [])), 2, res)
                            self.assertIsNotNone(res.get("label"))
                    ins = r.make_instruction()
                    self.assertIsNotNone(ins)
                    self.assertEqual(len(ins.get("pages", [])), 3)

                    # Manual SOS is an operational stop and must outrank the
                    # normal route instruction, without changing position.
                    r.manual_sos = True
                    ins_sos = r.make_instruction()
                    self.assertEqual(ins_sos.get("op"), "sos")
                    self.assertIn("SOS", ins_sos.get("action", ""))
                    before = r.pos
                    r.advance(steps=8, minutes=10)
                    self.assertEqual(r.pos, before)
                    alerts = r.env_state().get("alerts", [])
                    self.assertTrue(alerts and alerts[0]["name"] == "SOS", alerts[:1])
                    r.manual_sos = False

                    # Exercise rule priority on each generated world too.
                    r.emergency_wake = lambda: False
                    r.beast_threat = lambda: False
                    r.rain_rate = lambda: 0.0
                    r.visibility = 10
                    self.assertEqual(r.env_condition(), (True, False, "visibility", 0))
                    r.visibility = 20000
                    r.avalanche = {"distance_m": 100, "snow_depth": 30}
                    self.assertEqual(r.env_condition(), (True, False, "avalanche", 0))
                finally:
                    if r.store:
                        r.store.close()


if __name__ == "__main__":
    unittest.main()
