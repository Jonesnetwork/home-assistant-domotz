"""Shared entity identity."""
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


class DomotzEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, device, key):
        super().__init__(coordinator)
        self.device = device
        self._attr_unique_id = f"{coordinator.collector_id}_{device if device is not None else 'collector'}_{key}"
        self._key = key
        record = coordinator.data["devices"].get(device, {})
        collector = coordinator.data["collector"]
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{coordinator.collector_id}_{device if device is not None else 'collector'}")},
            name=(record.get("display_name") or f"Device {device}") if device is not None else
                 (collector.get("display_name") or "Domotz collector"),
            manufacturer=record.get("vendor") or ("Domotz" if device is None else None),
            model=record.get("model"),
            via_device=(DOMAIN, f"{coordinator.collector_id}_collector") if device is not None else None,
        )
