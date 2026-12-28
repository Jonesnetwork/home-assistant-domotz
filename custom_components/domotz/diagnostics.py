"""Only expose scrubbed schema metadata for the one-shot diagnostic entry."""
async def async_get_config_entry_diagnostics(hass, entry):
    return {"mcp_catalogue": entry.data.get("mcp_diagnostic", {}),
            "diagnostic_only": "mcp_diagnostic" in entry.data}
