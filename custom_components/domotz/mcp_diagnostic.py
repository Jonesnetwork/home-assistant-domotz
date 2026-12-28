"""One-shot MCP catalogue discovery; never call a Domotz tool or save its key."""
from __future__ import annotations

import asyncio
import json
import aiohttp
from .api import ApiError, AuthError, RateLimit

ENDPOINT = "https://mcp.domotz.com/mcp"
TOOLS = frozenset({
    "search_collectors", "collector_overview", "device_inventory",
    "search_devices", "device_performance", "get_uptime",
    "get_device_interfaces", "get_interface_traffic", "list_device_sensors",
    "list_device_metrics", "get_device_metrics", "list_collector_metrics",
    "get_collector_metrics", "list_metric_functions",
})
SCALARS = {"string", "integer", "number", "boolean", "object", "array", "null"}
# Only structural JSON Schema information; omit examples, defaults, value
# lists, descriptions and arbitrary extensions which may contain tenant data.
def schema_shape(s):
    if not isinstance(s, dict):
        return {}
    result = {}
    if isinstance(s.get("type"), str) and s["type"] in SCALARS:
        result["type"] = s["type"]
    elif isinstance(s.get("type"), list):
        result["type"] = [v for v in s["type"] if isinstance(v, str) and v in SCALARS]
    for key in ("properties", "$defs", "definitions"):
        if isinstance(s.get(key), dict):
            result[key] = {k: schema_shape(v) for k, v in s[key].items()}
    if isinstance(s.get("required"), list):
        result["required"] = [k for k in s["required"] if isinstance(k, str)]
    for key in ("items", "additionalProperties"):
        if isinstance(s.get(key), dict):
            result[key] = schema_shape(s[key])
        elif isinstance(s.get(key), bool):
            result[key] = s[key]
    for key in ("anyOf", "oneOf", "allOf", "prefixItems"):
        if isinstance(s.get(key), list):
            result[key] = [schema_shape(v) for v in s[key]]
    if isinstance(s.get("$ref"), str) and s["$ref"].startswith("#/"):
        result["$ref"] = s["$ref"]
    return result



MAX_RESPONSE = 2 * 1024 * 1024
PROTOCOLS = {"2025-03-26", "2025-06-18", "2025-11-25", "2026-07-28"}


async def response_message(response, request_id):
    """Read a bounded JSON reply or the matching event in an SSE stream."""
    if response.content_type == "application/json":
        # Read up to the limit even when the server fragments the payload.
        data = bytearray()
        async for chunk in response.content.iter_chunked(8192):
            data.extend(chunk)
            if len(data) > MAX_RESPONSE:
                raise ApiError("MCP response too large")
        msg = json.loads(data)
        if isinstance(msg, dict) and msg.get("id") == request_id:
            return msg
    elif response.content_type == "text/event-stream":
        lines, total = [], 0
        async for line in response.content:
            total += len(line)
            if total > MAX_RESPONSE:
                raise ApiError("MCP response too large")
            line = line.rstrip(b"\r\n")
            if line.startswith(b"data:"):
                lines.append(line[5:].lstrip(b" "))
            elif not line and lines:
                msg = json.loads(b"\n".join(lines))
                lines = []
                if isinstance(msg, dict) and msg.get("id") == request_id:
                    return msg
    raise ApiError("Unexpected MCP reply")


class CatalogueClient:
    def __init__(self, session, key):
        self.session, self.key = session, key
        self.session_id = None
        self.protocol = None
        self.request_id = 0

    async def request(self, method, params=None, notification=False):
        if method not in {"initialize", "notifications/initialized", "tools/list"}:
            raise ApiError("MCP method not allowed")
        body = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            body["params"] = params
        if not notification:
            self.request_id += 1
            body["id"] = self.request_id
        headers = {"Authorization": f"Bearer {self.key}",
                   "Accept": "application/json, text/event-stream"}
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        if self.protocol:
            headers["MCP-Protocol-Version"] = self.protocol
        try:
            async with self.session.post(
                ENDPOINT, headers=headers, json=body, allow_redirects=False,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as response:
                if response.status in (401, 403):
                    raise AuthError("MCP access denied")
                if response.status == 429:
                    raise RateLimit("MCP rate limit")
                if notification and response.status in (200, 202, 204):
                    return None
                if response.status != 200:
                    raise ApiError("MCP request failed")
                if method == "initialize":
                    self.session_id = response.headers.get("Mcp-Session-Id")
                msg = await response_message(response, self.request_id)
                if "error" in msg or not isinstance(msg.get("result"), dict):
                    raise ApiError("MCP request rejected")
                return msg["result"]
        except (aiohttp.ClientError, TimeoutError, ValueError, UnicodeError):
            raise ApiError("MCP connection failed") from None

    async def discover(self):
        result = await self.request("initialize", {
            "protocolVersion": "2025-11-25", "capabilities": {},
            "clientInfo": {"name": "home-assistant-domotz-diagnostic", "version": "0.1.0"},
        })
        self.protocol = result.get("protocolVersion")
        if not isinstance(self.protocol, str) or self.protocol not in PROTOCOLS:
            raise ApiError("Unsupported MCP protocol")
        await self.request("notifications/initialized", notification=True)
        found, seen, cursor = {}, set(), None
        for _ in range(20):
            page = await self.request("tools/list", {"cursor": cursor} if cursor else {})
            tools = page.get("tools")
            if not isinstance(tools, list):
                raise ApiError("Invalid MCP catalogue")
            for tool in tools:
                if isinstance(tool, dict) and isinstance(tool.get("name"), str) and tool["name"] in TOOLS:
                    found[tool["name"]] = {"input": schema_shape(tool.get("inputSchema")),
                                           "output": schema_shape(tool.get("outputSchema"))}
            cursor = page.get("nextCursor")
            if cursor is None:
                if not found:
                    raise ApiError("No expected monitoring tools found")
                return {"protocol": self.protocol, "tools": found, "not_listed": sorted(TOOLS - found.keys())}
            if not isinstance(cursor, str) or not cursor or cursor in seen:
                raise ApiError("Invalid MCP pagination")
            seen.add(cursor)
        raise ApiError("MCP pagination limit")


async def discover_catalogue(session, key):
    try:
        return await asyncio.wait_for(CatalogueClient(session, key).discover(), timeout=75)
    except TimeoutError:
        raise ApiError("MCP catalogue timeout") from None
