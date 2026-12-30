# Changelog

## 0.5.3 — 2026-12-29

**FR**
- **Cache local :** le cache est relu après le passage par le cloud. Avant, si le rafraîchissement horaire enregistrait une nouvelle clé locale et qu'une nouvelle adresse IP était trouvée dans le même cycle, l'ancienne clé était réécrite jusqu'au rafraîchissement suivant.

**EN**
- **Local cache:** the cache is read again after the cloud pass. Previously, when the hourly refresh saved a new local key and a new IP address was found in the same cycle, the old key was written back until the next refresh.

## 0.5.2 — 2026-12-29

**FR**
- **Session cloud expirée ou révoquée :** elle est maintenant détectée (`USER_SESSION_INVALID`...). L'intégration jette la session et se reconnecte une fois tout de suite ; si le mot de passe a changé, la **réauthentification** démarre. Avant, la liste horaire des appareils revenait vide sans erreur : la liste était redemandée à chaque minute, la réauthentification ne démarrait jamais et le secours par le cloud ne fonctionnait plus jusqu'au rechargement de l'intégration.
- **Liste des appareils :** les erreurs HTTP et les erreurs de session ne sont plus avalées. Une erreur est levée si aucun appel de liste des maisons ou de liste des appareils n'a répondu ; la liste connue est alors conservée et les nouveaux essais sont espacés (2, 4, 8... minutes, 1 heure au plus). Une liste vide n'est acceptée que si le cloud a réellement répondu.
- **Lecture par le cloud :** une erreur HTTP ou de session pendant la lecture d'un appareil suit le même chemin (reconnexion ou essais espacés) au lieu de renvoyer d'anciennes valeurs.
- **Cache local :** une nouvelle clé locale ou une nouvelle adresse IP est maintenant bien enregistrée dans l'entrée de configuration. La copie du cache modifiait `entry.data` sur place et Home Assistant n'y voyait aucun changement.

**EN**
- **Expired or revoked cloud session:** now detected (`USER_SESSION_INVALID`...). The integration drops the session and logs in again once right away; if the password changed, the **reauthentication** flow starts. Previously the hourly device list came back empty without an error: the list was requested again every minute, reauthentication never started, and the cloud fallback stopped working until the integration was reloaded.
- **Device list:** HTTP errors and session errors are no longer swallowed. An error is raised when every home list call or every device list call failed; the known list is then kept and retries back off (2, 4, 8... minutes, 1 hour at most). An empty list is only accepted when the cloud really answered.
- **Cloud reads:** an HTTP or session error while reading a device follows the same path (new login or back-off) instead of returning old values.
- **Local cache:** a new local key or a new IP address is now saved to the config entry. The cache copy used to change `entry.data` in place, so Home Assistant saw no difference.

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
