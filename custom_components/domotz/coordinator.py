"""Coordinate bulk read-only polls."""
from datetime import timedelta
import logging

from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import ApiError, AuthError
from .const import CONF_COLLECTOR, CONF_DEVICES, CONF_INTERVAL, DEFAULT_INTERVAL, DOMAIN, CONF_PROFILE, CONF_EXTRAS
from .profiles import filter_readings
from .discovery import active_selection
from .model import eligible_devices, variables, rtd_readings, online

_LOGGER = logging.getLogger(__name__)


class DomotzCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry, api):
        self.api = api
        self.collector_id = entry.data[CONF_COLLECTOR]
        self.settings = {**entry.data, **entry.options}
        self.explicit = {int(x) for x in self.settings[CONF_DEVICES]}
        self.selected = set(self.explicit)
        self.profile = entry.options.get(CONF_PROFILE, entry.data.get(CONF_PROFILE))
        self.extras = entry.options.get(CONF_EXTRAS, entry.data.get(CONF_EXTRAS, []))
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN,
                         update_interval=timedelta(seconds=entry.options.get(CONF_INTERVAL, DEFAULT_INTERVAL)))

    async def _async_update_data(self):
        try:
            collector = await self.api.collector(self.collector_id)
            state = online((collector.get("status") or {}).get("value"))
            # Do not present cached remote device/metric values as current when collector is down.
            if state is not True:
                return {"collector": collector, "devices": {}, "readings": {}}
            inventory = eligible_devices(await self.api.devices(self.collector_id))
            self.selected = active_selection(inventory, self.explicit, self.settings)
            devices = {i: r for i, r in inventory.items() if i in self.selected}
            readings = variables(await self.api.collector_variables(self.collector_id), devices, collector=True)
            if devices:
                readings.update(variables(await self.api.variables(self.collector_id), devices))
                readings.update(rtd_readings(await self.api.rtd(self.collector_id), devices))
            return {"collector": collector, "devices": devices, "readings": filter_readings(readings, self.profile, self.extras)}
        except AuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from None
        except ApiError as err:
            raise UpdateFailed(str(err)) from None
