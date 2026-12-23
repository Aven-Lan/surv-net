"""SURV-NET 启动入口。

用法： cd survball && .venv/bin/python app/app.py
打开： http://127.0.0.1:5050/
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
os.chdir(ROOT)
world_path = os.path.join(ROOT, "world")
if world_path not in sys.path:
    sys.path.insert(0, world_path)

from web import app


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5050, debug=False, threaded=True)
