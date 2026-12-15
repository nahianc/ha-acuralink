from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import BRANDS, CONF_BRAND, CONF_VEHICLE_INFO, CONF_VIN, DEFAULT_BRAND, DOMAIN
from .coordinator import HondaLinkDataUpdateCoordinator


class HondaLinkEntity(CoordinatorEntity[HondaLinkDataUpdateCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: HondaLinkDataUpdateCoordinator, entry: ConfigEntry, key: str) -> None:
        super().__init__(coordinator)
        self.entry = entry
        self.vin = entry.data[CONF_VIN]
        self._attr_unique_id = f"{self.vin}_{key}"

        brand_key = entry.data.get(CONF_BRAND, DEFAULT_BRAND)
        brand = BRANDS.get(brand_key, BRANDS[DEFAULT_BRAND])
        vehicle = entry.data.get(CONF_VEHICLE_INFO) or {}
        year = vehicle.get("ModelYear")
        model = vehicle.get("ModelGroupNameFriendly") or vehicle.get("ModelCode")
        trim = vehicle.get("ModelTrimTypeCode")
        model_name = " ".join(str(x) for x in (year, model, trim) if x)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self.vin)},
            manufacturer=vehicle.get("DivisionName") or brand["make"],
            model=model_name or None,
            name=vehicle.get("Alias Name") or model_name or f"{brand['make']} {self.vin[-6:]}",
            serial_number=self.vin,
            configuration_url=brand["configuration_url"],
        )

    @property
    def _body(self) -> dict[str, Any]:
        return self.coordinator.data or {}
