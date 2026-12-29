"""Capteurs « bruts » : un capteur par DP de chaque appareil Inkbird.

Sert à repérer quel DP contient la température de la piscine. Les entités
sont en catégorie Diagnostic. Les nouveaux DPs sont ajoutés automatiquement.
"""
from __future__ import annotations

import base64
import binascii
import json
import struct
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import InkbirdM1SCoordinator

# HA 2026.8+ : via_device est déprécié au profit de via_device_id
_HAS_VIA_DEVICE_ID = "via_device_id" in getattr(DeviceInfo, "__annotations__", {})


def _decode_hints(value: Any) -> dict[str, Any]:
    """Pistes de décodage pour aider à trouver la température."""
    hints: dict[str, Any] = {}
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        hints["divise_par_10"] = round(value / 10, 1)
        hints["divise_par_100"] = round(value / 100, 2)
        return hints
    if not isinstance(value, str) or len(value) < 4:
        return hints
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        raw = b""
    if raw:
        hints["base64_hex"] = raw.hex()
        hints["base64_longueur"] = len(raw)
        # Températures plausibles (-40 à 70 °C) en int16 little/big endian /10
        candidats = []
        for i in range(0, max(0, len(raw) - 1)):
            for fmt, nom in (("<h", "LE"), (">h", "BE")):
                t = struct.unpack_from(fmt, raw, i)[0] / 10
                if -40 <= t <= 70 and t != 0:
                    candidats.append(f"octet {i} {nom} = {t} °C")
        if candidats:
            hints["temperatures_possibles"] = candidats[:40]
    try:
        hints["json"] = json.loads(value)
    except (ValueError, TypeError):
        pass
    return hints


# ---------------------------------------------------------------------------
# Décodage IBS-M1S (passerelle) : DP 114 = ch_rtd1 (temps réel des canaux),
# DP 118..122 = ch_name1..5 (noms des canaux).
# Format DP 114 (base64) : 1 octet d'en-tête, puis 10 octets par canal :
#   0-1 température int16 LE /10 °C (0xFFFF = canal vide)
#   2-3 température sonde externe /10 (0x0514 = 130.0 -> absente)
#   4-5 humidité /10 % (0x0514 -> absente)
#   6-7 inconnu (0xFFFF)
#   8   pile % (0-100)
#   9   drapeau
# ---------------------------------------------------------------------------
RTD_DP = "114"
NAME_DPS = ("118", "119", "120", "121", "122")
_ABSENT = (0x0514, 0x7FFF, -1)


def decode_channels(dps: dict[str, Any]) -> dict[int, dict[str, Any]]:
    raw_b64 = dps.get(RTD_DP)
    if not isinstance(raw_b64, str):
        return {}
    try:
        raw = base64.b64decode(raw_b64)
    except (binascii.Error, ValueError):
        return {}
    channels: dict[int, dict[str, Any]] = {}
    for ch in range(5):
        rec = raw[1 + ch * 10: 11 + ch * 10]
        if len(rec) < 10:
            break
        t = struct.unpack_from("<h", rec, 0)[0]
        if t in _ABSENT:
            continue
        t2 = struct.unpack_from("<h", rec, 2)[0]
        hum = struct.unpack_from("<h", rec, 4)[0]
        name = ""
        nraw = dps.get(NAME_DPS[ch]) if ch < len(NAME_DPS) else None
        if isinstance(nraw, str):
            try:
                name = base64.b64decode(nraw).split(b"\x00")[0].decode("utf-8", "replace").strip()
            except (binascii.Error, ValueError):
                name = ""
        channels[ch + 1] = {
            "name": name or f"Canal {ch + 1}",
            "temperature": round(t / 10, 1),
            "temperature_ext": None if t2 in _ABSENT else round(t2 / 10, 1),
            "humidity": None if hum in _ABSENT or not 0 <= hum <= 1000 else round(hum / 10, 1),
            "battery": rec[8] if rec[8] <= 100 else None,
        }
    return channels


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: InkbirdM1SCoordinator = entry.runtime_data
    known: set[tuple[str, str]] = set()
    known_devices: set[str] = set()

    @callback
    def _add_new() -> None:
        new: list[SensorEntity] = []
        for dev_id, info in (coordinator.data or {}).items():
            if dev_id not in known_devices:
                known_devices.add(dev_id)
                new.append(InkbirdOnlineSensor(coordinator, dev_id))
            channels = decode_channels(info.get("dps", {}))
            gw_id: str | None = None
            if channels:
                # La passerelle doit exister avant les sondes qui passent par elle
                gw_id = dr.async_get(hass).async_get_or_create(
                    config_entry_id=entry.entry_id,
                    identifiers={(DOMAIN, dev_id)},
                    name=info.get("name") or dev_id,
                    manufacturer="Inkbird",
                    model=info.get("product_id") or None,
                ).id
            for ch, chinfo in channels.items():
                for key in ("temperature", "battery", "temperature_ext", "humidity"):
                    if chinfo.get(key) is None:
                        continue
                    ckey = (dev_id, f"ch{ch}_{key}")
                    if ckey not in known:
                        known.add(ckey)
                        new.append(InkbirdChannelSensor(coordinator, dev_id, ch, key, chinfo["name"], gw_id))
            for dp in info.get("dps", {}):
                key = (dev_id, str(dp))
                if key not in known:
                    known.add(key)
                    new.append(InkbirdRawDPSensor(coordinator, dev_id, str(dp)))
        if new:
            async_add_entities(new)

    _add_new()
    entry.async_on_unload(coordinator.async_add_listener(_add_new))


