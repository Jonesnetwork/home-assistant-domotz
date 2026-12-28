# Changelog

## 0.1.0-beta.4 — curated monitoring preview

- Vendor and discovered device-type filters, infrastructure suggestions and optional automatic inclusion of future matches with explicit exclusions.
- Essential health and Network performance profiles, filtering before entity creation.
- Conservative OID/label matching for FortiGate, UniFi and common network health metrics.
- Optional per-variable selection in Configure; no automatic full port/client import.
- Preserve existing unprofiled entries until configured.
- Synthetic tests for large inventories, scope, OID boundaries and optional metrics.

## 0.1.0-beta.3 — collector selection preview

- Add a collector dropdown between credential validation and device selection.
- Preserve strict single-collector checking by default and for existing entries.
- Add explicit non-customer demo mode with direct collector-specific polling; no server-side RBAC claims.
- Extend synthetic tests and setup documentation.

## 0.1.0-beta.1

- Initial single-collector read-only integration based on Domotz Public API v1.
- Explicit device selection, connectivity, counts, variable and latency/packet loss sensors.
- Config flow, options, reauthentication, basic defensive handling of stale readings and errors.
- Manual native webhook automation example.
- Synthetic test suite and CI workflow.

Known limitations: live API and HA lifecycle testing pending; no historical backfill, auto-generated dashboards, active device control, automatic webhook registration or direct FortiGate failover interpretation.
