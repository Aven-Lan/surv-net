"""ThingsBoard Cloud service adapter.

配置读取、登录、设备查找、双向 RPC 和遥测读取集中在这里；Flask 路由只负责
HTTP 参数解析和 JSON 响应。接口行为与拆分前 web.py 中的代理保持一致。
"""
import json
import os
import time

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class DeviceNotFound(Exception):
    """设备名在 ThingsBoard 中不存在。"""


def load_config():
    with open(os.path.join(ROOT, "devices", "tokens.json"), encoding="utf-8") as f:
        return json.load(f)


def login(cfg):
    last = None
    for _ in range(3):
        try:
            r = requests.post(
                cfg["tb_http"].rstrip("/") + "/api/auth/login",
                json={"username": cfg["tb_username"], "password": cfg["tb_password"]},
                timeout=20,
            )
            r.raise_for_status()
            return r.json()["token"]
        except Exception as e:
            last = e
            time.sleep(0.6)
    raise last


def device_id(cfg, jwt, name):
    base = cfg["tb_http"].rstrip("/")
    last = None
    for _ in range(3):
        try:
            r = requests.get(
                base + "/api/tenant/devices",
                params={"textSearch": name, "pageSize": 100, "page": 0},
                headers={"X-Authorization": "Bearer " + jwt},
                timeout=20,
            )
            r.raise_for_status()
            for d in r.json().get("data", []):
                if d.get("name") == name:
                    return d["id"]["id"]
            return None
        except Exception as e:
            last = e
            time.sleep(0.4)
    raise last


def rpc(device, method, params):
    cfg = load_config()
    jwt = login(cfg)
    did = device_id(cfg, jwt, device)
    if not did:
        raise DeviceNotFound(device)
    base = cfg["tb_http"].rstrip("/")
    r = requests.post(
        base + "/api/plugins/rpc/twoway/" + did,
        headers={"X-Authorization": "Bearer " + jwt, "Content-Type": "application/json"},
        json={"method": method, "params": params},
        timeout=15,
    )
    try:
        val = r.json()
    except Exception:
        val = r.text
    return r.status_code == 200, r.status_code, val


def telemetry(device, keys):
    cfg = load_config()
    jwt = login(cfg)
    did = device_id(cfg, jwt, device)
    if not did:
        raise DeviceNotFound(device)
    base = cfg["tb_http"].rstrip("/")
    r = requests.get(
        base + "/api/plugins/telemetry/DEVICE/" + did + "/values/timeseries",
        params={"keys": keys},
        headers={"X-Authorization": "Bearer " + jwt},
        timeout=20,
    )
    raw = r.json()
    out = {}
    for k, arr in raw.items():
        if arr:
            out[k] = arr[-1]["value"]
    return out
