"""SURV-NET 世界生成 v0.4
- 35 个地点 preset（data/presets.json）
- 随机选 1 个 / 指定 preset 生成
- 10km×10km，384×384 网格；地形→侵蚀→水系→气候→植被→预览→earth.js

用法：
  python3 world/worldgen.py                # 随机选一个 preset（随机 seed）
  python3 world/worldgen.py --preset 12    # 指定 preset
  python3 world/worldgen.py --seed 7       # 指定 seed
  python3 world/worldgen.py --list         # 列出 35 个 preset
"""
import json, os, random, argparse, heapq, math
import numpy as np
from PIL import Image, ImageDraw

N = 384
EXTENT_M = 10000.0
CELL_M = EXTENT_M / N

ELEV_PAL = [
    (58, 110, 66), (96, 138, 74), (140, 156, 84), (178, 172, 104),
    (200, 180, 120), (196, 162, 116), (168, 132, 96), (138, 116, 92),
    (160, 150, 140), (232, 230, 224),
]

BIOMES = [
    ("冰原/积雪",  (240, 244, 250)),
    ("苔原/地衣",  (150, 160, 140)),
    ("针叶林",     (40, 86, 58)),
    ("温带/亚热带森林", (72, 128, 70)),
    ("草原",       (150, 170, 92)),
    ("荒漠",       (214, 196, 142)),
    ("热带雨林",   (22, 104, 54)),
    ("稀树草原",   (184, 168, 90)),
    ("湿地/沼泽",  (96, 130, 84)),
    ("高山草甸",   (160, 160, 100)),
    ("地中海灌丛", (130, 140, 90)),
    ("裸岩/陡崖", (118, 108, 98)),
    ("稀疏灌草", (160, 148, 96)),
]

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRESETS = json.load(open(os.path.join(HERE, "data", "presets.json")))

def fade(t):
    return t * t * t * (t * (t * 6 - 15) + 10)

def perlin(res, rng, n=N):
    ang = rng.random((res + 1, res + 1)) * 2 * np.pi
    gx = np.cos(ang); gy = np.sin(ang)
    y = np.linspace(0, res, n, endpoint=False)
    x = np.linspace(0, res, n, endpoint=False)
    X, Y = np.meshgrid(x, y)
    x0 = X.astype(int); y0 = Y.astype(int)
    fx = X - x0; fy = Y - y0
    u = fade(fx); v = fade(fy)
    def g(ix, iy, dx, dy):
        return gx[iy, ix] * dx + gy[iy, ix] * dy
    n00 = g(x0,     y0,     fx,     fy)
    n10 = g(x0 + 1, y0,     fx - 1, fy)
    n01 = g(x0,     y0 + 1, fx,     fy - 1)
    n11 = g(x0 + 1, y0 + 1, fx - 1, fy - 1)
    nx0 = n00 * (1 - u) + n10 * u
    nx1 = n01 * (1 - u) + n11 * u
    return nx0 * (1 - v) + nx1 * v

def fbm(rng, octaves=6, base=2, gain=0.5, ridged=False):
    total = np.zeros((N, N)); amp = 1.0; norm = 0.0
    for o in range(octaves):
        p = perlin(base * (2 ** o), rng)
        if ridged:
            p = 1 - np.abs(p)
        total += amp * p
        norm += amp; amp *= gain
    return total / norm

def blur(H, k=2):
    out = H.copy()
    for _ in range(k):
        p = np.pad(out, 1, mode="edge")
        out = (p[1:-1, 1:-1] * 4 + p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:]) / 8
    return out

def make_terrain(seed, preset):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:N, 0:N]
    X = xx / (N - 1); Y = yy / (N - 1)
    shape = preset["shape"]
    sea = None
    if shape == "plain":
        H = 0.85 * fbm(rng, 6, 2, 0.5) + 0.15 * fbm(rng, 5, 2, 0.5, ridged=True)
    elif shape == "hill":
        H = 0.72 * fbm(rng, 6, 2, 0.5) + 0.28 * fbm(rng, 5, 2, 0.5, ridged=True)
    elif shape == "mountain":
        H = 0.62 * fbm(rng, 7, 2, 0.5) + 0.38 * fbm(rng, 6, 2, 0.5, ridged=True)
        H += 0.20 * (1 - X) + 0.05 * np.sin(Y * 3.1 + 0.6)
    elif shape == "glacier":
        H = 0.45 * fbm(rng, 7, 2, 0.5) + 0.55 * fbm(rng, 7, 2, 0.55, ridged=True)
        H += 0.18 * (1 - X)
    elif shape == "volcano":
        r = np.sqrt((X - 0.5) ** 2 + (Y - 0.5) ** 2)
        ang = np.arctan2(Y - 0.5, X - 0.5)
        gullies = 0.05 * np.sin(ang * 14 + 3 * np.sin(ang * 5))
        H = (0.25 * fbm(rng, 6, 2, 0.5) + 0.95 * np.exp(-(r / 0.30) ** 2)
             - 0.30 * np.exp(-(r / 0.07) ** 2) + gullies * (r > 0.06))
    elif shape == "karst":
        p = fbm(rng, 6, 2, 0.55, ridged=True)
        H = 0.35 * fbm(rng, 5, 2, 0.5) + 0.95 * (p ** 2)
    elif shape == "dune":
        b = fbm(rng, 4, 2, 0.5)
        H = 0.5 + 0.35 * np.sin((X * 5.0 + Y * 2.0) * 6.283 + 2.5 * b)
        H = 0.7 * H + 0.3 * fbm(rng, 5, 2, 0.5)
    elif shape == "atoll":
        r = np.sqrt((X - 0.5) ** 2 + (Y - 0.5) ** 2)
        ring = np.exp(-((r - 0.32) / 0.06) ** 2)
        H = ring * 0.9 + 0.1 * fbm(rng, 5, 2, 0.5)
        H = (H - H.min()) / (H.max() - H.min())
        sea = H < 0.35
    elif shape == "plateau":
        H = 0.5 * fbm(rng, 6, 2, 0.5) + 0.5 * fbm(rng, 5, 2, 0.5, ridged=True)
        H = np.clip((H - 0.25) / 0.5, 0, 1)
    elif shape == "canyon":
        H = 0.55 * fbm(rng, 6, 2, 0.5) + 0.45 * fbm(rng, 5, 2, 0.5, ridged=True)
        H = np.clip((H - 0.20) / 0.6, 0, 1)
        curve = 0.5 + 0.12 * np.sin(X * 4.0) + 0.05 * np.sin(X * 9.0 + 1.0)
        d = np.abs(Y - curve)
        H = H * (1 - 0.85 * np.exp(-(d / 0.05) ** 2))
    elif shape == "cliff":
        H = 0.3 * fbm(rng, 6, 2, 0.5)
        coast = 0.72 + 0.06 * np.sin(Y * 5.0) + 0.03 * np.sin(Y * 13.0)
        H = H + 0.9 / (1 + np.exp((X - coast) / 0.012))
        sea = X > coast
    elif shape == "wetland":
        H = 0.9 * fbm(rng, 5, 2, 0.55) + 0.1 * fbm(rng, 4, 2, 0.5)
    else:
        H = fbm(rng, 6, 2, 0.5)
    H = blur(H, 2)
    H = (H - H.min()) / (H.max() - H.min())
    return H, sea

