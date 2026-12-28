"""Filter the selected collector's inventory using discovery metadata."""

import re
from collections import Counter

UNKNOWN = "unknown"
NETWORK_ONLY = "network_only"
VENDORS = "vendors"
TYPES = "device_types"
AUTO = "auto_discover"
EXCLUDED = "discovery_exclusions"

NETWORK_TYPES = frozenset({
    "firewall", "router", "gateway", "network gateway", "switch", "network switch",
    "managed switch", "ethernet switch", "wireless access point", "access point",
    "wifi access point", "wi fi access point", "wireless router", "wireless controller",
    "network controller", "modem", "cellular router", "4g router", "5g router",
    "ups", "uninterruptible power supply", "power distribution unit", "pdu",
})

def normalize(value):
    return " ".join(re.sub(r"[^\w]+", " ", value.casefold()).split()) if isinstance(value, str) else ""

def vendor(record):
    value = normalize(record.get("vendor"))
    if value in {"ubiquiti", "ubiquiti inc", "ubiquiti networks", "ubiquiti networks inc", "unifi"}:
        return "ubiquiti"
    if value in {"fortinet", "fortinet inc"}:
        return "fortinet"
    if value in {"robustel", "guangzhou robustel", "guangzhou robustel technologies", "guangzhou robustel technologies co ltd"}:
        return "robustel"
    return value or UNKNOWN

def device_type(record):
    value = record.get("type")
    if isinstance(value, dict):
        value = value.get("label")
    return normalize(value) or UNKNOWN

def infrastructure(record):
    kind = device_type(record)
    if kind in NETWORK_TYPES:
        return True
    # Explicit endpoint classifications take precedence. Only infer when unknown.
    if kind not in {UNKNOWN, "network device", "other", "generic", "unidentified"}:
        return False
    model = normalize(record.get("model"))
    brand = vendor(record)
    if brand == "fortinet":
        return bool(re.match(r"(fortigate|fortiswitch|fortiap|fortiwifi|fg|fsw|fap)(?:\b|\d)", model))
    if brand == "ubiquiti":
        return bool(re.match(r"(unifi (?:switch|ap|access point|dream machine|gateway)|uap|usw|udm|uxg|u6|u7|uac)(?:\b|\d)", model))
    if brand == "robustel":
        return bool(re.match(r"r5010\b", model))
    return False

def matches(record, settings):
    vendors = settings.get(VENDORS, [])
    types = settings.get(TYPES, [])
    return ((not settings.get(NETWORK_ONLY, True) or infrastructure(record))
            and (not vendors or vendor(record) in vendors)
            and (not types or device_type(record) in types))

def matching_devices(devices, settings):
    return {key: row for key, row in devices.items() if matches(row, settings)}

def active_selection(devices, explicit, settings):
    selected = set(explicit)
    if settings.get(AUTO, False):
        selected.update(set(matching_devices(devices, settings)) - set(settings.get(EXCLUDED, [])))
    return selected

def filter_choices(devices, attribute):
    fn = vendor if attribute == VENDORS else device_type
    counts = Counter(fn(row) for row in devices.values())
    return [{"value": key, "label": f"{key.title()} ({count})"} for key, count in sorted(counts.items())]

def valid_rules(settings):
    # Never enable unrestricted automatic import of every discovered endpoint.
    return not (settings.get(AUTO) and not settings.get(NETWORK_ONLY, True)
                and not settings.get(VENDORS) and not settings.get(TYPES))
