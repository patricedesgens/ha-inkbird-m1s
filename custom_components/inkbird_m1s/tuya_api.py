"""Client minimal de l'API mobile Tuya, tel qu'utilisé par l'app INKBIRD.

Sert uniquement à :
  * ouvrir une session avec le courriel et le mot de passe de l'app INKBIRD ;
  * lister les appareils du compte (avec leur clé locale) ;
  * lire l'état d'un appareil quand le réseau local ne répond pas.

Protocole (API « api.json » des apps Tuya OEM) :
  * chaque requête est un POST de formulaire ; les paramètres listés dans
    ``_SIGNED`` sont signés en HMAC-SHA256 ;
  * le corps JSON (``postData``) est chiffré en AES-128-GCM avec une clé dérivée
    de l'identifiant de requête ; la réponse est chiffrée de la même façon ;
  * le mot de passe est envoyé sous forme RSA-PKCS1(MD5(mot de passe)).
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import hmac
import json
import logging
import os
import re
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import aiohttp
from Crypto.Cipher import AES, PKCS1_v1_5
from Crypto.PublicKey import RSA

_LOGGER = logging.getLogger(__name__)

# --------------------------------------------------------------------------
# Identité de l'app INKBIRD auprès de Tuya (valeurs publiques de l'app Android)
# --------------------------------------------------------------------------
_APP_PACKAGE = "com.inkbird.inkbirdapp"
_APP_CLIENT_ID = "nyfyxycreykp7jp4e593"
_APP_SECRET = "vupma4jwux4e7m3jry7sspcqhvw3gwet"
_APP_BMP = "sehhffxhxks3q7ukmc8u9hymp73n9wt9"
_APP_CERT_SHA256 = "60DE240C7AA9EFD8CE05D57FC92E58142BB1990722EC980D257623A970FFD898"
_SDK_VERSION = "6.7.0"
_USER_AGENT = f"Thing-UA=APP/Android/2.1.6.3/SDK/{_SDK_VERSION}/{_SDK_VERSION}/SDK/{_SDK_VERSION}"

# Paramètres fixes envoyés par l'app (même empreinte d'appareil à chaque fois, pour que
# Tuya ne considère pas chaque redémarrage de HA comme un nouveau téléphone).
_CLIENT_PARAMS: dict[str, str] = {
    "clientId": _APP_CLIENT_ID,
    "deviceId": "e5a1220d600384ea01c6c709a79a4260e2cf2bc0c0e7",
    "appVersion": _SDK_VERSION,
    "sdkVersion": _SDK_VERSION,
    "bizBaseVersion": _SDK_VERSION,
    "deviceCoreVersion": _SDK_VERSION,
    "appRnVersion": "5.97",
    "bizData": json.dumps(
        {"bizBaseVersion": _SDK_VERSION, "brand": "google", "customDomainSupport": "1",
         "nd": "1", "sdkInt": "34"},
        separators=(",", ":"),
    ),
    "os": "Android",
    "osSystem": "14",
    "platform": "sdk_gphone64_x86_64",
    "ttid": "android",
    "channel": "sdk",
    "lang": "en_US",
    "timeZoneId": "America/Toronto",
    "et": "3",
    "nd": "1",
    "cp": "gzip",
}

REGIONS: dict[str, str] = {
    "us": "https://a1.tuyaus.com/api.json",
    "eu": "https://a1.tuyaeu.com/api.json",
    "cn": "https://a1.tuyacn.com/api.json",
    "in": "https://a1.tuyain.com/api.json",
}
DEFAULT_REGION = "us"

_SIGNED = frozenset(
    "a v lat lon lang deviceId appVersion ttid isH5 h5Token os clientId "
    "postData time requestId et n4h5 sid chKey sp".split()
)

_LOGIN_ACTIONS = (
    ("smartlife.m.user.email.password.login", "3.0"),
    ("smartlife.m.user.email.password.login", "2.0"),
    ("smartlife.m.user.email.password.login", "1.0"),
    ("tuya.m.user.email.password.login", "1.0"),
)

# Les apps OEM n'utilisent pas toutes la même famille d'actions : on les essaie toutes
# (une fois par heure seulement) et on fusionne par devId.
_DEVICE_LIST_ACTIONS = (
    ("smartlife.m.my.group.device.list", "1.0"),
    ("smartlife.m.my.group.device.list", "2.0"),
    ("smartlife.m.my.group.device.sort.list", "1.0"),
    ("smartlife.m.my.group.mesh.list", "1.0"),
    ("smartlife.m.my.group.device.group.list", "1.0"),
    ("tuya.m.my.group.device.list", "1.0"),
    ("thing.m.my.group.device.list", "1.0"),
    ("thing.m.my.group.device.list", "2.0"),
    ("thing.m.my.rule.device.list", "1.0"),
)
_HOME_LIST_ACTIONS = (
    ("tuya.m.location.list", "2.1"),
    ("smartlife.m.location.list", "2.1"),
    ("smartlife.m.location.list", "1.0"),
)


class TuyaApiError(Exception):
    """Erreur de l'API Tuya (réponse refusée, format inattendu...)."""

    def __init__(self, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.code = code


class TuyaConnectionError(TuyaApiError):
    """Le cloud n'a pas répondu correctement (HTTP, réponse illisible) : à réessayer plus tard."""


class TuyaAuthError(TuyaApiError):
    """Le cloud a refusé le courriel ou le mot de passe : inutile de réessayer tel quel."""


class TuyaSessionError(TuyaApiError):
    """La session n'est plus acceptée (expirée, révoquée) : il faut se reconnecter."""


# Codes de refus qui ne mettent pas en cause les identifiants (limitation, panne côté Tuya).
_TRANSIENT_CODES = re.compile(r"FREQUENT|TOO_MANY|LIMIT|BUSY|SYSTEM|TIMEOUT|UNAVAILABLE", re.IGNORECASE)
# Codes renvoyés quand la session envoyée n'est plus valide (USER_SESSION_INVALID,
# USER_SESSION_LOSS...).
_SESSION_CODES = re.compile(r"SESSION|NOT_LOGIN|NEED_LOGIN", re.IGNORECASE)


# --------------------------------------------------------------------------
# Cryptographie
# --------------------------------------------------------------------------
def _cert_colon() -> str:
    c = _APP_CERT_SHA256
    return ":".join(c[i : i + 2] for i in range(0, len(c), 2))


_HMAC_KEY = f"{_APP_PACKAGE}_{_cert_colon()}_{_APP_BMP}_{_APP_SECRET}".encode()
_CH_KEY = hmac.new(
    _APP_CLIENT_ID.encode(), f"{_APP_PACKAGE}_{_cert_colon()}".encode(), hashlib.sha256
).hexdigest()[8:16]


def _shuffled_md5(text: str) -> str:
    """MD5 hexadécimal dont les quatre blocs de 8 caractères sont permutés (2,1,4,3)."""
    h = hashlib.md5(text.encode()).hexdigest()
    return "".join(h[i : i + 8] for i in (8, 0, 24, 16))


def signature(params: dict[str, str]) -> str:
    """Signature HMAC-SHA256 des paramètres signés, triés par nom."""
    items = []
    for name in sorted(params):
        value = params[name]
        if name not in _SIGNED or not value:
            continue
        items.append(f"{name}={_shuffled_md5(value) if name == 'postData' else value}")
    return hmac.new(_HMAC_KEY, "||".join(items).encode(), hashlib.sha256).hexdigest()


def _gcm_key(request_id: str, ecode: str | None) -> bytes:
    material = _HMAC_KEY if ecode is None else _HMAC_KEY + f"_{ecode}".encode()
    return hmac.new(request_id.encode(), material, hashlib.sha256).hexdigest()[:16].encode()


def seal(plain: str, request_id: str, ecode: str | None) -> str:
    """Chiffre en AES-GCM ; renvoie base64(nonce 12 o + texte chiffré + tag 16 o)."""
    nonce = os.urandom(12)
    ct, tag = AES.new(_gcm_key(request_id, ecode), AES.MODE_GCM, nonce=nonce).encrypt_and_digest(
        plain.encode()
    )
    return base64.b64encode(nonce + ct + tag).decode()


def unseal(blob_b64: str, request_id: str, ecode: str | None) -> Any:
    """Inverse de :func:`seal` ; décompresse le gzip éventuel et décode le JSON."""
    blob = base64.b64decode(blob_b64)
    cipher = AES.new(_gcm_key(request_id, ecode), AES.MODE_GCM, nonce=blob[:12])
    data = cipher.decrypt_and_verify(blob[12:-16], blob[-16:])
    if data.startswith(b"\x1f\x8b"):
        data = gzip.decompress(data)
    return json.loads(data)


def _rsa_md5(password: str, modulus: str, exponent: str) -> str:
    key = RSA.construct((int(modulus), int(exponent)))
    digest = hashlib.md5(password.encode()).hexdigest().encode()
    return PKCS1_v1_5.new(key).encrypt(digest).hex()


# --------------------------------------------------------------------------
# Client
# --------------------------------------------------------------------------
@dataclass
class TuyaDevice:
    dev_id: str
    name: str
    product_id: str
    local_key: str
    online: bool
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_record(cls, rec: dict[str, Any]) -> TuyaDevice:
        dev_id = rec.get("devId") or rec.get("id") or ""
        return cls(
            dev_id=dev_id,
            name=rec.get("name") or dev_id,
            product_id=rec.get("productId") or "",
            local_key=rec.get("localKey") or "",
            online=bool(rec.get("isOnline")),
            raw=rec,
        )


def _device_records(node: Any) -> Iterator[dict[str, Any]]:
    """Parcourt les différentes formes de réponse et renvoie chaque fiche d'appareil."""
    if isinstance(node, list):
        for item in node:
            yield from _device_records(item)
    elif isinstance(node, dict):
        if node.get("devId"):
            yield node
        for key in ("devices", "deviceList", "deviceGroupList", "meshList",
                    "subDeviceList", "subDevs", "children", "list"):
            if key in node:
                yield from _device_records(node[key])


class TuyaClient:
    """Session authentifiée sur l'API mobile Tuya."""

    def __init__(self, session: aiohttp.ClientSession, region: str = DEFAULT_REGION) -> None:
        self._http = session
        self._url = REGIONS.get(region, REGIONS[DEFAULT_REGION])
        self._sid: str | None = None
        self._ecode: str | None = None

    @property
    def logged_in(self) -> bool:
        return self._sid is not None

    async def request(
        self,
        action: str,
        version: str,
        body: dict[str, Any] | None = None,
        *,
        query: dict[str, str] | None = None,
    ) -> Any:
        """Appelle une action de l'API et renvoie son champ ``result``."""
        request_id = str(uuid.uuid4())
        params: dict[str, str] = {
            **_CLIENT_PARAMS,
            "chKey": _CH_KEY,
            "a": action,
            "v": version,
            "time": str(int(time.time())),
            "requestId": request_id,
            "postData": "" if body is None else seal(
                json.dumps(body, separators=(",", ":")), request_id, self._ecode
            ),
        }
        if self._sid:
            params["sid"] = self._sid
        if query:
            params.update(query)
        params["sign"] = signature(params)

        async with self._http.post(
            self._url,
            data=params,
            headers={"User-Agent": _USER_AGENT},
            timeout=aiohttp.ClientTimeout(total=20),
        ) as resp:
            text = await resp.text()
        if resp.status != 200:
            raise TuyaConnectionError(f"HTTP {resp.status}")

        try:
            envelope = json.loads(text)
            if isinstance(envelope.get("result"), str):
                envelope = unseal(envelope["result"], request_id, self._ecode)
        except (ValueError, AttributeError) as err:
            raise TuyaConnectionError(f"Réponse illisible : {err}") from err
        if not isinstance(envelope, dict):
            raise TuyaConnectionError("Réponse inattendue")
        if envelope.get("success") is False or envelope.get("errorCode"):
            code = str(envelope.get("errorCode") or "") or None
            message = f"{code}: {envelope.get('errorMsg')}"
            if "sid" in params and code and _SESSION_CODES.search(code):
                # Session expirée ou révoquée : on l'oublie, pour que ``logged_in``
                # redevienne faux et que l'appelant se reconnecte.
                self._sid = self._ecode = None
                raise TuyaSessionError(message, code)
            raise TuyaApiError(message, code)
        return envelope.get("result")

    async def login(self, email: str, password: str, country_code: str = "1") -> None:
        """Ouvre une session avec le courriel et le mot de passe de l'app INKBIRD.

        Lève :class:`TuyaAuthError` si le cloud refuse les identifiants, et une autre
        erreur (:class:`TuyaConnectionError`, erreur réseau aiohttp, délai dépassé)
        si le cloud est injoignable : seule la seconde mérite un nouvel essai.
        """
        refused: list[TuyaApiError] = []
        last: Exception | None = None
        for action, version in _LOGIN_ACTIONS:
            try:
                tok = await self.request(
                    "smartlife.m.user.username.token.get", "2.0",
                    {"countryCode": country_code, "isUid": False, "username": email},
                )
                res = await self.request(
                    action, version,
                    {
                        "countryCode": country_code,
                        "email": email,
                        "ifencrypt": 1,
                        "options": '{"group": 1}',
                        "passwd": _rsa_md5(password, tok["publicKey"], tok["exponent"]),
                        "token": tok["token"],
                    },
                )
            except TuyaConnectionError:
                raise
            except TuyaApiError as err:
                _LOGGER.debug("Connexion via %s v%s refusée : %s", action, version, err)
                refused.append(err)
                last = err
                continue
            except (KeyError, TypeError, ValueError) as err:
                _LOGGER.debug("Connexion via %s v%s : réponse inattendue : %s", action, version, err)
                last = err
                continue
            if isinstance(res, dict) and res.get("sid"):
                self._sid, self._ecode = res["sid"], res.get("ecode")
                _LOGGER.debug("Connecté via %s v%s", action, version)
                return
            last = TuyaApiError("réponse sans session")
        if refused and not any(_TRANSIENT_CODES.search(e.code or "") for e in refused):
            raise TuyaAuthError(f"Connexion refusée : {refused[-1]}", refused[-1].code)
        raise TuyaApiError(f"Connexion impossible : {last}")

    async def list_devices(self) -> list[TuyaDevice]:
        """Tous les appareils de toutes les « maisons » du compte.

        Les apps OEM n'exposent pas toutes les mêmes actions : une action refusée
        est normale et on passe à la suivante. En revanche :

        * :class:`TuyaConnectionError` et :class:`TuyaSessionError` remontent tout de
          suite (cloud injoignable, session à rouvrir) ;
        * si aucune action de liste des maisons n'a répondu, ou si aucune action de
          liste des appareils n'a répondu, la dernière erreur est levée.

        Une liste vide n'est donc renvoyée que si le cloud a réellement répondu
        qu'il n'y a aucun appareil.
        """
        if not self._sid:
            raise TuyaSessionError("Pas de session")
        gids: list[str] = []
        answered = False
        last: TuyaApiError | None = None
        for action, version in _HOME_LIST_ACTIONS:
            try:
                homes = await self.request(action, version)
            except (TuyaConnectionError, TuyaSessionError):
                raise
            except TuyaApiError as err:
                _LOGGER.debug("%s v%s : %s", action, version, err)
                last = err
                continue
            answered = True
            for home in homes if isinstance(homes, list) else []:
                gid = home.get("groupId") or home.get("gid") or home.get("id")
                if gid is not None and str(gid) not in gids:
                    gids.append(str(gid))
            if gids:
                break
        if not answered:
            raise TuyaApiError(f"Liste des maisons impossible : {last}", last.code if last else None)

        found: dict[str, TuyaDevice] = {}
        answered = False
        last = None
        for gid in gids:
            for action, version in _DEVICE_LIST_ACTIONS:
                try:
                    result = await self.request(action, version, query={"gid": gid})
                except (TuyaConnectionError, TuyaSessionError):
                    raise
                except TuyaApiError as err:
                    _LOGGER.debug("%s v%s : %s", action, version, err)
                    last = err
                    continue
                answered = True
                for rec in _device_records(result):
                    dev = TuyaDevice.from_record(rec)
                    if dev.dev_id and dev.dev_id not in found:
                        found[dev.dev_id] = dev
            try:
                shared = await self.request("thing.m.my.shared.device.list", "1.0", {"gid": gid})
            except (TuyaConnectionError, TuyaSessionError):
                raise
            except TuyaApiError as err:
                _LOGGER.debug("thing.m.my.shared.device.list v1.0 : %s", err)
                shared = None
            for rec in _device_records(shared):
                dev = TuyaDevice.from_record(rec)
                if dev.dev_id and dev.dev_id not in found:
                    found[dev.dev_id] = dev
        if gids and not answered:
            raise TuyaApiError(f"Liste des appareils impossible : {last}", last.code if last else None)
        _LOGGER.debug("Appareils du compte : %s", [d.name for d in found.values()])
        return list(found.values())

    async def get_device(self, dev_id: str) -> dict[str, Any]:
        """Fiche et DPs d'un appareil (lecture par le cloud)."""
        res = await self.request("tuya.m.device.get", "1.0", {"devId": dev_id})
        return res if isinstance(res, dict) else {}


async def connect(
    session: aiohttp.ClientSession,
    email: str,
    password: str,
    *,
    region: str = DEFAULT_REGION,
    country_code: str = "1",
) -> TuyaClient:
    """Crée un client et ouvre la session."""
    client = TuyaClient(session, region)
    await client.login(email, password, country_code)
    return client
