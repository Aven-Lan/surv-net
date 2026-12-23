#!/usr/bin/env python3
"""API smoke test for a running SURV-NET Flask server; no cloud connection needed."""
import os
import sys
import requests

BASE = os.environ.get("SURV_NET_BASE", "http://127.0.0.1:5050")


def check(path):
    r = requests.get(BASE + path, timeout=10)
    if r.status_code != 200:
        raise AssertionError("%s -> HTTP %s" % (path, r.status_code))
    return r.json()


def main():
    html = requests.get(BASE + "/", timeout=10)
    assert html.status_code == 200 and "SURV-NET" in html.text, "index page not ready"
    presets = check("/api/presets")
    assert len(presets) >= 30, "preset list is too short"
    # 冒烟测试可在全新 Flask 进程上运行；若页面尚未生成世界，先按固定种子生成一个。
    cur = requests.get(BASE + "/api/current", timeout=10)
    if cur.status_code == 404:
        gen = requests.get(BASE + "/api/generate?preset=35&seed=20261225", timeout=60)
        assert gen.status_code == 200, "/api/generate -> HTTP %s" % gen.status_code
    state = check("/api/env/state")
    assert "hour" in state and "route_version" in state, "env state missing fields"
    hist = check("/api/history")
    assert "samples" in hist and "events" in hist, "history response malformed"
    print("smoke ok: presets=%d samples=%d events=%d history_store=%s" % (
        len(presets), len(hist.get("samples", [])), len(hist.get("events", [])), hist.get("store")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
