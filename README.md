# Domotz for Home Assistant

**0.1.0-beta.4 — curated monitoring preview** | Unofficial, read-only cloud integration.

Bring network monitoring into Home Assistant without giving Home Assistant direct access to firewall, switch or router management credentials. Domotz remains the network monitoring authority.

## Features

- UI configuration using the regional Domotz API endpoint and dedicated API key.
- Collector dropdown after API authentication. Strict single-collector scope by default; explicit multi-collector demo mode for non-customer test credentials.
- Filter discovered devices by vendor and type; review suggested infrastructure and optionally include future matches.
- Collector and selected device connectivity binary sensors.
- Selected, online and offline device counts (unknown states are not counted as offline).
- Curated collector and device metrics, with optional individually selected extras.
- Per-device latest round-trip delay and packet loss from Domotz.
- Stable device identities and automatic discovery of matching metrics for selected devices.
- Historical recording in HA from installation onward; supported numeric metrics have units. No historical backfill.
- Reauthentication, adjustable polling, stale metrics unavailable, and cloud failures distinguished from device outages.
- Optional native HA webhook automation example (not automatically installed).

## Install for first test

Requires Home Assistant 2025.12 or newer. This minimum is a development target, not an end-to-end compatibility certification.

1. In HACS add `https://github.com/Jonesnetwork/home-assistant-domotz` as a custom **Integration**. Enable prereleases if needed. Alternatively copy `custom_components/domotz` into HA's `config/custom_components/`.
2. Restart Home Assistant, then Settings → Devices & services → Add Integration → Domotz.
3. Enter the regional HTTPS endpoint shown in the Domotz API Keys page and a dedicated restricted key. Select a collector, filter by discovered vendor and type, then review the suggested devices. Infrastructure-only and automatic inclusion of new matching devices are enabled by default for new setups; both can be changed before saving. Select Essential health or Network performance.
4. Check Collector Connectivity, device statuses, and metric entities before relying on alerts.

## Security and RBAC for multi-tenant accounts

A Home Assistant instance should **never** be given a company-wide API key. Create a dedicated Domotz user whose resource access is limited to the home collector and grant only the required read permissions. Confirm with Domotz that the generated key actually inherits those restrictions. The API's key permission semantics may differ from the UI.

The default client verifies that the list endpoint returns exactly one collector (including a second page check), and that its ID never changes. Existing entries retain this behaviour. This guard is not proof of server-side authorization or a read-only key. Verify server-side scoped access independently before using any production company account. This integration makes only GET requests, rejects non-official/non-HTTPS endpoints, disables HTTP redirects, never retrieves SNMP credentials or device configurations, and does not log keys or response bodies. It does not change FortiGate, Domotz or router settings.

### Interim collector selection demo

With a dedicated key that can see multiple **test** collectors, the setup screen lists collector names and IDs. Choose one and acknowledge the warning; subsequent reads target only that collector ID. The unselected collector list is not saved. Each integration entry monitors one collector; add another entry to monitor a different site. This is client-side selection, not RBAC, and the key retains its original privileges. Do not use a customer-access or company master key, and do not use demo mode for production. For a secure production MSP deployment use server-side scoped read-only credentials, or an authenticated read-only gateway enforcing collector scope server-side. Request native token scoping from Domotz.

API keys live in HA's configuration entry storage and may be present in backups; protect HA storage and backups. Never paste keys into GitHub, support tickets, chat or examples. No credentials or customer/site data are included in this repository.

## Device discovery filters

The collector inventory supplies vendor and detected/assigned device type (including the nested type label). Vendor and type filters can be combined. Infrastructure-only uses a conservative allowlist of device types, with limited vendor/model inference for unclassified Fortinet, Ubiquiti and Robustel devices; it does not infer from arbitrary friendly names. Unknown classifications can be included by disabling infrastructure-only and reviewing the list. A vendor match alone does not identify infrastructure (for example, UniFi cameras are excluded by the infrastructure filter).

New installations suggest matching infrastructure. Review and deselect devices before confirming; automatic discovery respects those exclusions, and can be disabled. When enabled, newly matching eligible devices on the chosen collector are included on subsequent polls. Auto discovery with no type, vendor or infrastructure restriction is rejected. Previously selected devices remain visible in Configure; selection is not a server-side RBAC restriction. Filtering reduces entity creation, not inventory response size. Existing installations without discovery settings remain manual until configured.

