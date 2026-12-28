# Changelog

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
