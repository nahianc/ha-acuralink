from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import HondaLinkAPI, HondaLinkAuthError, HondaLinkCommandResult, HondaLinkError
from .const import CONF_SCAN_INTERVAL, CONF_VIN, DEFAULT_SCAN_INTERVAL, DOMAIN
from .util import merge_dashboard, parse_iso_datetime, status_body

_LOGGER = logging.getLogger(__name__)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


class HondaLinkDataUpdateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, api: HondaLinkAPI) -> None:
        self.api = api
        self._entry = entry
        self.vin = entry.data[CONF_VIN]
        self._cached_body: dict[str, Any] = {}
        self._push_body: dict[str, Any] | None = None
        interval = max(1, int(entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)))
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}-{self.vin}",
            update_interval=timedelta(minutes=interval),
        )

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            data = await self.api.async_get_dashboard_latest(self.vin)
        except HondaLinkAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except HondaLinkError as err:
            raise UpdateFailed(str(err)) from err
        self._cached_body = status_body(data)
        return self._merged_body()

    def _merged_body(self) -> dict[str, Any]:
        """Overlay the last live (push) refresh on the cached dashboard data, newest value wins."""
        if not self._push_body:
            return dict(self._cached_body)
        cached_time = _as_utc(parse_iso_datetime(self._cached_body.get("timestamp")))
        push_time = _as_utc(parse_iso_datetime(self._push_body.get("timestamp")))
        if cached_time and push_time and cached_time > push_time:
            return merge_dashboard(self._push_body, self._cached_body)
        return merge_dashboard(self._cached_body, self._push_body)

    async def async_force_refresh(self) -> None:
        got_live_body = False
        try:
            result = await self.api.async_request_dashboard_update(self.vin)
            if self.api.push_active:
                body = (result.response or {}).get("responseBody")
                if isinstance(body, dict) and body.get("timestamp"):
                    # Merge, so values the dashboard result leaves empty (e.g. the last
                    # location from Update location) are kept.
                    self._push_body = merge_dashboard(self._push_body or {}, body)
                    got_live_body = True
        except HondaLinkAuthError as err:
            _LOGGER.warning("HondaLink live dashboard refresh failed authentication: %s", err)
            return
        except HondaLinkError as err:
            _LOGGER.warning("HondaLink live dashboard refresh request failed: %s", err)

        if got_live_body:
            self.async_set_updated_data(self._merged_body())
        else:
            await self.async_refresh()

    async def async_update_location(self) -> None:
        await self._run_command(self.api.async_request_location, location=True)

    async def async_start_engine(self) -> None:
        await self._run_command(self.api.async_start_engine, refresh_state=True)

    async def async_stop_engine(self) -> None:
        await self._run_command(self.api.async_stop_engine, refresh_state=True)

    async def async_lock(self) -> None:
        await self._run_command(self.api.async_lock, refresh_state=True)

    async def async_unlock(self) -> None:
        await self._run_command(self.api.async_unlock, refresh_state=True)

    async def async_horn(self) -> None:
        await self._run_command(self.api.async_horn)

    async def async_lights(self) -> None:
        await self._run_command(self.api.async_lights)

    async def async_stop_horn_lights(self) -> None:
        await self._run_command(self.api.async_stop_horn_lights)

    async def _run_command(
        self,
        command: Callable[[], Awaitable[HondaLinkCommandResult]],
        *,
        refresh_state: bool = False,
        location: bool = False,
    ) -> None:
        try:
            result = await command()
        except HondaLinkError as err:
            raise HomeAssistantError(str(err)) from err
        if location:
            body = (result.response or {}).get("responseBody")
            if isinstance(body, dict) and body.get("gpsData"):
                self._push_body = merge_dashboard(self._push_body or {}, {"gpsData": body["gpsData"]})
            self.async_set_updated_data(self._merged_body())
            return
        if self.api.push_active and refresh_state:
            # The cached dashboard does not reflect the new state; ask the vehicle for a live one.
            self._entry.async_create_background_task(
                self.hass, self.async_force_refresh(), f"{DOMAIN}-refresh-after-command"
            )
        else:
            await self.async_request_refresh()
