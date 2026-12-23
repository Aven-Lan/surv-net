"""紧急唤醒、指令生成、倒下判断（Runtime 的风险策略层）。"""

import math
import time

import numpy as np

import worldgen

class RuntimeRiskMixin:
    """紧急唤醒、指令生成、倒下判断（Runtime 的风险策略层）。"""

    def emergency_wake(self):
        """休息中遇到需要立刻躲避的突发情况。"""
        cur = self.current_cell()
        if cur is None:
            return False
        x, y = cur
        i = int(y) * self.N + int(x)
        if self.beast_threat() or self.volcano_event or self.elapsed_min < self.volcano_evac_until:
            return True
        if self.water_detour and self.hydration < 60:
            return True
        w2 = self.river | self.lake | self.sea
        if self.rain_accum >= 50 and bool(w2[i]):
            return True
        if float(self.hazard_risk[i]) > 70 and not self.at_final_destination():
            return True
        return False

    def make_instruction(self):
        """生成“现在做什么 / 为什么 / 注意”三页指令，优先级与策略层一致。"""
        cur = self.current_cell()
        if cur is None:
            return None
        rem = self._stats(self.route[self.pos:]) if self.route else {}
        dist_m = int(round(rem.get("dist_km", 0.0) * 1000))
        mins = int(rem.get("time_min", 0))
        nxt = self.route[min(len(self.route) - 1, self.pos + 1)] if self.route else cur
        heading, bear = self._heading(nxt[0] - cur[0], nxt[1] - cur[1])
        action = "沿路线前进"; target = getattr(self, "route_label", None) or "目标"; icon = "🧭"; level = 1
        op = "continue"
        reasons = []
        seen = [b for b in self.beasts if b["seen"] and b["distance_m"] <= 600]
        if self.collapsed:
            action, target, icon, level = "已倒下，等待救援", "SOS", "🆘", 4; op = "sos"
            heading = "—"
            reasons.append(self.collapsed["cause"] + " · " + self.collapsed["detail"])
        elif self.sos or self.manual_sos:
            action, target, icon, level = "已触发 SOS，原地等待救援", "SOS", "🆘", 4; op = "sos"
            heading = "—"
            if self.manual_sos:
                reasons.append("手动/云端触发 SOS")
            if self.sos:
                reasons.append("自动 SOS：跌倒后未能起身")
        elif seen:
            b = min(seen, key=lambda x: x["distance_m"])
            heading, bear = self._heading(cur[0] - b["x"], cur[1] - b["y"])
            action, target, icon, level = "立刻离开猛兽", "安全方向", "🐻", 4; op = "evade_beast"
            reasons.append("%s 距约 %d m" % (b["name"], b["distance_m"]))
        elif self.volcano_event:
            action, target, icon, level = "向上风高处撤离（火山气体）", "上风高处", "🌋", 4; op = "evade_volcano"
            ev = self.volcano_event
            reasons.append("SO₂ %.2f ppm · CO₂ %d ppm" % (ev.get("so2", 0), ev.get("co2", 0)))
        elif self.descending:
            action, target, icon, level = "下撤到更低海拔", "低海拔", "⬇", 3; op = "descend"
            reasons.append("血氧 %.0f%% 未恢复" % self.spo2)
        elif self.waiting:
            action, target, icon, level = "原地等待，等猛兽离开", "安全点", "⏳", 2; op = "wait"
            heading = "—"
        elif self.resting:
            rmap = {"spo2": "血氧偏低", "visibility": "能见度太低", "wind": "风太大", "slippery": "路太滑",
                    "night": "天黑了", "thunder": "雷暴", "rain": "暴雨", "avalanche": "雪崩",
                    "quake": "地震", "fatigue": "疲劳", "hr": "心率过高", "heat": "高温",
                    "dehydration": "脱水", "energy": "能量不足"}
            rn = rmap.get(self.rest_reason if self.rest_reason == "spo2" else self.env_rest_reason, "身体原因")
            action, target, icon, level = "原地休息（%s）" % rn, "休息", "⏸", 2; op = "rest"
            heading = "—"
        elif self.at_final_destination():
            action, target, icon, level = "已到达终点", "终点", "🏁", 1; op = "arrived"
            heading = "—"
        elif self.camping and self.route and self.pos >= len(self.route) - 1:
            action, target, icon, level = "已到达营地", "营地", "⛺", 1; op = "camped"
            heading = "—"
        elif self.camping:
            action, target, icon, level = "前往扎营地", "营地", "⛺", 2; op = "route:camp"
        elif self.dusk_soon():
            action, target, icon, level = "天黑前找地方扎营", "营地", "⛺", 2; op = "route:camp"
        elif self.water_detour or self.hydration < self.water_trigger_threshold():
            action, target, icon, level = "去找水", "水源", "💧", 2; op = "route:water"
            reasons.append("水分 %.0f%%" % self.hydration)
        elif self.energy < 20:
            action, target, icon, level = "找食物/休息", "食物", "🍞", 2; op = "rest"
            reasons.append("能量 %.0f%%" % self.energy)
        if heading != "—" and "约" not in action:
            line2 = "向%s方向，约 %.0f m · 预计 %d 分钟" % (heading, dist_m, mins)
        else:
            line2 = "剩余 %.0f m · 预计 %d 分钟" % (dist_m, mins)
        if not reasons:
            reasons.append("水分 %d%% · 能量 %d%% · 血氧 %d%%" % (self.hydration, self.energy, self.spo2))
        cautions = [a["name"] + "：" + a["msg"] for a in []]
        alerts = []
        if self.sos or self.manual_sos:
            alerts.append("SOS 已触发")
        if seen:
            alerts.append("猛兽在附近，保持距离")
        if self.hazard_risk[cur[1] * self.N + cur[0]] > 70:
            alerts.append("当前格地质灾害风险高")
        if not alerts:
            alerts.append("避开谷地，走高处/山脊")
        top = None
        # 用现有告警生成注意页
        try:
            st = self._alert_names()
            if st:
                alerts = st + alerts
        except Exception:
            pass
        pages = [
            {"title": "现在做什么", "lines": [action, line2, "目标：" + target]},
            {"title": "为什么", "lines": reasons},
            {"title": "注意", "lines": alerts},
        ]
        top_alert = alerts[0] if alerts else ""
        iid = "%s|%s|%d|%d|%s" % (action, heading, level, self.route_version, top_alert)
        return {"id": iid, "icon": icon, "action": action, "op": op, "heading": heading, "bearing": bear,
                "target": target, "distance_m": dist_m, "eta_min": mins, "level": level,
                "pages": pages}

    def _alert_names(self):
        return []

    def check_collapse(self):
        if self.collapsed:
            return
        cause = None; detail = ""
        if self.body_temp < 34.5:
            cause = "失温"; detail = "体温 %.1f ℃" % self.body_temp
        elif self.body_temp > 40.0:
            cause = "热射病"; detail = "体温 %.1f ℃" % self.body_temp
        elif self.hydration <= 5:
            cause = "严重脱水"; detail = "水分 %.0f%%" % self.hydration
        elif self.fatigue >= 98 and self.energy <= 3:
            cause = "力竭"; detail = "疲劳 %.0f%% / 能量 %.0f%%" % (self.fatigue, self.energy)
        elif self.spo2 < 70 and float(self.height[self.current_cell()[1] * self.N + self.current_cell()[0]]) >= 3500:
            if self.arng.random() < 0.30:
                cause = "高原反应"; detail = "血氧 %.0f%%" % self.spo2
            else:
                # 没倒下：立刻休息，这次休息一定恢复
                self.resting = True
                self.rest_reason = "spo2"
                self.rest_guaranteed = True
        elif any(b["seen"] and b["distance_m"] <= 30 for b in self.beasts):
            cause = "猛兽袭击"; detail = "猛兽逼近 30 m 内"
        elif self.sos and self.fall_ttl > 0:
            cause = "跌倒失能"; detail = "跌倒后未能起身"
        if cause:
            self.collapsed = {"cause": cause, "detail": detail, "at": self.elapsed_min}
            self.sos = True
