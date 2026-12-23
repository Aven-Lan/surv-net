#!/usr/bin/env bash
# SURV-NET static/test checks. API smoke is skipped if Flask is not running.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python
NODE=${NODE:-node}
"$PY" -m py_compile app/*.py world/worldgen.py devices/bridge.py scripts/*.py
for f in app/static/js/*.js; do "$NODE" --check "$f"; done
bash -n web.sh world.sh scripts/*.sh
"$PY" -m unittest discover -s tests -v
if curl -fsS http://127.0.0.1:5050/ >/dev/null 2>&1; then
  "$PY" scripts/smoke_test.py
else
  echo "Flask is not running; API smoke skipped"
fi