class _Base(CoordinatorEntity[InkbirdM1SCoordinator], SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator: InkbirdM1SCoordinator, dev_id: str) -> None:
        super().__init__(coordinator)
        self._dev_id = dev_id
        info = (coordinator.data or {}).get(dev_id, {})
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, dev_id)},
            name=info.get("name") or dev_id,
            manufacturer="Inkbird",
            model=info.get("product_id") or None,
        )

    @property
    def _info(self) -> dict[str, Any]:
        return (self.coordinator.data or {}).get(self._dev_id, {})


# Seuls champs de la fiche du cloud recopiés dans les attributs (utiles pour ajouter
# le support d'une nouvelle sonde). Tout le reste (ip, lat, lon, uuid, mac, clés...)
# reste en mémoire et n'est jamais exposé ni enregistré dans l'historique.
_FICHE_KEYS = ("dpName", "schema", "schemaExt", "category", "categoryCode", "pv", "bv", "verSw")


class InkbirdOnlineSensor(_Base):
    """État en ligne + quelques champs de la fiche de l'appareil (pour le diagnostic)."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:information-outline"

    def __init__(self, coordinator: InkbirdM1SCoordinator, dev_id: str) -> None:
        super().__init__(coordinator, dev_id)
        self._attr_unique_id = f"{dev_id}_infos"
        self._attr_name = "Infos appareil"

    @property
    def native_value(self) -> str:
        return "en ligne" if self._info.get("online") else "hors ligne"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        rec = self._info.get("record") or {}
        return {
            "dev_id": self._dev_id,
            "product_id": self._info.get("product_id"),
            "chemin": self._info.get("path"),
            # Liste blanche : rien d'autre de la fiche du cloud n'est exposé (ni IP,
            # ni coordonnées GPS, ni uuid, ni adresse MAC, ni clés).
            "fiche": {k: rec[k] for k in _FICHE_KEYS if k in rec},
        }


class InkbirdRawDPSensor(_Base):
    """Valeur brute d'un DP."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False
    _attr_icon = "mdi:code-braces"

    def __init__(self, coordinator: InkbirdM1SCoordinator, dev_id: str, dp: str) -> None:
        super().__init__(coordinator, dev_id)
        self._dp = dp
        self._attr_unique_id = f"{dev_id}_dp_{dp}"
        self._attr_name = f"DP {dp}"

    @property
    def _value(self) -> Any:
        return self._info.get("dps", {}).get(self._dp)

    @property
    def native_value(self) -> Any:
        v = self._value
        if isinstance(v, bool):
            return "vrai" if v else "faux"
        if isinstance(v, (int, float)):
            return v
        if v is None:
            return None
        s = str(v)
        return s if len(s) <= 250 else s[:247] + "..."

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        v = self._value
        attrs: dict[str, Any] = {"dp": self._dp, "valeur_complete": v}
        attrs.update(_decode_hints(v))
        return attrs


_CH_DESC = {
    "temperature": ("Température", SensorDeviceClass.TEMPERATURE, UnitOfTemperature.CELSIUS),
    "temperature_ext": ("Température sonde externe", SensorDeviceClass.TEMPERATURE, UnitOfTemperature.CELSIUS),
    "humidity": ("Humidité", SensorDeviceClass.HUMIDITY, PERCENTAGE),
    "battery": ("Pile", SensorDeviceClass.BATTERY, PERCENTAGE),
}


class InkbirdChannelSensor(CoordinatorEntity[InkbirdM1SCoordinator], SensorEntity):
    """Mesure d'un capteur raccordé à la passerelle (ex. IBS-P01R « Pool sensor »)."""

    _attr_has_entity_name = True
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self, coordinator: InkbirdM1SCoordinator, dev_id: str, ch: int, key: str,
        ch_name: str, gw_device_id: str | None = None,
    ) -> None:
        super().__init__(coordinator)
        self._dev_id = dev_id
        self._ch = ch
        self._key = key
        name, dclass, unit = _CH_DESC[key]
        self._attr_name = name
        self._attr_device_class = dclass
        self._attr_native_unit_of_measurement = unit
        if key != "battery":
            self._attr_suggested_display_precision = 1
        else:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        self._attr_unique_id = f"{dev_id}_ch{ch}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{dev_id}_ch{ch}")},
            name=ch_name,
            manufacturer="Inkbird",
            model="IBS-P01R",
        )
        if _HAS_VIA_DEVICE_ID and gw_device_id:
            self._attr_device_info["via_device_id"] = gw_device_id
        else:
            self._attr_device_info["via_device"] = (DOMAIN, dev_id)

    @property
    def _chinfo(self) -> dict[str, Any] | None:
        info = (self.coordinator.data or {}).get(self._dev_id, {})
        return decode_channels(info.get("dps", {})).get(self._ch)

    @property
    def available(self) -> bool:
        info = (self.coordinator.data or {}).get(self._dev_id, {})
        return super().available and bool(info.get("online")) and self._chinfo is not None

    @property
    def native_value(self) -> float | int | None:
        ci = self._chinfo
        return ci.get(self._key) if ci else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        info = (self.coordinator.data or {}).get(self._dev_id, {})
        return {"chemin": info.get("path")}
