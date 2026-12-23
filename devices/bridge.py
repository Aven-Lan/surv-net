#!/usr/bin/env python3
"""SURV-NET 设备桥：把模拟世界状态通过 MQTT 同步到 ThingsBoard 三个设备。
用法： .venv/bin/python devices/bridge.py
前提： Flask 页面已在 http://127.0.0.1:5050 运行并生成过世界。
"""
import json, os, time, sys, threading
import requests
import paho.mqtt.client as mqtt

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(HERE, "tokens.json"), encoding="utf-8"))
STATE_URL = "http://127.0.0.1:5050/api/env/state"
HISTORY_URL = "http://127.0.0.1:5050/api/history"
STATE_FILE = os.path.join(HERE, "bridge_state.json")
TB_BASE = CFG.get("tb_http", "https://thingsboard.cloud").rstrip("/")
# Default to a quota-safe mode. Set SURV_BRIDGE_MODE=demo only for short demos.
BRIDGE_MODE = (os.environ.get("SURV_BRIDGE_MODE") or CFG.get("bridge_mode") or "low").lower()
LOW_KEYS = {
    "env-01": {"temp", "humidity", "pressure", "wind", "rain_rate", "light", "visibility",
               "battery", "elev", "hazard_risk", "hour", "top_alert", "top_alert_level",
               "alerts", "resting", "camping", "collapsed"},
    "wearable-01": {"hr", "spo2", "body_temp", "battery", "hydration", "energy", "fatigue",
                    "steps", "fall", "sos", "collapsed", "manual_sos", "collapse_cause"},
    "uav-01": {"status", "coverage", "area_km2", "battery", "hazard_points", "settlements"},
}

def _load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

def _save_state(state):
    try:
        tmp = STATE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f)
        os.replace(tmp, STATE_FILE)
    except Exception:
        pass


class TbRest:
    """Tenant REST fallback for the ThingsBoard Cloud MQTT transport outage."""
    def __init__(self, cfg):
        self.base = cfg.get("tb_http", "https://thingsboard.cloud").rstrip("/")
        self.username = cfg.get("tb_username")
        self.password = cfg.get("tb_password")
        self.enabled = bool(self.username and self.password)
        self.jwt = None
        self.jwt_at = 0.0
        self.ids = {}
        self.lock = threading.Lock()
        self.last_error = ""
        self.session = requests.Session()

    def _login(self):
        r = self.session.post(self.base + "/api/auth/login",
                              json={"username": self.username, "password": self.password}, timeout=15)
        r.raise_for_status()
        tok = r.json().get("token")
        if not tok:
            raise RuntimeError("login returned no token")
        self.jwt = tok
        self.jwt_at = time.time()

    def _ensure(self):
        if not self.enabled:
            return False
        if not self.jwt or time.time() - self.jwt_at > 1500:
            self._login()
        return True

    def _device_id(self, name):
        if name in self.ids:
            return self.ids[name]
        r = self.session.get(self.base + "/api/tenant/devices",
                             params={"textSearch": name, "pageSize": 100, "page": 0},
                             headers={"X-Authorization": "Bearer " + self.jwt}, timeout=15)
        if r.status_code == 401:
            self.jwt = None
            self._login()
            r = self.session.get(self.base + "/api/tenant/devices",
                                 params={"textSearch": name, "pageSize": 100, "page": 0},
                                 headers={"X-Authorization": "Bearer " + self.jwt}, timeout=15)
        r.raise_for_status()
        for d in r.json().get("data", []):
            if d.get("name") == name:
                self.ids[name] = d["id"]["id"]
                return self.ids[name]
        return None

    def save(self, name, entries):
        """entries: [{"ts": ms, "values": {...}}, ...]"""
        if not entries:
            return True
        with self.lock:
            try:
                if not self._ensure():
                    return False
                did = self._device_id(name)
                if not did:
                    self.last_error = "device not found"
                    return False
                url = self.base + "/api/plugins/telemetry/DEVICE/" + did + "/timeseries/ANY"
                headers = {"X-Authorization": "Bearer " + self.jwt}
                r = self.session.post(url, headers=headers, json=entries, timeout=8)
                if r.status_code == 401:
                    self.jwt = None
                    self._login()
                    headers = {"X-Authorization": "Bearer " + self.jwt}
                    r = self.session.post(url, headers=headers, json=entries, timeout=8)
                self.last_error = "" if r.status_code == 200 else ("HTTP " + str(r.status_code))
                return r.status_code == 200
            except Exception as e:
                self.last_error = type(e).__name__
                return False