def flow_accumulation(H):
    n = H.shape[0]
    dirs = [(-1,-1),(-1,0),(-1,1),(0,-1),(0,1),(1,-1),(1,0),(1,1)]
    best = np.zeros((n, n)); target = np.full((n, n), -1, dtype=np.int64)
    flat_idx = np.arange(n * n).reshape(n, n)
    for dy, dx in dirs:
        nb = np.roll(np.roll(H, -dy, 0), -dx, 1)
        drop = (H - nb) / np.hypot(dy, dx)
        mask = np.ones((n, n), bool)
        if dy == 1: mask[-1, :] = False
        elif dy == -1: mask[0, :] = False
        if dx == 1: mask[:, -1] = False
        elif dx == -1: mask[:, 0] = False
        drop[~mask] = -np.inf
        better = drop > best
        target = np.where(better, flat_idx + dy * n + dx, target)
        best = np.where(better, drop, best)
    order = np.argsort(H.ravel())[::-1]
    acc = np.ones(n * n)
    tgt = target.ravel(); bs = best.ravel()
    for i in order:
        j = tgt[i]
        if j >= 0 and bs[i] > 0:
            acc[j] += acc[i]
    return acc.reshape(n, n), tgt.reshape(n, n), bs.reshape(n, n)

def erode(H, iters, K=0.0022, seed=0, jitter=0.6):
    rng = np.random.default_rng(seed + 99)
    for _ in range(iters):
        acc, tgt, drop = flow_accumulation(H)
        e = K * np.sqrt(acc) * np.clip(drop, 0, None)
        H = H - e + rng.normal(0, jitter, H.shape)
        H = blur(H, 1)
    return H

def climate(H, preset):
    yy, xx = np.mgrid[0:N, 0:N]
    T = preset["temp0"] - 6.5 * (H - preset["elev_min"]) / 1000.0
    X = xx / (N - 1); Y = yy / (N - 1)
    d_km = np.clip((0.86 + 0.05 * np.sin(Y * 9.0) + 0.035 * np.sin(Y * 23.0 + 2.0)) - X, 0, 1) * (EXTENT_M / 1000.0)
    pr = preset["precip"]
    P = pr["min"] + (pr["coast"] - pr["min"]) * np.exp(-d_km / pr["decay_km"])
    return T, P

MONSOON = {
    "eastasia": {7: 135, 1: 315},     # 夏 SE / 冬 NW
    "southasia": {7: 225, 1: 45},     # 夏 SW / 冬 NE
    "seasia":   {7: 225, 1: 45},      # 夏 SW / 冬 NE
    "australia": {7: 135, 1: 315},    # 7月(干季) SE / 1月(湿季) NW
}

def planetary_from_dir(lat, month):
    hemi = 1 if lat >= 0 else -1
    a = abs(lat)
    if a < 30:
        return 45 if hemi > 0 else 135       # 信风：北半球 NE，南半球 SE
    if a < 60:
        return 225 if hemi > 0 else 315      # 西风带：北半球 SW，南半球 NW
    return 60 if hemi > 0 else 120           # 极地东风

def wind_model(preset):
    m = int(preset.get("month", 7))
    reg = preset.get("regime", "westerly")
    if reg in MONSOON:
        summer = 5 <= m <= 9
        d = MONSOON[reg][7 if summer else 1]
    else:
        d = planetary_from_dir(float(preset.get("lat", 30)), m)
    return float(d), float(preset.get("wind_speed", 3.0))

def pressure_wind(H, T, P, cover, sea, preset, seed=0):
    """气压场 + 等压线 + 风。
    MSLP = 基础 + 天气尺度梯度 + 热力（暖低压）+ 海陆热力差。
    风 = 气压梯度力（北半球右偏、地面摩擦向低压偏转），再叠加地形暴露度与植被粗糙度。
    """
    n = N
    yy, xx = np.mgrid[0:n, 0:n]
    X = (xx / (n - 1) - 0.5) * (EXTENT_M / 1000.0)   # km，东为正
    Y = (yy / (n - 1) - 0.5) * (EXTENT_M / 1000.0)   # km，南为正
    from_dir, base_speed = wind_model(preset)
    toward = (from_dir + 180.0) % 360.0
    gdir = math.radians(toward - 90.0)      # 高压→低压方向（北半球）
    gx = math.sin(gdir); gy = -math.cos(gdir)   # (东, 南) 分量
    D = 6.0                                   # 10km 上总压差 hPa
    p_syn = -(D / 10.0) * (gx * X + gy * Y)
    p_th = -0.22 * (T - float(T.mean()))       # 暖低压
    sea_s = blur(sea.astype(float), 6) if sea is not None else np.zeros_like(H)
    p_ls = -1.0 * (1.0 - sea_s)                # 午后陆地为低压
    mslp = 1013.0 + p_syn + p_th + p_ls
    # 气压梯度（hPa/km，东/南）
    dpx = np.gradient(mslp, axis=1) / (CELL_M / 1000.0)
    dpy = np.gradient(mslp, axis=0) / (CELL_M / 1000.0)
    dpn = -dpy
    # 地转风：∇p 逆时针 90°（东,北）
    u = -dpn; v = dpx
    # 地面摩擦：向低压偏转 25°
    ang = math.radians(25.0)
    u2 = u * math.cos(ang) - v * math.sin(ang)
    v2 = u * math.sin(ang) + v * math.cos(ang)
    raw = np.hypot(u2, v2) + 1e-9
    ue = u2 / raw; vn = v2 / raw
    # 地形暴露度、植被粗糙度
    local_mean = blur(H, 8)
    rngH = float(H.max() - H.min()) + 1e-6
    ridge = np.clip((H - local_mean) / (0.15 * rngH), 0, 1)
    sp = raw / (raw.mean() + 1e-9) * base_speed * (0.75 + 0.6 * ridge) * (1.0 - 0.25 * cover)
    sp = sp / (sp.mean() + 1e-9) * base_speed
    sp = np.clip(sp, 0.0, base_speed * 2.5)
    # 局地环流叠加（白天）：山谷风上坡、焚风沿谷、海陆风上岸、冰川下降风
    lw = preset.get("local_wind")
    if lw:
        gh_y, gh_x = np.gradient(H)
        de = gh_x; dn = -gh_y
        if lw in ("foehn", "katabatic"):
            de = -de; dn = -dn
        if lw == "sea" and sea is not None:
            sm = blur(sea.astype(float), 6)
            de = -np.gradient(sm, axis=1)
            dn = np.gradient(sm, axis=0)
        mag = np.hypot(de, dn) + 1e-9
        de /= mag; dn /= mag
        k = 0.6
        ue = ue + k * de; vn = vn + k * dn
        m2 = np.hypot(ue, vn) + 1e-9
        ue /= m2; vn /= m2
    u2 = ue; v2 = vn
    toward_field = np.degrees(np.arctan2(u2, v2)) % 360.0   # atan2(东分量, 北分量)
    wind_dir = (toward_field + 180.0) % 360.0
    return mslp, sp, wind_dir

