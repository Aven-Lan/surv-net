#!/usr/bin/env python3
"""登录 ThingsBoard，自动创建/查找 uav-01 / wearable-01 / env-01 并写入 Access Token。
用法：先填好 devices/tokens.json 里的 tb_username / tb_password，再运行：
    .venv/bin/python devices/tb_setup.py
"""
import json, os, sys, requests

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = os.path.join(HERE, "tokens.json")

def main():
    cfg = json.load(open(CFG, encoding="utf-8"))
    base = cfg.get("tb_http", "https://thingsboard.cloud").rstrip("/")
    user = cfg.get("tb_username", "")
    pwd = cfg.get("tb_password", "")
    if not user or "你的" in user or not pwd or "你的" in pwd:
        print("请先在 devices/tokens.json 填 tb_username / tb_password")
        sys.exit(1)
    r = requests.post(base + "/api/auth/login",
                      json={"username": user, "password": pwd}, timeout=30)
    if r.status_code != 200:
        print("登录失败：", r.status_code, r.text[:300])
        sys.exit(1)
    jwt = r.json()["token"]
    H = {"X-Authorization": "Bearer " + jwt, "Content-Type": "application/json"}
    names = {"uav": "uav-01", "wearable": "wearable-01", "env": "env-01"}
    for key, name in names.items():
        r = requests.get(base + "/api/tenant/devices", headers=H,
                         params={"textSearch": name, "pageSize": 100, "page": 0}, timeout=30)
        dev = None
        if r.status_code == 200:
            for d in r.json().get("data", []):
                if d.get("name") == name:
                    dev = d
                    break
        if dev:
            print("已存在：", name)
        else:
            r = requests.post(base + "/api/device", headers=H,
                              json={"name": name, "type": "default"}, timeout=30)
            if r.status_code not in (200, 201):
                print("创建失败：", name, r.status_code, r.text[:200])
                continue
            dev = r.json()
            print("已创建：", name)
        did = dev["id"]["id"]
        r = requests.get(base + "/api/device/" + did + "/credentials", headers=H, timeout=30)
        if r.status_code != 200:
            print("取 Token 失败：", name, r.status_code, r.text[:200])
            continue
        tok = r.json().get("credentialsId")
        cfg[key] = tok
        print("Token 已写入：", name, tok[:8] + "…" if tok else None)
    json.dump(cfg, open(CFG, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("完成，tokens.json 已更新")

if __name__ == "__main__":
    main()
