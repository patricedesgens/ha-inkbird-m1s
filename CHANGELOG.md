# Changelog

## 0.5.1 — 2026-12-29

**FR**
- **Mot de passe masqué** dans le formulaire de configuration (champ de type mot de passe).
- **Vie privée :** l'attribut `fiche` du capteur « Infos appareil » ne contient plus qu'une liste blanche de champs techniques (`dpName`, `schema`, `schemaExt`, `category`, `categoryCode`, `pv`, `bv`, `verSw`). L'adresse IP, les coordonnées GPS, l'uuid et l'adresse MAC ne sont plus exposés. Les valeurs déjà enregistrées dans l'historique de Home Assistant y restent jusqu'à leur purge.
- **Identifiants refusés :** si le cloud refuse le courriel ou le mot de passe (mot de passe changé, par exemple), l'intégration cesse de se reconnecter et demande une **réauthentification**. Si la lecture locale fonctionne, les capteurs restent disponibles pendant ce temps.
- **Erreurs réseau :** les nouveaux essais du cloud sont de plus en plus espacés (2, 4, 8... minutes, 1 heure au plus), même quand la lecture locale ne fonctionne pas.
- Le formulaire distingue « identifiants refusés » et « cloud injoignable ».

**EN**
- **Password is masked** in the config form (password-type field).
- **Privacy:** the `fiche` attribute of the "Infos appareil" sensor now holds only a whitelist of technical fields (`dpName`, `schema`, `schemaExt`, `category`, `categoryCode`, `pv`, `bv`, `verSw`). IP address, GPS coordinates, uuid and MAC address are no longer exposed. Values already stored in the Home Assistant history stay there until purged.
- **Rejected credentials:** when the cloud rejects the email or password (after a password change, for example), the integration stops logging in and starts a **reauthentication** flow. If local polling works, sensors stay available meanwhile.
- **Network errors:** cloud retries back off (2, 4, 8... minutes, 1 hour at most), including when local polling is not working.
- The config form tells "credentials rejected" apart from "cloud unreachable".

## 0.5.0 — 2026-12-02

**FR**
- **Nouveau client cloud** (`tuya_api.py`), réécrit de zéro. Les requêtes envoyées sont identiques, vérifiées paramètre par paramètre ; seul le code change.
- Retrait du « pont uid » et des appels au serveur INKBIRD. Le pont créait un compte Tuya vide distinct ; seule la connexion par courriel est conservée.
- Projet sous **licence MIT**.
- `via_device_id` sur HA 2026.8+ (avertissement de dépréciation corrigé), avec repli `via_device` sur les versions plus anciennes.
- Icône de l'intégration (`brand/`, HA 2026.3+) et validations GitHub (Hassfest + HACS).

**EN**
- **New cloud client** (`tuya_api.py`), rewritten from scratch. Requests on the wire are identical, checked parameter by parameter; only the code changes.
- Removed the "uid bridge" and the INKBIRD backend calls. The bridge created a separate empty Tuya account; only email login is kept.
- Project is now **MIT-licensed**.
- `via_device_id` on HA 2026.8+ (deprecation warning fixed), with a `via_device` fallback on older versions.
- Integration icon (`brand/`, HA 2026.3+) and GitHub validation (Hassfest + HACS).

## 0.4.1 — 2026-12-02

**FR**
- **Correction :** une vraie coupure d'Internet (erreur réseau ou délai dépassé) n'était pas interceptée. Une heure après la coupure, à la vérification de la liste d'appareils, les capteurs passaient à « indisponible » même si la passerelle répondait en local. Toute erreur du cloud est maintenant interceptée : la lecture locale continue et le cloud n'est retenté qu'aux 10 minutes.
- L'erreur « Ni local ni cloud » n'est levée que si les deux chemins échouent en même temps.

**EN**
- **Fix:** a real Internet outage (network error or timeout) was not caught. One hour after the outage, at the device-list check, sensors became unavailable even though the gateway answered locally. Any cloud error is now caught: local polling continues and the cloud is retried only every 10 minutes.
- "Neither local nor cloud" is raised only when both paths fail at the same time.

## 0.4.0 — 2026-12-02

**FR**
- **Mode local (Tuya LAN)** avec tinytuya : découverte UDP, détection automatique du protocole (3.5 / 3.4 / 3.3 / 3.1), lecture locale toutes les 60 s.
- **Cache persistant** (IP, clé locale, version) dans l'entrée de configuration : la lecture reste locale après un redémarrage, même sans Internet.
- Le cloud ne sert plus qu'à la liste d'appareils (1×/h) et en secours. La clé locale est mise à jour automatiquement si l'appareil est ré-appairé.
- Nouvelle IP retrouvée automatiquement si la passerelle change d'adresse.
- Attribut `chemin` (`local` / `cloud`) sur tous les capteurs.

**EN**
- **Local mode (Tuya LAN)** with tinytuya: UDP discovery, automatic protocol detection (3.5 / 3.4 / 3.3 / 3.1), local polling every 60 s.
- **Persistent cache** (IP, local key, version) in the config entry: polling stays local after a restart, even without Internet.
- The cloud is now used only for the device list (hourly) and as a fallback. The local key is updated automatically if the device is re-paired.
- A new IP is found automatically if the gateway's address changes.
- `chemin` attribute (`local` / `cloud`) on every sensor.

## 0.3.0

**FR**
- Décodage du DP 114 (`ch_rtd1`) de l'IBS-M1S : température, pile, et sonde externe ou humidité si présentes.
- Noms des canaux lus dans les DP 118 à 122.
- Un appareil par sonde (ex. « Pool sensor », modèle IBS-P01R) relié à la passerelle.
- Capteur « Infos appareil » pour le diagnostic. Les secrets sont retirés des attributs.
- Les capteurs DP bruts sont désactivés par défaut.

**EN**
- IBS-M1S DP 114 (`ch_rtd1`) decoding: temperature, battery, and external probe or humidity when present.
- Channel names read from DPs 118 to 122.
- One device per probe (e.g. "Pool sensor", model IBS-P01R) linked to the gateway.
- "Device info" sensor for diagnostics. Secrets are stripped from attributes.
- Raw DP sensors are disabled by default.

## 0.2.0

**FR**
- **Connexion par courriel** au compte de l'app INKBIRD (`*.m.user.email.password.login`), avec repli sur l'ancienne méthode par uid. La méthode par uid créait un compte Tuya vide distinct, d'où « aucun appareil » en 0.1.

**EN**
- **Email login** to the INKBIRD app account (`*.m.user.email.password.login`), with fallback to the old uid method. The uid method created a separate empty Tuya account, hence "no devices" in 0.1.

## 0.1.0

**FR**
- Version de découverte, basée sur le client cloud de errrrata/hacs-inkbird-wifi sans filtre de modèle : un capteur par DP pour identifier les données de la M1S.

**EN**
- Discovery release, based on the errrrata/hacs-inkbird-wifi cloud client without the model filter: one sensor per DP to identify the M1S data.