def climate_extras(H, T, P):
    wet = np.clip(P / 1500.0, 0, 1)
    diurnal = 6.0 + 14.0 * (1.0 - wet)
    dryness = np.clip(1.0 - P / 1200.0, 0, 1)
    return diurnal, dryness

def biome_of(T, P, force=None, slope=None):
    """植被群系 + 植被覆盖度；坡度越大植被越少，陡崖=裸岩。
    湿润区（降水多）容陡能力更强，干旱区同样坡度更早稀疏。"""
    B = np.zeros(T.shape, dtype=int)
    B[T < -6] = 0
    m = (T >= -6) & (T < 0);   B[m] = 1
    m = (T >= 0) & (T < 6);    B[m] = np.where(P[m] > 250, 2, 1)
    m = (T >= 6) & (T < 12);   B[m] = np.where(P[m] > 500, 3, np.where(P[m] > 200, 4, 5))
    m = (T >= 12) & (T < 18);  B[m] = np.where(P[m] > 700, 3, np.where(P[m] > 300, 4, 5))
    m = (T >= 18) & (T < 24);  B[m] = np.where(P[m] > 1200, 6, np.where(P[m] > 500, 7, np.where(P[m] > 250, 4, 5)))
    m = (T >= 24);             B[m] = np.where(P[m] > 1500, 6, np.where(P[m] > 700, 7, np.where(P[m] > 300, 4, 5)))
    base = np.array([0.05, 0.35, 0.80, 0.85, 0.55, 0.05, 0.95, 0.60, 0.75, 0.50, 0.45, 0.0, 0.15])
    cover = base[B]
    if slope is not None:
        w = np.clip(P / 1500.0, 0, 1)          # 湿润度
        soft = 24.0 + 16.0 * w                  # 开始稀疏的坡度
        hard = 40.0 + 16.0 * w                  # 完全裸岩的坡度
        pen = np.clip((hard - slope) / np.maximum(hard - soft, 1e-6), 0, 1)
        pen = np.where(slope > soft, pen, 1.0)
        cover = cover * pen
        bare = slope > hard
        B[bare] = 11
        forest = np.isin(B, [2, 3, 6, 7, 10])
        thin = (slope > soft) & (~bare) & (pen < 0.55)
        B[thin & forest] = 12
    if force is not None:
        B[:] = int(force)
    return B, cover

def upmask(m, size=768):
    im = Image.fromarray((m.astype(np.uint8) * 255)).resize((size, size), Image.BILINEAR)
    return np.array(im) > 110

def render(H, acc, sink, B, sea=None, emin=0.0, emax=1.0, wdir=None, wspeed=None):
    shape = 768
    Hn = (H - emin) / max(emax - emin, 1e-6)
    Hb = np.array(Image.fromarray(Hn.astype(np.float32), mode="F").resize((shape, shape), Image.BICUBIC))
    idx = np.clip((Hb * len(ELEV_PAL)).astype(int), 0, len(ELEV_PAL) - 1)
    rgb = np.array(ELEV_PAL, dtype=float)[idx]
    gy, gx = np.gradient(Hb * 900, 1)
    slope = np.arctan(np.hypot(gx, gy)); aspect = np.arctan2(-gx, gy)
    az, alt = np.radians(315), np.radians(45)
    shade = np.clip(np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect), 0, 1)
    rgb *= (0.35 + 0.65 * shade[..., None])
    for k in range(1, 20):
        rgb[np.abs(Hb - k / 20.0) < 0.0009] = (40, 40, 40)
    rgb[upmask(acc > 200)] = (30, 110, 200)
    rgb[upmask(acc > 1500)] = (20, 80, 190)
    rgb[upmask(sink & (acc > 500))] = (36, 80, 160)
    if sea is not None:
        rgb[upmask(sea)] = (30, 80, 150)
    img = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8))
    if wdir is not None and wspeed is not None:
        d = ImageDraw.Draw(img)
        step = 64
        for y in range(32, shape, step):
            for x in range(32, shape, step):
                gy2 = int(y / shape * N); gx2 = int(x / shape * N)
                ang = np.radians(wdir[gy2, gx2] + 90.0)   # 风向=风吹去的方向
                L = 10 + 6 * min(wspeed[gy2, gx2], 12)
                x2 = x + L * np.cos(ang); y2 = y + L * np.sin(ang)
                d.line([(x, y), (x2, y2)], fill=(235, 240, 255), width=2)
                d.ellipse([x2-2, y2-2, x2+2, y2+2], fill=(235, 240, 255))
    return img


