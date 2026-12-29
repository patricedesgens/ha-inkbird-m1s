# Inkbird M1S — Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories)
![Version](https://img.shields.io/badge/version-0.5.2-blue)
![IoT class](https://img.shields.io/badge/IoT-local%20first-brightgreen)

**[Français](#français) · [English](#english)**

Intégration Home Assistant pour la passerelle Wi-Fi **Inkbird IBS-M1S** et le thermomètre de piscine sans fil **IBS-P01R**.
**Lecture locale sur le réseau (LAN)**, avec le cloud Inkbird en secours.

Home Assistant integration for the **Inkbird IBS-M1S** Wi-Fi gateway and the **IBS-P01R** wireless pool thermometer.
**Local (LAN) polling first**, with the Inkbird cloud as a fallback.

---

## Français

### Pourquoi cette intégration ?

L'IBS-M1S n'a pas d'API officielle et aucune intégration existante ne la prenait en charge :
- l'intégration Tuya officielle ne voit pas les appareils de l'app INKBIRD ;
- Tuya Local ne connaît pas son format de données ;
- les intégrations Inkbird existantes visent d'autres passerelles (IM-03-W).

Celle-ci se connecte une seule fois au compte de l'app INKBIRD pour récupérer la clé locale de la passerelle. Ensuite, elle lit la passerelle **directement sur ton réseau**.

### Fonctionnalités

- **Local d'abord.** La passerelle est lue en protocole Tuya LAN (3.1 à 3.5, détection automatique) chaque minute.
- **Fonctionne sans Internet.** L'IP, la clé locale et la version du protocole sont mémorisées. Après un redémarrage de Home Assistant, la lecture reste locale même si Internet est coupé.
- **Cloud en secours.** Si la passerelle ne répond pas en local, les données sont lues par le cloud Inkbird et l'intégration réessaie le local toutes les 10 minutes.
- **IP changeante gérée.** Si la passerelle change d'adresse, elle est retrouvée automatiquement par diffusion UDP (ports 6666/6667).
- **Décodage des données brutes.** Les données (DP 114) sont décodées en vraies valeurs : température, pile, et sonde externe ou humidité si présentes. Le nom de chaque canal vient de l'app INKBIRD.
- **Connexion par courriel** au compte de l'app INKBIRD (comptes nord-américains testés : code pays 1, région US).
- **Diagnostic.** Un capteur « Infos appareil » et un attribut `chemin` (`local` ou `cloud`) sur chaque capteur indiquent le chemin utilisé. Des capteurs DP bruts sont désactivés par défaut et réservés au débogage.

### Entités créées

| Entité | Description |
|---|---|
| `sensor.<canal>_temperature` | Température de la sonde (°C, convertie selon tes unités HA) |
| `sensor.<canal>_pile` | Niveau de pile de la sonde (%), catégorie diagnostic |
| `sensor.<canal>_temperature_sonde_externe` / `_humidite` | Créées seulement si la sonde les fournit |
| `sensor.ibs_m1s_infos_appareil` | État de la passerelle, attribut `chemin` |
| `sensor.ibs_m1s_dp_*` | DP bruts, désactivés par défaut |

`<canal>` reprend le nom donné dans l'app INKBIRD, par exemple « Pool sensor ».

### Prérequis

- Home Assistant **2025.1** ou plus récent.
- [HACS](https://hacs.xyz/).
- Une passerelle IBS-M1S déjà configurée dans l'**app INKBIRD** (pas Smart Life ni Tuya Smart), avec le courriel et le mot de passe de ce compte.
- Home Assistant et la passerelle sur le **même réseau local**. La diffusion UDP 6666/6667 doit passer entre les deux, ce qui n'est pas le cas d'un VLAN isolé sans relais.
- Dépendances Python installées automatiquement : `tinytuya`, `pycryptodome`.

### Installation

1. HACS → ⋮ → **Dépôts personnalisés** → ajoute `https://github.com/patricedesgens/ha-inkbird-m1s`, catégorie **Intégration**.
2. Installe **Inkbird M1S**, puis redémarre Home Assistant.
3. Paramètres → Appareils et services → **Ajouter une intégration** → « Inkbird M1S ».
4. Entre le courriel et le mot de passe de l'app INKBIRD. Au Canada et aux États-Unis : code pays `1`, région `us`.

Au premier démarrage, les données arrivent par le cloud. En moins d'une minute, l'intégration cherche la passerelle sur le réseau. Le journal affiche alors :

```
Inkbird M1S : IBS-M1S répond en LOCAL (192.168.x.x, protocole 3.3) — le cloud n'est plus nécessaire
```

### Recommandations

- **Réserve l'IP** de la passerelle dans ton routeur (bail DHCP statique). Le changement d'IP est géré, mais avec un délai d'environ 10 minutes.
- Les appareils Tuya acceptent souvent **une seule connexion locale à la fois**. Si Tuya Local, LocalTuya ou tinytuya interroge aussi la passerelle, elle peut refuser la connexion. L'intégration retombe alors sur le cloud et réessaie toutes les 10 minutes.
- L'app INKBIRD continue de fonctionner normalement en parallèle.

### Comment ça marche

```
             1 fois (et 1×/h si Internet est disponible)
HA ──► cloud Tuya/Inkbird ──► liste des appareils + clé locale
HA ──► diffusion UDP 6666/6667 ──► IP + version de la passerelle
HA ◄─► IBS-M1S (TCP 6668, chiffré avec la clé locale) ──► DP 114 toutes les 60 s
```

Le DP 114 (`ch_rtd1`) est une chaîne base64. Elle contient 1 octet d'en-tête, puis 10 octets par canal :
- température × 10, int16 little-endian, `0xFFFF` = canal vide ;
- sonde externe, `0x0514` = absente ;
- humidité, `0x0514` = absente ;
- 2 octets réservés ;
- pile en % ;
- un octet de drapeau.

Les DP 118 à 122 contiennent le nom des canaux.

### Confidentialité et sécurité

- Le courriel et le mot de passe sont stockés dans l'entrée de configuration de Home Assistant (`.storage`), comme pour les autres intégrations cloud.
- La clé locale est stockée au même endroit. Elle n'est jamais écrite dans les journaux.
- Rien n'est envoyé ailleurs qu'aux serveurs Tuya/Inkbird utilisés par l'app officielle.
- Pour couper aussi la passerelle d'Internet, bloque son IP dans le routeur. La lecture locale continue, mais l'app INKBIRD ne fonctionnera plus hors de la maison. À tester : certains appareils Tuya redémarrent en boucle sans cloud.

### Matériel testé

| Appareil | Modèle | productId | État |
|---|---|---|---|
| Passerelle Wi-Fi | IBS-M1S | `ojlc1dnjbrybk7di` | ✅ local (protocole 3.3) et cloud |
| Thermomètre de piscine | IBS-P01R | — | ✅ température + pile |

D'autres sondes Inkbird appairées à la M1S devraient fonctionner : le décodage gère plusieurs canaux. Ouvre une *issue* avec le `product_id` et les champs `dpName` / `schemaExt` de l'attribut `fiche` du capteur « Infos appareil ». Depuis la 0.5.1, cet attribut ne contient plus que quelques champs techniques : ni adresse IP, ni coordonnées, ni identifiants.

### Dépannage

Active le journal détaillé sans redémarrer : Outils de développement → Actions → `logger.set_level` :

```yaml
custom_components.inkbird_m1s: debug
```

| Message | Signification |
|---|---|
| `ne répond pas en local, lecture par le cloud` | Passerelle introuvable, ou occupée par un autre client local. Nouvel essai dans 10 min |
| `introuvable sur le réseau (diffusion UDP 6666/6667)` | HA ne reçoit pas les diffusions de la passerelle (VLAN, isolation AP, autre sous-réseau) |
| `Cloud indisponible — lecture locale seulement` | Internet coupé : normal, les valeurs continuent d'arriver en local |

---

## English

### Why this integration?

The IBS-M1S has no official API and no existing integration supported it:
- the official Tuya integration doesn't see INKBIRD-app devices;
- Tuya Local doesn't understand its data format;
- the existing Inkbird integrations target other gateways (IM-03-W).

This one logs in once to the INKBIRD app account to fetch the gateway's local key. After that, it reads the gateway **directly over your LAN**.

### Features

- **Local first.** The gateway is polled every minute over the Tuya LAN protocol (3.1 to 3.5, auto-detected).
- **Works without Internet.** The IP, local key and protocol version are persisted. After a Home Assistant restart, polling stays local even with the Internet down.
- **Cloud fallback.** If the gateway doesn't answer locally, data is read from the Inkbird cloud, and local mode is retried every 10 minutes.
- **IP changes handled.** If the gateway's address changes, it is found again automatically through UDP broadcast discovery (ports 6666/6667).
- **Raw data decoding.** The raw data (DP 114) is decoded into real values: temperature, battery, and external probe or humidity when present. Each channel's name comes from the INKBIRD app.
- **Email login** to the INKBIRD app account (tested with North American accounts: country code 1, region US).
- **Diagnostics.** A "Device info" sensor and a `chemin` attribute (`local` or `cloud`) on every sensor show the active path. Raw DP sensors are disabled by default and meant for debugging.

### Entities

| Entity | Description |
|---|---|
| `sensor.<channel>_temperature` | Probe temperature (°C, converted to your HA units) |
| `sensor.<channel>_pile` | Probe battery (%), diagnostic category |
| `sensor.<channel>_temperature_sonde_externe` / `_humidite` | Created only when the probe reports them |
| `sensor.ibs_m1s_infos_appareil` | Gateway status, `chemin` attribute |
| `sensor.ibs_m1s_dp_*` | Raw DPs, disabled by default |

`<channel>` is the name set in the INKBIRD app, for example "Pool sensor".

### Requirements

- Home Assistant **2025.1** or newer.
- [HACS](https://hacs.xyz/).
- An IBS-M1S gateway already set up in the **INKBIRD app** (not Smart Life or Tuya Smart), plus that account's email and password.
- Home Assistant and the gateway on the **same LAN**. UDP broadcast on 6666/6667 must reach HA, which is not the case on an isolated VLAN without a relay.
- Python dependencies are installed automatically: `tinytuya`, `pycryptodome`.

### Installation

1. HACS → ⋮ → **Custom repositories** → add `https://github.com/patricedesgens/ha-inkbird-m1s`, type **Integration**.
2. Install **Inkbird M1S**, then restart Home Assistant.
3. Settings → Devices & services → **Add integration** → "Inkbird M1S".
4. Enter your INKBIRD app email and password. In Canada and the US: country code `1`, region `us`.

On first start, data comes from the cloud. Within a minute, the integration looks for the gateway on the LAN. The log then shows:

```
Inkbird M1S : IBS-M1S répond en LOCAL (192.168.x.x, protocole 3.3) — le cloud n'est plus nécessaire
```

### Recommendations

- **Reserve the gateway's IP** in your router (static DHCP lease). IP changes are handled, but with a delay of about 10 minutes.
- Tuya devices often accept **only one local connection at a time**. If Tuya Local, LocalTuya or tinytuya also polls the gateway, it may refuse the connection. The integration then falls back to the cloud and retries every 10 minutes.
- The INKBIRD app keeps working normally alongside.

### How it works

```
             once (and hourly when Internet is available)
HA ──► Tuya/Inkbird cloud ──► device list + local key
HA ──► UDP broadcast 6666/6667 ──► gateway IP + protocol version
HA ◄─► IBS-M1S (TCP 6668, encrypted with the local key) ──► DP 114 every 60 s
```

DP 114 (`ch_rtd1`) is a base64 string. It holds 1 header byte, then 10 bytes per channel:
- temperature × 10, int16 little-endian, `0xFFFF` = empty channel;
- external probe, `0x0514` = absent;
- humidity, `0x0514` = absent;
- 2 reserved bytes;
- battery %;
- a flag byte.

DPs 118 to 122 hold the channel names.

### Privacy & security

- Email and password are stored in the Home Assistant config entry (`.storage`), like any other cloud integration.
- The local key is stored in the same place. It is never written to the logs.
- Nothing is sent anywhere other than the Tuya/Inkbird servers used by the official app.
- To also cut the gateway off from the Internet, block its IP in your router. Local polling keeps working, but the INKBIRD app will no longer work away from home. Test it first: some Tuya devices reboot-loop without the cloud.

### Tested hardware

| Device | Model | productId | Status |
|---|---|---|---|
| Wi-Fi gateway | IBS-M1S | `ojlc1dnjbrybk7di` | ✅ local (protocol 3.3) and cloud |
| Pool thermometer | IBS-P01R | — | ✅ temperature + battery |

Other Inkbird probes paired to the M1S should work, since the decoder handles multiple channels. Please open an issue with the `product_id` and the `dpName` / `schemaExt` fields of the `fiche` attribute of the "Infos appareil" sensor. Since 0.5.1 this attribute only holds a few technical fields: no IP address, no coordinates, no identifiers.

### Troubleshooting

Enable debug logging without restarting: Developer tools → Actions → `logger.set_level`:

```yaml
custom_components.inkbird_m1s: debug
```

| Message | Meaning |
|---|---|
| `ne répond pas en local, lecture par le cloud` | Gateway not found, or busy with another local client. Retry in 10 min |
| `introuvable sur le réseau (diffusion UDP 6666/6667)` | HA isn't receiving the gateway's broadcasts (VLAN, AP isolation, different subnet) |
| `Cloud indisponible — lecture locale seulement` | Internet is down: expected, values keep coming in locally |

---

## Changelog

See / voir [CHANGELOG.md](CHANGELOG.md).

## Credits / Crédits

- Thanks to **[errrrata/hacs-inkbird-wifi](https://github.com/errrrata/hacs-inkbird-wifi)** (IM-03-W gateway) for the reverse-engineering of the INKBIRD app's Tuya API, which made this project possible. Since 0.5.0 the cloud client (`tuya_api.py`) is an independent implementation; no code from that repository remains.
- Merci à **errrrata/hacs-inkbird-wifi** pour le travail d'analyse de l'API Tuya de l'app INKBIRD. Depuis la 0.5.0, le client cloud (`tuya_api.py`) est une implémentation indépendante : il ne reste plus de code de ce dépôt.
- Local protocol / protocole local : [tinytuya](https://github.com/jasonacox/tinytuya).

## License / Licence

[MIT](LICENSE)

*Not affiliated with INKBIRD or Tuya. / Non affilié à INKBIRD ni à Tuya.*
