"""营地、取水、A* 路线与火山/山洪/下撤（Runtime 的空间决策层）。"""

import math
import time

import numpy as np

import worldgen

class RuntimeRouteMixin:
    """营地、取水、A* 路线与火山/山洪/下撤（Runtime 的空间决策层）。"""

    def avoid_local_hazard(self):
        """所在格处于高风险（滑坡/落石易发区）时，改道去附近低风险处。"""
        cur = self.current_cell()
        if cur is None:
            return
        n = self.N
        x, y = cur
        i = int(y) * n + int(x)
        if float(self.hazard_risk[i]) <= 70:
            return
        yy, xx = np.mgrid[0:n, 0:n]
        hz = self.hazard_risk.reshape(n, n)
        passable = (~(self.river | self.lake | self.sea).reshape(n, n)) & (self.slope.reshape(n, n) < 55)
        dd = np.hypot(xx - x, yy - y) * self.CELL
        cand = passable & (hz < 30) & (dd > 300) & (dd < 1200)
        if not cand.any():
            cand = passable & (hz < 40) & (dd < 1800)
        if not cand.any():
            return
        best = np.where(cand, dd, 1e9)
        k = int(np.argmin(best))
        gy, gx = divmod(k, n)
        self.replan_to((int(gx), int(gy)))

    def dusk_soon(self):
        return 16.5 <= self.hour < 18.5

    def camp_target(self):
        from worldgen import blur as _blur
        n = self.N
        cur = self.current_cell()
        if cur is None:
            return None
        sx, sy = cur
        water = (self.river | self.lake | self.sea).reshape(n, n)
        dist = np.full((n, n), 99, dtype=np.int16)
        dist[water] = 0
        curm = water.copy()
        for d in range(1, 29):
            nxt = curm.copy()
            for dy, dx in ((1,0),(-1,0),(0,1),(0,-1)):
                nxt |= np.roll(np.roll(curm, dy, 0), dx, 1)
            nxt &= ~(dist < d)
            dist[nxt] = d
            curm = nxt
        h2 = self.height.reshape(n, n)
        s2 = self.slope.reshape(n, n)
        fl2 = self.flood.reshape(n, n)
        hz2 = self.hazard_risk.reshape(n, n)
        cv2 = self.cover.reshape(n, n)
        ridge = h2 - _blur(h2, 8)
        rn = np.clip(ridge / (np.percentile(ridge, 95) + 1e-6), 0, 1)
        cand = (~water) & (s2 < 7) & (dist >= 3) & (dist <= 28) & (fl2 < 0.15) & (hz2 < 40)
        if not cand.any():
            return None
        score = np.where(cand,
            0.35 * rn + 0.22 * np.clip(1 - np.abs(dist - 12) / 16.0, 0, 1)
            + 0.14 * (1 - s2 / 14.0) + 0.12 * cv2 - 0.40 * hz2 / 100.0 - 0.40 * fl2, -9)
        yy, xx = np.mgrid[0:n, 0:n]
        d2 = np.hypot(yy - sy, xx - sx) * self.CELL
        sel = cand & (d2 > 300) & (d2 < 2500)
        m = np.where(sel, score, -9)
        i = int(np.argmax(m))
        gy, gx = divmod(i, n)
        return (int(gx), int(gy))

    def at_goal_cell(self):
        if not self.route or not self.final_goal:
            return False
        if self.pos < len(self.route) - 1:
            return False
        end = self.route[-1]
        return int(end[0]) == int(self.final_goal[0]) and int(end[1]) == int(self.final_goal[1])

    def at_final_destination(self):
        if self.collapsed or self.camping or self.waiting or self.descending:
            return False
        return self.at_goal_cell()

    def camp_here_ok(self):
        """当前格是否适合直接扎营（沿用营地硬性条件）。"""
        cur = self.current_cell()
        if cur is None:
            return False
        x, y = cur
        n = self.N
        i = int(y) * n + int(x)
        if float(self.slope[i]) >= 7.0 or float(self.flood[i]) >= 0.15 or float(self.hazard_risk[i]) >= 40:
            return False
        water = (self.river | self.lake | self.sea).reshape(n, n)
        r = 28
        y0, y1 = max(0, y - r), min(n, y + r + 1)
        x0, x1 = max(0, x - r), min(n, x + r + 1)
        sub = water[y0:y1, x0:x1]
        if not sub.any():
            return False
        ys, xs = np.nonzero(sub)
        dm = int(np.min(np.abs((xs + x0) - x) + np.abs((ys + y0) - y)))
        return 3 <= dm <= r

    def start_camping(self):
        if self.camping or not self.route or self.water_detour or (self.at_final_destination() and self.camp_here_ok()):
            return
        t = self.camp_target()
        if t is None:
            return
        self.camp_dest = list(self.final_goal) if getattr(self, 'final_goal', None) else list(self.route[-1])
        self.camping = True
        self.camped_night = False
        self.replan_to(t, via_water=True)
        self.hydration = 100.0
        self._log_event("camp", "天黑前前往营地过夜（营地水源充足）")

    def replan_to(self, target, via_water=False):
        """从当前脚下重规划到目标（自动绕开所有已识别野兽）。"""
        if not self.route or target is None:
            return
        cur = self.current_cell()
        if cur is None:
            return
        seen = [b for b in self.beasts if b["seen"]]
        circles = [(b["x"], b["y"], 16.0) for b in seen]
        path = self._path_with_water((int(cur[0]), int(cur[1])),
                                     (int(target[0]), int(target[1])),
                                     circles, via_water=via_water)
        if not path:
            return
        self.route = path
        self.pos = 0
        self.route_version += 1

    def flee_volcano(self):
        """火山气体：向上风方向 + 更高处撤离。"""
        if not self.route:
            return
        cur = self.current_cell()
        if cur is None:
            return
        self.volcano_evac_until = self.elapsed_min + 45
        n = self.N
        x, y = cur
        i = int(y) * n + int(x)
        th = math.radians(float(self.wind_dir[i]))   # 气象风向 = 来向
        upx = math.sin(th); upy = -math.cos(th)        # 上风方向（东、南）
        h2 = self.height.reshape(n, n)
        s2 = self.slope.reshape(n, n)
        w2 = (self.river | self.lake | self.sea).reshape(n, n)
        yy, xx = np.mgrid[0:n, 0:n]
        dd = np.hypot(xx - x, yy - y) * self.CELL
        cand = (~w2) & (s2 < 55) & (dd > 400) & (dd < 2200)
        if not cand.any():
            return
        vx = xx - x; vy = yy - y
        dist = np.hypot(vx, vy) + 1e-6
        align = (vx * upx + vy * upy) / dist
        gain = h2 - h2[y, x]
        score = np.where(cand, align * 1.0 + np.clip(gain / 200.0, -1, 1) * 0.65 - dd / 8000.0, -9)
        k = int(np.argmax(score))
        gy, gx = divmod(k, n)
        if score[gy, gx] <= -8:
            return
        self.replan_to((int(gx), int(gy)))

    def maybe_flee_volcano(self):
        if not self.volcano_event:
            return
        if self.elapsed_min - self.last_volcano_flee < 45:
            return
        self.last_volcano_flee = self.elapsed_min
        self.flee_volcano()

    def ascend_route(self):
        """山洪/洪水：往高处撤。"""
        if not self.route:
            return
        cur = self.current_cell()
        if cur is None:
            return
        n = self.N
        yy, xx = np.mgrid[0:n, 0:n]
        h2 = self.height.reshape(n, n)
        passable = (~(self.river | self.lake | self.sea).reshape(n, n)) & (self.slope.reshape(n, n) < 55)
        cur_h = float(h2[cur[1], cur[0]])
        dd = np.hypot(xx - cur[0], yy - cur[1]) * self.CELL
        cand = passable & (h2 > cur_h + 100) & (dd > 200) & (dd < 1500)
        if not cand.any():
            cand = passable & (h2 > cur_h + 50) & (dd < 2500)
        if not cand.any():
            return
        best = np.where(cand, dd, 1e9)
        k = int(np.argmin(best))
        gy, gx = divmod(k, n)
        self.replan_to((int(gx), int(gy)))

    def descend_route(self):
        """休息不缓解：立刻改道去更低海拔的地方。"""
        if not self.route:
            return
        cur = self.current_cell()
        if cur is None:
            return
        n = self.N
        yy, xx = np.mgrid[0:n, 0:n]
        h2 = self.height.reshape(n, n)
        passable = (~(self.river | self.lake | self.sea).reshape(n, n)) & (self.slope.reshape(n, n) < 55)
        cur_h = float(h2[cur[1], cur[0]])
        dd = np.hypot(xx - cur[0], yy - cur[1]) * self.CELL
        cand = passable & (h2 < cur_h - 300) & (dd > 300) & (dd < 4000)
        if not cand.any():
            cand = passable & (h2 < cur_h - 150) & (dd < 5000)
        if not cand.any():
            return
        best = np.where(cand, dd, 1e9)
        i = int(np.argmin(best))
        gy, gx = divmod(i, n)
        if not self.descending:
            self.descending_dest = self.route[-1]
            self.descending = True
        self.replan_to((int(gx), int(gy)))

    def maybe_resume(self):
        """血氧恢复到 85% 以上：结束下撤，重新走回原目标。"""
        if self.descending and self.spo2 >= 85 and self.descending_dest:
            target = self.descending_dest
            self.descending_dest = None
            self.descending = False
            self.spo2_rest_floor = 75.0
            self.replan_to(target, via_water=True)

    def _heading(self, dx, dy):
        ang = (math.degrees(math.atan2(dx, -dy)) + 360.0) % 360.0
        dirs = ["北", "东北", "东", "东南", "南", "西南", "西", "西北"]
        return dirs[int((ang + 22.5) // 45) % 8], int(round(ang))

    def _near_water_at(self, x, y, r=2):
        n = self.N
        water = (self.river | self.lake | self.sea).reshape(n, n)
        y0, y1 = max(0, int(y) - r), min(n, int(y) + r + 1)
        x0, x1 = max(0, int(x) - r), min(n, int(x) + r + 1)
        return bool(water[y0:y1, x0:x1].any())

    def nearest_water_goal(self):
        cur = self.current_cell()
        if cur is None:
            return None
        x, y = cur
        n = self.N
        water = (self.river | self.lake | self.sea).reshape(n, n)
        near = np.zeros((n, n), dtype=bool)
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            near |= np.roll(np.roll(water, dy, 0), dx, 1)
        cand = near & (~water) & (self.slope.reshape(n, n) < 55)
        if not cand.any():
            return None
        ys, xs = np.nonzero(cand)
        k = int(np.argmin((xs - x) ** 2 + (ys - y) ** 2))
        return (int(xs[k]), int(ys[k]))

    def water_trigger_threshold(self):
        """按当地干湿程度决定提前找水的阈值：干旱 45%、一般 35%、湿润 25%。"""
        cur = self.current_cell()
        if cur is None:
            return 35.0
        x, y = cur
        d = float(self.dryness[int(y) * self.N + int(x)])
        if d >= 0.67:
            return 45.0
        if d <= 0.33:
            return 25.0
        return 35.0

    def maybe_start_water_detour(self):
        """严重缺水时，自动规划去最近水源的临时路线（保留原始终点）。"""
        if self.water_detour or self.collapsed or self.hydration >= self.water_trigger_threshold():
            return
        if self.beast_threat() or self.volcano_event:
            return
        cur = self.current_cell()
        if cur is None or self._near_water_at(cur[0], cur[1]):
            return
        goal = self.nearest_water_goal()
        if goal is None:
            return
        old_version = self.route_version
        self.replan_to(goal, via_water=False)
        if self.route_version == old_version:
            return
        self.water_detour = True
        self.water_detour_goal = [int(goal[0]), int(goal[1])]
        self.water_detour_prev_label = self.route_label
        self.route_label = "水源"
        self.camping = False
        self.camped_night = False
        self.camp_dest = None
        self.resting = False
        self.rest_reason = None
        self.manual_rest = False
        self._log_event("water", "严重缺水，自动绕道取水", 3)

    def maybe_finish_water_detour(self):
        if not self.water_detour or self.hydration < 60:
            return
        self.water_detour = False
        self.water_detour_goal = None
        if getattr(self, "water_detour_prev_label", None):
            self.route_label = self.water_detour_prev_label
        self.water_detour_prev_label = None
        if self.final_goal:
            self.replan_to(self.final_goal, via_water=True)
        self._log_event("water", "补水完成，继续原路线", 1)

    def _stats(self, path):
        if not path or len(path) < 2:
            return {}
        dist = 0.0; climb = 0.0; t = 0.0
        for i in range(1, len(path)):
            x0, y0 = path[i-1]; x1, y1 = path[i]
            d = math.hypot(x1 - x0, y1 - y0) * self.CELL
            dh = float(self.height[y1 * self.N + x1] - self.height[y0 * self.N + x0])
            dist += d; climb += max(dh, 0.0)
            if d > 0:
                sp = 6.0 * math.exp(-3.5 * abs(dh / d + 0.05))
                t += d / (max(sp, 0.3) * 1000.0 / 3600.0)
        return {"dist_km": round(dist / 1000.0, 2), "climb_m": int(round(climb)),
                "time_min": int(round(t / 60.0)), "points": len(path),
                "start": path[0], "goal": path[-1]}

    def _path_with_water(self, start, goal, avoid_circles=None, via_water=True):
        """规划一条经过沿途取水点的路线（非水源目的地时使用）；avoid_circles 用于避开已识别猛兽。"""
        from worldgen import astar_path
        n = self.N
        H2 = self.height.reshape(n, n); sl2 = self.slope.reshape(n, n)
        cv2 = self.cover.reshape(n, n); wt2 = (self.river | self.lake | self.sea).reshape(n, n)
        hz2 = self.hazard_risk.reshape(n, n) / 100.0; fl2 = self.flood.reshape(n, n)
        circles = avoid_circles or []
        def seg(a, b):
            return astar_path(H2, sl2, cv2, wt2, a, b, hazard=hz2, flood=fl2, avoid_circles=circles)
        direct = seg(start, goal)
        if not direct:
            return None
        if (not via_water) or len(direct) < 2:
            return direct
        # 口渴程度决定取水点间隔：越渴安排得越密
        if self.hydration < 40:
            spacing = 1200.0
        elif self.hydration < 60:
            spacing = 1800.0
        else:
            spacing = 2500.0
        d = [0.0]
        for i in range(1, len(direct)):
            d.append(d[-1] + math.hypot(direct[i][0] - direct[i - 1][0],
                                        direct[i][1] - direct[i - 1][1]) * self.CELL)
        total = d[-1]
        if total < spacing:
            return direct
        # 取水点候选：紧邻水体且可通行的格子
        near = np.zeros((n, n), dtype=bool)
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            near |= np.roll(np.roll(wt2, dy, 0), dx, 1)
        cand = near & (~wt2) & (sl2 < 55)
        if not cand.any():
            return direct
        ys, xs = np.nonzero(cand)
        def near2(px, py):
            y0, y1 = max(0, py - 2), min(n, py + 3)
            x0, x1 = max(0, px - 2), min(n, px + 3)
            return bool(wt2[y0:y1, x0:x1].any())
        stops = []; last = None
        k = 1
        while k * spacing < total - 300.0:
            target = k * spacing
            idx = min(int(np.searchsorted(d, target)), len(direct) - 1)
            px, py = direct[idx]
            if not near2(px, py):
                dd = np.hypot(xs - px, ys - py) * self.CELL
                j = int(np.argmin(dd))
                if dd[j] <= 1500.0:
                    pt = (int(xs[j]), int(ys[j]))
                    if pt != last:
                        stops.append(pt); last = pt
            k += 1
        if not stops:
            return direct
        final = []; prev = (int(start[0]), int(start[1]))
        for stop in stops:
            p = seg(prev, stop)
            if not p:
                continue
            if final:
                p = p[1:]
            final += p; prev = stop
        p = seg(prev, (int(goal[0]), int(goal[1])))
        if not p:
            return direct
        if final:
            p = p[1:]
        final += p
        return final if final else direct

    def select_route(self, mode):
        """按 water/camp/settlement/exit 重新选择路线，并重置路线版本。"""
        from worldgen import astar_path
        cur = self.current_cell()
        if cur is None:
            return {"error": "没有路线"}
        sx, sy = cur
        n = self.N
        water = (self.river | self.lake | self.sea).reshape(n, n)
        slope = self.slope.reshape(n, n)
        cover2 = self.cover.reshape(n, n)
        haz2 = self.hazard_risk.reshape(n, n)
        height2 = self.height.reshape(n, n)
        goal = None; label = ""
        if mode == "settlement":
            if not self.settlements:
                return {"error": "该地点无人烟，没有聚落"}
            t = min(self.settlements, key=lambda q: (q["x"] - sx) ** 2 + (q["y"] - sy) ** 2)
            goal = (t["x"], t["y"]); label = "聚落"
        elif mode == "water":
            cand = []
            for p in self.water_points:
                for dx, dy in ((1,0),(-1,0),(0,1),(0,-1),(1,1),(1,-1),(-1,1),(-1,-1)):
                    nx, ny = p["x"] + dx, p["y"] + dy
                    if 0 <= nx < n and 0 <= ny < n and not water[ny, nx]:
                        cand.append((nx, ny))
            if not cand:
                return {"error": "附近没有可取水点"}
            goal = min(cand, key=lambda q: (q[0] - sx) ** 2 + (q[1] - sy) ** 2)
            label = "可饮用水源"
        elif mode == "camp":
            from worldgen import blur as _blur
            # 营地：山脊/高处 + 离水不远（约 80–700m）但不贴河 + 缓坡 + 避灾害
            dist = np.full((n, n), 99, dtype=np.int16); dist[water] = 0
            curm = water.copy()
            for d in range(1, 29):
                nxt = curm.copy()
                for dy, dx in ((1,0),(-1,0),(0,1),(0,-1)):
                    nxt |= np.roll(np.roll(curm, dy, 0), dx, 1)
                nxt &= ~(dist < d)
                dist[nxt] = d; curm = nxt
            ridge = height2 - _blur(height2, 8)
            rn = np.clip(ridge / (np.percentile(ridge, 95) + 1e-6), 0, 1)
            fl_n = self.flood.reshape(n, n)
            cand = (~water) & (slope < 7) & (dist >= 3) & (dist <= 28) & (fl_n < 0.15) & (haz2 < 40)
            score = np.where(cand,
                0.35 * rn + 0.22 * np.clip(1 - np.abs(dist - 12) / 16.0, 0, 1)
                + 0.14 * (1 - slope / 14.0) + 0.12 * cover2
                - 0.40 * haz2 / 100.0 - 0.40 * fl_n, -9)
            dy, dx = np.mgrid[0:n, 0:n]
            d2 = np.hypot(dy - sy, dx - sx) * self.CELL
            sel = cand & (d2 > 300) & (d2 < 3000)
            cand_mask = np.where(sel, score, -9) if sel.any() else score
            if cand_mask.max() <= -9:
                return {"error": "周围没有合适的营地"}
            i = int(np.argmax(cand_mask)); gy, gx = divmod(i, n)
            goal = (int(gx), int(gy)); label = "高性价比营地（山脊）"
        elif mode == "exit":
            # 离开此区域：朝最可能有道路的方向 → 先到最近的道路；无路则去最近聚落
            targets = []
            for r in self.roads:
                targets.extend([(q[0], q[1]) for q in r["path"]])
            if targets:
                goal = min(targets, key=lambda q: (q[0] - sx) ** 2 + (q[1] - sy) ** 2)
                label = "最近道路"
            elif self.settlements:
                t = min(self.settlements, key=lambda q: (q["x"] - sx) ** 2 + (q["y"] - sy) ** 2)
                goal = (t["x"], t["y"]); label = "最近聚落（无路）"
            else:
                border = np.zeros((n, n), dtype=bool)
                border[0, :] = 1; border[-1, :] = 1; border[:, 0] = 1; border[:, -1] = 1
                cand = border & (~water) & (slope < 50)
                if not cand.any():
                    return {"error": "边界不可达"}
                ys, xs = np.nonzero(cand)
                k = int(np.argmin((xs - sx) ** 2 + (ys - sy) ** 2))
                goal = (int(xs[k]), int(ys[k])); label = "区域边界（无路无聚落）"
        else:
            return {"error": "未知目标"}
        path = self._path_with_water((sx, sy), goal, None, via_water=(mode != "water"))
        if not path or len(path) < 2:
            return {"error": "找不到可行路线（目标被地形阻隔）"}
        self.route = path
        self.pos = 0
        self.final_goal = [int(goal[0]), int(goal[1])]
        self.goal_reached = False
        self.water_detour = False
        self.water_detour_goal = None
        self.route_label = label
        self.waiting = False
        self.destination = None
        self.camping = False
        self.camped_night = False
        self.descending = False
        self.descending_dest = None
        stats = self._stats(path)
        self.route_version += 1
        return {"route": path, "stats": stats, "label": label, "mode": mode,
                "goal": [goal[0], goal[1]], "route_version": self.route_version}