def plan_route(H, cover, sea, river, lake, seed, hazard=None, flood=None):
    """A* 寻路：起点随机，目标优先选能取水的岸边；返回路线与统计。"""
    n = H.shape[0]
    gy, gx = np.gradient(H, CELL_M)
    slope = np.degrees(np.arctan(np.hypot(gx, gy)))
    water = river | lake | (sea if sea is not None else np.zeros_like(H, dtype=bool))
    passable = (~water) & (slope < 55)
    avoid = None
    if hazard is not None:
        valley = np.clip((blur(H, 8) - H) / (0.08 * (H.max() - H.min() + 1e-6)), 0, 1)
        fl = flood if flood is not None else 0.0
        risk = np.clip(hazard + fl, 0, 1.5)
        avoid = (1.0 + 1.2 * hazard + 1.0 * fl) * (1.0 + 1.2 * valley * risk)
    if not passable.any():
        return None
    # 起点固定在放飞无人机的图中心；中心若不可通行则找最近可通行格
    sy, sx = n // 2, n // 2
    if not passable[sy, sx]:
        ys, xs = np.nonzero(passable)
        k = int(np.argmin((ys - sy) ** 2 + (xs - sx) ** 2))
        sy, sx = int(ys[k]), int(xs[k])
    rng = np.random.default_rng(seed + 7)
    ys, xs = np.nonzero(passable)
    # 岸边（水边 3 格内）作为取水目标
    near = water.copy()
    for d in (1, 2, 3):
        near |= np.roll(np.roll(water, d, 0), 0, 1) | np.roll(np.roll(water, -d, 0), 0, 1)
        near |= np.roll(np.roll(water, 0, 0), d, 1) | np.roll(np.roll(water, 0, 0), -d, 1)
    cand = passable & near
    dist = np.hypot(ys - sy, xs - sx) * CELL_M
    sel = cand[ys, xs] & (dist > 1200) & (dist < 4500)
    if sel.any():
        j = rng.integers(int(sel.sum()))
        goal = (int(ys[sel][j]), int(xs[sel][j]))
    else:
        sel2 = (dist > 1500) & (dist < 4500)
        if not sel2.any():
            sel2 = dist > 500
        j = rng.integers(int(sel2.sum()))
        goal = (int(ys[sel2][j]), int(xs[sel2][j]))
    gy_, gx_ = goal
    if (gy_, gx_) == (sy, sx):
        return None
    dirs = [(-1,0,1.0),(1,0,1.0),(0,-1,1.0),(0,1,1.0),(-1,-1,1.4142),(-1,1,1.4142),(1,-1,1.4142),(1,1,1.4142)]
    INF = float("inf")
    gscore = np.full((n, n), INF, dtype=np.float32)
    came = np.full((n, n, 2), -1, dtype=np.int32)
    closed = np.zeros((n, n), dtype=bool)
    gscore[sy, sx] = 0.0
    def hcost(y, x):
        return math.hypot(y - gy_, x - gx_) * CELL_M
    openh = [(hcost(sy, sx), 0.0, sy, sx)]
    found = False
    while openh:
        f, gc, y, x = heapq.heappop(openh)
        if closed[y, x]:
            continue
        closed[y, x] = True
        if y == gy_ and x == gx_:
            found = True
            break
        for dy, dx, fac in dirs:
            ny, nx = y + dy, x + dx
            if ny < 0 or nx < 0 or ny >= n or nx >= n: continue
            if not passable[ny, nx] or closed[ny, nx]: continue
            d = CELL_M * fac
            dh = H[ny, nx] - H[y, x]
            sl = math.degrees(math.atan2(abs(dh), d))
            cost = d * (1.0 + (sl / 14.0) ** 2) * (1.0 + 0.7 * (1.0 - cover[ny, nx]))
            if avoid is not None:
                cost *= float(avoid[ny, nx])
            ng = gc + cost
            if ng < gscore[ny, nx]:
                gscore[ny, nx] = ng
                came[ny, nx] = (y, x)
                heapq.heappush(openh, (ng + hcost(ny, nx), ng, ny, nx))
    if not found:
        return None
    route = []
    y, x = gy_, gx_
    while True:
        route.append([int(x), int(y)])
        if y == sy and x == sx: break
        py, px = came[y, x]
        if py < 0: break
        y, x = int(py), int(px)
    route.reverse()
    # 统计：距离、爬升、时间（Tobler 徒步速度）
    dist_m = 0.0; climb = 0.0; time_s = 0.0
    for i in range(1, len(route)):
        x0, y0 = route[i-1]; x1, y1 = route[i]
        d = math.hypot(x1 - x0, y1 - y0) * CELL_M
        dh = H[y1, x1] - H[y0, x0]
        dist_m += d; climb += max(dh, 0.0)
        if d > 0:
            sr = dh / d
            speed = 6.0 * math.exp(-3.5 * abs(sr + 0.05))
            time_s += d / (max(speed, 0.3) * 1000.0 / 3600.0)
    stats = {"dist_km": round(dist_m / 1000.0, 2), "climb_m": int(round(climb)),
             "time_min": int(round(time_s / 60.0)), "points": len(route),
             "start": route[0], "goal": route[-1]}
    return {"route": route, "stats": stats}



def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-x))

def hazards(H, slope_deg, cover, acc, sea, P, emin, emax, geo=1.0, rock="岩石"):
    """地质灾害：滑坡、泥石流、崩塌/落石。返回 (类型 0-3, 风险 0-1)。"""
    ls = sigmoid((slope_deg - 25.0) / 5.0) * sigmoid((P - 400.0) / 300.0) * (1.15 - cover)
    accn = np.clip(acc / 3000.0, 0, 1)
    mf = sigmoid((accn - 0.12) / 0.06) * sigmoid((slope_deg - 22.0) / 8.0) * sigmoid((P - 500.0) / 300.0) * (1.15 - cover)
    rf = sigmoid((slope_deg - 42.0) / 5.0) * (0.6 + 0.4 * (1 - cover))
    ls = np.clip(ls * geo, 0, 1); mf = np.clip(mf * geo, 0, 1); rf = np.clip(rf * geo, 0, 1)
    if sea is not None:
        ls[sea] = 0; mf[sea] = 0; rf[sea] = 0
    hz = np.stack([ls, mf, rf], axis=0)
    typ = hz.argmax(axis=0) + 1
    risk = hz.max(axis=0)
    risk[risk < 0.35] = 0
    typ[risk <= 0] = 0
    return typ.astype(int), risk



def strahler_order(H, tgt):
    """Strahler 河网分级（1 源头，汇合同级 +1）。"""
    n = H.shape[0]
    m1 = np.zeros(n * n, dtype=np.int32)
    m2 = np.zeros(n * n, dtype=np.int32)
    flat = H.ravel(); tf = tgt.ravel()
    for i in np.argsort(flat)[::-1]:
        r = (1 if m1[i] == 0 else (m1[i] if m1[i] > m2[i] else m1[i] + 1))
        j = tf[i]
        if j < 0: continue
        a = m1[j]; b = m2[j]
        if r > a: b = a; a = r
        elif r > b: b = r
        m1[j] = a; m2[j] = b
    o = np.where(m1 == 0, 1, np.where(m1 > m2, m1, m1 + 1))
    return o.reshape(n, n)

def flood_risk(H, slope_deg, sea, river, lake, preset):
    n = H.shape[0]
    water = river | lake | (sea if sea is not None else np.zeros_like(H, dtype=bool))
    dist = np.full((n, n), 99, dtype=np.int16)
    dist[water] = 0
    cur = water.copy()
    for d in range(1, 9):
        nxt = cur.copy()
        for dy, dx in ((1,0),(-1,0),(0,1),(0,-1),(1,1),(1,-1),(-1,1),(-1,-1)):
            nxt |= np.roll(np.roll(cur, dy, 0), dx, 1)
        nxt &= ~(dist < d)
        dist[nxt] = d
        cur = nxt
    lvl = float(preset.get("hydro", {}).get("flood", 1)) / 3.0
    r = (1.0 - np.clip(dist, 0, 8) / 8.0) * np.clip(1.0 - slope_deg / 14.0, 0, 1) * (0.45 + 0.55 * lvl)
    r[water] = 0
    r[r < 0.15] = 0
    return np.clip(r, 0, 1)

