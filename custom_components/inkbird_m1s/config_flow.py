"""Assistant de configuration : connexion au compte de l'app INKBIRD."""
from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import CONF_COUNTRY_CODE, CONF_EMAIL, CONF_PASSWORD, CONF_REGION, DOMAIN
from .tuya_api import DEFAULT_REGION, REGIONS, TuyaApiError, TuyaAuthError, connect

_LOGGER = logging.getLogger(__name__)

_EMAIL = selector.TextSelector(
    selector.TextSelectorConfig(type=selector.TextSelectorType.EMAIL, autocomplete="username")
)
_PASSWORD = selector.TextSelector(
    selector.TextSelectorConfig(
        type=selector.TextSelectorType.PASSWORD, autocomplete="current-password"
    )
)

SCHEMA = vol.Schema({
    vol.Required(CONF_EMAIL): _EMAIL,
    vol.Required(CONF_PASSWORD): _PASSWORD,
    vol.Required(CONF_COUNTRY_CODE, default="1"): str,
    vol.Required(CONF_REGION, default=DEFAULT_REGION): vol.In({k: k.upper() for k in REGIONS}),
})
REAUTH_SCHEMA = vol.Schema({vol.Required(CONF_PASSWORD): _PASSWORD})


class InkbirdM1SConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def _try_login(
        self, email: str, password: str, region: str, country_code: str,
        errors: dict[str, str], placeholders: dict[str, str],
    ):
        """Ouvre une session ; renvoie le client, ou None en remplissant ``errors``."""
        try:
            return await connect(
                async_get_clientsession(self.hass), email, password,
                region=region, country_code=country_code,
            )
        except TuyaAuthError as err:
            _LOGGER.warning("Connexion Inkbird refusée : %s", err)
            errors["base"] = "invalid_auth"
            placeholders["details"] = str(err)[:200]
        except (TuyaApiError, aiohttp.ClientError, TimeoutError) as err:
            _LOGGER.warning("Cloud Inkbird injoignable : %r", err)
            errors["base"] = "cannot_connect"
            placeholders["details"] = str(err)[:200]
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Erreur inattendue à la connexion Inkbird")
            errors["base"] = "unknown"
        return None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"details": ""}
        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            country_code = user_input[CONF_COUNTRY_CODE].strip()
            await self.async_set_unique_id(email.lower())
            self._abort_if_unique_id_configured()
            cloud = await self._try_login(
                email, user_input[CONF_PASSWORD], user_input[CONF_REGION], country_code,
                errors, placeholders,
            )
            devices = []
            if cloud is not None:
                try:
                    devices = await cloud.list_devices()
                except (TuyaApiError, aiohttp.ClientError, TimeoutError) as err:
                    _LOGGER.warning("Liste des appareils Inkbird impossible : %r", err)
                    errors["base"] = "cannot_connect"
                    placeholders["details"] = str(err)[:200]
                else:
                    for d in devices:
                        _LOGGER.info(
                            "Trouvé : %r devId=%s productId=%s en_ligne=%s",
                            d.name, d.dev_id, d.product_id, d.online,
                        )
                    if not devices:
                        errors["base"] = "no_devices"
            if cloud is not None and not errors:
                return self.async_create_entry(
                    title=f"Inkbird ({len(devices)} appareil(s))",
                    data={
                        CONF_EMAIL: email,
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                        CONF_REGION: user_input[CONF_REGION],
                        CONF_COUNTRY_CODE: country_code,
                    },
                )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                SCHEMA,
                {k: v for k, v in (user_input or {}).items() if k != CONF_PASSWORD},
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Le cloud a refusé les identifiants mémorisés : on redemande le mot de passe."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        placeholders = {"email": entry.data[CONF_EMAIL], "details": ""}
        if user_input is not None:
            cloud = await self._try_login(
                entry.data[CONF_EMAIL],
                user_input[CONF_PASSWORD],
                entry.data.get(CONF_REGION, DEFAULT_REGION),
                entry.data.get(CONF_COUNTRY_CODE, "1"),
                errors, placeholders,
            )
            if cloud is not None:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]},
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=REAUTH_SCHEMA,
            errors=errors,
            description_placeholders=placeholders,
        )
