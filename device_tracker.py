from __future__ import annotations

from homeassistant.components.device_tracker import SourceType, TrackerEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import HondaLinkConfigEntry
from .entity import HondaLinkEntity
from .util import dms_to_decimal, get_path, to_float


async def async_setup_entry(
    hass: HomeAssistant, entry: HondaLinkConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([HondaLinkDeviceTracker(entry.runtime_data, entry)])


class HondaLinkDeviceTracker(HondaLinkEntity, TrackerEntity):
    _attr_translation_key = "location"
    _attr_source_type = SourceType.GPS

    def __init__(self, coordinator, entry: HondaLinkConfigEntry) -> None:
        super().__init__(coordinator, entry, "location")

    @property
    def latitude(self) -> float | None:
        return dms_to_decimal(get_path(self._body, "gpsData.coordinate.latitude"))

    @property
    def longitude(self) -> float | None:
        return dms_to_decimal(get_path(self._body, "gpsData.coordinate.longitude"))

    @property
    def location_accuracy(self) -> int | None:
        radius = to_float(get_path(self._body, "gpsData.accuracy.radius"))
        if radius is None:
            radius = to_float(get_path(self._body, "gpsData.accuracy.horizontal"))
        return int(radius) if radius is not None else None
