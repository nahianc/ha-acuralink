from __future__ import annotations

from typing import Any, TypeAlias
import uuid

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import HondaLinkAPI, HondaLinkAuthError, HondaLinkError
from .const import (
    CONF_ACCESS_TOKEN,
    CONF_BRAND,
    CONF_CLIENT_REG_KEY,
    CONF_COUNTRY,
    CONF_DEVICE_ID,
    CONF_EMAIL,
    CONF_EXPIRES_AT,
    CONF_HIDAS_IDENT,
    CONF_LANGUAGE,
    CONF_LOCK_COMMAND,
    CONF_PASSWORD,
    CONF_PIN,
    CONF_SESSION_ID,
    CONF_UNLOCK_COMMAND,
    CONF_VIN,
    DEFAULT_BRAND,
    DEFAULT_LOCK_COMMAND,
    DEFAULT_UNLOCK_COMMAND,
    DOMAIN,
)
from .coordinator import HondaLinkDataUpdateCoordinator

HondaLinkConfigEntry: TypeAlias = ConfigEntry[HondaLinkDataUpdateCoordinator]

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.LOCK,
    Platform.BUTTON,
    Platform.DEVICE_TRACKER,
]


async def async_setup_entry(hass: HomeAssistant, entry: HondaLinkConfigEntry) -> bool:
    data = dict(entry.data)
    changed = False
    if not data.get(CONF_DEVICE_ID):
        data[CONF_DEVICE_ID] = str(uuid.uuid4())
        changed = True
    if not data.get(CONF_SESSION_ID):
        data[CONF_SESSION_ID] = str(uuid.uuid4())
        changed = True
    if changed:
        hass.config_entries.async_update_entry(entry, data=data)

    def _persist_auth_data(auth_data: dict[str, Any]) -> None:
        current = entry.data
        if any(current.get(key) != value for key, value in auth_data.items()):
            hass.config_entries.async_update_entry(entry, data={**current, **auth_data})

    session = async_get_clientsession(hass)
    api = HondaLinkAPI(
        session,
        email=data[CONF_EMAIL],
        password=data[CONF_PASSWORD],
        pin=entry.options.get(CONF_PIN, data.get(CONF_PIN)),
        vin=data[CONF_VIN],
        client_reg_key=data.get(CONF_CLIENT_REG_KEY),
        access_token=data.get(CONF_ACCESS_TOKEN),
        expires_at=data.get(CONF_EXPIRES_AT),
        country=data.get(CONF_COUNTRY, "US"),
        language=data.get(CONF_LANGUAGE, "en"),
        hidas_ident=data.get(CONF_HIDAS_IDENT),
        device_id=data[CONF_DEVICE_ID],
        session_id=data[CONF_SESSION_ID],
        lock_command=entry.options.get(CONF_LOCK_COMMAND, DEFAULT_LOCK_COMMAND),
        unlock_command=entry.options.get(CONF_UNLOCK_COMMAND, DEFAULT_UNLOCK_COMMAND),
        brand=data.get(CONF_BRAND, DEFAULT_BRAND),
        on_auth_update=_persist_auth_data,
    )
    try:
        await api.async_ensure_login()
    except HondaLinkAuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except HondaLinkError as err:
        raise ConfigEntryNotReady(str(err)) from err
    _persist_auth_data(api.export_auth_data())

    await api.async_ensure_push()
    entry.async_on_unload(api.async_stop_push)

    try:
        coordinator = HondaLinkDataUpdateCoordinator(hass, entry, api)
        await coordinator.async_config_entry_first_refresh()
    except Exception:
        await api.async_stop_push()
        raise
    if api.push_active:
        # Populate lock and door state, which the cached dashboard does not include.
        entry.async_create_background_task(
            hass, coordinator.async_force_refresh(), f"{DOMAIN}-initial-refresh"
        )

    entry.runtime_data = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_reload_entry(hass: HomeAssistant, entry: HondaLinkConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: HondaLinkConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
