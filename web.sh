#!/usr/bin/env bash
# 启动世界生成 Web 服务： bash web.sh   然后浏览器打开 http://127.0.0.1:5050/
cd "$(dirname "$0")"
exec .venv/bin/python app/app.py
