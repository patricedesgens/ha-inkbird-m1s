"""Assistant de configuration : connexion au compte de l'app INKBIRD."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import CONF_COUNTRY_CODE, CONF_EMAIL, CONF_PASSWORD, CONF_REGION, DOMAIN
from .email_login import login_any
from .tuya_cloud import DEFAULT_REGION, REGIONS, TuyaCloudError

_LOGGER = logging.getLogger(__name__)

SCHEMA = vol.Schema({
    vol.Required(CONF_EMAIL): str,
    vol.Required(CONF_PASSWORD): str,
    vol.Required(CONF_COUNTRY_CODE, default="1"): str,
    vol.Required(CONF_REGION, default=DEFAULT_REGION): vol.In({k: k.upper() for k in REGIONS}),
})


class InkbirdM1SConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"details": ""}
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_EMAIL].strip().lower())
            self._abort_if_unique_id_configured()
            try:
                cloud = await login_any(
                    async_get_clientsession(self.hass),
                    user_input[CONF_EMAIL].strip(),
                    user_input[CONF_PASSWORD],
                    region=user_input[CONF_REGION],
                    country_code=user_input[CONF_COUNTRY_CODE].strip(),
                )
                devices = await cloud.list_devices()
            except TuyaCloudError as err:
                _LOGGER.warning("Connexion Inkbird échouée : %s", err)
                errors["base"] = "cannot_connect"
                placeholders["details"] = str(err)[:200]
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Erreur inattendue à la connexion Inkbird")
                errors["base"] = "unknown"
            else:
                for d in devices:
                    _LOGGER.info(
                        "Trouvé : %r devId=%s productId=%s en_ligne=%s",
                        d.name, d.dev_id, d.product_id, d.online,
                    )
                if not devices:
                    errors["base"] = "no_devices"
                else:
                    return self.async_create_entry(
                        title=f"Inkbird ({len(devices)} appareil(s))",
                        data={
                            CONF_EMAIL: user_input[CONF_EMAIL].strip(),
                            CONF_PASSWORD: user_input[CONF_PASSWORD],
                            CONF_REGION: user_input[CONF_REGION],
                            CONF_COUNTRY_CODE: user_input[CONF_COUNTRY_CODE].strip(),
                        },
                    )

        return self.async_show_form(
            step_id="user",
            data_schema=SCHEMA,
            errors=errors,
            description_placeholders=placeholders,
        )
