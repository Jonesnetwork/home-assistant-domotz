"""Conservative metric allowlists. No direct SNMP polling or inferred counters."""
import re

ESSENTIAL = "essential"
NETWORK = "network"
PROFILES = (ESSENTIAL, NETWORK)

# Scalar object identifiers, not arbitrary subtree prefixes.
CORE_OIDS = {
    "1.3.6.1.2.1.1.3",  # sysUpTime (management agent uptime)
    "1.3.6.1.4.1.12356.101.4.1.1",  # FortiGate firmware
    "1.3.6.1.4.1.12356.101.4.1.3",  # CPU
    "1.3.6.1.4.1.12356.101.4.1.4",  # memory
    "1.3.6.1.4.1.12356.101.4.1.8",  # sessions
    "1.3.6.1.4.1.41112.1.6.3.2",  # UniFi isolation
    "1.3.6.1.4.1.41112.1.6.3.5",  # UniFi AP uptime
    "1.3.6.1.4.1.41112.1.6.3.6",  # UniFi firmware
}
# Indexed columns; no blanket import of interface, client or VAP tables.
NETWORK_COLUMNS = {
    *("1.3.6.1.4.1.12356.101.4.9.2.1." + str(n) for n in (2, 3, 4, 5, 6, 9)),
    "1.3.6.1.4.1.41112.1.6.1.1.1.6",  # UniFi radio channel utilisation
    "1.3.6.1.4.1.41112.1.6.1.2.1.8",  # station count per virtual AP, NOT total
}
CORE_LABELS = frozenset({
    "cpu", "cpu usage", "cpu utilization", "cpu load", "memory", "memory usage",
    "memory utilization", "ram usage", "uptime", "system uptime", "firmware",
    "firmware version", "temperature", "system temperature", "cpu temperature",
    "fan status", "power supply status", "session count", "active sessions",
    "sessions", "connected clients", "client count", "number of clients",
    "battery level", "battery charge", "battery runtime", "ups load",
    "poe consumption", "total poe consumption", "poe power", "poe budget",
})
NETWORK_LABELS = frozenset({
    "channel utilization", "channel utilisation", "noise level", "signal strength",
    "rsrp", "rsrq", "sinr", "rssi", "wan status", "wan latency", "wan packet loss",
    "wan jitter", "cellular connection status", "uplink status", "ap isolation",
    "download speed", "upload speed", "download", "upload", "jitter",
    "latency", "packet loss", "round trip delay", "internet latency",
    "internet packet loss", "internet jitter", "internet download", "internet upload",
})
SDWAN_LABELS = frozenset({
    "health check name", "interface name", "link status", "link state",
    "health check status", "latency", "jitter", "packet loss",
    "packet loss (%)", "latency (ms)", "jitter (ms)", "state",
})

def normalize_oid(value):
    if isinstance(value, str):
        candidate = value.strip().removeprefix(".")
        if re.fullmatch(r"1\.3\.6\.1(?:\.[0-9]+){2,30}", candidate):
            return candidate
    return None

def label(value):
    return " ".join(value.casefold().split())

def indexed_label(name):
    match = re.fullmatch(r"(\d+)\s*[-:]\s*(.+)", label(name))
    return match.groups() if match else (None, None)

def metric_id(reading):
    return f"{reading.device if reading.device is not None else 'collector'}:{reading.key}"

def filter_readings(readings, profile, extras=()):
    """Identify only known metrics; explicit OIDs take precedence over friendly names."""
    if profile is None:  # compatibility for existing installations until options are saved
        return readings
    selected = set(extras)
    health_indices = {(r.device, index) for r in readings.values()
                      for index, name in [indexed_label(r.name)]
                      if index and name == "health check name" and not r.oid}
    result = {}
    for key, r in readings.items():
        if r.key in ("rtd", "packet_loss") or metric_id(r) in selected:
            result[key] = r
            continue
        if r.oid:
            core = r.oid in CORE_OIDS or r.oid.removesuffix(".0") in CORE_OIDS
            network = any(r.oid.startswith(column + ".") for column in NETWORK_COLUMNS)
        else:
            name = label(r.name)
            index, field = indexed_label(r.name)
            core = name in CORE_LABELS
            network = name in NETWORK_LABELS or (
                (r.device, index) in health_indices and field in SDWAN_LABELS)
        if core or (profile == NETWORK and network):
            result[key] = r
    return result
