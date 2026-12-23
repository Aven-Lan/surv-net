"""SURV-NET Runtime 核心：初始化、主循环、状态输出。

环境的规则判断、猛兽、路线、风险和历史的细粒度方法拆分在 runtime_*.py 的 Mixin 中；
这里只保留对象生命周期和跨领域的主循环，方法体均为原 runtime.py 的逐字迁移。
"""

import math
import time

import numpy as np

from history_store import HistoryStore
import worldgen

from runtime_env import RuntimeEnvMixin
from runtime_beasts import RuntimeBeastMixin
from runtime_route import RuntimeRouteMixin
from runtime_risk import RuntimeRiskMixin
from runtime_history import RuntimeHistoryMixin


class Runtime(RuntimeEnvMixin, RuntimeBeastMixin, RuntimeRouteMixin, RuntimeRiskMixin, RuntimeHistoryMixin):
    """环境站 + 行走模拟：位置沿路线前进，时间推移，天气过程演化。"""

    def __init__(self, data):
        self.data = data
        self.meta = data["meta"]
        self.store = None
        self.run_id = ""
        try:
            self.store = HistoryStore()
            self.run_id = self.store.start_run(self.meta)
        except Exception as e:
            print("history store init failed:", e, flush=True)
        self.N = self.meta["size"]
        A = lambda k: np.array(data[k], dtype=float)
        self.height = A("height")
        self.temp = A("temp")
        self.precip = A("precip")
        self.diurnal = A("diurnal")
        self.dryness = A("dryness") / 100.0
        self.wind_speed = A("wind_speed")
        self.wind_dir = A("wind_dir")
        self.mslp = A("mslp") / 10.0
        self.slope = A("slope")
        self.hazard_risk = A("hazard_risk")
        self.flood = A("flood_risk") / 100.0
        self.river = np.array(data["river_mask"], dtype=bool)
        self.lake = np.array(data["lake_mask"], dtype=bool)
        self.sea = np.array(data["sea_mask"], dtype=bool)
        self.biome = np.array(data["biome"], dtype=int)
        self.cover = np.array(data["veg_cover"], dtype=float) / 100.0
        self.settlements = data.get("settlements", [])
        self.water_points = data.get("water_points", [])
        self.roads = data.get("roads", [])
        self.food_points = data.get("food_points", [])
        self.CELL = float(self.meta["cell_m"])
        self.fauna = self.meta.get("fauna", [])
        self.fauna_rate = float(self.meta.get("fauna_rate", 0.2))
        self.weather_hazards = self.meta.get("weather_hazards", [])
        self.volcanic = bool(set(self.weather_hazards) & {"火山灰", "火山气体"})
        self.efield = 0.5
        self.snow_depth = 0.0
        self.so2 = 0.0
        self.co2 = 420.0
        self.visibility = 20000.0
        self.snowfall = 0.0
        self.quake = None
        self.lightning = None
        self.avalanche = None
        self.volcano_event = None
        self.dust = False
        self.arng = np.random.default_rng(int(self.meta.get("seed", 1)) + 101)
        self.spo2_sens = float(self.arng.uniform(0.5, 1.8))
        self.beast = None
        self.beasts = []
        self.spawn_beasts()
        self.route = data.get("route", [])
        self.final_goal = list(self.route[-1]) if self.route else None
        self.goal_reached = False
        self.route_version = 1
        self.route_label = "水源"
        self.beast_seen = False
        self.waiting = False
        self.destination = None
        self.collapsed = None
        self.pos = 0
        self.hour = 8.0
        self.elapsed_min = 0
        self.rain_accum = 0.0
        self.battery = 100.0
        self.hr = 72.0
        self.spo2 = 98.0
        self.body_temp = 36.8
        self.steps = 0
        self.w_battery = 100.0
        self.fall_ttl = 0
        self.hydration = 80.0
        self.energy = 80.0
        self.fatigue = 0.0
        self.fall_streak = 0
        self.sos = False
        self.spo2_sens = 1.0
        self.resting = False
        self.spo2_rest_floor = 75.0
        self.cold_ttl = 0
        self.cold_mag = 0.0
        self.descending = False
        self.descending_dest = None
        self.rest_reason = None
        self.env_rest_reason = None
        self.env_rest_count = 0
        self.wind_var = 1.0
        self.env_rest_max = 0; self.feels = 20.0
        self.storm_risk = False; self.rain_rest = False
        self.slippery_cooldown = 0
        self.rest_guaranteed = False
        self.spo2_rest_count = 0
        self.slow_walk = False
        self.goal_reached = False
        self.last_volcano_flee = -999
        self.solar = 0.0
        self.camping = False; self.camp_dest = None; self.camped_night = False
        self.manual_sos = False
        self.manual_rest = False
        self.volcano_evac_until = 0
        self.water_detour = False
        self.water_detour_goal = None
        self.water_detour_prev_label = None
        self.history = []
        self.events = []
        self._seen_alert_keys = set()
        rng = np.random.default_rng(int(self.meta.get("seed", 1)) + 7)
        # 48 小时降雨时间轴（分钟）：按降水多少放 1–4 场雨
        tl = np.zeros(48 * 60)
        pmean = float(self.precip.mean())
        n_events = max(1, min(4, int(round(pmean / 800))))
        for _ in range(n_events):
            start = int(rng.integers(0, 48 * 60 - 180))
            dur = int(rng.integers(40, 180))
            peak = float(rng.uniform(8, 45)) * (0.4 + pmean / 2000)
            tl[start:start + dur] += peak * np.sin(np.linspace(0, math.pi, dur)) ** 2
        self.rain_timeline = tl
        self.update_events()
        self._record_initial_sample()

    def reset(self):
        self.pos = 0; self.hour = 8.0; self.elapsed_min = 0
        self.rain_accum = 0.0; self.battery = 100.0
        self.hr = 72.0; self.spo2 = 98.0; self.body_temp = 36.8
        self.steps = 0; self.w_battery = 100.0; self.fall_ttl = 0
        self.hydration = 80.0; self.energy = 80.0; self.fatigue = 0.0
        self.fall_streak = 0; self.sos = False
        self.manual_sos = False
        self.manual_rest = False
        self.volcano_evac_until = 0
        self.water_detour = False
        self.water_detour_goal = None
        self.water_detour_prev_label = None
        self.goal_reached = False
        self.history = []
        self.events = []
        if self.store:
            try:
                self.run_id = self.store.start_run(self.meta)
            except Exception as e:
                print("history store reset failed:", e, flush=True)
        self._seen_alert_keys = set()
        self.resting = False; self.spo2_rest_floor = 75.0
        self.cold_ttl = 0; self.cold_mag = 0.0
        self.descending = False; self.descending_dest = None
        self.rest_reason = None; self.env_rest_reason = None; self.env_rest_count = 0
        self.wind_var = 1.0
        self.env_rest_max = 0; self.feels = 20.0
        self.storm_risk = False; self.rain_rest = False
        self.slippery_cooldown = 0
        self.rest_guaranteed = False
        self.spo2_rest_count = 0
        self.slow_walk = False
        self.last_volcano_flee = -999
        self.solar = 0.0
        self.camping = False; self.camp_dest = None; self.camped_night = False
        self.beasts = []; self.spawn_beasts()
        self.beast_seen = False; self.waiting = False; self.destination = None; self.collapsed = None; self.route_version += 1
        self.efield = 0.5; self.snow_depth = 0.0; self.so2 = 0.0; self.co2 = 420.0
        self.visibility = 20000.0; self.snowfall = 0.0; self.quake = None; self.lightning = None
        self.avalanche = None; self.volcano_event = None; self.dust = False
        self._record_initial_sample()

    def _record_initial_sample(self):
        cur = self.current_cell()
        if cur:
            self._record_history(*cur)

    def _check_goal_arrival(self):
        """Mark goal arrival and pitch the tent immediately at the endpoint."""
        if self.at_goal_cell() and not self.goal_reached:
            self.goal_reached = True
            self._log_event("goal", "到达终点")
            # The selected endpoint may itself be a campsite (or a suitable
            # final stop). Enter camping immediately so the tent is shown at
            # the destination instead of waiting for a later dusk tick.
            if self.camp_here_ok():
                self.camping = True
                self.camped_night = self.hour >= 18.5
                self.camp_dest = list(self.final_goal)
                self._log_event("camp", "到达终点，在营地扎营")

    def advance(self, steps=8, minutes=10):
        if not self.route:
            return
        self._check_goal_arrival()
        # SOS is an operational stop, not just a UI state. Keep time/weather
        # alive but do not move the route while waiting for rescue.
        if self.collapsed or self.sos or self.manual_sos:
            if self.collapsed:
                self.hour = (self.hour + minutes / 60.0) % 24
                self.elapsed_min += int(minutes)
                self.battery = max(0.0, self.battery - 1.2)
                self.solar_charge()
                return
            self.hour = (self.hour + minutes / 60.0) % 24
            self.elapsed_min += int(minutes)
            self.battery = max(0.0, self.battery - 1.2)
            self.solar_charge()
            self.update_events()
            return
        self.maybe_start_water_detour()
        self.maybe_finish_water_detour()
        self.slippery_cooldown = max(0, self.slippery_cooldown - int(minutes))
        if not self.collapsed:
            if self.camping and self.camped_night and 6.0 <= self.hour < 12.0:
                target = self.camp_dest
                self.camping = False
                self.camped_night = False
                self.camp_dest = None
                if self.goal_reached:
                    if self.route:
                        self.final_goal = [int(self.route[-1][0]), int(self.route[-1][1])]
                        self.route_label = "营地"
                    self._log_event("dawn", "天亮，留在营地（已到过终点）")
                elif target:
                    self.replan_to(target, via_water=True)
                    self._log_event("dawn", "天亮，从营地继续前往终点")
            elif self.camping and self.hour > 18.5:
                self.camped_night = True
            elif (not self.camping) and self.dusk_soon() and (not self.water_detour) and (not (self.at_final_destination() and self.camp_here_ok())):
                self.start_camping()
        emerg = self.emergency_wake()
        if emerg:
            if self.resting or self.manual_rest:
                self._log_event("wake", "突发险情，结束休息并躲避", 3)
            self.resting = False
            self.rest_reason = None
            self.manual_rest = False
        elif (not self.manual_rest) and self.rest_reason == "manual":
            self.resting = False
            self.rest_reason = None
        if (not emerg) and (not self.collapsed) and (self.hour < 6 or self.hour > 18.5):
            self.resting = True
            self.rest_reason = "env"
            self.env_rest_reason = "night"
            self.env_rest_max = 0
        if (not emerg) and self.manual_rest and (not self.collapsed):
            self.resting = True
            self.rest_reason = "manual"
        if (not self.resting) and (not self.collapsed):
            cur = self.current_cell()
            if cur:
                i2 = cur[1] * self.N + cur[0]
                if self.rain_accum >= 50 and (self.river[i2] or self.lake[i2]):
                    self.ascend_route()
            self.avoid_local_hazard()
            hard, soft, rs, rmax = self.env_condition()
            if hard or (soft and self.env_rest_count < rmax):
                if (not hard) and (not self.water_detour) and (self.camping or self.dusk_soon()) and (not (self.at_final_destination() and self.camp_here_ok())):
                    self.start_camping()
                else:
                    self.resting = True
                    self.rest_reason = "env"
                    self.env_rest_reason = rs
                    self.env_rest_max = rmax
            # Severe hypoxia is uncomfortable enough to stop before this step.
            # Mild hypoxia (75-84) continues at reduced speed; see env_condition
            # and speed_factor for the graded slow-walk policy.
            if (not self.resting) and (not self.beast_threat()) and (not self.volcano_event) and self.spo2 < self.spo2_rest_threshold():
                if (not self.water_detour) and (self.camping or self.dusk_soon()) and (not (self.at_final_destination() and self.camp_here_ok())):
                    self.start_camping()
                else:
                    self.resting = True
                    self.rest_reason = "spo2"
        if self.resting:
            reason = self.rest_reason
            self.resting = False
            self.rest_reason = None
            self.hour = (self.hour + minutes / 60.0) % 24
            self.elapsed_min += int(minutes)
            self.battery = max(0.0, self.battery - 1.2)
            if reason == "spo2":
                self.spo2_rest_count += 1
                if self.rest_guaranteed:
                    self.spo2 = min(100.0, max(self.spo2 + float(self.arng.uniform(10, 20)), 85.0))
                    self.rest_guaranteed = False
                    helped = True
                else:
                    helped = self.arng.random() < 0.75
                if helped:
                    self.spo2 = min(100.0, self.spo2 + float(self.arng.uniform(0.5, 2.5)))
                else:
                    self.spo2 = max(55.0, self.spo2 - float(self.arng.uniform(0.0, 0.8)))
                if self.spo2 >= 85.0:
                    self.spo2_rest_floor = 75.0
                    self.spo2_rest_count = 0
                    self.maybe_resume()
                elif self.spo2_rest_count >= 2:
                    self.spo2_rest_count = 0
                    self.descend_route()
                else:
                    self.resting = True
                    self.rest_reason = "spo2"
            else:
                if reason != "manual":
                    self.env_rest_count += 1
                    if self.env_rest_reason == "slippery":
                        self.slippery_cooldown = 120
            self.fatigue = max(0.0, self.fatigue - 4.0)
            self.hr = max(70.0, self.hr - 8.0)
            self.body_temp += (36.8 - self.body_temp) * 0.1
            cur2 = self.current_cell()
            if cur2:
                x2, y2 = cur2
                w2 = (self.river | self.lake | self.sea).reshape(self.N, self.N)
                if w2[max(0, y2 - 2):y2 + 3, max(0, x2 - 2):x2 + 3].any():
                    self.hydration = min(100.0, self.hydration + 8.0)
                if any(abs(p["x"] - x2) <= 2 and abs(p["y"] - y2) <= 2 for p in self.food_points):
                    self.energy = min(100.0, self.energy + 3.0)
                else:
                    self.energy = min(100.0, self.energy + 2.0)
            self.update_beasts()
            self.update_events()
            self.solar_charge()
            if self.volcano_event:
                self.maybe_flee_volcano()
            if self.emergency_wake():
                self.resting = False
                self.rest_reason = None
                self.manual_rest = False
                return
            if reason == "manual":
                self.resting = True
                self.rest_reason = "manual"
            elif reason != "spo2":
                self.maybe_env_rest()
            return
        cur0 = self.current_cell()
        mult = 1.0
        if cur0:
            mult, _sr = self.speed_factor(cur0[1] * self.N + cur0[0])
        if self.beast_threat():
            mult = max(mult, 2.0)
        move_steps = max(1, int(round(int(steps) * mult)))
        self.pos = min(len(self.route) - 1, self.pos + move_steps)
        self._check_goal_arrival()
        self.hour = (self.hour + minutes / 60.0) % 24
        self.elapsed_min += int(minutes)
        self.battery = max(0.0, self.battery - 1.2)
        self.update_beasts()
        self.update_vitals()
        self.update_events()
        self.solar_charge()
        self.maybe_flee_volcano()
        self.maybe_resume()
        if not self.collapsed:
            if (not self.beast_threat()) and (not self.volcano_event) and self.spo2 < self.spo2_rest_threshold():
                if (not self.water_detour) and (self.camping or self.dusk_soon()) and (not (self.at_final_destination() and self.camp_here_ok())):
                    self.start_camping()
                else:
                    self.resting = True
                    self.rest_reason = "spo2"
            else:
                self.maybe_env_rest()
                if not self.resting:
                    self.env_rest_count = 0

    def spo2_rest_threshold(self):
        """下降途中下撤本身就是恢复手段，阈值降到 72%；否则 75% 才短休息。"""
        return 72.0 if self.descending else self.spo2_rest_floor

    def current_cell(self):
        if not self.route:
            return None
        x, y = self.route[self.pos]
        return int(x), int(y)

    def env_state(self, accumulate_rain=True, record=True):
        if not self.route:
            return {"error": "no route"}
        x, y = self.route[self.pos]
        i = int(y) * self.N + int(x)
        h = float(self.height[i])
        T = float(self.temp[i]) + 0.5 * float(self.diurnal[i]) * math.cos(2 * math.pi * (self.hour - 14) / 24) - self.cold_mag
        rh = float(np.clip(100 - 65 * self.dryness[i], 10, 100))
        P = float(self.mslp[i]) + 0.6 * math.cos(2 * math.pi * (self.hour - 10) / 24)
        w = float(self.wind_speed[i]) * self.wind_var
        rr = self.rain_rate()
        if accumulate_rain:
            self.rain_accum += rr * 10 / 60.0
        day = 6 <= self.hour <= 18
        alt = math.sin(math.pi * (self.hour - 6) / 12) if day else 0.0
        light = 900 * alt
        uv = 8 * alt ** 1.2
        # 体感温度
        feels = T
        if T < 10 and w > 2:
            feels = T - 1.2 * w
        elif T > 27 and rh > 55:
            feels = T + 0.12 * (rh - 55) + 1.0
        alerts = []
        def add(level, name, msg):
            alerts.append({"level": level, "name": name, "msg": msg})
        # SOS is a 救援分支 and must be first in the alert order. Collapse is
        # the most serious case; manual SOS is next; fall-auto SOS follows.
        if self.collapsed:
            add(4, "已倒下", self.collapsed["cause"] + " · " + self.collapsed["detail"] + " · 自动 SOS")
        if self.manual_sos:
            add(4, "SOS", "云端/手动触发 SOS")
        if self.sos and not self.collapsed:
            add(4, "跌倒后失能", "自动 SOS 已触发，等待救援")
        # 基础气象读数只记录，以下为动态险情触发后的分级提示
        if rr >= 20:
            add(3 if rr >= 35 else 2, "暴雨", "雨强 %.0f mm/h" % rr)
        if self.rain_accum >= 50 and (self.river[i] or self.lake[i]):
            add(4 if self.rain_accum >= 80 else 3, "山洪风险", "河道/低洼，累计降雨 %.0f mm" % self.rain_accum)
        if float(self.hazard_risk[i]) > 40 and self.rain_accum > 30:
            add(4 if (float(self.hazard_risk[i]) > 70 and self.rain_accum > 60) else 3,
                "地质灾害风险", "易发区，累计降雨 %.0f mm" % self.rain_accum)
        if w >= 8:
            add(2 if w >= 10.8 else 1, "大风", "%.0f m/s" % w)
        extreme_cold2 = (w >= 12 and T <= 5) or (feels <= -20) or (self.cold_mag >= 8 and T <= 0)
        if extreme_cold2:
            add(3 if self.body_temp < 36.0 else 2, "极端寒冷", "体感 %.0f ℃ · 风 %.0f m/s" % (feels, w))
        if self.cold_ttl > 0:
            add(2, "急剧降温", "气温骤降 %.0f ℃" % self.cold_mag)
        if feels >= 33:
            add(4 if feels >= 36 else 3, "中暑风险", "体感 %.0f ℃" % feels)
        if self.spo2 < 90:
            add(3 if self.spo2 < 82 else 2, "低氧/高反", "血氧 %.0f%% · 海拔 %.0f m" % (self.spo2, h))
        elif h >= 3500:
            add(2, "高海拔", "海拔 %.0f m，注意高原反应" % h)
        if self.body_temp < 35.8:
            add(4 if self.body_temp < 35.0 else 3, "体温过低", "%.1f ℃ · 体感 %.0f ℃" % (self.body_temp, feels))
        if self.body_temp > 38.5:
            add(4 if self.body_temp > 39.5 else 3, "体温过高", "%.1f ℃" % self.body_temp)
        if self.hr > 150:
            add(3 if self.hr > 170 else 2, "心率过高", "%d bpm" % self.hr)
        if self.fall_ttl > 0:
            add(3, "跌倒", "检测到剧烈跌倒，请确认状态")
        if self.w_battery < 15:
            add(1, "穿戴低电量", "%.0f%%" % self.w_battery)
        if self.hydration < 40:
            add(4 if self.hydration < 10 else (3 if self.hydration < 20 else (2 if self.hydration < 30 else 1)),
                "脱水", "体内水分 %.0f%% · 请补水" % self.hydration)
        if self.energy < 20:
            add(3 if self.energy < 10 else 2, "能量不足", "能量 %.0f%%，需要进食/休息" % self.energy)
        if self.fatigue > 75:
            add(3 if self.fatigue > 90 else 2, "疲劳", "疲劳度 %.0f%%" % self.fatigue)
        if self.battery < 15:
            add(1, "低电量", "环境站 %.0f%%" % self.battery)
        seen_beasts = [b for b in self.beasts if b["seen"]]
        if seen_beasts:
            an = min(seen_beasts, key=lambda b: b["distance_m"])
            dist = an["distance_m"]
            if dist <= 600:
                if an["danger"] >= 3 and dist < 80:
                    lvl = 4
                elif an["danger"] >= 3 and dist < 180:
                    lvl = 3
                elif an["danger"] >= 3 and dist < 320:
                    lvl = 2
                else:
                    lvl = 1
                add(lvl, "猛兽逼近", "%s · 约 %d m · 基站识别（附近 %d 只）" % (an["name"], dist, len(seen_beasts)))
        wh = self.weather_hazards
        if "雷暴" in wh:
            if self.efield >= 9:
                add(3, "雷击风险", "电场 %.1f kV/m，远离山顶/孤立物" % self.efield)
            elif self.efield >= 6:
                add(2, "雷击风险", "电场 %.1f kV/m" % self.efield)
            if self.lightning:
                add(4 if self.lightning["distance_m"] < 500 else 3, "落雷",
                    "约 %d m 处落雷" % self.lightning["distance_m"])
        if "雪崩" in wh:
            if self.snow_depth > 5 and 22 < float(self.slope[i]) < 48:
                add(1, "雪崩风险", "积雪 %d cm" % self.snow_depth)
            if self.avalanche:
                add(4 if self.avalanche["distance_m"] < 100 else 3, "雪崩",
                    "约 %d m，积雪 %d cm" % (self.avalanche["distance_m"], self.avalanche["snow_depth"]))
        if self.volcano_event:
            ev = self.volcano_event
            add(3, "火山活动", "SO₂ %.2f ppm · CO₂ %d ppm · 约 %d m" % (ev["so2"], ev["co2"], ev["distance_m"]))
        if self.quake:
            mag = self.quake["mag"]
            add(4 if mag >= 7 else (3 if mag >= 5.5 else (2 if mag >= 4.5 else 1)), "地震", "震级 %.1f" % mag)
        if self.visibility < 1000:
            lv = 4 if self.visibility < 30 else (3 if self.visibility < 300 else 2)
            add(lv, "沙尘暴" if self.dust else "浓雾", "能见度 %d m" % self.visibility)
        if float(self.slope[i]) > 10 and (rr > 2 or self.snow_depth > 2):
            add(2, "路滑", "坡陡 + 湿滑")
        max_level = max([a["level"] for a in alerts], default=0)
        if max_level >= 3:
            alerts.append({"level": 0, "name": "避险规则", "msg": "避开谷地，走高处/山脊，勿靠近河谷"})
        if record:
            self._record_history(x, y)
            self._record_alert_events(alerts)
        return {
            "x": int(x), "y": int(y), "pos": self.pos, "total": len(self.route),
            "hour": round(self.hour, 2), "elapsed_min": self.elapsed_min,
            "temp": round(T, 1), "humidity": round(rh), "pressure": round(P, 1),
            "wind": round(w, 1), "rain_rate": round(rr, 1), "rain_accum": round(self.rain_accum, 1),
            "light": round(light), "uv": round(uv, 1), "feels": round(feels, 1),
            "elev": round(h), "battery": round(self.battery, 1),
            "slope": round(float(self.slope[i])), "hazard_risk": int(self.hazard_risk[i]),
            "alerts": alerts,
            "max_level": max_level,
            "beasts": seen_beasts,
            "beast": (min(seen_beasts, key=lambda b: b["distance_m"]) if seen_beasts else None),
            "route_version": self.route_version,
            "route": self.route,
            "route_stats": self._stats(self.route[self.pos:]),
            "waiting": self.waiting,
            "resting": self.resting,
            "rest_reason": (self.env_rest_reason if self.rest_reason == "env" else self.rest_reason),
            "descending": self.descending,
            "slow_walk": self.slow_walk,
            "speed": round(self.speed_factor(i)[0], 2),
            "speed_reasons": self.speed_factor(i)[1],
            "solar": self.solar,
            "camping": self.camping,
            "camped_night": self.camped_night,
            "instruction": self.make_instruction(),
            "emergency": self.emergency_wake(),
            "water_detour": self.water_detour,
            "final_goal": self.final_goal,
            "fog_level": self.fog_level(),
            "fog_name": ["晴", "薄雾", "雾/沙尘", "浓雾", "强浓雾", "不可见"][self.fog_level()],
            "hazard_points_count": len(self.data.get("hazard_points", [])),
            "settlements_count": len(self.data.get("settlements", [])),
            "preset_id": self.meta.get("preset_id"),
            "seed": self.meta.get("seed"),
            "collapsed": self.collapsed,
            "efield": round(self.efield, 1), "snow_depth": round(self.snow_depth, 1),
            "snowfall": round(self.snowfall, 1),
            "so2": self.so2, "co2": round(self.co2), "visibility": self.visibility,
            "haze": ("dust" if self.dust else ("snow" if (self.snowfall > 0 and self.visibility < 1000)
                      else ("fog" if self.visibility < 1000 else ""))),
            "earthquake": self.quake, "lightning": self.lightning, "avalanche": self.avalanche,
            "volcano": self.volcano_event,
            "manual_sos": self.manual_sos,
            "wearable": {"hr": int(round(self.hr)), "spo2": int(round(self.spo2)),
                         "body_temp": round(self.body_temp, 1), "steps": int(self.steps),
                         "battery": round(self.w_battery, 1), "fall": self.fall_ttl > 0,
                         "hydration": int(round(self.hydration)), "energy": int(round(self.energy)),
                         "fatigue": int(round(self.fatigue)), "sos": (self.sos or self.manual_sos)},
        }
