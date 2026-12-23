"""环境、天气、体感与规则条件（Runtime 的规则判断层）。"""

import math
import time

import numpy as np

import worldgen

class RuntimeEnvMixin:
    """环境、天气、体感与规则条件（Runtime 的规则判断层）。"""

    def solar_charge(self):
        """白天晴天时，太阳能充电宝给环境站/穿戴充电。"""
        rr = self.rain_rate()
        if 6.0 < self.hour < 18.0 and rr == 0 and self.visibility > 2000 and self.snowfall <= 0:
            s = math.sin(math.pi * (self.hour - 6.0) / 12.0)
            self.battery = min(100.0, self.battery + 5.0 * s)
            self.w_battery = min(100.0, self.w_battery + 6.0 * s)
            self.solar = round(s, 2)
        else:
            self.solar = 0.0

    def speed_factor(self, i):
        sl = float(self.slope[i]); w = float(self.wind_speed[i]) * self.wind_var
        rr = self.rain_rate()
        mult = 1.0; reasons = []
        if self.slow_walk:
            mult *= 0.5; reasons.append("能见度")
        if self.fatigue >= 85:
            mult *= 0.4; reasons.append("疲劳")
        elif self.fatigue >= 60:
            mult *= 0.65; reasons.append("疲劳")
        if self.energy < 15:
            mult *= 0.5; reasons.append("能量")
        elif self.energy < 30:
            mult *= 0.75; reasons.append("能量")
        if self.hydration < 25:
            mult *= 0.5; reasons.append("脱水")
        elif self.hydration < 40:
            mult *= 0.75; reasons.append("脱水")
        if sl > 10 and (rr > 2 or self.snow_depth > 2):
            mult *= 0.6; reasons.append("路滑")
        if w >= 10.8:
            mult *= 0.5; reasons.append("大风")
        elif w >= 8:
            mult *= 0.75; reasons.append("大风")
        if sl > 40:
            mult *= 0.5; reasons.append("陡坡")
        elif sl > 25:
            mult *= 0.7; reasons.append("陡坡")
        if self.snow_depth > 30:
            mult *= 0.6; reasons.append("积雪")
        if self.descending:
            mult *= 0.7; reasons.append("下撤")
        h = float(self.height[i])
        if h >= 3000 and self.spo2 < 80:
            mult *= 0.45; reasons.append("高反慢行")
        elif h >= 3000 and self.spo2 < 85:
            mult *= 0.7; reasons.append("血氧")
        b = int(self.biome[i])
        if b == 8:
            mult *= 0.6; reasons.append("湿地")
        elif b == 5:
            mult *= 0.75; reasons.append("沙地")
        return max(0.2, mult), reasons

    def fog_level(self):
        v = self.visibility
        if v > 5000:
            return 0
        if v > 1000:
            return 1
        if v > 300:
            return 2
        if v > 100:
            return 3
        if v > 30:
            return 4
        return 5

    def env_condition(self):
        """返回 (hard, soft, 原因, 最多休息步数)。hard=必须停，soft=可休息但最多 N 步。"""
        cur = self.current_cell()
        if cur is None:
            return False, False, None, 0
        if self.emergency_wake():
            return False, False, None, 0
        x, y = cur
        i = int(y) * self.N + int(x)
        sl = float(self.slope[i])
        w = float(self.wind_speed[i]) * self.wind_var
        rr = self.rain_rate()
        # 强制
        if self.visibility < 30:
            return True, False, "visibility", 0
        if self.visibility < 300:
            if self.slow_walk:
                return False, False, None, 0
            return False, True, "visibility", 6
        if self.hour < 6 or self.hour > 18.5:
            return True, False, "night", 0
        if self.storm_risk:
            return True, False, "thunder", 0
        if self.rain_rest:
            return True, False, "rain", 0
        if self.avalanche:
            return True, False, "avalanche", 0
        if self.quake:
            return True, False, "quake", 0
        # 有限休息（猛兽威胁 / 火山气体时全部忽略，先撤）
        if self.beast_threat() or self.volcano_event:
            return False, False, None, 0
        if w >= 10.8:
            return False, True, "wind", 3
        if sl > 10 and (rr > 2 or self.snow_depth > 2) and self.slippery_cooldown <= 0:
            return False, True, "slippery", 1
        if self.fatigue >= 75:
            return False, True, "fatigue", 3
        if self.hr > 150:
            return False, True, "hr", 3
        if self.feels >= 33:
            return False, True, "heat", 6
        if self.hydration < 30:
            return False, True, "dehydration", 3
        if self.energy < 20:
            return False, True, "energy", 3
        return False, False, None, 0

    def maybe_env_rest(self):
        hard, soft, reason, rmax = self.env_condition()
        if hard:
            self.resting = True
            self.rest_reason = "env"
            self.env_rest_reason = reason
            self.env_rest_max = rmax
            return
        if soft and (self.camping or self.dusk_soon()):
            self.start_camping()
            return
        if soft and self.env_rest_count < rmax:
            self.resting = True
            self.rest_reason = "env"
            self.env_rest_reason = reason
            self.env_rest_max = rmax
            return
        if soft and reason == "visibility" and self.env_rest_count >= rmax:
            self.slow_walk = True

    def update_cold(self):
        self.wind_var = 0.72 + 0.56 * float(self.arng.random())
        wh = self.weather_hazards
        if self.cold_ttl > 0:
            self.cold_ttl -= 1
            if self.cold_ttl == 0:
                self.cold_mag = 0.0
            return
        if any(k in wh for k in ("寒潮", "极寒", "暴雪", "寒夜")) and self.arng.random() < 0.02:
            self.cold_ttl = int(self.arng.integers(6, 18))
            self.cold_mag = float(self.arng.uniform(8, 16))

    def update_events(self):
        self.update_cold()
        cur = self.current_cell()
        if cur is None:
            return
        x, y = cur
        i = int(y) * self.N + int(x)
        sl = float(self.slope[i])
        rr = self.rain_rate()
        T = float(self.temp[i]) + 0.5 * float(self.diurnal[i]) * math.cos(2 * math.pi * (self.hour - 14) / 24) - self.cold_mag
        w = float(self.wind_speed[i]) * self.wind_var; dry = float(self.dryness[i])
        wh = self.weather_hazards
        # 大气电场（雷暴时升高）
        exposed = float(np.clip((sl - 10) / 30.0, 0, 1))
        if "雷暴" in wh:
            self.efield = float(np.clip(0.6 + 9.0 * (rr / 40.0) + 3.0 * exposed + float(self.arng.normal(0, 0.4)), 0, 15))
        else:
            self.efield = 0.5
        self.lightning = None
        if "雷暴" in wh and self.efield > 6 and self.arng.random() < 0.04 + 0.12 * max(0.0, self.efield - 6) / 8:
            self.lightning = {"distance_m": int(self.arng.integers(30, 2500)), "efield": round(self.efield, 1)}
        # 积雪（雪崩）
        if "雪崩" in wh:
            if T < 2.0:
                self.snow_depth = min(200.0, self.snow_depth + 0.4 + rr * 0.15)
            elif T > 6.0:
                self.snow_depth = max(0.0, self.snow_depth - 0.8)
        else:
            self.snow_depth = 0.0
        self.snowfall = rr if (T < 2.0 and rr > 0) else 0.0
        self.avalanche = None
        if ("雪崩" in wh) and self.snow_depth > 15 and 22 < sl < 48 and self.arng.random() < 0.02:
            self.avalanche = {"distance_m": int(self.arng.integers(30, 400)), "snow_depth": int(self.snow_depth)}
        # 火山气体
        self.volcano_event = None
        if self.volcanic:
            if self.arng.random() < 0.02:
                self.so2 = round(float(self.arng.uniform(0.5, 6.0)), 2)
                self.co2 = int(self.arng.integers(800, 4000))
                self.volcano_event = {"so2": self.so2, "co2": self.co2,
                                      "distance_m": int(self.arng.integers(250, 2600))}
            else:
                self.so2 = round(max(0.02, self.so2 * 0.5), 2)
                self.co2 = 420 + int(self.arng.normal(0, 30))
        # 地震
        self.quake = None
        if self.arng.random() < 0.008:
            self.quake = {"mag": round(float(self.arng.uniform(3.5, 7.2)), 1)}
        # 能见度：雨、沙尘、浓雾
        vis = 20000.0
        if rr > 0:
            vis = min(vis, 20000.0 / (1 + rr * 0.6))
        if self.visibility >= 300:
            self.slow_walk = False
        self.solar = 0.0
        if (("沙暴" in wh) or ("沙尘暴" in wh)) and dry > 0.6 and w > 5:
            vis = min(vis, 1200.0 * math.exp(-0.9 * max(0.0, w - 4.0)))
        if (1 - dry) > 0.85 and w < 1.5:
            vis = min(vis, 300.0)
        self.visibility = round(vis)
        self.dust = bool((("沙暴" in wh) or ("沙尘暴" in wh)) and vis < 1000 and dry > 0.6)
        if self.efield >= 9:
            self.storm_risk = True
        elif self.efield < 6:
            self.storm_risk = False
        if rr >= 20:
            self.rain_rest = True
        elif rr < 5:
            self.rain_rest = False
        if rr == 0:
            self.rain_accum = max(0.0, self.rain_accum - 3.0)
        self.check_collapse()

    def update_vitals(self):
        cur = self.current_cell()
        if cur is None:
            return
        x, y = cur
        i = int(y) * self.N + int(x)
        h = float(self.height[i]); sl = float(self.slope[i])
        T = float(self.temp[i]) + 0.5 * float(self.diurnal[i]) * math.cos(2 * math.pi * (self.hour - 14) / 24) - self.cold_mag
        w = float(self.wind_speed[i]) * self.wind_var
        rh = float(np.clip(100 - 65 * self.dryness[i], 10, 100))
        feels = T
        if T < 10 and w > 2:
            feels = T - 1.2 * w
        elif T > 27 and rh > 55:
            feels = T + 0.12 * (rh - 55) + 1.0
        self.feels = feels
        self.steps += 650
        stress = 35 if any(b["distance_m"] < 150 for b in self.beasts) else 0
        target = 78 + min(50, sl * 1.2) + stress
        if feels >= 33:
            target += 15
        if feels <= 5:
            target += 10
        target += float(self.arng.normal(0, 4))
        self.hr = float(np.clip(0.6 * self.hr + 0.4 * target, 45, 190))
        # 血氧：随海拔与行走时间逐步下降（不是随机跳变）
        if h < 2000:
            self.spo2 += 1.6
        else:
            alt_trend = max(0.0, (h - 2000.0) / 1000.0)
            drop = (0.25 + alt_trend * 0.6) * self.spo2_sens + float(self.arng.normal(0, 0.8))
            slow_hypoxia = (self.spo2 < 80 and h >= 3000)
            if slow_hypoxia:
                # Slow high-altitude walking: less hypoxic load than normal pace,
                # but still not a substitute for descending or resting.
                drop *= 0.55
            self.spo2 -= drop
            if slow_hypoxia:
                self.spo2 += self.slow_walk_spo2_recovery(h)
        if self.descending:
            if self.arng.random() < 0.55:
                self.spo2 += float(self.arng.uniform(0.5, 2.5))
            else:
                self.spo2 -= float(self.arng.uniform(0.0, 0.8))
        self.spo2 = float(np.clip(self.spo2, 55, 100))
        extreme_cold = (w >= 12 and T <= 5) or (feels <= -20) or (self.cold_mag >= 8 and T <= 0)
        if extreme_cold:
            self.body_temp -= 0.10 + min(0.12, self.cold_mag * 0.01)
        elif feels >= 33:
            self.body_temp += 0.12
        else:
            self.body_temp += (36.8 - self.body_temp) * 0.15
        self.body_temp = float(np.clip(self.body_temp, 33, 41))
        # 水分：靠近水源可补给，否则持续消耗
        water2 = (self.river | self.lake | self.sea).reshape(self.N, self.N)
        y0, y1 = max(0, y - 2), min(self.N, y + 3)
        x0, x1 = max(0, x - 2), min(self.N, x + 3)
        near_w = bool(water2[y0:y1, x0:x1].any())
        if self.camping:
            self.hydration = 100.0
        else:
            hloss = 1.0 + (0.8 if feels >= 28 else 0.0) + (0.4 if sl > 20 else 0.0)
            self.hydration = float(np.clip(self.hydration + (8.0 if near_w else -hloss), 0, 100))
        # 能量：靠近食物点可补给
        near_f = any(abs(p["x"] - x) <= 2 and abs(p["y"] - y) <= 2 for p in self.food_points)
        self.energy = float(np.clip(self.energy + (3.0 if near_f else -0.7), 0, 100))
        # 疲劳
        self.fatigue = float(np.clip(self.fatigue + 0.8 + (sl / 30.0) * 0.8 + (0.5 if stress else 0.0), 0, 100))
        # 跌倒 / 失能
        if self.fall_ttl > 0:
            self.fall_streak += 1
        else:
            self.fall_streak = 0
        self.fall_ttl = max(0, self.fall_ttl - 1)
        pfall = 0.0005 + (0.0015 if sl > 30 else 0.0) + (0.003 if sl > 40 else 0.0) + (0.002 if self.fatigue > 75 else 0.0)
        if self.arng.random() < pfall:
            self.fall_ttl = 6
            self.fall_streak += 1
        if self.fall_streak >= 3:
            self.sos = True
        self.w_battery = max(0.0, self.w_battery - 0.8)

    def slow_walk_spo2_recovery(self, h):
        """Timed micro-recovery during high-altitude slow walking.

        It is deliberately probabilistic and small: the slow-walk path still
        loses oxygen overall at very high altitude, but no longer drops every
        single step. Descending keeps its own stronger recovery path.
        """
        if h < 3000 or self.spo2 >= 80 or self.descending:
            return 0.0
        prob = 0.35 if h < 4500 else 0.25
        if self.arng.random() < prob:
            return float(self.arng.uniform(0.5, 1.5))
        return 0.0

    def rain_rate(self):
        if self.rain_timeline.size == 0:
            return 0.0
        return float(self.rain_timeline[self.elapsed_min % self.rain_timeline.size])
