# Beta release acceptance checklist

## Automated local checks
- Compile all Python modules.
- Synthetic API/transform tests: HTTPS hostname restrictions, redirects disabled, scope checks, pagination, explicit device selection, unavailable values, packet loss arithmetic and stale timestamps.
- Ten synthetic contract tests passed locally for this preview, including collector discovery and selected-ID-only demo polling.
- Home Assistant 2025.12.5 smoke checks are included in CI; the updated selector has not been run locally.
- No live credentials or customer data.

## Demo acceptance
- Use a dedicated non-customer test API key with at least two collectors. Confirm the selection dropdown, refusal without acknowledgement, selected collector and devices only, and no automatic expansion. Never use an MSP master key.

## Before production use
1. Create a restricted Domotz service user and API key; verify the API authorization is server-side and limited to exactly the home collector.
2. Use a test HA instance or take a backup before installing the beta.
3. Confirm discovered entities match selected inventory only; verify actual API state strings, unit formats and timestamp freshness.
4. Compare one FortiGate variable and RTD reading against Domotz. Confirm WAN member identity and SLA thresholds before making failover automations.
5. Test an offline device, an inaccessible collector, a revoked key and API unavailability without disrupting the live network.
6. Test the options flow, reauthentication, reload, entity removal and Home Assistant restart.
7. Check the API request rate with real device counts.
8. If enabling optional webhooks, validate the payload shape and secure endpoint. Test only informational notifications.
9. Verify HACS repository metadata after adding your actual repository URL and codeowner.

No live integration or HACS acceptance testing was completed for this beta.
