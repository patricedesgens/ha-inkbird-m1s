"""Coordinateur Inkbird M1S : LOCAL d'abord (protocole Tuya LAN), cloud en secours.

- Au premier contact, le cloud fournit la liste des appareils et leur clé locale.
- On cherche l'IP de chaque appareil sur le réseau (diffusion UDP Tuya) et on teste
  les versions de protocole 3.5 / 3.4 / 3.3 / 3.1.
- Quand le local répond, l'IP, la clé et la version sont mémorisées dans l'entrée :
  après un redémarrage, la lecture reste locale même sans Internet.
- Le cloud ne sert ensuite qu'à rafraîchir la liste (1 fois par heure) ou en secours.
- Identifiants refusés par le cloud : on arrête de se reconnecter et on demande une
  réauthentification. Erreur réseau : nouveaux essais de plus en plus espacés.
- Session expirée ou révoquée : on la jette et on se reconnecte une fois tout de suite ;
  si cela échoue encore, mêmes essais espacés (ou réauthentification si le mot de
  passe est refusé).
"""
from __future__ import annotations

import logging
import time
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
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
from .tuya_api import (
    DEFAULT_REGION,
    TuyaApiError,
    TuyaAuthError,
    TuyaClient,
    TuyaConnectionError,
    TuyaDevice,
    TuyaSessionError,
    connect,
)

_LOGGER = logging.getLogger(__name__)

CONF_LAN_CACHE = "lan_cache"
RTD_DP = "114"
_VERSIONS = (3.5, 3.4, 3.3, 3.1)
_PROBE_RETRY = 600  # secondes entre deux recherches locales qui ont échoué
_CLOUD_BACKOFF_MAX = 3600  # délai maximal entre deux essais du cloud après des erreurs réseau


# ----------------------------------------------------------------------------
# Fonctions bloquantes (exécutées dans un thread)
# ----------------------------------------------------------------------------

def _local_status(dev_id: str, ip: str, key: str, version: float) -> dict[str, Any] | None:
    import tinytuya

    d = tinytuya.Device(dev_id=dev_id, address=ip, local_key=key, version=version)
    d.set_socketTimeout(4)
    d.set_socketRetryLimit(1)
    try:
        st = d.status()
        if not isinstance(st, dict) or st.get("Error") or "dps" not in st:
            return None
        dps = {str(k): v for k, v in (st.get("dps") or {}).items()}
        if RTD_DP not in dps:
            # La passerelle pousse parfois ses DPs juste après : on écoute 3 s.
            d.set_socketPersistent(True)
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                msg = d.receive()
                if isinstance(msg, dict) and msg.get("dps"):
                    dps.update({str(k): v for k, v in msg["dps"].items()})
                    if RTD_DP in dps:
                        break
        return dps or None
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Local %s@%s v%s : %s", dev_id, ip, version, err)
        return None
    finally:
        try:
            d.close()
        except Exception:  # noqa: BLE001
            pass


def _find_ip(dev_id: str) -> tuple[str | None, float | None]:
    try:
        import tinytuya

        r = tinytuya.find_device(dev_id=dev_id)
        if isinstance(r, dict) and r.get("ip") and r["ip"] != "0.0.0.0":
            ver = r.get("version")
            try:
                ver = float(ver) if ver else None
            except (TypeError, ValueError):
                ver = None
            return r["ip"], ver
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Recherche UDP de %s : %s", dev_id, err)
    return None, None


def _probe(dev_id: str, key: str, ip_hint: str | None) -> tuple[str, float, dict] | None:
    ip, found_ver = (ip_hint, None) if ip_hint else _find_ip(dev_id)
    if not ip:
        _LOGGER.info("Local : %s introuvable sur le réseau (diffusion UDP 6666/6667)", dev_id)
        return None
    order = ([found_ver] if found_ver else []) + [v for v in _VERSIONS if v != found_ver]
    for ver in order:
        dps = _local_status(dev_id, ip, key, ver)
        if dps:
            return ip, ver, dps
        _LOGGER.info("Local : %s@%s ne répond pas en v%s", dev_id, ip, ver)
    return None


# ----------------------------------------------------------------------------
# Coordinateur
# ----------------------------------------------------------------------------

