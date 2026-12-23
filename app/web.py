"""SURV-NET Flask Web/API 层。

所有 URL、返回字段与页面交互保持拆分前不变；Runtime 位于 runtime.py，
ThingsBoard 配置、登录、设备查找、RPC 和遥测读取位于 tb_service.py。
"""
import csv
import html
import json
import io
import os
import shutil
import time

from flask import Flask, Response, jsonify, render_template, request

import worldgen
from runtime import Runtime
import tb_service

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

RUNTIME = None
LAST_T = None

app = Flask(__name__, template_folder=os.path.join(HERE, "templates"),
            static_folder=os.path.join(HERE, "static"))
app.jinja_env.auto_reload = True
app.config["TEMPLATES_AUTO_RELOAD"] = True

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/presets")
def presets():
    return jsonify([{"id": p["id"], "name": p["name"], "climate": p["climate"],
                     "difficulty": p["difficulty"], "shape": p["shape"]} for p in worldgen.PRESETS])

@app.route("/api/generate")
def generate():
    pid = request.args.get("preset", type=int)
    seed = request.args.get("seed", type=int)
    try:
        data, preset, used_seed = worldgen.generate(pid, seed, save=True, verbose=False)
        global RUNTIME
        RUNTIME = Runtime(data)
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    for k in ("temp", "precip", "mslp"):
        data.pop(k, None)
    data["route_version"] = RUNTIME.route_version
    global LAST_T
    LAST_T = data
    shutil.copyfile(os.path.join(ROOT, "data", "preview_biome.png"),
                    os.path.join(HERE, "static", "preview.png"))
    shutil.copyfile(os.path.join(ROOT, "data", "preview_hazard.png"),
                    os.path.join(HERE, "static", "preview_hazard.png"))
    shutil.copyfile(os.path.join(ROOT, "data", "preview_hydro.png"),
                    os.path.join(HERE, "static", "preview_hydro.png"))
    shutil.copyfile(os.path.join(ROOT, "data", "preview_infra.png"),
                    os.path.join(HERE, "static", "preview_infra.png"))
    return Response(json.dumps(data, ensure_ascii=False), mimetype="application/json")

@app.route("/api/current")
def current_world():
    if RUNTIME is None or LAST_T is None:
        return jsonify({"error": "no world"}), 404
    T = dict(LAST_T)
    T["route"] = RUNTIME.route
    T["route_version"] = RUNTIME.route_version
    T["route_stats"] = RUNTIME._stats(RUNTIME.route[RUNTIME.pos:])
    return Response(json.dumps(T, ensure_ascii=False), mimetype="application/json")

@app.route("/api/route/select", methods=["POST"])
def route_select():
    if RUNTIME is None:
        return jsonify({"error": "no world"}), 400
    body = request.get_json(silent=True) or {}
    return jsonify(RUNTIME.select_route(body.get("mode", "water")))

@app.route("/api/env/state")
def env_state():
    if RUNTIME is None:
        return jsonify({"error": "no world"}), 400
    return jsonify(RUNTIME.env_state(accumulate_rain=False, record=False))

def _history_snapshot():
    if RUNTIME is None:
        return None
    samples, events, source = RUNTIME.history, RUNTIME.events, "memory"
    if RUNTIME.store:
        try:
            db_samples = RUNTIME.store.samples(RUNTIME.run_id, 720)
            db_events = RUNTIME.store.events(RUNTIME.run_id, 300)
            if db_samples:
                samples, events, source = db_samples, db_events, "sqlite"
        except Exception as e:
            print("history store read failed:", e, flush=True)
    return samples, events, source


@app.route("/api/history")
def history():
    data = _history_snapshot()
    if data is None:
        return jsonify({"error": "no world"}), 400
    samples, events, source = data
    return jsonify({"samples": samples, "events": events, "store": source})


def _csv_text(rows, fields):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({field: row.get(field, "") for field in fields})
    return out.getvalue()


