"""Unit tests for the local SQLite time-series history store."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from history_store import HistoryStore


class HistoryStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.tmp.name) / "history.sqlite3")
        self.store = HistoryStore(self.db_path)
        self.run_id = self.store.start_run({"preset_id": 35, "seed": 7})

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_sample_roundtrip_and_limit(self):
        for i in range(3):
            self.store.add_sample(self.run_id, {"t": i * 10, "hour": 8 + i / 6, "temp": 10 + i})
        rows = self.store.samples(self.run_id, limit=2)
        self.assertEqual([r["t"] for r in rows], [10, 20])
        self.assertEqual(rows[-1]["temp"], 12)

    def test_event_order_and_persistence(self):
        self.store.add_event(self.run_id, {"t": 10, "hour": 8.2, "type": "alert", "level": 2, "msg": "wind"})
        self.store.add_event(self.run_id, {"t": 20, "hour": 8.4, "type": "dawn", "level": 1, "msg": "day"})
        reopened = HistoryStore(self.db_path)
        self.addCleanup(reopened.close)
        events = reopened.events(self.run_id)
        self.assertEqual([e["type"] for e in events], ["alert", "dawn"])

    def test_runs_are_isolated(self):
        other = self.store.start_run({"preset_id": 25, "seed": 9})
        self.store.add_sample(self.run_id, {"t": 1, "hour": 8.0})
        self.store.add_sample(other, {"t": 1, "hour": 9.0})
        self.assertEqual(self.store.samples(self.run_id)[0]["hour"], 8.0)
        self.assertEqual(self.store.samples(other)[0]["hour"], 9.0)


if __name__ == "__main__":
    unittest.main()