def water_points(river, lake, order, max_points=24):
    ys, xs = np.nonzero(river & (order >= 2))
    pts = []
    if len(ys):
        step = max(1, len(ys) // max_points)
        for k in range(0, len(ys), step):
            pts.append({"x": int(xs[k]), "y": int(ys[k]), "kind": 1})
    return pts[:max_points]


def render_infra(H, sig, settlements, roads, emin, emax, shape=768):
    Hn = (H - emin) / max(emax - emin, 1e-6)
    Hb = np.array(Image.fromarray(Hn.astype(np.float32), mode="F").resize((shape, shape), Image.BICUBIC))
    idx = np.clip((Hb * len(ELEV_PAL)).astype(int), 0, len(ELEV_PAL) - 1)
    rgb = np.array(ELEV_PAL, dtype=float)[idx].copy()
    gy, gx = np.gradient(Hb * 900, 1)
    slope = np.arctan(np.hypot(gx, gy)); aspect = np.arctan2(-gx, gy)
    az, alt = np.radians(315), np.radians(45)
    shade = np.clip(np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect), 0, 1)
    rgb *= (0.35 + 0.65 * shade[..., None])
    s = np.array(Image.fromarray(np.clip(sig, 0, 100).astype(np.uint8)).resize((shape, shape), Image.BILINEAR)).astype(float) / 100.0
    m = s > 0.2
    alpha = np.clip(s * 0.55, 0, 0.55)[..., None]
    rgb[m] = rgb[m] * (1 - alpha[m]) + np.array([90, 220, 190]) * alpha[m]
    img = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(img)
    sc = shape / float(N)
    for r in roads:
        pts = [(p[0] * sc, p[1] * sc) for p in r["path"]]
        d.line(pts, fill=(255, 255, 255), width=4)
    for st in settlements:
        x, y = st["x"] * sc, st["y"] * sc
        d.rectangle([x - 5, y - 5, x + 5, y + 5], fill=(255, 240, 80), outline=(40, 40, 40))
    d.text((12, 12), "Infra: white=road  yellow=settlement  cyan=signal", fill=(20, 25, 40))
    return img

def render_hydro(H, acc, order, flood, wetland, sea, river, lake, emin, emax, shape=768):
    Hn = (H - emin) / max(emax - emin, 1e-6)
    Hb = np.array(Image.fromarray(Hn.astype(np.float32), mode="F").resize((shape, shape), Image.BICUBIC))
    idx = np.clip((Hb * len(ELEV_PAL)).astype(int), 0, len(ELEV_PAL) - 1)
    rgb = np.array(ELEV_PAL, dtype=float)[idx].copy()
    gy, gx = np.gradient(Hb * 900, 1)
    slope = np.arctan(np.hypot(gx, gy)); aspect = np.arctan2(-gx, gy)
    az, alt = np.radians(315), np.radians(45)
    shade = np.clip(np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect), 0, 1)
    rgb *= (0.35 + 0.65 * shade[..., None])
    up = lambda m: upmask(m)
    if wetland is not None:
        rgb[up(wetland)] = rgb[up(wetland)] * 0.5 + np.array([70, 130, 120]) * 0.5
    if flood is not None:
        f = upmask(flood > 0.15) if flood.ndim == 2 and flood.max() <= 1 else None
        fb = np.array(Image.fromarray((np.clip(flood,0,1)*255).astype(np.uint8)).resize((shape,shape), Image.BILINEAR)).astype(float)/255.0
        m = fb > 0.12
        alpha = np.clip(fb, 0, 0.7)[..., None]
        rgb[m] = rgb[m]*(1-alpha[m]) + np.array([70, 160, 225])*alpha[m]
    if river is not None:
        rmask = upmask(river)
        rgb[rmask] = (20, 90, 200)
        if order is not None:
            ob = np.array(Image.fromarray(order.astype(np.uint8)).resize((shape, shape), Image.NEAREST))
            big = rmask & (ob >= 3)
            rgb[big] = (10, 60, 170)
    if lake is not None:
        rgb[upmask(lake)] = (30, 72, 150)
    if sea is not None:
        rgb[upmask(sea)] = (30, 80, 150)
    img = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(img)
    d.text((12, 12), "Hydrology: blue=river / dark=main river / light-cyan=flood risk / teal=wetland", fill=(255, 255, 255))
    return img


def _dilate(mask, n=1):
    m = mask.copy()
    for _ in range(n):
        m2 = m.copy()
        for dy, dx in ((1,0),(-1,0),(0,1),(0,-1)):
            m2 |= np.roll(np.roll(m, dy, 0), dx, 1)
        m = m2
    return m


def astar_path(H, slope_deg, cover, water, start, goal, max_slope=55, hazard=None, flood=None,
               avoid_center=None, avoid_radius=0.0, avoid_circles=None):
    """A*：起点/终点任意（用于道路）。"""
    n = H.shape[0]
    sy, sx = int(start[1]), int(start[0]); gy, gx = int(goal[1]), int(goal[0])
    passable = (~water) & (slope_deg < max_slope)
    if avoid_center is not None and avoid_radius > 0:
        yy, xx = np.ogrid[0:n, 0:n]
        passable &= ((xx - avoid_center[0]) ** 2 + (yy - avoid_center[1]) ** 2) > avoid_radius ** 2
    if avoid_circles:
        yy, xx = np.ogrid[0:n, 0:n]
        for (cx0, cy0, r0) in avoid_circles:
            passable &= ((xx - cx0) ** 2 + (yy - cy0) ** 2) > r0 ** 2
    if not (passable[sy, sx] and passable[gy, gx]):
        return None
    avoid = None
    if hazard is not None:
        valley = np.clip((blur(H, 8) - H) / (0.08 * (H.max() - H.min() + 1e-6)), 0, 1)
        fl = flood if flood is not None else 0.0
        risk = np.clip(hazard + fl, 0, 1.5)
        avoid = (1.0 + 1.2 * hazard + 1.0 * fl) * (1.0 + 1.2 * valley * risk)
    INF = float("inf")
    gscore = np.full((n, n), INF, dtype=np.float32)
    came = np.full((n, n, 2), -1, dtype=np.int32)
    closed = np.zeros((n, n), dtype=bool)
    gscore[sy, sx] = 0.0
    dirs = [(-1,0,1.0),(1,0,1.0),(0,-1,1.0),(0,1,1.0),(-1,-1,1.4142),(-1,1,1.4142),(1,-1,1.4142),(1,1,1.4142)]
    hc = lambda y, x: math.hypot(y - gy, x - gx) * CELL_M
    openh = [(hc(sy, sx), 0.0, sy, sx)]
    found = False
    while openh:
        f, gc, y, x = heapq.heappop(openh)
        if closed[y, x]: continue
        closed[y, x] = True
        if y == gy and x == gx:
            found = True; break
        for dy, dx, fac in dirs:
            ny, nx = y + dy, x + dx
            if ny < 0 or nx < 0 or ny >= n or nx >= n: continue
            if not passable[ny, nx] or closed[ny, nx]: continue
            d = CELL_M * fac
            sl = abs(slope_deg[ny, nx])
            c = d * (1.0 + (sl / 16.0) ** 2) * (1.0 + 0.6 * (1.0 - cover[ny, nx]))
            if avoid is not None:
                c *= float(avoid[ny, nx])
            ng = gc + c
            if ng < gscore[ny, nx]:
                gscore[ny, nx] = ng
                came[ny, nx] = (y, x)
                heapq.heappush(openh, (ng + hc(ny, nx), ng, ny, nx))
    if not found:
        return None
    path = []
    y, x = gy, gx
    while True:
        path.append([int(x), int(y)])
        if y == sy and x == sx: break
        py, px = came[y, x]
        if py < 0: break
        y, x = int(py), int(px)
    path.reverse()
    return path

