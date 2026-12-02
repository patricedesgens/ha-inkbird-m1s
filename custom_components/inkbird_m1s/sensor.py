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

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import InkbirdM1SCoordinator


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


class InkbirdOnlineSensor(_Base):
    """État en ligne + fiche complète de l'appareil (pour le diagnostic)."""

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
        rec = dict(self._info.get("record") or {})
        for secret in ("localKey", "local_key", "secKey", "sid"):
            rec.pop(secret, None)
        return {
            "dev_id": self._dev_id,
            "product_id": self._info.get("product_id"),
            "fiche": {k: v for k, v in rec.items() if not isinstance(v, (dict, list)) or k in ("dpName", "schemaExt")},
        }


class InkbirdRawDPSensor(_Base):
    """Valeur brute d'un DP."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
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