class InkbirdM1SCoordinator(DataUpdateCoordinator[dict[str, dict[str, Any]]]):
    """Données : {dev_id: {"name", "product_id", "online", "dps", "record", "path"}}."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass, _LOGGER, name=DOMAIN,
            update_interval=timedelta(seconds=SCAN_INTERVAL),
        )
        self._entry = entry
        self._cloud: TuyaClient | None = None
        self._devices: dict[str, TuyaDevice] = {}
        self._devices_ts: float | None = None  # dernière liste obtenue du cloud
        self._probe_ts: dict[str, float] = {}
        self._cloud_retry_ts: float = 0.0
        self._cloud_failures: int = 0
        self._auth_failed: bool = False

    # --- cache local persistant ---
    @property
    def _cache(self) -> dict[str, dict[str, Any]]:
        # Copie des dictionnaires internes aussi : sans cela, les modifications
        # toucheraient ``entry.data`` sur place et ``async_update_entry`` ne verrait
        # aucune différence à enregistrer.
        return {
            dev_id: dict(c)
            for dev_id, c in (self._entry.data.get(CONF_LAN_CACHE) or {}).items()
        }

    def _save_cache(self, cache: dict[str, dict[str, Any]]) -> None:
        self.hass.config_entries.async_update_entry(
            self._entry, data={**self._entry.data, CONF_LAN_CACHE: cache},
        )

    # --- cloud ---
    async def _login(self) -> TuyaClient:
        if self._cloud and self._cloud.logged_in:
            return self._cloud
        data = self._entry.data
        self._cloud = await connect(
            async_get_clientsession(self.hass),
            data[CONF_EMAIL],
            data[CONF_PASSWORD],
            region=data.get(CONF_REGION, DEFAULT_REGION),
            country_code=data.get(CONF_COUNTRY_CODE, "1"),
        )
        return self._cloud

    async def _refresh_device_list(self, cloud: TuyaClient) -> None:
        devices = await cloud.list_devices()
        self._devices = {d.dev_id: d for d in devices if d.dev_id}
        self._devices_ts = time.monotonic()
        _LOGGER.info(
            "Inkbird M1S : %d appareil(s) : %s",
            len(self._devices),
            ", ".join(f"{d.name} [{d.product_id}]" for d in self._devices.values()),
        )
        # Clé locale changée (appareil ré-appairé) -> on met le cache à jour
        cache = self._cache
        changed = False
        for dev_id, dev in self._devices.items():
            c = cache.get(dev_id)
            if c and dev.local_key and c.get("key") != dev.local_key:
                c["key"] = dev.local_key
                changed = True
        if changed:
            self._save_cache(cache)

    async def _cloud_dps(self, cloud: TuyaClient, dev_id: str) -> tuple[dict, bool, dict]:
        dev = self._devices.get(dev_id)
        record: dict[str, Any] = dict((dev.raw if dev else None) or {})
        online = dev.online if dev else False
        dps: dict[str, Any] = {}
        try:
            r = await cloud.get_device(dev_id)
            if isinstance(r, dict):
                dps = dict(r.get("dps") or {})
                online = bool(r.get("isOnline", online))
                record.update({k: v for k, v in r.items() if k != "dps"})
        except (TuyaConnectionError, TuyaSessionError):
            # Cloud injoignable ou session à rouvrir : c'est à la boucle principale
            # de se reconnecter ou d'espacer les essais.
            raise
        except TuyaApiError as err:
            _LOGGER.debug("Cloud : lecture de %s impossible : %s", dev_id, err)
            dps = dict(record.get("dps") or {})
        return dps, online, record

    @property
    def _list_stale(self) -> bool:
        """Vrai tant que le cloud n'a pas fourni de liste, puis une fois par heure."""
        return (
            self._devices_ts is None
            or time.monotonic() - self._devices_ts > DEVICE_LIST_INTERVAL
        )

    async def _cloud_pass(self, result: dict[str, dict[str, Any]]) -> None:
        """Un passage complet par le cloud : session, liste si périmée, appareils manquants."""
        cloud = await self._login()
        if self._list_stale:
            await self._refresh_device_list(cloud)
        for dev_id, dev in self._devices.items():
            if dev_id in result:
                continue
            dps, online, record = await self._cloud_dps(cloud, dev_id)
            result[dev_id] = {
                "name": dev.name, "product_id": dev.product_id, "online": online,
                "dps": dps, "record": record, "path": "cloud",
            }

    # --- boucle principale ---
    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        prev = self.data or {}
        cache = self._cache
        result: dict[str, dict[str, Any]] = {}

        # 1) LOCAL pour les appareils déjà connus
        for dev_id, c in cache.items():
            dps = await self.hass.async_add_executor_job(
                _local_status, dev_id, c["ip"], c["key"], float(c["ver"]),
            )
            if dps:
                old = prev.get(dev_id, {})
                result[dev_id] = {
                    "name": c.get("name") or old.get("name") or dev_id,
                    "product_id": c.get("product_id") or old.get("product_id"),
                    "online": True,
                    "dps": {**old.get("dps", {}), **dps},
                    "record": old.get("record", {}),
                    "path": "local",
                }

        # 2) CLOUD seulement si nécessaire
        list_stale = self._list_stale
        missing = [d for d in self._devices if d not in result] if self._devices else []
        wait = self._cloud_retry_ts - time.monotonic()
        if list_stale or missing or not result:
            if self._auth_failed:
                # Identifiants refusés : aucun nouvel essai avant la réauthentification.
                if not result:
                    raise ConfigEntryAuthFailed("Identifiants INKBIRD refusés")
            elif wait > 0:
                if not result:
                    raise UpdateFailed(
                        f"Ni local ni cloud ; nouvel essai du cloud dans {int(wait)} s"
                    )
            else:
                try:
                    try:
                        await self._cloud_pass(result)
                    except TuyaSessionError as err:
                        # Session expirée ou révoquée : on la jette et on se reconnecte
                        # une seule fois. Un mot de passe refusé lève TuyaAuthError ;
                        # un second échec passe aux essais espacés ci-dessous.
                        _LOGGER.debug("Session cloud refusée (%s) : reconnexion", err)
                        self._cloud = None
                        await self._cloud_pass(result)
                    self._cloud_failures = 0
                    self._cloud_retry_ts = 0.0
                except TuyaAuthError as err:
                    # Mot de passe changé, compte fermé... : réessayer ne sert à rien.
                    self._cloud = None
                    self._auth_failed = True
                    if not result:
                        raise ConfigEntryAuthFailed(str(err)) from err
                    # Le local fonctionne : les capteurs restent disponibles, et on
                    # demande quand même la réauthentification.
                    _LOGGER.warning(
                        "Identifiants INKBIRD refusés (%s) — lecture locale seulement "
                        "jusqu'à la réauthentification", err,
                    )
                    self._entry.async_start_reauth(self.hass)
                except Exception as err:  # noqa: BLE001  (Internet coupé = erreurs réseau aiohttp/timeout)
                    self._cloud = None
                    # Essais de plus en plus espacés : 2, 4, 8... minutes, 1 heure au plus.
                    self._cloud_failures += 1
                    delay = min(SCAN_INTERVAL * 2 ** min(self._cloud_failures, 10), _CLOUD_BACKOFF_MAX)
                    self._cloud_retry_ts = time.monotonic() + delay
                    if not result:
                        raise UpdateFailed(
                            f"Ni local ni cloud : {err!r} (nouvel essai dans {delay} s)"
                        ) from err
                    _LOGGER.info(
                        "Cloud indisponible (%r) — lecture locale seulement, nouvel essai dans %d s",
                        err, delay,
                    )

        # Le passage par le cloud a pu enregistrer une nouvelle clé locale : on relit le
        # cache, sinon un enregistrement plus bas (nouvelle IP, nouvel appareil local)
        # réécrirait l'ancienne clé jusqu'au prochain rafraîchissement de la liste.
        cache = self._cache

        # 3) Tenter de passer en LOCAL les appareils encore lus par le cloud
        for dev_id, dev in self._devices.items():
            if dev_id in cache or not dev.local_key:
                continue
            if time.monotonic() - self._probe_ts.get(dev_id, float("-inf")) < _PROBE_RETRY:
                continue
            self._probe_ts[dev_id] = time.monotonic()
            found = await self.hass.async_add_executor_job(_probe, dev_id, dev.local_key, None)
            if found:
                ip, ver, dps = found
                _LOGGER.warning(
                    "Inkbird M1S : %s répond en LOCAL (%s, protocole %s) — le cloud n'est plus nécessaire",
                    dev.name, ip, ver,
                )
                cache[dev_id] = {
                    "ip": ip, "ver": ver, "key": dev.local_key,
                    "name": dev.name, "product_id": dev.product_id,
                }
                self._save_cache(cache)
                if dev_id in result:
                    result[dev_id]["dps"] = {**result[dev_id]["dps"], **dps}
                    result[dev_id]["path"] = "local"
            else:
                _LOGGER.warning(
                    "Inkbird M1S : %s ne répond pas en local, lecture par le cloud (nouvel essai dans %d min)",
                    dev.name, _PROBE_RETRY // 60,
                )

        # Appareil en cache local qui ne répond plus : on retente l'IP au prochain tour
        for dev_id in list(cache):
            if dev_id not in result or result[dev_id]["path"] != "local":
                if time.monotonic() - self._probe_ts.get(f"ip_{dev_id}", float("-inf")) < _PROBE_RETRY:
                    continue
                self._probe_ts[f"ip_{dev_id}"] = time.monotonic()
                ip, _ = await self.hass.async_add_executor_job(_find_ip, dev_id)
                if ip and ip != cache[dev_id]["ip"]:
                    _LOGGER.info("Inkbird M1S : nouvelle IP locale pour %s : %s", dev_id, ip)
                    cache[dev_id]["ip"] = ip
                    self._save_cache(cache)

        return result
