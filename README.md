# Inkbird M1S (passerelle Wi-Fi + IBS-P01R) pour Home Assistant

Version 0.1 « découverte ». Elle se connecte au compte de l'app INKBIRD et crée,
pour chaque appareil du compte, un capteur par DP (valeur brute + pistes de décodage).
Ça sert à repérer le DP qui contient la température de la piscine. La version 0.2
ajoutera le vrai capteur de température une fois le DP identifié.

Le client cloud vient de [errrrata/hacs-inkbird-wifi](https://github.com/errrrata/hacs-inkbird-wifi)
(passerelle IM-03-W) ; seul le filtre de modèle a été retiré.

## Installation (HACS)
1. HACS → ⋮ → Dépôts personnalisés → ajouter ce dépôt, catégorie *Intégration*.
2. Télécharger « Inkbird M1S », redémarrer Home Assistant.
3. Paramètres → Appareils et services → Ajouter une intégration → « Inkbird M1S ».
