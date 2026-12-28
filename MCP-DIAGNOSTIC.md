# MCP diagnostic preview — beta.2
This branch contains a one-shot Home Assistant diagnostic, NOT an MCP monitoring release.
The existing REST API monitoring path is unchanged.

Install the `feature/mcp-api` branch as an experimental build, restart Home Assistant,
then Settings > Devices & services > Add Integration > Domotz > MCP API (one-time diagnostic).
Enter a dedicated personal MCP key with read-only access to the home collector only.
Only the structural definitions of documented monitoring tools are requested from
`https://mcp.domotz.com/mcp`. No tools are called and no collector/device records are
retrieved. The key is not saved in the diagnostic config entry. The report is stored
in a separate diagnostic entry with no entities, polling or network management actions.
Download diagnostics from this entry or inspect it through HA after setup.
Review the report before sharing. Do not share the key.

This is not evidence of server-side collector scope: that must be verified before
implementing polling. Live authentication and the Home Assistant UI are not yet tested.
