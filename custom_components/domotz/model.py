"""Pure transformations of documented API response fields."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
import math
from .profiles import normalize_oid

UNITS = {"%": "%", "ms": "ms", "s": "s", "°C": "°C", "°F": "°F", "C": "°C",
         "W": "W", "kW": "kW", "Wh": "Wh", "kWh": "kWh", "V": "V", "A": "A",
         "B": "B", "kB": "kB", "MB": "MB", "GB": "GB", "TB": "TB",
         "bit/s": "bit/s", "kbit/s": "kbit/s", "Mbit/s": "Mbit/s", "Gbit/s": "Gbit/s",
         "bps": "bit/s", "Mbps": "Mbit/s", "dBm": "dBm", "dB": "dB", "rpm": "rpm"}


@dataclass(frozen=True)
class Reading:
    device: int | None
    key: str
    name: str
    value: str | float | int | None
    unit: str | None = None
    timestamp: str | None = None
    oid: str | None = None


def numeric(value):
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (ValueError, TypeError, OverflowError):
        return None


def freshness(timestamp, max_age=3600, now=None):
    try:
        t = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        return -300 <= ((now or datetime.now(timezone.utc)) - t).total_seconds() <= max_age
    except (AttributeError, TypeError, ValueError):
        return False


def online(status):
    return True if status in ("ONLINE", "UP") else False if status in ("DOWN", "OFFLINE") else None


def eligible_devices(rows):
    return {r["id"]: r for r in rows if type(r.get("id")) is int and r["id"] > 0
            and r.get("protocol") not in ("DUMMY",)
            and not r.get("is_excluded") and r.get("status") != "HIDDEN"}


def variables(rows, selected, collector=False):
    readings = {}
    for row in rows:
        device = None if collector else row.get("device_id")
        if not collector and device not in selected:
            continue
        if type(row.get("id")) is not int:
            continue
        key = f"variable_{row['id']}"
        unit = UNITS.get(row.get("unit"))
        raw = row.get("value")
        value = numeric(raw) if unit else (str(raw)[:255] if raw is not None else None)
        name = str(row.get("label") or row.get("path") or key)[:150]
        readings[(device, key)] = Reading(device, key, name, value, unit, row.get("value_update_time"),
                                          normalize_oid(row.get("oid")) or normalize_oid(row.get("path")))
    return readings


def rtd_readings(rows, selected):
    result = {}
    for r in rows:
        d = r.get("device_id")
        if d not in selected:
            continue
        sent, lost = numeric(r.get("latest_sent_packet_count")), numeric(r.get("latest_lost_packet_count"))
        loss = round(lost / sent * 100, 2) if sent and lost is not None and 0 <= lost <= sent else None
        latency = numeric(r.get("latest_median"))
        if latency is not None and latency < 0:
            latency = None
        for key, name, val, unit in (("rtd", "Round trip delay", latency, "ms"),
                                     ("packet_loss", "Packet loss", loss, "%")):
            result[(d, key)] = Reading(d, key, name, val, unit, r.get("timestamp"))
    return result
