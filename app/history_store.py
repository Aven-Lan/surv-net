"""SURV-NET 本地 SQLite 时序历史。

用途：保存当前 Runtime 的历史样本与事件，作为 ThingsBoard Cloud 遥测存储的本地补充。
表结构以 (run_id, t) 作为样本主键；event 以自增 id 排序。
"""
import json
import os
import sqlite3
import threading
import time


class HistoryStore:
    def __init__(self, path=None):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.path = path or os.path.join(root, "data", "runtime_history.sqlite3")
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.lock = threading.Lock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self._init_schema()

    def _init_schema(self):
        with self.lock:
            self.conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY,
                    preset_id INTEGER,
                    seed INTEGER,
                    created_at INTEGER
                );
                CREATE TABLE IF NOT EXISTS samples (
                    run_id TEXT NOT NULL,
                    t INTEGER NOT NULL,
                    hour REAL,
                    payload TEXT NOT NULL,
                    PRIMARY KEY (run_id, t)
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    t INTEGER,
                    hour REAL,
                    payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_samples_run_t ON samples(run_id, t);
                CREATE INDEX IF NOT EXISTS idx_events_run_id ON events(run_id, id);
                """
            )
            self.conn.commit()

    def start_run(self, meta):
        run_id = "%d-%s-%s" % (time.time_ns(), meta.get("preset_id"), meta.get("seed"))
        with self.lock:
            self.conn.execute(
                "INSERT INTO runs(run_id, preset_id, seed, created_at) VALUES (?,?,?,?)",
                (run_id, int(meta.get("preset_id") or 0), int(meta.get("seed") or 0), int(time.time() * 1000)),
            )
            self.conn.commit()
        return run_id

    def add_sample(self, run_id, sample):
        payload = json.dumps(sample, ensure_ascii=False, separators=(",", ":"))
        with self.lock:
            self.conn.execute(
                "INSERT OR REPLACE INTO samples(run_id, t, hour, payload) VALUES (?,?,?,?)",
                (run_id, int(sample.get("t", 0)), float(sample.get("hour", 0)), payload),
            )
            self.conn.commit()

    def add_event(self, run_id, event):
        payload = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
        with self.lock:
            self.conn.execute(
                "INSERT INTO events(run_id, t, hour, payload) VALUES (?,?,?,?)",
                (run_id, int(event.get("t", 0)), float(event.get("hour", 0)), payload),
            )
            self.conn.commit()

    def samples(self, run_id, limit=720):
        with self.lock:
            rows = self.conn.execute(
                "SELECT payload FROM samples WHERE run_id=? ORDER BY t DESC LIMIT ?",
                (run_id, int(limit)),
            ).fetchall()
        return [json.loads(r[0]) for r in reversed(rows)]

    def events(self, run_id, limit=300):
        with self.lock:
            rows = self.conn.execute(
                "SELECT payload FROM events WHERE run_id=? ORDER BY id DESC LIMIT ?",
                (run_id, int(limit)),
            ).fetchall()
        return [json.loads(r[0]) for r in reversed(rows)]

    def close(self):
        with self.lock:
            self.conn.close()