def place_settlements(H, slope_deg, water, level, rng):
    want = {0: 0, 1: 1, 2: 2, 3: 3}.get(min(3, int(level)), 0)
    if want <= 0:
        return []
    n = H.shape[0]
    dist = np.full((n, n), 99, dtype=np.int16)
    dist[water] = 0
    cur = water.copy()
    for d in range(1, 12):
        nxt = _dilate(cur, 1)
        nxt &= ~(dist < d)
        dist[nxt] = d
        cur = nxt
    cand = (~water) & (slope_deg < 12) & (dist <= 10)
    score = np.where(cand, (10.0 - np.clip(dist, 0, 10)) / 10.0 * 0.6 + (1.0 - slope_deg / 40.0) * 0.4, -1)
    score += rng.random(score.shape) * 0.05
    idx = np.argsort(score.ravel())[::-1]
    chosen = []
    for flat in idx:
        if score.ravel()[flat] <= 0: break
        y, x = divmod(int(flat), n)
        if any((x - cx) ** 2 + (y - cy) ** 2 < 22 ** 2 for cx, cy in chosen):
            continue
        chosen.append((int(x), int(y)))
        if len(chosen) >= want: break
    return [{"x": x, "y": y} for x, y in chosen]

def build_roads(H, slope_deg, cover, water, settlements, level):
    if level <= 0 or not settlements:
        return []
    if len(settlements) == 1:
        n = H.shape[0]
        border = np.zeros((n, n), dtype=bool)
        border[0, :] = 1; border[-1, :] = 1; border[:, 0] = 1; border[:, -1] = 1
        cand = border & (~water) & (slope_deg < 50)
        if not cand.any():
            return []
        ys, xs = np.nonzero(cand)
        s0 = settlements[0]
        k = int(np.argmin((xs - s0["x"]) ** 2 + (ys - s0["y"]) ** 2))
        path = astar_path(H, slope_deg, cover, water, (s0["x"], s0["y"]), (int(xs[k]), int(ys[k])))
        return [{"a": 0, "b": -1, "path": path}] if path and len(path) > 1 else []
    pts = [(s["x"], s["y"]) for s in settlements]
    remaining = set(range(1, len(pts)))
    cur = 0
    roads = []
    while remaining:
        nxt = min(remaining, key=lambda i: (pts[i][0] - pts[cur][0]) ** 2 + (pts[i][1] - pts[cur][1]) ** 2)
        path = astar_path(H, slope_deg, cover, water, pts[cur], pts[nxt])
        if path and len(path) > 1:
            roads.append({"a": cur, "b": nxt, "path": path})
        remaining.remove(nxt)
        cur = nxt
    return roads

def signal_coverage(H, water, settlements, level):
    n = H.shape[0]
    base = {0: 0.02, 1: 0.35, 2: 0.65, 3: 0.95}.get(min(3, int(level)), 0.0)
    local = blur(H, 8)
    rngH = float(H.max() - H.min()) + 1e-6
    ridge = np.clip((H - local) / (0.15 * rngH), 0, 1)
    cov = base * (0.55 + 0.45 * ridge)
    for st in settlements:
        y, x = st["y"], st["x"]
        y0, y1 = max(0, y - 25), min(n, y + 26)
        x0, x1 = max(0, x - 25), min(n, x + 26)
        dy, dx = np.mgrid[y0:y1, x0:x1]
        d = np.hypot(dy - y, dx - x)
        cov[y0:y1, x0:x1] = np.maximum(cov[y0:y1, x0:x1], base * np.clip(1 - d / 22.0, 0, 1) * 0.9)
    cov = np.clip(cov * 100, 0, 100)
    return cov

def sample_points(mask, score, count, rng):
    idx = np.argsort(score.ravel())[::-1]
    n = mask.shape[0]
    out = []
    for flat in idx:
        if len(out) >= count: break
        f = int(flat)
        if not mask.ravel()[f]: continue
        y, x = divmod(f, n)
        out.append({"x": int(x), "y": int(y)})
    return out

HAZARD_NAMES = ["", "滑坡", "泥石流", "崩塌/落石"]

def hazard_points(haz_type, haz_risk, min_cells=40, max_points=40):
    """把连成片的危险区归并成危险点：位置、类型、风险、面积。"""
    from collections import deque
    mask = (haz_risk > 0) & (haz_type > 0)
    H, W = mask.shape
    seen = np.zeros_like(mask, dtype=bool)
    pts = []
    for y0 in range(H):
        for x0 in range(W):
            if not mask[y0, x0] or seen[y0, x0]:
                continue
            q = deque([(y0, x0)]); seen[y0, x0] = True
            cells = []
            while q:
                cy, cx = q.popleft(); cells.append((cy, cx))
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        ny, nx = cy + dy, cx + dx
                        if 0 <= ny < H and 0 <= nx < W and mask[ny, nx] and not seen[ny, nx]:
                            seen[ny, nx] = True; q.append((ny, nx))
            if len(cells) < min_cells:
                continue
            ys = np.array([c[0] for c in cells]); xs = np.array([c[1] for c in cells])
            tt = haz_type[ys, xs]
            typ = int(np.bincount(tt, minlength=4)[1:].argmax() + 1)
            risk = float(haz_risk[ys, xs].max())
            pts.append({"x": int(xs.mean()), "y": int(ys.mean()), "type": typ,
                        "risk": int(round(risk * 100)), "cells": len(cells)})
    pts.sort(key=lambda p: -p["risk"])
    return pts[:max_points]

HAZARD_COLORS = [(0, 0, 0), (255, 92, 46), (180, 86, 214), (255, 206, 64)]

