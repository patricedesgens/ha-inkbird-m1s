"""Connexion Tuya par courriel + mot de passe, comme le fait l'app INKBIRD
pour un compte courriel (pas de pont Google/uid).

Flux Tuya mobile standard :
  1. smartlife.m.user.username.token.get v2.0 (isUid=False) -> clé publique RSA + token
  2. RSA(MD5(mot de passe)) -> passwd
  3. *.m.user.email.password.login -> session (sid)
Plusieurs variantes d'action sont essayées ; le journal indique laquelle a marché.
"""
from __future__ import annotations

import hashlib
import logging

import aiohttp

from .tuya_cloud import (
    DEFAULT_REGION,
    TuyaCloud,
    TuyaCloudError,
    _rsa_encrypt,
    inkbird_login,
)

_LOGGER = logging.getLogger(__name__)

_LOGIN_ACTIONS: tuple[tuple[str, str], ...] = (
    ("smartlife.m.user.email.password.login", "3.0"),
    ("smartlife.m.user.email.password.login", "2.0"),
    ("smartlife.m.user.email.password.login", "1.0"),
    ("tuya.m.user.email.password.login", "1.0"),
)


async def login_email(cloud: TuyaCloud, country_code: str, email: str, password: str) -> None:
    """Ouvre une session Tuya avec courriel + mot de passe. Lève TuyaCloudError sinon."""
    md5_pw = hashlib.md5(password.encode()).hexdigest().encode()
    last_err: Exception | None = None
    for action, version in _LOGIN_ACTIONS:
        try:
            tok = await cloud._call(  # noqa: SLF001
                "smartlife.m.user.username.token.get", "2.0",
                {"countryCode": country_code, "isUid": False, "username": email},
            )
            enc_pw = _rsa_encrypt(md5_pw, int(tok["publicKey"]), int(tok["exponent"]))
            res = await cloud._call(  # noqa: SLF001
                action, version,
                {
                    "countryCode": country_code,
                    "email": email,
                    "ifencrypt": 1,
                    "options": '{"group": 1}',
                    "passwd": enc_pw,
                    "token": tok["token"],
                },
            )
        except (TuyaCloudError, KeyError, ValueError, TypeError) as err:
            _LOGGER.info("Connexion courriel via %s v%s refusée : %s", action, version, err)
            last_err = err
            continue
        sid = (res or {}).get("sid")
        if sid:
            cloud._sid = sid  # noqa: SLF001
            cloud._ecode = res.get("ecode")  # noqa: SLF001
            _LOGGER.info(
                "Connexion courriel réussie via %s v%s (uid=%s, compte créé le %s)",
                action, version, res.get("uid"), res.get("gmtCreate") or res.get("createTime"),
            )
            return
        last_err = TuyaCloudError(f"{action} v{version} : pas de sid")
    raise TuyaCloudError(f"Connexion courriel impossible : {last_err}")


async def login_any(
    session: aiohttp.ClientSession,
    email: str,
    password: str,
    *,
    region: str = DEFAULT_REGION,
    country_code: str = "1",
) -> TuyaCloud:
    """Courriel d'abord (méthode de l'app pour ce type de compte), pont uid en secours."""
    cloud = TuyaCloud(session, region=region)
    try:
        await login_email(cloud, country_code, email, password)
        return cloud
    except TuyaCloudError as err:
        _LOGGER.warning("Connexion courriel Tuya échouée, essai du pont INKBIRD : %s", err)

    data = await inkbird_login(session, email, password, country_code=country_code)
    user = data.get("user", {}) or {}
    tuya_uid = user.get("tuyaUid") or user.get("thirdUid")
    if not tuya_uid:
        raise TuyaCloudError("Aucune méthode de connexion n'a fonctionné")
    cloud = TuyaCloud(session, region=region)
    await cloud.login_with_tuya_uid(country_code, tuya_uid)
    _LOGGER.warning("Connecté par le pont uid : ce compte peut être différent de celui de l'app")
    return cloud
