"""Minimal read-only Domotz v1 REST API client."""
from __future__ import annotations

import asyncio
import re
from urllib.parse import urlsplit

import aiohttp


class ApiError(Exception):
    """API failure; messages never contain response bodies or credentials."""


class AuthError(ApiError):
    """Invalid or restricted credential."""


class ScopeError(AuthError):
    """Credential is not confined to a single collector."""


class RateLimit(ApiError):
    """API rate limit."""


def normalize_endpoint(endpoint: str) -> str:
    """Only send credentials to the official Domotz HTTPS regional API."""
    try:
        parsed = urlsplit(endpoint.strip())
        valid = (
            parsed.scheme == "https"
            and re.fullmatch(r"api-[a-z0-9]+(?:-[a-z0-9]+)+\.domotz\.com", parsed.hostname or "")
            and parsed.netloc == parsed.hostname
            and parsed.path.rstrip("/") == "/public-api/v1"
            and not parsed.query and not parsed.fragment
        )
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("Use the official HTTPS Domotz API endpoint")
    return endpoint.strip().rstrip("/")


def as_id(value) -> int:
    """Accept only integer API identifiers."""
    if type(value) is not int or value <= 0:
        raise ApiError("Invalid API identifier")
    return value


class DomotzApi:
    """A credential-scoped, read-only client."""

    def __init__(self, session: aiohttp.ClientSession, endpoint: str, key: str):
        self.session = session
        self.endpoint = normalize_endpoint(endpoint)
        self._key = key

    async def _get(self, path, params=None):
        try:
            async with self.session.get(
                self.endpoint + path,
                params=params,
                headers={"X-Api-Key": self._key, "Accept": "application/json"},
                timeout=aiohttp.ClientTimeout(total=25),
                allow_redirects=False,
            ) as response:
                if response.status in (401, 403):
                    raise AuthError("Domotz denied access")
                if response.status == 429:
                    raise RateLimit("Domotz rate limit reached")
                if response.status != 200:
                    raise ApiError(f"Domotz returned HTTP {response.status}")
                try:
                    return await response.json()
                except (ValueError, aiohttp.ContentTypeError):
                    raise ApiError("Invalid Domotz JSON") from None
        except (aiohttp.ClientError, asyncio.TimeoutError):
            raise ApiError("Cannot connect to Domotz") from None

    @staticmethod
    def _rows(data):
        if not isinstance(data, list) or any(not isinstance(row, dict) for row in data):
            raise ApiError("Unexpected API list")
        return data

    async def _pages(self, path, size=100):
        result = []
        for page in range(100):
            rows = self._rows(await self._get(path, {"page_size": size, "page_number": page}))
            result.extend(rows)
            if len(rows) < size:
                return result
        raise ApiError("Pagination safety limit exceeded")

    async def collector(self, expected=None):
        """Fail closed for a key with access to multiple collectors."""
        rows = self._rows(await self._get("/agent", {"page_size": 2, "page_number": 0}))
        if len(rows) != 1:
            raise ScopeError("Use a key with exactly one accessible collector")
        if self._rows(await self._get("/agent", {"page_size": 2, "page_number": 1})):
            raise ScopeError("Use a key with exactly one accessible collector")
        row = rows[0]
        collector = as_id(row.get("id"))
        if expected is not None and collector != expected:
            raise ScopeError("Collector scope changed")
        return row

    async def devices(self, collector):
        return self._rows(await self._get(f"/agent/{as_id(collector)}/device", {
            "show_hidden": "false", "show_excluded": "false"
        }))

    async def variables(self, collector):
        return await self._pages(f"/agent/{as_id(collector)}/device/variable", 1000)

    async def collector_variables(self, collector):
        return await self._pages(f"/agent/{as_id(collector)}/variable", 1000)

    async def rtd(self, collector):
        return self._rows(await self._get(f"/agent/{as_id(collector)}/device/rtd"))
