from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any
import uuid

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from .api import HondaLinkAPI, HondaLinkAuthError, HondaLinkError
from .const import (
    BRANDS,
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
    CONF_NAME,
    CONF_PASSWORD,
    CONF_PIN,
    CONF_SCAN_INTERVAL,
    CONF_SESSION_ID,
    CONF_UNLOCK_COMMAND,
    CONF_VEHICLE_INFO,
    CONF_VIN,
    DEFAULT_BRAND,
    DEFAULT_LOCK_COMMAND,
    DEFAULT_NAME,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_UNLOCK_COMMAND,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

_PASSWORD_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


def _vehicle_title(
    vehicle: dict[str, Any] | None,
    vin: str,
    custom_name: str | None = None,
    make: str = "Honda",
    brand_name: str = DEFAULT_NAME,
) -> str:
    if custom_name:
        return custom_name
    vehicle = vehicle or {}
    alias = vehicle.get("Alias Name") or vehicle.get("alias")
    if alias:
        return str(alias)
    year = vehicle.get("ModelYear")
    model = vehicle.get("ModelGroupNameFriendly") or vehicle.get("ModelCode")
    if year and model:
        return f"{year} {make} {model}"
    return f"{brand_name} {vin[-6:]}"


def _vehicle_label(vehicle: dict[str, Any], make: str = "Honda", brand_name: str = DEFAULT_NAME) -> str:
    vin = vehicle.get("VIN", "")
    title = _vehicle_title(vehicle, vin, make=make, brand_name=brand_name)
    return f"{title} ({vin})"


class HondaLinkConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._api: HondaLinkAPI | None = None
        self._base_data: dict[str, Any] = {}
        self._vehicles: list[dict[str, Any]] = []
        self._custom_name: str | None = None
        self._brand: str = DEFAULT_BRAND
        self._reauth_entry: config_entries.ConfigEntry | None = None

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}

        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            password = user_input[CONF_PASSWORD]
            pin = user_input[CONF_PIN].strip()
            vin = user_input.get(CONF_VIN, "").strip().upper()
            self._custom_name = user_input.get(CONF_NAME, "").strip() or None
            self._brand = user_input.get(CONF_BRAND, DEFAULT_BRAND)

            if vin:
                await self.async_set_unique_id(vin)
                self._abort_if_unique_id_configured()

            device_id = str(uuid.uuid4())
            session_id = str(uuid.uuid4())

            session = async_get_clientsession(self.hass)
            api = HondaLinkAPI(
                session,
                email=email,
                password=password,
                pin=pin,
                vin=vin or None,
                device_id=device_id,
                session_id=session_id,
                brand=self._brand,
            )

            try:
                await api.async_login()
                vehicles = await api.async_get_vehicles()
            except HondaLinkAuthError as err:
                _LOGGER.warning("HondaLink authentication failed during config flow: %s", err)
                errors["base"] = "invalid_auth"
            except HondaLinkError as err:
                _LOGGER.warning("HondaLink connection failed during config flow: %s", err)
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected HondaLink config flow error")
                errors["base"] = "unknown"
            else:
                vehicle_info: dict[str, Any] | None = None
                if vin:
                    vehicle_info = next((item for item in vehicles if item.get("VIN") == vin), None)
                    if vehicle_info is None:
                        try:
                            vehicle_info = await api.async_get_vehicle_by_vin(vin)
                        except HondaLinkError as err:
                            _LOGGER.warning(
                                "HondaLink VIN lookup failed for %s during config flow: %s",
                                vin,
                                err,
                            )
                            vehicle_info = None
                elif len(vehicles) == 1:
                    vehicle_info = vehicles[0]
                    vin = str(vehicle_info.get("VIN", "")).upper()
                    api.vin = vin
                elif len(vehicles) > 1:
                    self._api = api
                    self._vehicles = vehicles
                    self._base_data = self._entry_data(api, email, password, pin, "", None)
                    return await self.async_step_vehicle()
                else:
                    errors["base"] = "vin_required"

                if not errors:
                    if not vin:
                        errors["base"] = "vin_required"
                    else:
                        api.vin = vin
                        return await self._async_create_vehicle_entry(api, email, password, pin, vin, vehicle_info)

        schema = vol.Schema(
            {
                vol.Required(CONF_BRAND, default=DEFAULT_BRAND): vol.In({key: item["name"] for key, item in BRANDS.items()}),
                vol.Required(CONF_EMAIL): str,
                vol.Required(CONF_PASSWORD): _PASSWORD_SELECTOR,
                vol.Required(CONF_PIN): _PASSWORD_SELECTOR,
                vol.Optional(CONF_VIN, default=""): str,
                vol.Optional(CONF_NAME, default=""): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_vehicle(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}
        vehicles_by_vin = {item["VIN"]: item for item in self._vehicles if item.get("VIN")}
        brand_info = BRANDS.get(self._brand, BRANDS[DEFAULT_BRAND])

        if user_input is not None:
            vin = user_input[CONF_VIN]
            vehicle_info = vehicles_by_vin.get(vin)
            if self._api is None:
                errors["base"] = "unknown"
            else:
                self._api.vin = vin
                data = {**self._base_data, CONF_VIN: vin, CONF_VEHICLE_INFO: vehicle_info or {}}
                await self.async_set_unique_id(vin)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=_vehicle_title(
                        vehicle_info, vin, self._custom_name, brand_info["make"], brand_info["name"]
                    ),
                    data=data,
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_VIN): vol.In(
                    {
                        vin: _vehicle_label(vehicle, brand_info["make"], brand_info["name"])
                        for vin, vehicle in vehicles_by_vin.items()
                    }
                )
            }
        )
        return self.async_show_form(step_id="vehicle", data_schema=schema, errors=errors)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]):
        self._reauth_entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}
        entry = self._reauth_entry
        if entry is None:
            return self.async_abort(reason="unknown")

        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            password = user_input[CONF_PASSWORD]
            api = HondaLinkAPI(
                async_get_clientsession(self.hass),
                email=email,
                password=password,
                pin=entry.options.get(CONF_PIN, entry.data.get(CONF_PIN)),
                vin=entry.data.get(CONF_VIN),
                device_id=entry.data.get(CONF_DEVICE_ID),
                session_id=entry.data.get(CONF_SESSION_ID),
                brand=entry.data.get(CONF_BRAND, DEFAULT_BRAND),
            )
            try:
                await api.async_login()
            except HondaLinkAuthError as err:
                _LOGGER.warning("HondaLink re-authentication failed: %s", err)
                errors["base"] = "invalid_auth"
            except HondaLinkError as err:
                _LOGGER.warning("HondaLink connection failed during re-authentication: %s", err)
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected HondaLink re-authentication error")
                errors["base"] = "unknown"
            else:
                self.hass.config_entries.async_update_entry(
                    entry,
                    data={
                        **entry.data,
                        CONF_EMAIL: email,
                        CONF_PASSWORD: password,
                        **api.export_auth_data(),
                    },
                )
                await self.hass.config_entries.async_reload(entry.entry_id)
                return self.async_abort(reason="reauth_successful")

        schema = vol.Schema(
            {
                vol.Required(CONF_EMAIL, default=entry.data.get(CONF_EMAIL, "")): str,
                vol.Required(CONF_PASSWORD): _PASSWORD_SELECTOR,
            }
        )
        return self.async_show_form(step_id="reauth_confirm", data_schema=schema, errors=errors)

    async def _async_create_vehicle_entry(
        self,
        api: HondaLinkAPI,
        email: str,
        password: str,
        pin: str,
        vin: str,
        vehicle_info: dict[str, Any] | None,
    ):
        brand_info = BRANDS.get(self._brand, BRANDS[DEFAULT_BRAND])
        await self.async_set_unique_id(vin)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=_vehicle_title(
                vehicle_info, vin, self._custom_name, brand_info["make"], brand_info["name"]
            ),
            data=self._entry_data(api, email, password, pin, vin, vehicle_info),
        )

    def _entry_data(
        self,
        api: HondaLinkAPI,
        email: str,
        password: str,
        pin: str,
        vin: str,
        vehicle_info: dict[str, Any] | None,
    ) -> dict[str, Any]:
        return {
            CONF_BRAND: api.brand,
            CONF_EMAIL: email,
            CONF_PASSWORD: password,
            CONF_PIN: pin,
            CONF_VIN: vin,
            CONF_VEHICLE_INFO: vehicle_info or {},
            CONF_CLIENT_REG_KEY: api.client_reg_key,
            CONF_ACCESS_TOKEN: api.access_token,
            CONF_EXPIRES_AT: api.expires_at,
            CONF_COUNTRY: api.country,
            CONF_LANGUAGE: api.language,
            CONF_HIDAS_IDENT: api.hidas_ident,
            CONF_DEVICE_ID: api.device_id,
            CONF_SESSION_ID: api.session_id,
        }

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry):
        return HondaLinkOptionsFlowHandler()


class HondaLinkOptionsFlowHandler(config_entries.OptionsFlow):
    # HA sets self.config_entry itself; assigning it raises on 2026.11+.

    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        options = self.config_entry.options
        data = self.config_entry.data
        schema = vol.Schema(
            {
                vol.Required(CONF_PIN, default=options.get(CONF_PIN, data.get(CONF_PIN, ""))): _PASSWORD_SELECTOR,
                vol.Required(
                    CONF_SCAN_INTERVAL,
                    default=options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                ): vol.All(vol.Coerce(int), vol.Range(min=1)),
                vol.Required(CONF_LOCK_COMMAND, default=options.get(CONF_LOCK_COMMAND, DEFAULT_LOCK_COMMAND)): str,
                vol.Required(CONF_UNLOCK_COMMAND, default=options.get(CONF_UNLOCK_COMMAND, DEFAULT_UNLOCK_COMMAND)): str,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
