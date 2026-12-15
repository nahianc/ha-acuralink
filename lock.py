from __future__ import annotations

from homeassistant.components.lock import LockEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import HondaLinkConfigEntry
from .const import BRAND_ACURA
from .entity import HondaLinkEntity
from .util import all_door_locks_locked


async def async_setup_entry(
    hass: HomeAssistant, entry: HondaLinkConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([HondaLinkDoorLock(entry.runtime_data, entry)])


class HondaLinkDoorLock(HondaLinkEntity, LockEntity):
    _attr_translation_key = "doors"

    def __init__(self, coordinator, entry: HondaLinkConfigEntry) -> None:
        super().__init__(coordinator, entry, "doors_lock")
        self._assumed_locked: bool | None = None
        self._optimistic_locked: bool | None = None
        self._track_assumed = coordinator.api.brand == BRAND_ACURA

    def _reported_locked(self) -> bool | None:
        return all_door_locks_locked(self._body)

    @callback
    def _handle_coordinator_update(self) -> None:
        self._optimistic_locked = None
        super()._handle_coordinator_update()

    @property
    def assumed_state(self) -> bool:
        # True while awaiting live post-command refresh or when cached data omits lock state.
        return self._optimistic_locked is not None or (self._track_assumed and self._reported_locked() is None)

    @property
    def is_locked(self) -> bool | None:
        if self._optimistic_locked is not None:
            return self._optimistic_locked
        reported = self._reported_locked()
        if reported is None and self._track_assumed:
            return self._assumed_locked
        return reported

    async def async_lock(self, **kwargs) -> None:
        await self.coordinator.async_lock()
        self._optimistic_locked = True
        if self._track_assumed:
            self._assumed_locked = True
        self.async_write_ha_state()

    async def async_unlock(self, **kwargs) -> None:
        await self.coordinator.async_unlock()
        self._optimistic_locked = False
        if self._track_assumed:
            self._assumed_locked = False
        self.async_write_ha_state()
