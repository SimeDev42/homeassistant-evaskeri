"""Config flow for e-Vaskeri (Nortec) — email & password login."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.util import dt as dt_util

from .api import (
    EVaskeriAuthError,
    EVaskeriClient,
    EVaskeriConnectionError,
    EVaskeriError,
)
from .const import (
    CONF_LIVE_SCAN_INTERVAL,
    CONF_SLOW_SCAN_INTERVAL,
    DEFAULT_LIVE_SCAN_INTERVAL,
    DEFAULT_SLOW_SCAN_INTERVAL,
    DOMAIN,
    MAX_LIVE_SCAN_INTERVAL,
    MAX_SLOW_SCAN_INTERVAL,
    MIN_LIVE_SCAN_INTERVAL,
    MIN_SLOW_SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)


def _credentials_schema(default_email: str = "") -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_EMAIL, default=default_email): TextSelector(
                TextSelectorConfig(
                    type=TextSelectorType.EMAIL,
                    autocomplete="email",
                )
            ),
            vol.Required(CONF_PASSWORD): TextSelector(
                TextSelectorConfig(
                    type=TextSelectorType.PASSWORD,
                    autocomplete="current-password",
                )
            ),
        }
    )


class EVaskeriConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for e-Vaskeri using email and password only."""

    VERSION = 1

    async def _async_validate_credentials(
        self, email: str, password: str
    ) -> str:
        """Validate email & password against Nortec API and return location title."""
        session = async_get_clientsession(self.hass)
        client = EVaskeriClient(
            session=session,
            email=email,
            password=password,
        )
        await client.async_login()
        live = await client.async_get_live(now=dt_util.now())
        return live.location_title or "e-Vaskeri"

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial email & password setup step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            password = user_input[CONF_PASSWORD]

            try:
                title = await self._async_validate_credentials(email, password)
            except EVaskeriAuthError:
                errors["base"] = "invalid_auth"
            except EVaskeriConnectionError:
                errors["base"] = "cannot_connect"
            except EVaskeriError:
                _LOGGER.exception("Unexpected e-Vaskeri API error during setup")
                errors["base"] = "unknown"
            except Exception:
                _LOGGER.exception("Unexpected error during e-Vaskeri setup")
                errors["base"] = "unknown"
            else:
                await self.async_set_unique_id(email.lower())
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=title,
                    data={
                        CONF_EMAIL: email,
                        CONF_PASSWORD: password,
                    },
                )

        default_email = user_input.get(CONF_EMAIL, "") if user_input else ""
        return self.async_show_form(
            step_id="user",
            data_schema=_credentials_schema(default_email),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Handle reauthentication when stored credentials expire or change."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Prompt user for updated email and password."""
        reauth_entry = self._get_reauth_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            password = user_input[CONF_PASSWORD]
            try:
                await self._async_validate_credentials(email, password)
            except EVaskeriAuthError:
                errors["base"] = "invalid_auth"
            except EVaskeriConnectionError:
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected error during e-Vaskeri reauth")
                errors["base"] = "unknown"
            else:
                return self.async_update_reload_and_abort(
                    reauth_entry,
                    data_updates={
                        CONF_EMAIL: email,
                        CONF_PASSWORD: password,
                    },
                )

        default_email = (
            user_input.get(CONF_EMAIL, "")
            if user_input
            else str(reauth_entry.data.get(CONF_EMAIL, ""))
        )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=_credentials_schema(default_email),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Allow updating email and password via UI reconfigure flow."""
        reconfigure_entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            password = user_input[CONF_PASSWORD]
            try:
                await self._async_validate_credentials(email, password)
            except EVaskeriAuthError:
                errors["base"] = "invalid_auth"
            except EVaskeriConnectionError:
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected error during e-Vaskeri reconfigure")
                errors["base"] = "unknown"
            else:
                await self.async_set_unique_id(email.lower())
                self._abort_if_unique_id_mismatch()
                return self.async_update_reload_and_abort(
                    reconfigure_entry,
                    data_updates={
                        CONF_EMAIL: email,
                        CONF_PASSWORD: password,
                    },
                )

        default_email = (
            user_input.get(CONF_EMAIL, "")
            if user_input
            else str(reconfigure_entry.data.get(CONF_EMAIL, ""))
        )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_credentials_schema(default_email),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: ConfigEntry,
    ) -> EVaskeriOptionsFlowHandler:
        """Return the options flow handler."""
        return EVaskeriOptionsFlowHandler()


class EVaskeriOptionsFlowHandler(OptionsFlow):
    """Handle polling interval options for e-Vaskeri."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage polling intervals."""
        if user_input is not None:
            return self.async_create_entry(
                title="",
                data={
                    CONF_LIVE_SCAN_INTERVAL: int(user_input[CONF_LIVE_SCAN_INTERVAL]),
                    CONF_SLOW_SCAN_INTERVAL: int(user_input[CONF_SLOW_SCAN_INTERVAL]),
                },
            )

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_LIVE_SCAN_INTERVAL,
                    default=self.config_entry.options.get(
                        CONF_LIVE_SCAN_INTERVAL, DEFAULT_LIVE_SCAN_INTERVAL
                    ),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_LIVE_SCAN_INTERVAL,
                        max=MAX_LIVE_SCAN_INTERVAL,
                        step=10,
                        unit_of_measurement="s",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_SLOW_SCAN_INTERVAL,
                    default=self.config_entry.options.get(
                        CONF_SLOW_SCAN_INTERVAL, DEFAULT_SLOW_SCAN_INTERVAL
                    ),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_SLOW_SCAN_INTERVAL,
                        max=MAX_SLOW_SCAN_INTERVAL,
                        step=60,
                        unit_of_measurement="s",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