class DeviceClient:
    def __init__(self, name, token, host):
        self.name = name
        self.host = host
        self.token = token
        self.rate = 2.0 if BRIDGE_MODE == "demo" else 18.0
        self.last = 0.0
        self.calibrated = False
        self.connected = False
        self.last_ms = _load_state().get(name)
        self.rest = None
        self.need_backfill = True
        self.transport = None
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="survball-" + name)
        self.client.username_pw_set(token)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message

    def connect(self):
        self.client.connect(self.host, 1883, 60)
        self.client.loop_start()

    def _on_connect(self, client, userdata, flags, rc, properties=None):
        try:
            ok = (rc == 0 or getattr(rc, "is_failure", True) is False)
        except Exception:
            ok = True
        self.connected = ok
        if not ok:
            print("[%s] mqtt connect failed rc=%s (will retry; REST fallback if available)" % (self.name, rc), flush=True)
            return
        self.need_backfill = True
        client.subscribe("v1/devices/me/rpc/request/+")
        print("[%s] connected rc=%s" % (self.name, rc), flush=True)

    def _on_disconnect(self, client, userdata, flags, rc, properties=None):
        self.connected = False
        print("[%s] disconnected rc=%s" % (self.name, rc), flush=True)

    def _save_marker(self, ms):
        self.last_ms = int(ms)
        st = _load_state()
        st[self.name] = self.last_ms
        _save_state(st)

    def _set_transport(self, mode):
        if self.transport == mode:
            return
        self.transport = mode
        st = _load_state()
        st["_transport"] = {"mode": mode, "at": int(time.time() * 1000)}
        _save_state(st)
        print("[%s] transport = %s" % (self.name, mode), flush=True)

    def _backfill_payload(self, s):
        if self.name == "env-01":
            keys = ("temp", "humidity", "pressure", "wind", "rain_rate", "visibility",
                    "elev", "battery", "hazard_risk", "hour")
            data = {k: s[k] for k in keys if k in s}
        elif self.name == "wearable-01":
            keys = ("hr", "spo2", "body_temp", "hydration", "energy", "fatigue", "steps", "w_battery")
            data = {k: s[k] for k in keys if k in s}
        else:
            data = {"status": "surveyed", "coverage": 100, "area_km2": 100, "battery": 100}
        data["offline_backfill"] = 1
        return data

    def maybe_backfill(self):
        if not self.need_backfill:
            return
        if not self.client.is_connected() and not (self.rest and self.rest.enabled):
            return
        self.need_backfill = False
        try:
            hist = requests.get(HISTORY_URL, timeout=3).json()
        except Exception:
            self.need_backfill = True
            return
        samples = sorted([s for s in (hist.get("samples") or []) if isinstance(s, dict) and s.get("ts_ms")],
                         key=lambda s: int(s["ts_ms"]))
        if self.last_ms is None:
            if samples:
                self._save_marker(max(int(s["ts_ms"]) for s in samples))
            else:
                self._save_marker(int(time.time() * 1000))
            print("[%s] baseline marker %s" % (self.name, self.last_ms), flush=True)
            return
        pending = [s for s in samples if int(s["ts_ms"]) > int(self.last_ms)]
        if not pending:
            return
        first_t = pending[0].get("t")
        last_t = pending[-1].get("t")
        sent = 0
        if self.rest and self.rest.enabled:
            # Tenant REST fallback; batch to keep the backlog fast.
            for i in range(0, len(pending), 80):
                chunk = pending[i:i + 80]
                entries = []
                for sample in chunk:
                    data = self._backfill_payload(sample)
                    data["offline_backfill_from"] = first_t
                    data["offline_backfill_to"] = last_t
                    data["offline_backfill_samples"] = len(pending)
                    entries.append({"ts": int(sample["ts_ms"]), "values": data})
                if not self.rest.save(self.name, entries):
                    print("[%s] REST backfill failed (%s); skip old backlog and continue live" %
                          (self.name, getattr(self.rest, "last_error", "?")), flush=True)
                    self.need_backfill = False
                    return
                sent += len(chunk)
                self._save_marker(int(chunk[-1]["ts_ms"]))
                self._set_transport("rest")
            summary = {"offline_backfill": 1, "offline_backfill_samples": len(pending),
                       "offline_backfill_from": first_t, "offline_backfill_to": last_t}
            self.rest.save(self.name, [{"ts": int(time.time() * 1000), "values": summary}])
            mode = "REST"
        else:
            # Old device HTTP API path (kept if tenant credentials are unavailable).
            for s in pending:
                data = self._backfill_payload(s)
                data["offline_backfill_from"] = first_t
                data["offline_backfill_to"] = last_t
                data["offline_backfill_samples"] = len(pending)
                payload = {"ts": int(s["ts_ms"]), "values": data}
                try:
                    r = requests.post(TB_BASE + "/api/v1/" + self.token + "/telemetry",
                                      json=payload, timeout=10)
                    ok = r.status_code == 200
                except Exception:
                    ok = False
                if not ok:
                    self.need_backfill = True
                    return
                sent += 1
                self._save_marker(int(s["ts_ms"]))
            summary = {"offline_backfill": 1, "offline_backfill_samples": len(pending),
                       "offline_backfill_from": first_t, "offline_backfill_to": last_t}
            try:
                requests.post(TB_BASE + "/api/v1/" + self.token + "/telemetry", json=summary, timeout=10)
            except Exception:
                pass
            mode = "device HTTP"
        try:
            st = _load_state()
            bf = st.get("_backfill") if isinstance(st.get("_backfill"), dict) else {}
            bf[self.name] = {"at": int(time.time() * 1000), "samples": len(pending),
                             "from": first_t, "to": last_t}
            st["_backfill"] = bf
            _save_state(st)
        except Exception:
            pass
        print("[%s] backfilled %d samples via %s, sim t %s..%s" % (self.name, sent, mode, first_t, last_t), flush=True)

    def _on_message(self, client, userdata, msg):
        topic = msg.topic
        try:
            payload = json.loads(msg.payload.decode())
        except Exception:
            payload = {}
        if "/rpc/request/" in topic:
            req_id = topic.rsplit("/", 1)[-1]
            method = payload.get("method")
            params = payload.get("params")
            print("[%s] RPC %s %s" % (self.name, method, params), flush=True)
            if method == "set_rate" and isinstance(params, dict):
                try:
                    self.rate = max(0.5, min(60.0, float(params.get("seconds", 2))))
                except Exception:
                    pass
            if method == "calibrate":
                self.calibrated = True
            if method == "sos":
                try:
                    requests.post("http://127.0.0.1:5050/api/sos", timeout=3)
                except Exception:
                    pass
            if method == "clear_sos":
                try:
                    requests.post("http://127.0.0.1:5050/api/sos/clear", timeout=3)
                except Exception:
                    pass
            resp = {"ok": True, "method": method, "device": self.name}
            client.publish("v1/devices/me/rpc/response/" + str(req_id), json.dumps(resp))
            self.publish_telemetry(force=True)

    def publish_telemetry(self, force=False):
        now = time.time()
        if not force and now - self.last < self.rate:
            return
        if self.need_backfill:
            return
        if (not self.client.is_connected()) and not (self.rest and self.rest.enabled):
            return
        self.last = now
        try:
            st = requests.get(STATE_URL, timeout=2).json()
            if isinstance(st, dict) and "error" in st:
                return
        except Exception:
            return
        if self.name == "env-01":
            data = {}
            for k in ("temp", "humidity", "pressure", "wind", "rain_rate", "rain_accum", "light",
                      "uv", "feels", "efield", "visibility", "snow_depth", "snowfall", "so2", "co2",
                      "battery", "elev", "hazard_risk", "fog_level", "haze", "slope", "hour",
                      "x", "y", "solar", "speed", "rest_reason", "route_version", "max_level"):
                if k in st:
                    data[k] = st[k]
            data["resting"] = 1 if st.get("resting") else 0
            data["waiting"] = 1 if st.get("waiting") else 0
            data["camping"] = 1 if st.get("camping") else 0
            data["descending"] = 1 if st.get("descending") else 0
            data["slow_walk"] = 1 if st.get("slow_walk") else 0
            data["collapsed"] = 1 if st.get("collapsed") else 0
            data["collapse_cause"] = (st.get("collapsed") or {}).get("cause", "")
            alerts = st.get("alerts") or []
            data["alerts"] = len(alerts)
            top = max(alerts, key=lambda a: a.get("level", 0)) if alerts else None
            data["top_alert"] = top["name"] if top else ""
            data["top_alert_level"] = top["level"] if top else 0
            data["top_alert_msg"] = top["msg"] if top else ""
            b = st.get("beast")
            data["beast"] = b["name"] if b else ""
            data["beast_distance"] = b["distance_m"] if b else 0
            data["lightning"] = 1 if st.get("lightning") else 0
            data["avalanche"] = 1 if st.get("avalanche") else 0
            data["quake_mag"] = (st.get("earthquake") or {}).get("mag", 0)
            data["report_rate"] = self.rate
            data["calibrated"] = 1 if self.calibrated else 0
        elif self.name == "wearable-01":
            w = st.get("wearable", {})
            data = {}
            for k in ("hr", "spo2", "body_temp", "steps", "battery", "hydration", "energy", "fatigue", "fall", "sos"):
                if k in w:
                    data[k] = w[k]
            data["collapsed"] = 1 if st.get("collapsed") else 0
            data["collapse_cause"] = (st.get("collapsed") or {}).get("cause", "")
            data["manual_sos"] = 1 if st.get("manual_sos") else 0
        else:
            data = {"status": "surveyed", "coverage": 100, "area_km2": 100,
                    "battery": 100,
                    "preset_id": st.get("preset_id"), "seed": st.get("seed"),
                    "hazard_points": st.get("hazard_points_count", 0),
                    "settlements": st.get("settlements_count", 0)}
        if BRIDGE_MODE == "low":
            keep = LOW_KEYS.get(self.name)
            if keep:
                data = {k: v for k, v in data.items() if k in keep}
        sent = False
        mode = ""
        if self.client.is_connected():
            info = self.client.publish("v1/devices/me/telemetry", json.dumps(data))
            sent = (getattr(info, "rc", 1) == mqtt.MQTT_ERR_SUCCESS and self.client.is_connected())
            mode = "mqtt"
        elif self.rest and self.rest.enabled:
            sent = self.rest.save(self.name, [{"ts": int(time.time() * 1000), "values": data}])
            mode = "rest"
        if sent:
            self._save_marker(int(time.time() * 1000))
            self._set_transport(mode)
        elif mode == "rest":
            now2 = time.time()
            if now2 - getattr(self, "last_rest_log", 0) > 15:
                self.last_rest_log = now2
                print("[%s] REST publish failed (%s); retrying" %
                      (self.name, getattr(self.rest, "last_error", "?")), flush=True)

def main():
    host = CFG.get("tb_host", "mqtt.thingsboard.cloud")
    print("bridge mode:", BRIDGE_MODE, "| low-quota interval:", "18s" if BRIDGE_MODE != "demo" else "2s", flush=True)
    rest = TbRest(CFG)
    if rest.enabled:
        print("REST fallback ready", flush=True)
    clients = []
    for key, name in (("uav", "uav-01"), ("wearable", "wearable-01"), ("env", "env-01")):
        tok = CFG.get(key)
        if not tok:
            continue
        c = DeviceClient(name, tok, host)
        c.rest = rest
        try:
            c.connect()
            clients.append(c)
        except Exception as e:
            print("connect failed", name, e, flush=True)
    print("bridge started; polling", STATE_URL, flush=True)
    try:
        while True:
            for c in clients:
                c.maybe_backfill()
            for c in clients:
                c.publish_telemetry()
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    main()
