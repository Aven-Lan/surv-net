#!/usr/bin/env bash
# 用法： bash world.sh            → 随机挑一个地点（随机 seed）
#        bash world.sh --preset 3 → 指定地点
#        bash world.sh --list     → 列出 35 个地点
cd "$(dirname "$0")"
if [ -z "${PY:-}" ]; then
  if [ -x ".venv/bin/python" ]; then PY=".venv/bin/python"; else PY="python3"; fi
fi
exec "$PY" world/worldgen.py "$@"
