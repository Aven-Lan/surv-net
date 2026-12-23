"""事件与历史样本记录（Runtime 的历史层）。"""

import math
import time

import numpy as np

import worldgen

class RuntimeHistoryMixin:
    """事件与历史样本记录（Runtime 的历史层）。"""

    def _log_event(self, kind, msg, level=1):
        event = {"t": int(self.elapsed_min), "hour": round(self.hour, 2),
                 "type": kind, "level": int(level), "msg": msg}
        self.events.append(event)
        if len(self.events) > 300:
            self.events = self.events[-300:]
        if self.store:
            try:
                self.store.add_event(self.run_id, event)
            except Exception as e:
                print("history store add_event failed:", e, flush=True)

    def _record_history(self, x, y):
        """生成一条时序样本；同时写入内存和本地 SQLite 历史库。"""
        if self.history and self.history[-1]["t"] == self.elapsed_min:
            return
        n = self.N
        i = int(y) * n + int(x)
        T = (float(self.temp[i]) + 0.5 * float(self.diurnal[i]) * math.cos(2 * math.pi * (self.hour - 14) / 24)
             - self.cold_mag)
        rh = float(np.clip(100 - 65 * self.dryness[i], 10, 100))
        P = float(self.mslp[i]) + 0.6 * math.cos(2 * math.pi * (self.hour - 10) / 24)
        w = float(self.wind_speed[i]) * self.wind_var
        self.history.append({
            "ts_ms": int(time.time() * 1000),
            "t": int(self.elapsed_min), "hour": round(self.hour, 2),
            "hr": round(self.hr, 1), "spo2": round(self.spo2, 1),
            "body_temp": round(self.body_temp, 1), "hydration": round(self.hydration, 1),
            "energy": round(self.energy, 1), "fatigue": round(self.fatigue, 1),
            "rain_rate": round(self.rain_rate(), 1), "temp": round(T, 1),
            "visibility": int(self.visibility), "elev": int(self.height[i]),
            "humidity": round(rh), "pressure": round(P, 1), "wind": round(w, 1),
            "battery": round(self.battery, 1), "steps": int(self.steps),
            "w_battery": round(self.w_battery, 1), "hazard_risk": int(self.hazard_risk[i]),
            "camping": 1 if self.camping else 0, "resting": 1 if self.resting else 0,
        })
        if len(self.history) > 720:
            self.history = self.history[-720:]
        if self.store:
            try:
                self.store.add_sample(self.run_id, self.history[-1])
            except Exception as e:
                print("history store add_sample failed:", e, flush=True)

    def _record_alert_events(self, alerts):
        current = set()
        for a in alerts:
            lvl = int(a.get("level", 0))
            if lvl < 1:
                continue
            key = a.get("name", "") + "|" + str(lvl)
            current.add(key)
            if key not in self._seen_alert_keys:
                self._log_event("alert", a.get("name", "") + " — " + a.get("msg", ""), lvl)
        self._seen_alert_keys = current
