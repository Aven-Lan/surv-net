"""猛兽生成、移动、识别与避险（Runtime 的动物行为层）。"""

import math
import time

import numpy as np

import worldgen

class RuntimeBeastMixin:
    """猛兽生成、移动、识别与避险（Runtime 的动物行为层）。"""

    def beast_threat(self):
        return any(b["seen"] and b["distance_m"] <= 600 for b in self.beasts)

    def spawn_beasts(self):
        self.beasts = []
        if not self.fauna:
            return
        count = min(8, max(1, int(round(self.fauna_rate * 5))))
        land2 = ~(self.river | self.lake | self.sea).reshape(self.N, self.N)
        cx = self.N // 2
        yy, xx = np.mgrid[0:self.N, 0:self.N]
        dd = np.hypot(yy - cx, xx - cx) * self.CELL
        cand = land2 & (dd > 600) & (dd < 3500)
        if not cand.any():
            cand = land2
        ys, xs = np.nonzero(cand)
        if len(ys) == 0:
            return
        used = set()
        for _ in range(count):
            k = 0
            for _t in range(25):
                k = int(self.arng.integers(len(ys)))
                if (int(xs[k]), int(ys[k])) not in used:
                    used.add((int(xs[k]), int(ys[k])))
                    break
            f = self.fauna[int(self.arng.integers(len(self.fauna)))]
            self.beasts.append({"name": f[0], "danger": int(f[1]),
                                "x": int(xs[k]), "y": int(ys[k]),
                                "distance_m": int(dd[ys[k], xs[k]]), "seen": False})

    def nearest_water_dir(self, bx, by, r=20):
        w = (self.river | self.lake | self.sea).reshape(self.N, self.N)
        y0, y1 = max(0, by - r), min(self.N, by + r + 1)
        x0, x1 = max(0, bx - r), min(self.N, bx + r + 1)
        sub = w[y0:y1, x0:x1]
        ys, xs = np.nonzero(sub)
        if len(ys) == 0:
            return None
        dy = (ys + y0 - by).astype(int)
        dx = (xs + x0 - bx).astype(int)
        k = int(np.argmin(dy * dy + dx * dx))
        return (int(np.sign(dx[k])), int(np.sign(dy[k])))

    def update_beasts(self):
        """每只猛兽都是地图上缓慢移动的动点：向水源，靠近人时转向人。"""
        if not self.beasts:
            return
        cur = self.current_cell()
        if cur is None:
            return
        px, py = cur
        water2 = (self.river | self.lake | self.sea).reshape(self.N, self.N)
        triggered = None
        for b in self.beasts:
            bx, by = b["x"], b["y"]
            dcell = math.hypot(px - bx, py - by)
            for _ in range(2):
                if dcell * self.CELL < 500:
                    dx = 1 if px > bx else (-1 if px < bx else 0)
                    dy = 1 if py > by else (-1 if py < by else 0)
                else:
                    wd = self.nearest_water_dir(bx, by)
                    if wd is not None:
                        dx, dy = wd
                    else:
                        dx = int(self.arng.integers(-1, 2))
                        dy = int(self.arng.integers(-1, 2))
                if self.arng.random() < 0.25:
                    dx += int(self.arng.integers(-1, 2))
                    dy += int(self.arng.integers(-1, 2))
                nx, ny = bx + dx, by + dy
                if 0 <= nx < self.N and 0 <= ny < self.N and not water2[ny, nx]:
                    bx, by = nx, ny
                dcell = math.hypot(px - bx, py - by)
            b["x"] = int(bx); b["y"] = int(by); b["distance_m"] = int(dcell * self.CELL)
            if (not b["seen"]) and b["distance_m"] <= 600:
                b["seen"] = True
            elif b["seen"] and b["distance_m"] > 1000:
                b["seen"] = False
        self.handle_beasts()

    def safe_point(self, seen):
        n = self.N
        yy, xx = np.mgrid[0:n, 0:n]
        s2 = self.slope.reshape(n, n)
        w2 = (self.river | self.lake | self.sea).reshape(n, n)
        passable = (~w2) & (s2 < 55)
        dmin = np.full((n, n), 1e9)
        for b in seen:
            dmin = np.minimum(dmin, np.hypot(xx - b["x"], yy - b["y"]) * self.CELL)
        cand = passable & (dmin > 800)
        if not cand.any():
            cand = passable & (dmin > 600)
        if not cand.any():
            cand = passable
        cur = self.current_cell()
        dc = np.hypot(xx - cur[0], yy - cur[1]) * self.CELL
        dc = np.where(cand, dc, 1e18)
        i = int(np.argmin(dc))
        gy, gx = divmod(i, n)
        return (int(gx), int(gy))

    def handle_beasts(self):
        """任意已识别野兽：靠近 600m 就绕路；终点在 500m 内则先撤到安全点等它离开。"""
        seen = [b for b in self.beasts if b["seen"]]
        dest = self.destination if (self.waiting and self.destination) else (self.route[-1] if self.route else None)
        if not seen:
            if self.waiting and self.destination:
                self.waiting = False
                self.destination = None
                self.replan_to(dest if dest else None, via_water=True)
            return
        if self.waiting and self.destination:
            dmin = min(math.hypot(self.destination[0] - b["x"], self.destination[1] - b["y"]) * self.CELL for b in seen)
            if dmin > 600:
                target = self.destination
                self.waiting = False
                self.destination = None
                self.replan_to(target, via_water=True)
            return
        threats = [b for b in seen if b["distance_m"] <= 600]
        if not threats or dest is None:
            return
        dmin = min(math.hypot(dest[0] - b["x"], dest[1] - b["y"]) * self.CELL for b in threats)
        if dmin < 500:
            self.waiting = True
            self.destination = dest
            safe = self.safe_point(seen)
            if safe:
                self.replan_to(safe)
            return
        self.replan_to(dest)
