"""Coordinateur : se connecte au cloud Inkbird et lit les DPs de TOUS les appareils du compte.

Version « découverte » : on ne présume rien du format de la M1S ou de l'IBS-P01R.
Chaque DP de chaque appareil devient une entité brute, ce qui permet d'identifier
celui qui contient la température de la piscine.
"""
from __future__ import annotations

import logging
import time
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_COUNTRY_CODE,
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_REGION,
    DEVICE_LIST_INTERVAL,
    DOMAIN,
    SCAN_INTERVAL,
)
from .email_login import login_any
from .tuya_cloud import DEFAULT_REGION, TuyaCloud, TuyaCloudError, TuyaDevice

_LOGGER = logging.getLogger(__name__)


class InkbirdM1SCoordinator(DataUpdateCoordinator[dict[str, dict[str, Any]]]):
    """Données : {dev_id: {"name", "product_id", "online", "dps", "record"}}."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass, _LOGGER, name=DOMAIN,
            update_interval=timedelta(seconds=SCAN_INTERVAL),
        )
        self._entry = entry
        self._cloud: TuyaCloud | None = None
        self._devices: dict[str, TuyaDevice] = {}
        self._devices_ts: float = 0.0

    async def _login(self) -> TuyaCloud:
        if self._cloud and getattr(self._cloud, "_sid", None):
            return self._cloud
        data = self._entry.data
        self._cloud = await login_any(
            async_get_clientsession(self.hass),
            data[CONF_EMAIL],
            data[CONF_PASSWORD],
            region=data.get(CONF_REGION, DEFAULT_REGION),
            country_code=data.get(CONF_COUNTRY_CODE, "1"),
        )
        return self._cloud

    async def _refresh_device_list(self, cloud: TuyaCloud) -> None:
        devices = await cloud.list_devices()
        self._devices = {d.dev_id: d for d in devices if d.dev_id}
        self._devices_ts = time.monotonic()
        _LOGGER.info(
            "Inkbird M1S : %d appareil(s) trouvé(s) : %s",
            len(self._devices),
            ", ".join(f"{d.name} [{d.product_id}]" for d in self._devices.values()),
        )

    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        try:
            cloud = await self._login()
            if not self._devices or time.monotonic() - self._devices_ts > DEVICE_LIST_INTERVAL:
                await self._refresh_device_list(cloud)
        except TuyaCloudError as err:
            self._cloud = None
            raise UpdateFailed(f"Connexion au cloud Inkbird impossible : {err}") from err

        result: dict[str, dict[str, Any]] = {}
        for dev_id, dev in self._devices.items():
            dps: dict[str, Any] = {}
            record: dict[str, Any] = dict(dev.raw or {})
            online = dev.online
            try:
                r = await cloud._call(  # noqa: SLF001
                    "tuya.m.device.get", "1.0", {"devId": dev_id},
                )
                if isinstance(r, dict):
                    dps = dict(r.get("dps") or {})
                    online = bool(r.get("isOnline", online))
                    record.update({k: v for k, v in r.items() if k != "dps"})
            except TuyaCloudError as err:
                _LOGGER.debug("Lecture de %s (%s) impossible : %s", dev.name, dev_id, err)
                # Repli : les DPs inclus dans la liste d'appareils
                dps = dict((dev.raw or {}).get("dps") or {})
                if "not login" in str(err).lower() or "session" in str(err).lower():
                    self._cloud = None
            _LOGGER.debug("%s (%s) DPs : %s", dev.name, dev_id, dps)
            result[dev_id] = {
                "name": dev.name,
                "product_id": dev.product_id,
                "online": online,
                "dps": dps,
                "record": record,
            }
        return result
