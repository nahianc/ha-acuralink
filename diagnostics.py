from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import HondaLinkConfigEntry
from .const import (
    CONF_ACCESS_TOKEN,
    CONF_CLIENT_REG_KEY,
    CONF_DEVICE_ID,
    CONF_EMAIL,
    CONF_HIDAS_IDENT,
    CONF_PASSWORD,
    CONF_PIN,
    CONF_SESSION_ID,
    CONF_VIN,
)
from .util import find_12v_battery_candidates, leaf_paths

TO_REDACT = {
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_PIN,
    CONF_VIN,
    "VIN",
    CONF_ACCESS_TOKEN,
    "refresh_token",
    CONF_CLIENT_REG_KEY,
    CONF_HIDAS_IDENT,
    CONF_DEVICE_ID,
    CONF_SESSION_ID,
    "latitude",
    "longitude",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: HondaLinkConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator = entry.runtime_data
    body = coordinator.data or {}
    return {
        "entry_data": async_redact_data(dict(entry.data), TO_REDACT),
        "entry_options": async_redact_data(dict(entry.options), TO_REDACT),
        "push_active": coordinator.api.push_active,
        "dashboard_keys": sorted(body.keys()),
        "dashboard_leaf_paths": leaf_paths(body),
        "battery_candidates": find_12v_battery_candidates(body),
        "data": async_redact_data(body, TO_REDACT),
    }