def render_hazard(H, typ, risk, emin, emax, shape=768):
    Hn = (H - emin) / max(emax - emin, 1e-6)
    Hb = np.array(Image.fromarray(Hn.astype(np.float32), mode="F").resize((shape, shape), Image.BICUBIC))
    idx = np.clip((Hb * len(ELEV_PAL)).astype(int), 0, len(ELEV_PAL) - 1)
    rgb = np.array(ELEV_PAL, dtype=float)[idx]
    gy, gx = np.gradient(Hb * 900, 1)
    slope = np.arctan(np.hypot(gx, gy)); aspect = np.arctan2(-gx, gy)
    az, alt = np.radians(315), np.radians(45)
    shade = np.clip(np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect), 0, 1)
    rgb *= (0.35 + 0.65 * shade[..., None])
    Tt = np.array(Image.fromarray(typ.astype(np.uint8)).resize((shape, shape), Image.NEAREST))
    Rr = np.array(Image.fromarray((risk * 255).astype(np.uint8)).resize((shape, shape), Image.BILINEAR)).astype(float) / 255.0
    pal = np.array(HAZARD_COLORS, dtype=float)
    mask = Rr > 0.15
    alpha = np.clip(Rr * 1.2, 0, 0.85)[..., None]
    for t in (1, 2, 3):
        m = mask & (Tt == t)
        rgb[m] = rgb[m] * (1 - alpha[m]) + pal[t] * alpha[m]
    img = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(img)
    for i, name in enumerate(["", "滑坡", "泥石流", "崩塌/落石"]):
        if i:
            c = HAZARD_COLORS[i]
            d.rectangle([14, 14 + (i-1)*30, 34, 34 + (i-1)*30], fill=c)
            d.text((42, 16 + (i-1)*30), name, fill=(255, 255, 255))
    return img