@app.route("/api/history/export")
def history_export():
    """Export event log or sample history as UTF-8 CSV with a download filename."""
    kind = request.args.get("kind", "events")
    if kind not in ("events", "samples"):
        return jsonify({"error": "kind must be events or samples"}), 400
    data = _history_snapshot()
    if data is None:
        return jsonify({"error": "no world"}), 400
    samples, events, _source = data
    if kind == "events":
        fields = ["t", "hour", "type", "level", "msg"]
        rows = events
        filename = "survnet_events.csv"
    else:
        keys = set()
        for sample in samples:
            keys.update(sample.keys())
        fields = ["t", "hour"] + sorted(k for k in keys if k not in ("t", "hour"))
        rows = samples
        filename = "survnet_samples.csv"
    body = "﻿" + _csv_text(rows, fields)
    return Response(body, mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="%s"' % filename})


def _clock_text(t, hour):
    try:
        t = float(t)
        hour = float(hour)
        hh = int(hour % 24)
        mm = int(round((hour - int(hour)) * 60))
        if mm >= 60:
            hh = (hh + 1) % 24
            mm = 0
        return "D%d %02d:%02d" % (int(t // 1440) + 1, hh, mm)
    except Exception:
        return "—"


@app.route("/api/history/print")
def history_print():
    """Printable event log and recent sample table (browser Print / Save as PDF)."""
    data = _history_snapshot()
    if data is None:
        return "No world generated.", 400
    samples, events, source = data
    samples = samples[-50:]
    kind_map = {"alert": "告警", "camp": "扎营", "dawn": "天亮", "goal": "终点",
                "wake": "起身", "water": "取水"}
    ev_rows = []
    for idx, event in enumerate(events, 1):
        level = max(0, min(4, int(event.get("level") or 0)))
        ev_rows.append(
            "<tr><td>%d</td><td>%s</td><td>%s</td><td>%d</td><td>%s</td></tr>" % (
                idx,
                html.escape(_clock_text(event.get("t"), event.get("hour"))),
                html.escape(kind_map.get(event.get("type"), str(event.get("type") or "事件"))),
                level,
                html.escape(str(event.get("msg") or "")),
            )
        )
    env_cols = [
        ("temp", "温度 ℃"), ("humidity", "湿度 %"), ("pressure", "气压 hPa"),
        ("rain_rate", "雨强 mm/h"), ("wind", "风速 m/s"), ("visibility", "能见度 m"),
    ]
    body_cols = [
        ("hr", "心率"), ("spo2", "血氧 %"), ("body_temp", "体温 ℃"),
        ("hydration", "水分 %"), ("energy", "能量 %"), ("fatigue", "疲劳"),
    ]
    def table_rows(cols):
        rows = []
        for sample in samples:
            cells = ["<td>%s</td>" % html.escape(_clock_text(sample.get("t"), sample.get("hour")))]
            for key, _label in cols:
                val = sample.get(key, "")
                if isinstance(val, float):
                    val = round(val, 1)
                cells.append("<td>%s</td>" % html.escape(str(val)))
            rows.append("<tr>" + "".join(cells) + "</tr>")
        return "".join(rows), "".join("<th>%s</th>" % html.escape(label) for _key, label in cols)
    env_rows, env_head = table_rows(env_cols)
    body_rows, body_head = table_rows(body_cols)
    doc = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>SURV-NET 运行日志</title>
<style>
@page { size: A4; margin: 13mm 12mm; }
body { font-family: "Songti SC", SimSun, serif; color: #111; font-size: 10pt; line-height: 1.45; }
h1 { font-size: 18pt; margin: 0 0 4mm; }
h2 { font-size: 13pt; margin: 6mm 0 2mm; }
.meta { color: #555; font-size: 9pt; margin-bottom: 4mm; }
table { width: 100%%; border-collapse: collapse; table-layout: fixed; }
table.sample th, table.sample td { white-space: nowrap; }
table.sample td:first-child, table.sample th:first-child { width: 15%%; }
th, td { border: 1px solid #999; padding: 2.2mm 1.6mm; vertical-align: top; word-break: break-all; }
th { background: #eee; font-weight: 600; }
td:nth-child(1), th:nth-child(1) { width: 8%%; }
td:nth-child(2), th:nth-child(2) { width: 16%%; }
td:nth-child(3), th:nth-child(3) { width: 12%%; }
td:nth-child(4), th:nth-child(4) { width: 8%%; }
.note { color: #555; font-size: 8.5pt; margin-top: 2mm; }
@media print { .no-print { display: none; } }
</style></head><body>
<h1>SURV-NET 运行日志与历史样本</h1>
<div class="meta">导出时间：%s / 数据源：%s / 事件 %d 条 / 最近样本 %d 条</div>
<h2>事件日志</h2>
<table class="event"><thead><tr><th>序号</th><th>时间</th><th>类型</th><th>等级</th><th>内容</th></tr></thead>
<tbody>%s</tbody></table>
<h2>最近历史样本（环境）</h2>
<table class="sample"><thead><tr><th>时间</th>%s</tr></thead><tbody>%s</tbody></table>
<h2>最近历史样本（身体）</h2>
<table class="sample"><thead><tr><th>时间</th>%s</tr></thead><tbody>%s</tbody></table>
<div class="note">完整历史样本可在日志面板使用“导出样本 CSV”输出；事件日志可使用“导出事件 CSV”输出。</div>
<button class="no-print" onclick="window.print()">打印 / 保存为 PDF</button>
<script>window.addEventListener('load', function(){ setTimeout(function(){ window.print(); }, 300); });</script>
</body></html>""" % (time.strftime("%Y-%m-%d %H:%M:%S"), html.escape(source),
                         len(events), len(samples), "".join(ev_rows), env_head, env_rows, body_head, body_rows)
    return Response(doc, mimetype="text/html; charset=utf-8")

@app.route("/api/offline/status")
def offline_status():
    if RUNTIME is None:
        return jsonify({"ok": False, "error": "no world"}), 400
    try:
        with open(os.path.join(ROOT, "devices", "bridge_state.json"), encoding="utf-8") as f:
            state = json.load(f)
    except Exception:
        state = {}
    now = int(time.time() * 1000)
    names = ("env-01", "wearable-01", "uav-01")
    hist = [x for x in RUNTIME.history if isinstance(x, dict) and x.get("ts_ms")]
    devices = {}
    ages = []
    for name in names:
        try:
            marker = int(state.get(name) or 0)
        except Exception:
            marker = 0
        if marker:
            pending = sum(1 for x in hist if int(x["ts_ms"]) > marker)
            age = max(0.0, (now - marker) / 1000.0)
            ages.append(age)
        else:
            pending = len(hist)
            age = None
        devices[name] = {"last_upload_ms": marker or None,
                         "last_upload_ago_s": (round(age, 1) if age is not None else None),
                         "pending": pending}
    pending_total = max([d["pending"] for d in devices.values()] or [0])
    bridge_online = (len(ages) == len(names) and all(a <= 20 for a in ages))
    bfraw = state.get("_backfill") if isinstance(state.get("_backfill"), dict) else {}
    last_bf = None
    for name, info in bfraw.items():
        if not isinstance(info, dict):
            continue
        if last_bf is None or int(info.get("at", 0)) > int(last_bf.get("at", 0)):
            last_bf = {"device": name, "at": int(info.get("at", 0)),
                       "samples": int(info.get("samples", 0)),
                       "from": info.get("from"), "to": info.get("to")}
    if last_bf is not None:
        last_bf["ago_s"] = round(max(0.0, (now - last_bf["at"]) / 1000.0), 1)
    tr = state.get("_transport") if isinstance(state.get("_transport"), dict) else {}
    return jsonify({"ok": True, "pending_total": pending_total,
                    "bridge_online": bridge_online,
                    "transport": tr.get("mode"),
                    "last_upload_ago_s": (round(max(ages), 1) if ages else None),
                    "devices": devices, "last_backfill": last_bf,
                    "history_samples": len(hist)})


@app.route("/api/env/move", methods=["POST"])
def env_move():
    if RUNTIME is None:
        return jsonify({"error": "no world"}), 400
    body = request.get_json(silent=True) or {}
    steps = int(body.get("steps", 8))
    RUNTIME.manual_rest = False
    RUNTIME.advance(steps, 10)
    return jsonify(RUNTIME.env_state())

@app.route("/api/env/rest", methods=["POST"])
def env_rest():
    if RUNTIME is None:
        return jsonify({"error": "no world"}), 400
    RUNTIME.manual_rest = True
    RUNTIME.advance(0, 10)
    return jsonify(RUNTIME.env_state())

@app.route("/api/env/camp", methods=["POST"])
def env_camp():
    if RUNTIME is None:
        return jsonify({"error": "no world"}), 400
    RUNTIME.start_camping()
    return jsonify(RUNTIME.env_state(accumulate_rain=False, record=False))

@app.route("/api/env/reset", methods=["POST"])
def env_reset():
    if RUNTIME is None:
        return jsonify({"error": "no world"}), 400
    RUNTIME.reset()
    return jsonify(RUNTIME.env_state(accumulate_rain=False, record=False))


@app.route("/api/tb/rpc", methods=["POST"])
def tb_rpc():
    body = request.get_json(silent=True) or {}
    device = body.get("device", "env-01")
    method = body.get("method", "request_report")
    params = body.get("params") or {}
    try:
        ok, status, val = tb_service.rpc(device, method, params)
        return jsonify({"ok": ok, "status": status, "response": val})
    except tb_service.DeviceNotFound:
        return jsonify({"ok": False, "error": "device not found"}), 404
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500

@app.route("/api/tb/telemetry")
def tb_telemetry():
    device = request.args.get("device", "env-01")
    keys = request.args.get("keys", "temp,rain_rate,hr,spo2,visibility,snow_depth")
    try:
        out = tb_service.telemetry(device, keys)
        return jsonify({"ok": True, "device": device, "telemetry": out})
    except tb_service.DeviceNotFound:
        return jsonify({"ok": False, "error": "device not found"}), 404
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500

@app.route("/api/sos/clear", methods=["POST"])
def sos_clear():
    if RUNTIME is not None:
        RUNTIME.manual_sos = False
        RUNTIME.sos = False
        if not RUNTIME.collapsed:
            RUNTIME.fall_streak = 0
            RUNTIME.fall_ttl = 0
    return jsonify({"ok": True})

@app.route("/api/sos", methods=["POST"])
def sos():
    if RUNTIME is None:
        return jsonify({"error": "no world"}), 400
    RUNTIME.manual_sos = True
    return jsonify({"ok": True})

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5050, debug=False, threaded=True)
