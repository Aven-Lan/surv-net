#!/usr/bin/env python3
"""从 devices/tokens.new.json 读取新账号，自动检测 EU/Global 区域，
创建/查找三台设备，写入 Access Token，并把结果保存到 devices/tokens.json。

用法：
    .venv/bin/python devices/provision_account.py

用户只需要在 devices/tokens.new.json 填写 tb_username / tb_password。
"""
import json, os, shutil, sys, time
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
NEW = os.path.join(HERE, "tokens.new.json")
OLD = os.path.join(HERE, "tokens.json")
BACKUP = os.path.join(HERE, "tokens.old.json")
REGIONS = {
    "eu": ("https://eu.thingsboard.cloud", "mqtt.eu.thingsboard.cloud"),
    "global": ("https://thingsboard.cloud", "mqtt.thingsboard.cloud"),
}
NAMES = {"uav": "uav-01", "wearable": "wearable-01", "env": "env-01"}


def fail(msg):
    print(msg, flush=True)
    sys.exit(1)


def login(base, user, pwd, session):
    r = session.post(base + "/api/auth/login", json={"username": user, "password": pwd}, timeout=25)
    return r


def choose_region(cfg, session):
    user = str(cfg.get("tb_username", "")).strip()
    pwd = str(cfg.get("tb_password", "")).strip()
    if not user or not pwd or "你的" in user or "你的" in pwd:
        fail("请先在 devices/tokens.new.json 填 tb_username / tb_password，保存后再运行。")
    wanted = str(cfg.get("tb_region", "auto")).strip().lower()
    order = ["eu", "global"] if wanted in ("", "auto") else ([wanted] if wanted in REGIONS else [])
    if not order:
        fail("tb_region 只能是 auto、eu 或 global。")
    for region in order:
        base, host = REGIONS[region]
        try:
            r = login(base, user, pwd, session)
        except Exception as e:
            print(f"{region}: 网络异常 {type(e).__name__}", flush=True)
            continue
        if r.status_code == 200:
            return region, base, host, user, pwd
        print(f"{region}: 登录返回 HTTP {r.status_code}", flush=True)
    fail("新账号在 EU/Global 都登录失败，请确认区域和邮箱/密码。")


def main():
    if not os.path.exists(NEW):
        fail("缺少 devices/tokens.new.json。")
    cfg = json.load(open(NEW, encoding="utf-8"))
    session = requests.Session()
    region, base, host, user, pwd = choose_region(cfg, session)
    print("账号区域:", region, "| 登录成功", flush=True)
    r = login(base, user, pwd, session)
    jwt = r.json()["token"]
    H = {"X-Authorization": "Bearer " + jwt, "Content-Type": "application/json"}

    tokens = {}
    for key, name in NAMES.items():
        rr = session.get(base + "/api/tenant/devices", headers=H,
                         params={"textSearch": name, "pageSize": 100, "page": 0}, timeout=25)
        if rr.status_code != 200:
            fail(f"{name}: 查询设备失败 HTTP {rr.status_code}")
        dev = next((d for d in rr.json().get("data", []) if d.get("name") == name), None)
        if dev:
            print("已存在设备:", name, flush=True)
        else:
            rr = session.post(base + "/api/device", headers=H,
                              json={"name": name, "type": "default"}, timeout=25)
            if rr.status_code not in (200, 201):
                fail(f"{name}: 创建设备失败 HTTP {rr.status_code}")
            dev = rr.json()
            print("已创建设备:", name, flush=True)
        did = dev["id"]["id"]
        rr = session.get(base + "/api/device/" + did + "/credentials", headers=H, timeout=25)
        if rr.status_code != 200:
            fail(f"{name}: 读取 Access Token 失败 HTTP {rr.status_code}")
        tok = rr.json().get("credentialsId")
        if not tok:
            fail(f"{name}: 返回的 Access Token 为空")
        tokens[key] = tok
        print(f"{name}: Access Token 已获取", flush=True)

    # Keep a backup of the previous account setup.
    if os.path.exists(OLD):
        shutil.copy2(OLD, BACKUP)
        print("旧 tokens.json 已备份为 tokens.old.json", flush=True)

    out = {
        "tb_region": region,
        "tb_http": base,
        "tb_host": host,
        "tb_username": user,
        "tb_password": pwd,
        "bridge_mode": "low",
        "uav": tokens["uav"],
        "wearable": tokens["wearable"],
        "env": tokens["env"],
    }
    with open(OLD, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    try:
        os.chmod(OLD, 0o600)
        os.chmod(NEW, 0o600)
    except Exception:
        pass

    # Clear the password from the user-facing template after successful setup.
    cfg_out = {
        "tb_region": region,
        "tb_username": user,
        "tb_password": "",
        "uav": "",
        "wearable": "",
        "env": "",
    }
    with open(NEW, "w", encoding="utf-8") as f:
        json.dump(cfg_out, f, ensure_ascii=False, indent=2)
    print("完成：tokens.json 已切换到新账号，模式 low；密码已从 tokens.new.json 清空。", flush=True)


if __name__ == "__main__":
    main()