def render_pressure(mslp, wind_dir, wind_speed, shape=768):
    """等压线图：底=气压色带，黑线=等压线，白箭头=地面风。"""
    Pb = np.array(Image.fromarray(mslp.astype(np.float32), mode="F").resize((shape, shape), Image.BICUBIC))
    lo, hi = float(Pb.min()), float(Pb.max())
    t = (Pb - lo) / max(hi - lo, 1e-6)
    rgb = np.zeros((shape, shape, 3))
    rgb[..., 0] = 60 + 190 * t
    rgb[..., 1] = 120 + 90 * t
    rgb[..., 2] = 200 + 50 * t
    img = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(img)
    step = 1.0
    level = math.ceil(lo / step) * step
    while level <= hi:
        band = np.abs(Pb - level) < 0.018
        img.paste((20, 25, 45), mask=Image.fromarray((band * 255).astype(np.uint8)))
        # 标注
        idx = np.argwhere(band)
        if len(idx) > 40:
            yy, xx = idx[len(idx) // 2]
            d.text((int(xx) + 4, int(yy) - 12), "%.1f" % level, fill=(250, 250, 255))
        level += step
    # wind arrows
    st = 64
    for y in range(32, shape, st):
        for x in range(32, shape, st):
            gy = int(y / shape * N); gx = int(x / shape * N)
            az = math.radians((wind_dir[gy, gx]) + 180.0)
            dx = math.sin(az); dy = -math.cos(az)
            L = 12 + 5 * min(float(wind_speed[gy, gx]), 12)
            x2 = x + dx * L; y2 = y + dy * L
            d.line([(x, y), (x2, y2)], fill=(255, 240, 180), width=2)
            d.ellipse([x2 - 2, y2 - 2, x2 + 2, y2 + 2], fill=(255, 240, 180))
    d.text((10, 10), "MSLP hPa  %.1f–%.1f   black=isobars   arrows=surface wind" % (lo, hi), fill=(15, 20, 35))
    return img

def generate(preset_id=None, seed=None, save=True, verbose=True):
    """生成一个世界，返回 (data, preset, seed)。"""
    if preset_id:
        preset = next(p for p in PRESETS if p["id"] == int(preset_id))
    else:
        preset = random.choice(PRESETS)
    if seed is None:
        seed = random.randint(1, 99999)
    if verbose:
        print("生成地点：#%d %s（%s，%s）  seed=%d" % (
            preset["id"], preset["name"], preset["climate"], "★" * preset["difficulty"], seed))
    Hn, sea = make_terrain(seed, preset)
    emin, emax = preset["elev_min"], preset["elev_max"]
    emax = emin + min(emax - emin, 1500)   # 10km 范围内局部高差上限 1500m
    H = emin + Hn * (emax - emin)
    iters = int(round(preset["erode"] * 90))
    sm0 = preset.get("smooth", 0.4)
    if iters > 0:
        H = erode(H, iters, seed=seed, jitter=max(0.08, 0.6 * (1 - sm0)))
        H = blur(H, 1)
        H = emin + (H - H.min()) / (H.max() - H.min()) * (emax - emin)
    # 地形柔和度：多轮平滑（先平滑，再加陡崖，保证崖壁锐利）
    sm = preset.get("smooth", 0.4)
    if sm > 0:
        H = blur(H, max(1, int(round(1 + sm * 20))))
        H = emin + (H - H.min()) / (H.max() - H.min()) * (emax - emin)
    # 陡崖 / 阶地：不规则阈值的 S 形陡坎
    c = preset.get("cliff", 0)
    if c:
        Hn2 = (H - emin) / max(emax - emin, 1e-6)
        nz = blur(fbm(np.random.default_rng(seed + 5), 3, 2, 0.5), 2)
        for lv in (0.32, 0.52, 0.72):
            Hn2 = Hn2 + c * 0.11 / (1.0 + np.exp(-(Hn2 - (lv + 0.06 * nz)) / 0.016))
        Hn2 = (Hn2 - Hn2.min()) / (Hn2.max() - Hn2.min())
        H = emin + Hn2 * (emax - emin)
    acc, tgt, bs = flow_accumulation(H + np.random.default_rng(seed).random(H.shape) * 1e-7)
    sink = (tgt == -1) & (sea == False if sea is not None else True)
    T, P = climate(H, preset)
    gy, gx = np.gradient(H, CELL_M)
    slope_deg = np.degrees(np.arctan(np.hypot(gx, gy)))
    diurnal, dryness = climate_extras(H, T, P)
    B, cover = biome_of(T, P, preset.get("force_biome"), slope_deg)
    if sea is not None:
        B = np.where(sea, 0, B)
        cover = np.where(sea, 0, cover)
    mslp, wind_speed, wind_dir = pressure_wind(H, T, P, cover, sea, preset, seed)
    wind_risk = np.clip((wind_speed - 8.0) / 6.0, 0, 1)   # 8m/s 起警，14m/s 满级
    wind_share = float((wind_risk > 0.25).mean())
    geo = preset.get("geo", {"hazard": 1.0, "rock": "岩石"})
    haz_type, haz_risk = hazards(H, slope_deg, cover, acc, sea, P, emin, emax, float(geo["hazard"]), geo["rock"])
    hz_pts = hazard_points(haz_type, haz_risk)
    river_mask = acc > 200
    river_order = strahler_order(H, tgt)
    flood = flood_risk(H, slope_deg, sea, river_mask, sink & (acc > 500), preset)
    wetland = (B == 8) & (~river_mask) & (~(sink & (acc > 500))) & ((sea == False) if sea is not None else True)
    wpts = water_points(river_mask, sink & (acc > 500), river_order)
    inf = preset.get("infra", {})
    res = preset.get("resources", {})
    rngS = np.random.default_rng(seed + 21)
    water_all = river_mask | (sink & (acc > 500)) | (sea if sea is not None else np.zeros_like(H, dtype=bool))
    settlements = place_settlements(H, slope_deg, water_all, inf.get("settlement", 0), rngS)
    roads = build_roads(H, slope_deg, cover, water_all, settlements, inf.get("road", 0))
    sig = signal_coverage(H, water_all, settlements, inf.get("signal", 0))
    food_score = cover * np.where(np.isin(B, [2, 3, 4, 6, 7]), 1.0, 0.2) + rngS.random(H.shape) * 0.1
    food_pts = sample_points((~water_all) & (cover > 0.35), food_score, {0: 0, 1: 4, 2: 8, 3: 14}.get(res.get("food", 0), 0), rngS)
    shelter_score = np.clip(slope_deg / 40.0, 0, 1) * 0.6 + cover * 0.4 + rngS.random(H.shape) * 0.1
    shelter_pts = sample_points((~water_all) & (slope_deg > 12), shelter_score, {0: 0, 1: 3, 2: 6, 3: 10}.get(res.get("shelter", 0), 0), rngS)
    route_info = plan_route(H, cover, sea, acc > 200, sink & (acc > 500), seed, haz_risk, flood)
    if verbose:
        print("elev %.0f–%.0f m | slope median %.1f p90 %.1f | cell %.1f m" % (
            H.min(), H.max(), np.percentile(slope_deg, 50), np.percentile(slope_deg, 90), CELL_M))
        print("biome:", {BIOMES[k][0]: int(v) for k, v in enumerate(np.bincount(B.ravel(), minlength=len(BIOMES))) if v})
    data = {
        "meta": {"preset_id": preset["id"], "preset_name": preset["name"], "climate": preset["climate"],
                 "difficulty": preset["difficulty"], "seed": seed, "size": N,
                 "extent_m": EXTENT_M, "cell_m": round(CELL_M, 2),
                 "elev_min": emin, "elev_max": emax,
                 "fauna": preset.get("fauna", []),
                 "fauna_rate": preset.get("fauna_rate", 0.2),
                 "weather_hazards": preset.get("weather_hazards", []),
                 "snowline_m": preset.get("snowline_m"),
                 "climate_summary": {"temp_min": int(np.floor(T.min())), "temp_max": int(np.ceil(T.max())),
                                     "precip_min": int(P.min()), "precip_max": int(P.max()),
                                     "wind_dir": int(wind_model(preset)[0]),
                                     "wind_speed": float(wind_model(preset)[1]),
                                     "regime": preset.get("regime", "westerly"),
                                     "month": preset.get("month", 7),
                                     "lat": preset.get("lat", 0),
                                     "diurnal_max": int(np.ceil(diurnal.max())),
                                     "wind_risk_share": round(wind_share * 100, 1),
                                     "rock": geo["rock"], "hazard_factor": float(geo["hazard"])}},
        "height": np.round(H).astype(int).flatten().tolist(),
        "biome": B.astype(int).flatten().tolist(),
        "temp": np.round(T).astype(int).flatten().tolist(),
        "precip": np.round(P).astype(int).flatten().tolist(),
        "river_mask": (acc > 200).astype(int).flatten().tolist(),
        "lake_mask": (sink & (acc > 500)).astype(int).flatten().tolist(),
        "sea_mask": (sea.astype(int).flatten().tolist() if sea is not None else [0] * (N * N)),
        "veg_cover": np.clip(np.round(cover * 100), 0, 100).astype(int).flatten().tolist(),
        "slope": np.round(slope_deg).astype(int).flatten().tolist(),
        "mslp": np.round(mslp * 10).astype(int).flatten().tolist(),
        "wind_speed": np.round(wind_speed).astype(int).flatten().tolist(),
        "wind_risk": np.round(wind_risk * 100).astype(int).flatten().tolist(),
        "hazard_type": haz_type.astype(int).flatten().tolist(),
        "hazard_risk": np.clip(np.round(haz_risk * 100), 0, 100).astype(int).flatten().tolist(),
        "hazard_points": hz_pts,
        "river_order": river_order.astype(int).flatten().tolist(),
        "flood_risk": np.clip(np.round(flood * 100), 0, 100).astype(int).flatten().tolist(),
        "wetland": wetland.astype(int).flatten().tolist(),
        "water_points": wpts,
        "settlements": settlements,
        "roads": roads,
        "signal_cov": sig.astype(int).flatten().tolist(),
        "food_points": food_pts,
        "shelter_points": shelter_pts,
        "wind_dir": np.round(wind_dir).astype(int).flatten().tolist(),
        "diurnal": np.round(diurnal).astype(int).flatten().tolist(),
        "dryness": np.round(dryness * 100).astype(int).flatten().tolist(),
        "route": route_info["route"] if route_info else [],
        "route_stats": route_info["stats"] if route_info else {},
        "biome_names": [b[0] for b in BIOMES],
        "biome_colors": [list(b[1]) for b in BIOMES],
    }
    if save:
        os.makedirs("data", exist_ok=True)
        render(H, acc, sink, B, sea, emin, emax).save("data/preview_biome.png")
        render_hazard(H, haz_type, haz_risk, emin, emax).save("data/preview_hazard.png")
        render_hydro(H, acc, river_order, flood, wetland, sea, river_mask, sink & (acc > 500), emin, emax).save("data/preview_hydro.png")
        render_infra(H, sig, settlements, roads, emin, emax).save("data/preview_infra.png")
        json.dump(data, open("data/terrain.json", "w"))
        os.makedirs("app/static", exist_ok=True)
        with open("app/static/earth.js", "w") as f:
            f.write("window.TERRAIN = " + json.dumps(data) + ";\n")
        if verbose:
            print("saved preview + terrain.json + app/static/earth.js")
    return data, preset, seed

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--preset", type=int, default=None)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()
    if args.list:
        for p in PRESETS:
            print("%2d  %s  (%s, %s)" % (p["id"], p["name"], p["climate"], "★" * p["difficulty"]))
        raise SystemExit
    generate(args.preset, args.seed)
