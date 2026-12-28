"""Run against an installed Home Assistant, without accessing a network."""
import asyncio
import tempfile
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock, AsyncMock, patch
from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from custom_components.domotz.coordinator import DomotzCoordinator
from custom_components.domotz.config_flow import credentials, collector_schema, device_schema, filter_schema, DomotzConfigFlow
from custom_components.domotz.binary_sensor import DomotzConnectivity
from custom_components.domotz.sensor import MetricSensor, CountSensor
from custom_components.domotz.const import DOMAIN


class Api:
    async def collector(self, expected):
        return {"id": 1, "display_name": "Example", "status": {"value": "UP"}}
    async def devices(self, collector):
        return [{"id": 2, "display_name": "Example device", "status": "ONLINE"},
                {"id": 3, "display_name": "Other device", "status": "ONLINE"}]
    async def collector_variables(self, collector):
        return []
    async def variables(self, collector):
        return [{"id": 5, "device_id": 2, "label": "CPU", "unit": "%", "value": "23",
                 "value_update_time": datetime.now(timezone.utc).isoformat()}]
    async def rtd(self, collector):
        return [{"device_id": 2, "timestamp": datetime.now(timezone.utc).isoformat(),
                 "latest_median": "11.5", "latest_sent_packet_count": 4, "latest_lost_packet_count": 0}]


async def check_setup_flow(hass):
    flow = DomotzConfigFlow()
    flow.hass = hass
    flow.async_show_form = Mock(side_effect=lambda **kw: kw)
    flow.async_set_unique_id = AsyncMock()
    flow._abort_if_unique_id_configured = Mock()
    flow.async_create_entry = Mock(side_effect=lambda **kw: kw)
    discovery = Mock()
    discovery.endpoint = "https://api-eu-west-1-cell-1.domotz.com/public-api/v1"
    discovery.collectors = AsyncMock(return_value={1: "Home", 2: "Lab"})
    selected = Mock()
    selected.collector = AsyncMock(return_value={"id": 2, "display_name": "Lab"})
    selected.devices = AsyncMock(return_value=[{"id": 3, "display_name": "Device", "type": {"label": "Firewall"}}])
    with patch("custom_components.domotz.config_flow.async_get_clientsession"), \
         patch("custom_components.domotz.config_flow.DomotzApi", side_effect=[discovery, selected]):
        result = await flow.async_step_user({"endpoint": discovery.endpoint, "api_key": "synthetic"})
        assert result["step_id"] == "collector"
        result = await flow.async_step_collector({"collector_id": "2"})
        assert result["errors"]["base"] == "confirm_demo"
        result = await flow.async_step_collector({"collector_id": "999", "allow_multiple_collectors": True})
        assert result["errors"]["base"] == "invalid_collector"
        discovery.devices.assert_not_called()
        result = await flow.async_step_collector({"collector_id": "2", "allow_multiple_collectors": True})
        assert result["step_id"] == "filters"
        result = await flow.async_step_filters({"network_only": True, "auto_discover": True})
        assert result["step_id"] == "devices"
        selected.collector.assert_awaited_once_with(2)
        selected.devices.assert_awaited_once_with(2)
        result = await flow.async_step_devices({"device_ids": ["3"]})
        assert result["data"]["collector_id"] == 2
        assert result["data"]["allow_multiple_collectors"] is True
        assert result["data"]["device_ids"] == ["3"]
        assert result["data"]["auto_discover"] is True
        assert result["data"]["monitoring_profile"] == "essential"
        assert "collectors" not in result["data"]


async def main():
    with tempfile.TemporaryDirectory() as directory:
        hass = HomeAssistant(directory)
        await check_setup_flow(hass)
        entry = ConfigEntry(domain=DOMAIN, entry_id="test", title="Example", data={"collector_id": 1, "device_ids": ["2"], "monitoring_profile": "essential"},
                            options={}, source="user", unique_id="1", version=1, minor_version=1,
                            discovery_keys={}, pref_disable_new_entities=False, pref_disable_polling=False,
                            subentries_data=None)
        coordinator = DomotzCoordinator(hass, entry, Api())
        coordinator.data = await coordinator._async_update_data()
        coordinator.last_update_success = True
        assert list(coordinator.data["devices"]) == [2]
        c = DomotzConnectivity(coordinator, 2, "connectivity")
        assert c.is_on and c.available
        count = CountSensor(coordinator, None, "online")
        assert count.native_value == 1 and count.available
        metric = MetricSensor(coordinator, coordinator.data["readings"][(2, "variable_5")])
        assert metric.native_value == 23 and metric.available
        assert collector_schema({1: "Home", 2: "Lab"})(
            {"collector_id": "2", "allow_multiple_collectors": True}
        )["collector_id"] == "2"
        assert "allow_multiple_collectors" not in collector_schema({1: "Home"})({"collector_id": "1"})
        assert credentials() is not None
        assert device_schema(coordinator.data["devices"], ["2"]) is not None
        assert filter_schema(coordinator.data["devices"], {}, new=True)({})["auto_discover"] is True
        assert DomotzConfigFlow.VERSION == 1
        coordinator.data["devices"][2]["status"] = "DOWN"
        assert c.is_on is False and c.available and not metric.available
        coordinator.last_update_success = False
        assert not c.available and not count.available
        await hass.async_stop(force=True)
        print("HA import, coordinator, entity and selector smoke checks passed")


if __name__ == "__main__":
    asyncio.run(main())