## Monitoring profiles

- **Essential health (default):** connectivity, counts, per-device round-trip delay and packet loss, recognised system resources, uptime, firmware, temperature, session counts, battery and aggregate PoE/client metrics where returned.
- **Network performance:** adds recognised SD-WAN health-check rows, UniFi radio utilisation and station counts per virtual AP, and known network, signal and cellular measurements.
- **Optional metrics:** after setup, Configure lets you select individual additional returned variables (e.g. specific uplinks, PoE ports or other vendor metrics). No full port/client table import by default.

The allowlist uses exact numeric SNMP OIDs if provided as an OID or numeric path; otherwise it uses conservative exact label matches, including paired indexed health-check labels. The bulk API may not include OIDs; actual collector metadata must be checked before expanding mappings. The UniFi virtual AP station count is per VAP, not a deduplicated device-wide count. No inference of active SD-WAN path, counter-to-rate conversion, client-level tracking or direct UniFi controller/SNMP polling. Unsupported or unmatched metrics are opt-in. Filtering reduces entities, not bulk API response size. Existing entries without a profile retain previous behaviour until Configure is saved. Excluded registry entities may need manual removal.

OID references:
- https://docs.fortinet.com/document/fortigate/7.4.2/administration-guide/971573/using-snmp-to-monitor-health-check
- https://mibs.observium.org/mib/UBNT-UniFi-MIB/
- https://help.ui.com/hc/en-us/articles/33502980942615-SNMP-Monitoring-in-UniFi-Network
- https://help.domotz.com/integrations/ubiquiti-unifi-integration/

## Metric behaviour

Domotz controls sample intervals. HA polling cannot produce measurements faster than Domotz samples them. Polling defaults to 120 seconds and is adjustable up to one hour. With a small single-collector installation, a normal poll uses the collector list (two calls), device list, collector variables, device variables and RTD (about six calls; pagination can increase this). Demo mode uses a single collector detail request instead of two list requests. Check API quotas and increase the interval if needed. Rate-limited polls fail safely and resume on the normal interval; no tight retries.

Variables use the public bulk endpoints, not the SNMP metadata endpoint (the latter does not include current values). Raw variables without recognized units are text rather than inferred numbers. Only metrics Domotz actually exposes are imported; no fabricated OIDs or values. Samples older than one hour (15 minutes for RTD), missing timestamps, unrecognized statuses or missing devices become unavailable. Older values are not substituted with zeros.

A device present in HA after removal from the selection will be marked unavailable; remove unwanted entities through HA if desired. Variables are not imported from devices outside the explicit or automatic selection. The collector count reflects selected devices, not the entire network. A lost Domotz cloud connection marks entities unavailable rather than declaring the entire network down.

For a FortiGate, configure the required SD-WAN health-check variables or custom sensors in Domotz. Recognised metrics are imported in the Network performance profile when returned by the variables endpoint. Other metrics can be selected individually in Configure. The R5010 follows the same approach. Starlink can use HA's native local integration. Independent local WAN tests are recommended for outages where the Domotz cloud is not reachable.

## Webhooks

Use the included optional native automation example in `examples/domotz_webhook.yaml`. It filters on the known collector ID and accepts only two documented event types. It generates informational HA events; it never changes device state, invokes security actions or bypasses polling. Configure the shared alert profile and webhook destination in Domotz yourself. The webhook URL is a bearer secret; use a random ID, HTTPS and an appropriate secured endpoint. Do not expose HA directly just to support this example. Polling remains the source of entity state. Test the webhook payload first; its live delivery has not been verified.

## Testing and status

Run `python -m unittest discover -s tests -v` with aiohttp installed. The tests use synthetic fixtures derived from Domotz's public API schema. See `TESTING.md` for the release gate. Synthetic contract tests cover filtering and API behaviour. The Home Assistant smoke checks are included for CI; live API, HACS installation and production HA restart have not been verified for this preview.

## References

- API documentation: https://portal.domotz.com/developers/
- Public OpenAPI: https://api-us-east-1-cell-1.domotz.com/public-api/v1/meta/open-api-definition
- API keys: https://help.domotz.com/admin-global-features/domotz-api/
- RBAC: https://help.domotz.com/admin-global-features/role-based-access-control-rbac/

Unofficial integration; not endorsed by Domotz or Home Assistant. Domotz and Home Assistant are trademarks of their respective owners.
