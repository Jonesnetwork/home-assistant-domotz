"""Connectivity sensors."""
from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from .entity import DomotzEntity
from .model import online


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    known = set()

    def discover():
        new = [d for d in [None, *c.data["devices"]] if d not in known]
        known.update(new)
        async_add_entities([DomotzConnectivity(c, d, "connectivity") for d in new])

    discover()
    entry.async_on_unload(c.async_add_listener(discover))


class DomotzConnectivity(DomotzEntity, BinarySensorEntity):
    _attr_name = "Connectivity"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    @property
    def is_on(self):
        if self.device is None:
            return online((self.coordinator.data["collector"].get("status") or {}).get("value"))
        return online(self.coordinator.data["devices"].get(self.device, {}).get("status"))

    @property
    def available(self):
        return super().available and self.is_on is not None
