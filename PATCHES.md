# ha-acuralink: installed copy and local patches

Installed via Home Assistant Marketplace as a custom repository (`nahianc/ha-acuralink`, tracking GitHub Releases). Keeps internal domain `hondalink` (`/homeassistant/custom_components/hondalink`). Restart Core after updating.

Repo (public): https://github.com/nahianc/ha-acuralink, `main` branch. That's the upstream history plus these patches as commits.

## Source
- Repo: `rossserven/ha-hondalink`, branch `feature/acuralink-support`, commit `d749e8bd` (2026-11-03).
  This is a fork of `daviddelahoz/ha-hondalink` v0.1.3 that adds the AcuraLink brand, an MQTT push channel and
  Acura request bodies. See upstream issue #11.
- Repo files kept: the integration modules, `manifest.json`, `translations/`, `brand/` and `icon.png`. The README,
  `.github/`, `assets/` and `logo.png` were left out.
- Requires `paho-mqtt>=2.0.0`. HA installs it from `manifest.json`.

## Local patches (2026-11-06 / 2026-11-08)
1. `config_flow.py`: the options flow no longer assigns `self.config_entry`, which raises
   `AttributeError ... has no setter` on HA 2026.11. `async_get_options_flow` returns `HondaLinkOptionsFlowHandler()`.
2. Removed 3 entities this car can never fill:
   - `sensor.*_remote_engine_status` and `binary_sensor.*_remote_engine_running` (`sensor.py`, `binary_sensor.py`)
   - `binary_sensor.*_any_window_open` and the `WINDOW_KEYS` list (`binary_sensor.py`)
   - matching names in `translations/en.json`

   Why: on the 2025 RDX (MY17 telematics), diagnostics on 2026-11-08 showed that `remoteEngineStart`,
   `windowStatus` and `temperature` are `null` in every live refresh. That held with the engine off and with it
   remote-started (confirmed running). The engine start/stop results return `ignition: engineOff` and
   `vehicleControl.vehicleStartStatus: null`. Inferring engine state from HA's own commands was rejected.

`const.py` `ACURA_DASHBOARD_FILTERS` still requests `windowStatus` and `remoteEngineStart`. It's left as-is
because that exact list is known to work, and Honda answers some other filter lists with "Unauthorized".

## Local patches (2026-12-15)
3. `api.py`, `__init__.py`: re-authenticate on HTTP 401/403 and persist refreshed tokens.
   - `_send()` raises `HondaLinkAuthError` on HTTP 401/403 before returning to `_request_api()`, so the
     existing `Header.ErrorCode == "401"` retry branch was unreachable when Honda revoked an access token
     server-side before its ~180-day `expires_in`. `_request_api()` now catches `HondaLinkAuthError`,
     re-logs in once (serialized with an `asyncio.Lock`), and retries the request.
   - `HondaLinkAPI` accepts an `on_auth_update` callback used by `__init__.py` to persist refreshed tokens
     back to `entry.data` immediately.
