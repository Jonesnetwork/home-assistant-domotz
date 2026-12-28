"""Contract-based tests with synthetic data, no live credentials."""
import asyncio
import importlib
import pathlib
import sys
import types
import unittest
from datetime import datetime, timezone

# Import the plain Python modules without importing Home Assistant's entry point.
package = types.ModuleType("custom_components.domotz")
package.__path__ = [str(pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "domotz")]
sys.modules[package.__name__] = package
api = importlib.import_module("custom_components.domotz.api")
model = importlib.import_module("custom_components.domotz.model")
profiles = importlib.import_module("custom_components.domotz.profiles")
discovery = importlib.import_module("custom_components.domotz.discovery")


class FakeApi(api.DomotzApi):
    def __init__(self, responses, *, allow_multiple=False):
        self.allow_multiple = allow_multiple
        self.responses = iter(responses)
        self.calls = []

    async def _get(self, path, params=None):
        self.calls.append((path, params))
        return next(self.responses)


class TestCore(unittest.TestCase):
    def test_endpoint(self):
        self.assertEqual(api.normalize_endpoint("https://api-eu-west-1-cell-1.domotz.com/public-api/v1/"),
                         "https://api-eu-west-1-cell-1.domotz.com/public-api/v1")
        for url in ("http://api-eu-west-1-cell-1.domotz.com/public-api/v1", "https://api-eu-west-1-cell-1.domotz.com.evil.org/public-api/v1",
                    "https://evil.org/public-api/v1", "https://user@api-eu-west-1-cell-1.domotz.com/public-api/v1",
                    "https://api-eu-west-1-cell-1.domotz.com/public-api/v1?x=y"):
            with self.assertRaises(ValueError):
                api.normalize_endpoint(url)

    def test_http_read_only_and_no_redirects(self):
        class Response:
            status = 200
            async def __aenter__(self): return self
            async def __aexit__(self, *args): return None
            async def json(self): return []
        class Session:
            def get(self, url, **kwargs):
                self.url, self.kwargs = url, kwargs
                return response
        response = Response()
        session = Session()
        a = api.DomotzApi(session, "https://api-eu-west-1-cell-1.domotz.com/public-api/v1", "synthetic")
        self.assertEqual(asyncio.run(a._get("/agent")), [])
        self.assertFalse(session.kwargs["allow_redirects"])
        self.assertEqual(session.kwargs["headers"]["X-Api-Key"], "synthetic")
        for status, error in ((301, api.ApiError), (401, api.AuthError), (403, api.AuthError), (429, api.RateLimit)):
            response.status = status
            with self.assertRaises(error):
                asyncio.run(a._get("/agent"))

    def test_scope(self):
        a = FakeApi([[{"id": 1}], []])
        self.assertEqual(asyncio.run(a.collector(1))["id"], 1)
        for rows in ([], [{"id": 1}, {"id": 2}], [{"id": 2}]):
            with self.assertRaises(api.ScopeError):
                asyncio.run(FakeApi([rows, []]).collector(1))
        with self.assertRaises(api.ScopeError):
            asyncio.run(FakeApi([[{"id": 1}], [{"id": 2}]]).collector(1))

    def test_collector_discovery(self):
        a = FakeApi([[{"id": 1, "display_name": "Home", "unneeded": "ignored"},
                      {"id": 2, "display_name": "Lab"}]])
        self.assertEqual(asyncio.run(a.collectors()), {1: "Home", 2: "Lab"})
        self.assertEqual([path for path, _ in a.calls], ["/agent"])
        for rows in ([], [{"id": 1}, {"id": 1}], [{"id": "1"}]):
            with self.assertRaises(api.ApiError):
                asyncio.run(FakeApi([rows]).collectors())

    def test_demo_collector_only(self):
        a = FakeApi([{"id": 2}, [], [], [], []], allow_multiple=True)
        self.assertEqual(asyncio.run(a.collector(2)), {"id": 2})
        for method in (a.devices, a.collector_variables, a.variables, a.rtd):
            asyncio.run(method(2))
        self.assertEqual([path for path, _ in a.calls],
                         ["/agent/2", "/agent/2/device", "/agent/2/variable",
                          "/agent/2/device/variable", "/agent/2/device/rtd"])
        for data in ({"id": 1}, [], {"id": None}):
            with self.assertRaises(api.ApiError):
                asyncio.run(FakeApi([data], allow_multiple=True).collector(2))
        for identifier in (None, "2", -1):
            a = FakeApi([], allow_multiple=True)
            with self.assertRaises(api.ApiError):
                asyncio.run(a.collector(identifier))
            self.assertFalse(a.calls)

    def test_pages(self):
        a = FakeApi([[{"id": 1}, {"id": 2}], [{"id": 3}]])
        self.assertEqual(len(asyncio.run(a._pages("/test", 2))), 3)
        self.assertEqual(a.calls[1][1]["page_number"], 1)

    def test_device_filter(self):
        result = model.eligible_devices([{"id": 1}, {"id": 2, "is_excluded": True},
            {"id": 3, "protocol": "DUMMY"}, {"id": 4, "status": "HIDDEN"}])
        self.assertEqual(list(result), [1])

    def test_variable_scope_and_types(self):
        readings = model.variables([{"device_id": 1, "id": 2, "label": "CPU", "unit": "%", "value": "12.5"},
                                    {"device_id": 9, "id": 3, "value": "secret"},
                                    {"device_id": 1, "id": 4, "unit": "%", "value": "NaN"}], {1})
        self.assertEqual(readings[(1, "variable_2")].value, 12.5)
        self.assertNotIn((9, "variable_3"), readings)
        self.assertIsNone(readings[(1, "variable_4")].value)

    def test_discovery_filters(self):
        rows = {
            1: {"vendor": "Fortinet, Inc.", "type": {"id": 1, "label": "Firewall"}},
            2: {"vendor": "Ubiquiti Networks, Inc.", "type": {"label": "Wireless Access Point"}},
            3: {"vendor": "Ubiquiti", "type": {"label": "IP Camera"}},
            4: {"vendor": "Apple", "type": {"label": "Smartphone"}},
            5: {"vendor": "Fortinet", "model": "FortiSwitch 124F"},
            6: {"vendor": "Unknown", "display_name": "Switch"},
            7: {"vendor": "Robustel", "model": "R5010"},
            8: {"vendor": "Ubiquiti", "type": {"label": "Network Switch"}},
        }
        self.assertEqual(set(discovery.matching_devices(rows, {})), {1, 2, 5, 7, 8})
        settings = {"vendors": ["ubiquiti"], "auto_discover": True, "discovery_exclusions": [2]}
        self.assertEqual(set(discovery.matching_devices(rows, settings)), {2, 8})
        self.assertEqual(discovery.active_selection(rows, {1}, settings), {1, 8})
        self.assertEqual(discovery.active_selection(rows, {1}, {**settings, "auto_discover": False}), {1})
        self.assertEqual(set(discovery.matching_devices(rows, {"network_only": False, "device_types": ["ip camera"]})), {3})
        self.assertFalse(discovery.valid_rules({"auto_discover": True, "network_only": False}))
        self.assertTrue(discovery.valid_rules({"auto_discover": True, "network_only": False, "vendors": ["fortinet"]}))
        self.assertEqual(discovery.device_type({"type": {"label": None}}), "unknown")
        self.assertFalse(discovery.infrastructure({"vendor": "Ubiquiti", "model": "USW", "type": "Camera"}))

    def test_profiles(self):
        rows = [
            {"id": 1, "device_id": 1, "label": "CPU usage", "value": 20, "unit": "%"},
            {"id": 2, "device_id": 1, "label": "Opaque", "oid": ".1.3.6.1.4.1.12356.101.4.1.4.0"},
            {"id": 3, "device_id": 1, "label": "CPU", "oid": "1.3.6.1.4.1.12356.101.4.1.30.0"},
            {"id": 4, "device_id": 2, "label": "Radio load", "path": "1.3.6.1.4.1.41112.1.6.1.1.1.6.1"},
            {"id": 5, "device_id": 2, "label": "VAP stations", "oid": "1.3.6.1.4.1.41112.1.6.1.2.1.8.1"},
            {"id": 6, "device_id": 2, "label": "VAP Tx retries", "oid": "1.3.6.1.4.1.41112.1.6.1.2.1.20.1"},
            {"id": 7, "device_id": 1, "label": "1 - Health Check Name"},
            {"id": 8, "device_id": 1, "label": "1 - Latency"},
            {"id": 9, "device_id": 2, "label": "1 - Interface Name"},
            {"id": 10, "device_id": 3, "label": "CPU usage"},
        ]
        readings = model.variables(rows, {1, 2})
        def ids(profile, extras=()):
            return {int(r.key.split("_")[1]) for r in profiles.filter_readings(readings, profile, extras).values()}
        self.assertEqual(ids("essential"), {1, 2})
        self.assertEqual(ids("network"), {1, 2, 4, 5, 7, 8})
        self.assertEqual(ids("network", ["2:variable_6", "3:variable_10"]), {1, 2, 4, 5, 6, 7, 8})
        self.assertEqual(len(ids(None)), 9)
        self.assertIsNone(profiles.normalize_oid("sensor/1.3.6.1.2.1.1.3.0"))

    def test_large_inventory_is_filtered(self):
        rows = [{"id": i, "device_id": 1, "label": f"{i} - Interface Name"} for i in range(1800)]
        rows.append({"id": 1800, "device_id": 1, "label": "CPU usage"})
        readings = model.variables(rows, {1})
        self.assertEqual(len(profiles.filter_readings(readings, "network")), 1)

    def test_loss(self):
        r = model.rtd_readings([{"device_id": 1, "latest_median": "12.3",
                                "latest_lost_packet_count": 1, "latest_sent_packet_count": 4}], {1})
        self.assertEqual(r[(1, "packet_loss")].value, 25)
        self.assertEqual(r[(1, "rtd")].value, 12.3)

    def test_status_and_freshness(self):
        self.assertIsNone(model.online("HIDDEN"))
        self.assertFalse(model.online("DOWN"))
        self.assertTrue(model.online("UP"))
        now = datetime(2026, 12, 27, tzinfo=timezone.utc)
        self.assertTrue(model.freshness("2026-12-27T00:00:00Z", now=now))
        self.assertFalse(model.freshness("2026-12-26T12:00:00Z", now=now))
        self.assertFalse(model.freshness(None, now=now))


if __name__ == "__main__":
    unittest.main()
