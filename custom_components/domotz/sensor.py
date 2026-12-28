"""Collector counts, status and dynamic metrics."""
from homeassistant.components.sensor import SensorEntity, SensorStateClass
from .entity import DomotzEntity
from .model import freshness, online


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    async_add_entities([CountSensor(c, None, key) for key in ("monitored", "online", "offline")])
    known = set()

    def discover():
        readings = c.data["readings"]
        new = set(readings) - known
        known.update(new)
        async_add_entities([MetricSensor(c, readings[k]) for k in sorted(new, key=str)])

    discover()
    entry.async_on_unload(c.async_add_listener(discover))


class CountSensor(DomotzEntity, SensorEntity):
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, device, key):
        super().__init__(coordinator, device, key)
        self._attr_name = {"monitored": "Selected devices", "online": "Online devices", "offline": "Offline devices"}[key]

    @property
    def native_value(self):
        devices = self.coordinator.data["devices"]
        if self._key == "monitored":
            return len(self.coordinator.selected)
        return sum(online(d.get("status")) is (self._key == "online") for d in devices.values())

    @property
    def available(self):
        return super().available and online((self.coordinator.data["collector"].get("status") or {}).get("value")) is True


class MetricSensor(DomotzEntity, SensorEntity):
    def __init__(self, coordinator, reading):
        super().__init__(coordinator, reading.device, reading.key)
        self._attr_name = reading.name
        self._attr_native_unit_of_measurement = reading.unit
        if reading.unit and reading.unit not in ("Wh", "kWh", "B", "kB", "MB", "GB", "TB"):
            self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def reading(self):
        return self.coordinator.data["readings"].get((self.device, self._key))

    @property
    def available(self):
        r = self.reading
        return (super().available and r is not None and r.value is not None
                and r.unit == self._attr_native_unit_of_measurement
                and freshness(r.timestamp, max_age=900 if r.key in ('rtd', 'packet_loss') else 3600)
                and (self.device is None or online(self.coordinator.data["devices"].get(self.device, {}).get("status")) is True))

    @property
    def native_value(self):
        return self.reading.value if self.reading else None
