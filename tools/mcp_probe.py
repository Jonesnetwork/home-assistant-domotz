"""Domotz MCP beta.2 discovery probe (no device or collector queries).

Run locally with Python 3.10+:
    python -m pip install "mcp==1.29.0"
    python tools/mcp_probe.py

Paste the dedicated personal MCP key at the hidden terminal prompt, never
into a command, chat, or file. The key goes only to the official TLS
endpoint. Output is limited to tool/schema metadata, not resource data.
Review the resulting JSON before sharing it with the developer.
"""
from __future__ import annotations

import asyncio
import getpass
import json
import logging
import sys
import warnings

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


async def collect_schemas(session):
    found = {}
    cursor = None
    seen = set()
    for _ in range(50):
        page = await session.list_tools(cursor=cursor)
        for tool in page.tools:
            if tool.name not in TOOLS:
                continue
            found[tool.name] = {
                "input": schema_shape(tool.inputSchema),
                "output": schema_shape(getattr(tool, "outputSchema", None)),
            }
        cursor = page.nextCursor
        if not cursor:
            return {"tools": found, "not_listed": sorted(TOOLS - found.keys())}
        if cursor in seen:
            raise RuntimeError("Repeated tools pagination cursor")
        seen.add(cursor)
    raise RuntimeError("Tool catalogue pagination limit reached")


async def probe(key):
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    # No proxy environment, redirects, or non-official configurable URL.
    async with httpx.AsyncClient(
        headers={"Authorization": f"Bearer {key}"},
        follow_redirects=False, trust_env=False,
        timeout=httpx.Timeout(25.0, read=45.0),
    ) as http:
        async with streamable_http_client(ENDPOINT, http_client=http) as streams:
            async with ClientSession(streams[0], streams[1]) as session:
                await session.initialize()
                return await collect_schemas(session)


def main():
    logging.disable(logging.CRITICAL)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            key = getpass.getpass("Domotz personal MCP key (hidden): ").strip()
        if not key:
            print("No key supplied.", file=sys.stderr)
            return 1
        report = asyncio.run(asyncio.wait_for(probe(key), timeout=90))
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0
    except (KeyboardInterrupt, EOFError):
        print("Cancelled.", file=sys.stderr)
        return 1
    except Exception as err:
        # Do not print exception messages, tracebacks, or HTTP bodies.
        print(f"Probe failed ({type(err).__name__}). Check key, network and MCP access.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
