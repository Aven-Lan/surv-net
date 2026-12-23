"""Mocked tests for the ThingsBoard adapter; no network or cloud quota is used."""
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import tb_service


class FakeResponse:
    def __init__(self, status=200, payload=None, text=""):
        self.status_code = status
        self._payload = payload
        self.text = text

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("HTTP %s" % self.status_code)


class TbServiceTest(unittest.TestCase):
    def test_rpc_success_with_mocks(self):
        with patch.object(tb_service, "load_config", return_value={"tb_http": "http://tb"}):
            with patch.object(tb_service, "login", return_value="jwt"):
                with patch.object(tb_service, "device_id", return_value="dev-id"):
                    with patch.object(tb_service.requests, "post", return_value=FakeResponse(200, {"ok": True})):
                        ok, status, value = tb_service.rpc("env-01", "request_report", {})
        self.assertTrue(ok)
        self.assertEqual(status, 200)
        self.assertEqual(value, {"ok": True})

    def test_rpc_device_not_found_in_mocks(self):
        with patch.object(tb_service, "load_config", return_value={"tb_http": "http://tb"}):
            with patch.object(tb_service, "login", return_value="jwt"):
                with patch.object(tb_service, "device_id", return_value=None):
                    with self.assertRaises(tb_service.DeviceNotFound):
                        tb_service.rpc("missing", "request_report", {})

    def test_telemetry_parses_latest_value(self):
        raw = {"temp": [{"ts": 1, "value": "10"}, {"ts": 2, "value": "12"}], "battery": []}
        with patch.object(tb_service, "load_config", return_value={"tb_http": "http://tb"}):
            with patch.object(tb_service, "login", return_value="jwt"):
                with patch.object(tb_service, "device_id", return_value="dev-id"):
                    with patch.object(tb_service.requests, "get", return_value=FakeResponse(200, raw)):
                        out = tb_service.telemetry("env-01", "temp,battery")
        self.assertEqual(out, {"temp": "12"})


if __name__ == "__main__":
    unittest.main()
