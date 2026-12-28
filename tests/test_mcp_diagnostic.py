"""MCP catalogue fixture tests: no credentials or network access."""
import asyncio
import importlib
import json
import pathlib
import sys
import types
import unittest

package = types.ModuleType("custom_components.domotz")
package.__path__ = [str(pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "domotz")]
sys.modules[package.__name__] = package
mcp = importlib.import_module("custom_components.domotz.mcp_diagnostic")
api = importlib.import_module("custom_components.domotz.api")


class Content:
    def __init__(self, body):
        self.body = body
    async def iter_chunked(self, n):
        yield self.body
    async def __aiter__(self):
        for line in self.body.splitlines(keepends=True):
            yield line


class Response:
    def __init__(self, body=None, status=200, sse=False):
        self.status = status
        self.headers = {"Mcp-Session-Id": "test-id"}
        data = json.dumps(body).encode()
        self.content_type = "text/event-stream" if sse else "application/json"
        self.content = Content(b"data: " + data + b"\n\n" if sse else data)
    async def __aenter__(self):
        return self
    async def __aexit__(self, *args):
        pass


class Session:
    def __init__(self, responses):
        self.responses, self.calls = iter(responses), []
    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return next(self.responses)


class Tests(unittest.TestCase):
    def test_catalogue(self):
        s = Session([
            Response({"id": 1, "result": {"protocolVersion": "2025-11-25"}}),
            Response(status=202),
            Response({"id": 2, "result": {"tools": [{"name": "search_collectors", "inputSchema": {
                "type": "object", "properties": {"id": {"type": "integer", "default": 123, "description": "private"}}}},
                {"name": "delete_device"}], "nextCursor": "p2"}}, sse=True),
            Response({"id": 3, "result": {"tools": [{"name": "device_inventory", "inputSchema": {"type": "object"}}]}}),
        ])
        report = asyncio.run(mcp.discover_catalogue(s, "synthetic"))
        self.assertEqual(set(report["tools"]), {"search_collectors", "device_inventory"})
        self.assertEqual(report["tools"]["search_collectors"]["input"]["properties"]["id"], {"type": "integer"})
        self.assertNotIn("synthetic", json.dumps(report))
        self.assertEqual([x[1]["json"]["method"] for x in s.calls],
                         ["initialize", "notifications/initialized", "tools/list", "tools/list"])
        self.assertTrue(all(x[0] == mcp.ENDPOINT and not x[1]["allow_redirects"] for x in s.calls))
        self.assertEqual(s.calls[-1][1]["headers"]["Mcp-Session-Id"], "test-id")
        self.assertEqual(s.calls[-1][1]["headers"]["Authorization"], "Bearer synthetic")

    def test_reject_mutation(self):
        s = Session([])
        with self.assertRaises(api.ApiError):
            asyncio.run(mcp.CatalogueClient(s, "synthetic").request("tools/call", {}))
        self.assertFalse(s.calls)

    def test_http_errors(self):
        for status, cls in ((301, api.ApiError), (401, api.AuthError), (403, api.AuthError), (429, api.RateLimit)):
            with self.assertRaises(cls):
                asyncio.run(mcp.discover_catalogue(Session([Response(status=status)]), "synthetic"))


if __name__ == "__main__":
    unittest.main()
