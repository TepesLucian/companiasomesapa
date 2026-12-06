"""Config flow: a myCAS account (email and password), or an address watched for outages only."""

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
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import CasomesAuthError, CasomesClient, CasomesError
from .const import (
    CONF_LOCALITY,
    CONF_OUTAGES,
    CONF_STREET,
    CONF_UPDATE_INTERVAL,
    DEFAULT_UPDATE_INTERVAL_HOURS,
    DOMAIN,
    MAX_UPDATE_INTERVAL_HOURS,
    MIN_UPDATE_INTERVAL_HOURS,
    PORTAL_URL,
)
from .coordinator import create_session
from .outages import NOTICES_URL, locality_key, street_key

_LOGGER = logging.getLogger(__name__)

_EMAIL = TextSelector(TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="username"))
_PASSWORD = TextSelector(
    TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="current-password")
)
_TEXT = TextSelector()


async def _try_login(hass: HomeAssistant, email: str, password: str) -> dict[str, str]:
    """Log in and read the bills page once. Returns form errors (empty if it worked)."""
    session = create_session(hass, auto_cleanup=False)
    try:
        await CasomesClient(session, email, password).async_get_data()
    except CasomesAuthError:
        return {"base": "invalid_auth"}
    except CasomesError as err:
        _LOGGER.warning("Could not log in to the portal: %s", err)
        return {"base": "cannot_connect"}
    except Exception:
        _LOGGER.exception("Unexpected error while logging in to the portal")
        return {"base": "unknown"}
    finally:
        session.detach()
    return {}


class CasomesConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a myCAS account, or an address to watch for outages."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(step_id="user", menu_options=["account", "address"])

    async def async_step_account(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            await self.async_set_unique_id(email.lower())
            self._abort_if_unique_id_configured()
            errors = await _try_login(self.hass, email, user_input[CONF_PASSWORD])
            if not errors:
                return self.async_create_entry(
                    title=email,
                    data={CONF_EMAIL: email, CONF_PASSWORD: user_input[CONF_PASSWORD]},
                )

        return self.async_show_form(
            step_id="account",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {vol.Required(CONF_EMAIL): _EMAIL, vol.Required(CONF_PASSWORD): _PASSWORD}
                ),
                {CONF_EMAIL: user_input[CONF_EMAIL]} if user_input else {},
            ),
            errors=errors,
            description_placeholders={"portal_url": PORTAL_URL},
        )

    async def async_step_address(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Outages only: no account, nothing is sent to the portal."""
        errors: dict[str, str] = {}
        if user_input is not None:
            locality = " ".join(user_input[CONF_LOCALITY].split())
            street = " ".join(user_input.get(CONF_STREET, "").split())
            key = street_key(street) if street else None
            if not locality_key(locality):
                errors[CONF_LOCALITY] = "invalid_locality"
            elif street and key is None:
                errors[CONF_STREET] = "invalid_street"
            else:
                await self.async_set_unique_id(
                    f"address:{locality_key(locality)}|{key[1] if key else ''}"
                )
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=", ".join(p for p in (street, locality) if p),
                    data={CONF_LOCALITY: locality, CONF_STREET: street},
                )

        return self.async_show_form(
            step_id="address",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {vol.Required(CONF_LOCALITY): _TEXT, vol.Optional(CONF_STREET): _TEXT}
                ),
                user_input or {},
            ),
            errors=errors,
            description_placeholders={"notices_url": NOTICES_URL},
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """The portal stopped accepting the password."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = await _try_login(
                self.hass, entry.data[CONF_EMAIL], user_input[CONF_PASSWORD]
            )
            if not errors:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): _PASSWORD}),
            errors=errors,
            description_placeholders={
                "email": entry.data[CONF_EMAIL],
                "portal_url": PORTAL_URL,
            },
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> CasomesOptionsFlow:
        return CasomesOptionsFlow()

    @classmethod
    @callback
    def async_supports_options_flow(cls, config_entry: ConfigEntry) -> bool:
        """Only accounts have options; a watched address has nothing to set."""
        return CONF_EMAIL in config_entry.data


class CasomesOptionsFlow(OptionsFlow):
    """How often to read the portal, and whether to look for outages."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                data={
                    CONF_UPDATE_INTERVAL: int(user_input[CONF_UPDATE_INTERVAL]),
                    CONF_OUTAGES: bool(user_input[CONF_OUTAGES]),
                }
            )
        options = self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_UPDATE_INTERVAL,
                        default=options.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL_HOURS),
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=MIN_UPDATE_INTERVAL_HOURS,
                            max=MAX_UPDATE_INTERVAL_HOURS,
                            step=1,
                            mode=NumberSelectorMode.BOX,
                            unit_of_measurement="h",
                        )
                    ),
                    vol.Required(
                        CONF_OUTAGES, default=options.get(CONF_OUTAGES, True)
                    ): BooleanSelector(),
                }
            ),
            description_placeholders={"notices_url": NOTICES_URL},
        )
