_ce code est un fork de https://github.com/AtlasScientific/Raspberry-Pi-sample-code, maintenu séparément ici et optimisé pour les cartes Whitebox_

Ceci est un exemple de code pour les cartes Whitebox destinées à la plateforme
Raspberry Pi, à utiliser avec les modules Atlas Scientific EZO et des
périphériques tiers. Ce code est compatible avec les Whitebox T3 et T5.

Documentation matérielle complète et guide de démarrage rapide
- pour le Whitebox Tentacle T3 pour Raspberry Pi : ici https://www.whiteboxes.ch/docs/tentacle/t3
- pour le Whitebox Tentacle T5 pour Raspberry Pi : ici https://www.whiteboxes.ch/docs/tentacle/t5

# Préparation du Raspberry Pi #
### Installer la dernière version de Raspberry Pi OS
Suivez les instructions de cette page pour installer Raspberry Pi OS :
https://www.raspberrypi.org/downloads/raspberry-pi-os/

# Téléchargement du code d'exemple.

    cd ~
    git clone https://github.com/whitebox-labs/whitebox-raspberry-ezo.git


# MODE I2C #

### Activer le bus I2C sur le Raspberry Pi ###

Activez le bus I2C sur le Raspberry Pi en suivant ce guide :

https://learn.adafruit.com/adafruits-raspberry-pi-lesson-4-gpio-setup/configuring-i2c

Vous pouvez vérifier que la configuration a fonctionné et que les capteurs
sont détectés avec la commande `sudo i2cdetect -y 1`.

### Tester une sonde ###

Exécutez l'exemple de code ci-dessous :

    cd ~/Raspberry-Pi-sample-code
    sudo python i2c.py

Au démarrage, une liste de commandes disponibles s'affiche.

Pour plus de détails sur les commandes et les réponses, reportez-vous aux
fiches techniques (Datasheets) des capteurs Atlas Scientific.


---

# i2c-FL.py — service de mesure pH/température + envoi Fibaro HC3

`i2c-FL.py` interroge les modules Atlas Scientific EZO en I2C (une sonde pH,
deux sondes de température Tin/Tout), envoie les mesures vers une Fibaro HC3
(variables globales) et journalise. Il est conçu pour tourner en service
systemd.

## Fonctionnement

- **Cadence** : un cycle de mesure/envoi toutes les `I2C_FL_INTERVAL_S`
  secondes (défaut 10 s). La durée réelle d'un cycle dépend de
  `I2C_FL_SAMPLES` (voir plus bas).
- **Échantillonnage** : chaque sonde est lue `I2C_FL_SAMPLES` fois par cycle
  (défaut 5). Les valeurs sont agrégées par **moyenne tronquée** (rejet du min
  et du max) pour lisser le bruit.
- **Compensation en température** : le pH est lu avec la commande EZO
  `RT,<Tin>` (Tin calibrée), qui règle la compensation et lit en une commande.
- **Validation** : les mesures hors plage physique (pH 0–14, température
  −5…60 °C) sont rejetées avant moyenne.
- **Étalonnage** : offsets appliqués avant envoi HC3, ordre `[pH, Tin, Tout]`.
- **Sorties** :
  - `/root/OutputTinTout.txt` : mesures (rotation, taille bornée).
  - `/root/i2c-FL.log` : logs applicatifs (rotation).
  - Variables globales HC3 : `sensorPH`, `sensorTin`, `sensorTout`.
- **Alerte écart Tin/Tout** : si la pompe (device HC3 `HC3_PUMP_DEVICE_ID`) est
  en marche et que l'écart `|Tin − Tout|` dépasse `I2C_FL_DELTA_MAX_C` pendant
  `I2C_FL_FAIL_ALERT` cycles consécutifs, une alerte est journalisée (et
  optionnellement poussée vers `HC3_DELTA_ALERT_VAR`).
- **Ré-étalonnage de Tout** (Tin sert de référence) :
  - **Automatique** : une nuit sur deux fenêtres `I2C_FL_RECAL_NIGHT_START`–
    `I2C_FL_RECAL_NIGHT_END`, pompe à l'arrêt, dès que Tin est stable
    (`I2C_FL_RECAL_STABLE_C` sur `I2C_FL_RECAL_STABLE_MIN` minutes). La
    correction est plafonnée à `I2C_FL_RECAL_MAX_DELTA_C` (au-delà, elle est
    refusée et journalisée pour investigation manuelle).
  - **Manuel** : en armant la variable HC3 `HC3_MANUAL_RECAL_VAR` (remise à 0
    automatiquement après application). Si la pompe n'est pas confirmée à
    l'arrêt, un avertissement est journalisé (la correction peut être faussée)
    mais elle est tout de même appliquée.
  - L'offset résultant est persisté dans `/root/i2c-FL-calibration.json`
    (historique des 20 derniers ré-étalonnages inclus) et survit aux
    redémarrages du service.
  - **Alerte « corrections répétées »** : si `I2C_FL_RECAL_NOTABLE_STREAK`
    nuits d'affilée nécessitent une correction automatique notable
    (> `I2C_FL_RECAL_NOTABLE_C`), une alerte dédiée est journalisée (indice
    d'un problème matériel — sonde déplacée/hors de l'eau — plutôt qu'une
    dérive normale) et optionnellement poussée vers `HC3_RECAL_ISSUE_VAR`.
  - **Alerte « refus répétés »** : un refus (garde-fou `I2C_FL_RECAL_MAX_DELTA_C`
    ou `I2C_FL_RECAL_MAX_ABS_OFFSET_C`) peut se reproduire à chaque cycle de
    mesure tant que les conditions nocturnes restent réunies ; la notification
    push correspondante est donc limitée à une fois par jour calendaire
    (compteur persisté dans `/root/i2c-FL-calibration.json`). Si le refus se
    répète `I2C_FL_RECAL_NOTABLE_STREAK` nuits d'affilée sans aucun
    ré-étalonnage réussi, la même alerte dédiée que ci-dessus se déclenche
    (`HC3_RECAL_ISSUE_VAR`) : un ré-étalonnage MANUEL est probablement
    nécessaire. Le compteur revient à 0 dès qu'un ré-étalonnage (AUTO ou
    MANUEL) est à nouveau appliqué avec succès.
- **Alerte pH hors plage sûre** : si le pH mesuré sort de
  `I2C_FL_PH_MIN`–`I2C_FL_PH_MAX` pendant `I2C_FL_FAIL_ALERT` cycles
  consécutifs, une alerte est journalisée (et optionnellement poussée vers
  `HC3_PH_ALERT_VAR`).
- **Seuil de sensibilité avant envoi HC3** : une mesure n'est renvoyée à la
  HC3 que si elle a varié d'au moins `I2C_FL_SEND_DELTA_PH` /
  `I2C_FL_SEND_DELTA_TIN` / `I2C_FL_SEND_DELTA_TOUT` depuis le dernier envoi
  effectivement transmis (évite de spammer la HC3 à chaque cycle pour du
  bruit de mesure). N'affecte que l'envoi HC3 : les alertes, le
  ré-étalonnage et le fichier de mesures continuent d'utiliser la mesure
  locale de chaque cycle.

## Variables d'environnement (`/etc/default/i2c-fl`)

| Variable | Rôle | Défaut |
| --- | --- | --- |
| `HC3_HOST` | hôte/IP de la Fibaro HC3 | — (obligatoire) |
| `HC3_USERNAME` | identifiant HC3 | — (obligatoire) |
| `HC3_PASSWORD` | mot de passe HC3 | — (obligatoire) |
| `I2C_FL_INTERVAL_S` | intervalle mesure/envoi (s) | 10 |
| `I2C_FL_FILE_INTERVAL_S` | intervalle écriture fichier (s) | 600 |
| `I2C_FL_EZO_WAIT_S` | attente conversion EZO (s) | ~1.5 |
| `I2C_FL_SAMPLES` | échantillons par sonde et par cycle | 5 |
| `I2C_FL_FAIL_ALERT` | cycles sans mesure valide (ou hors plage) avant alerte | 3 |
| `HC3_ALERT_VAR` | variable HC3 mise à 1/0 en alerte mesure invalide | — (logs seuls) |
| `I2C_FL_CAL_PH` | offset d'étalonnage pH | -3.551 |
| `I2C_FL_CAL_TIN` | offset d'étalonnage Tin | -1.82 |
| `I2C_FL_CAL_TOUT` | offset d'étalonnage Tout initial (écrasé ensuite par l'état persisté) | 0 |
| `I2C_FL_DELTA_MAX_C` | écart Tin/Tout max toléré, pompe en marche (°C) | 5 |
| `HC3_DELTA_ALERT_VAR` | variable HC3 mise à 1/0 si écart Tin/Tout anormal | — (logs seuls) |
| `HC3_PUMP_DEVICE_ID` | ID du device HC3 reflétant l'état de la pompe | 273 |
| `I2C_FL_RECAL_NIGHT_START` / `I2C_FL_RECAL_NIGHT_END` | fenêtre nocturne pour le ré-étalonnage auto de Tout | 01:00 / 05:00 |
| `I2C_FL_RECAL_STABLE_C` / `I2C_FL_RECAL_STABLE_MIN` | stabilité de Tin requise avant ré-étalonnage (°C / minutes) | 0.2 / 15 |
| `I2C_FL_RECAL_MAX_DELTA_C` | correction auto max acceptée (°C), au-delà refusée | 8 |
| `HC3_MANUAL_RECAL_VAR` | variable HC3 à armer pour un ré-étalonnage manuel immédiat | — (désactivé) |
| `I2C_FL_RECAL_NOTABLE_C` | amplitude de correction jugée « notable » (°C) | 2 |
| `I2C_FL_RECAL_NOTABLE_STREAK` | nb de nuits consécutives de correction notable avant alerte | 3 |
| `HC3_RECAL_ISSUE_VAR` | variable HC3 mise à 1/0 si corrections répétées anormales | — (logs seuls) |
| `I2C_FL_PH_MIN` / `I2C_FL_PH_MAX` | plage de pH considérée sûre | 6.8 / 8.0 |
| `HC3_PH_ALERT_VAR` | variable HC3 mise à 1/0 si pH hors plage sûre | — (logs seuls) |
| `I2C_FL_SEND_DELTA_PH` | variation minimale de pH depuis le dernier envoi pour renvoyer à la HC3 | 0.3 |
| `I2C_FL_SEND_DELTA_TIN` | variation minimale de Tin (°C) depuis le dernier envoi pour renvoyer à la HC3 | 0.25 |
| `I2C_FL_SEND_DELTA_TOUT` | variation minimale de Tout (°C) depuis le dernier envoi pour renvoyer à la HC3 | 0.25 |

Le fichier doit être protégé : `sudo chmod 600 /etc/default/i2c-fl` (il contient
le mot de passe). Un modèle est fourni dans
[`deploy/systemd/i2c-fl.env.example`](deploy/systemd/i2c-fl.env.example).

> Attention : la durée de lecture par cycle vaut environ
> `2 × I2C_FL_SAMPLES × I2C_FL_EZO_WAIT_S` (températures puis pH). Avec les
> valeurs par défaut : ~15 s. Baissez `I2C_FL_SAMPLES` pour un cycle plus court.

## Service systemd

Le service est de type `notify` avec **watchdog** : le script signale `READY=1`
au démarrage et pingue le watchdog à chaque cycle. Si la boucle se fige
(lecture I2C bloquée), systemd redémarre automatiquement le process.

```bash
# installer / mettre à jour
sudo cp deploy/systemd/i2c-fl.service /etc/systemd/system/i2c-fl.service
sudo cp deploy/systemd/i2c-fl.env.example /etc/default/i2c-fl   # puis éditer
sudo chmod 600 /etc/default/i2c-fl
sudo systemctl daemon-reload
sudo systemctl enable --now i2c-fl.service

# exploitation
sudo systemctl restart i2c-fl.service
systemctl status i2c-fl.service
journalctl -u i2c-fl.service -f
```

## Tests

```bash
cd whitebox-raspberry-ezo
python3 tests/test_parsing.py       # ou : python3 -m pytest tests/
```

Les tests couvrent le parsing des lectures EZO, l'agrégation (moyenne
tronquée), la validation de plage, le chargement de l'étalonnage, l'ordre des
sondes et l'envoi HC3 (mocké).

## Journal des évolutions

- **2026-12-19** :
  - **Ré-étalonnage AUTO de Tout bloqué silencieusement depuis le 09/11**
    (diagnostiqué ce jour) : la panne PT1000 de début novembre avait poussé
    l'offset de Tout à +12,42 °C avant d'être détectée ; une fois la sonde
    revenue à des lectures brutes normales, la correction nécessaire pour
    revenir sur Tin (~-19 °C) dépassait le garde-fou `I2C_FL_RECAL_MAX_DELTA_C`
    (8 °C), refusant le recalage **à chaque cycle, chaque nuit, pendant 40
    jours** sans qu'aucune alerte dédiée ne se déclenche (seule l'alerte des
    *corrections appliquées* répétées existait ; un refus répété n'était pas
    suivi). Débloqué par un ré-étalonnage MANUEL (`PoolRecalManuel`) : offset
    Tout -7,217 (Tin=Tout=10,61 °C). `I2C_FL_RECAL_MAX_ABS_OFFSET_C` relevé de
    6 à 9 °C (`/etc/default/i2c-fl`) pour laisser de la marge à ce nouvel
    offset de repos lors des prochains recalages AUTO.
  - **Nouveau suivi des refus consécutifs** (`_register_recal_refusal` /
    `_reset_recal_refusal_streak`) pour éviter la récidive silencieuse
    ci-dessus : la notification push de refus est désormais limitée à une
    fois par jour calendaire (au lieu d'une fois par cycle de mesure, ~tous
    les `I2C_FL_INTERVAL_S`), et un refus qui persiste `I2C_FL_RECAL_NOTABLE_STREAK`
    nuits d'affilée déclenche la même alerte dédiée que les corrections
    notables répétées (`HC3_RECAL_ISSUE_VAR`). Compteur persisté dans
    `/root/i2c-FL-calibration.json` (`refused_streak` / `last_refusal_date`),
    remis à 0 dès qu'un ré-étalonnage réussit à nouveau. Tests unitaires
    ajoutés dans `tests/test_recalibration.py`.

- **2026-11-11** :
  - **Panne matérielle sonde Tout (RTD 102) diagnostiquée** : lectures -1023
    (circuit ouvert = sonde PT1000 débranchée/HS) après plusieurs jours de
    valeurs erratiques (1089/394/377 °C). Le ré-étalonnage AUTO nocturne
    masquait la dérive depuis le 02/11 : l'offset de Tout est monté jusqu'à
    16,8 °C sans alerte (chaque correction individuelle restait sous les
    garde-fous existants). L'électrode pH est également suspecte (brut 12,2,
    offset accumulé -6,5). Sonde Tout à rebrancher/remplacer puis
    ré-étalonnage MANUEL.
  - **Nouveaux garde-fous anti-masquage** : plafond d'offset ABSOLU après un
    ré-étalonnage AUTO (`I2C_FL_RECAL_MAX_ABS_OFFSET_C`, défaut 6 °C pour
    Tout ; `I2C_FL_RECAL_PH_MAX_ABS_OFFSET`, défaut ±2 pour le pH) : au-delà,
    recalage refusé + log ERROR + notification push mobile. Push également
    ajouté au refus existant sur la correction max (8 °C). Le MANUEL reste
    libre.
  - **Fichier de mesures enrichi** : une ligne incomplète conserve désormais
    les valeurs des sondes valides (`N/A` pour les manquantes) et se termine
    par `MESURE_INCOMPLETE [diagnostic par sonde]` (échantillons valides +
    cause probable : -1023 circuit ouvert / dernière lecture brute / module
    muet) au lieu d'un `MESURE_INCOMPLETE` sec qui perdait tout.
  - **Nouvelle variable `HC3_STATUS_VAR`** (créée automatiquement sur la HC3,
    comme désormais toute variable écrite via `set_hc3_variable`) : état de
    santé horodaté "OK" / "PANNE <diagnostic>", mis à jour à chaque
    changement et en heartbeat toutes les `I2C_FL_FILE_INTERVAL_S` secondes
    (permet de voir depuis Fibaro qu'une valeur sensor* est figée).
  - Polling de la config HC3 réduit de 10 s à 60 s (~90 % de requêtes en
    moins vers la HC3) ; suppression des `print()` de la boucle (doublons du
    logger dans le journal systemd).
  - (hors dépôt) SSH inaccessible résolu : `ssh.socket` (activation socket,
    limite de démarrages saturée par les bots) désactivé au profit de
    `ssh.service` autonome ; base fail2ban corrompue reconstruite, IP du Mac
    en liste blanche (`/etc/fail2ban/jail.d/ignoreip.local`).

- **2026-08-05** :
  - **Bug critique corrigé : le ré-étalonnage AUTO nocturne ne s'était
    jamais déclenché** depuis sa création. La purge de l'historique Tin
    supprimait tout échantillon plus vieux que `now − I2C_FL_RECAL_STABLE_MIN`,
    si bien que l'historique restant couvrait toujours *strictement moins*
    que la fenêtre exigée par `_is_tin_stable()` (≥ 15 min) : le critère de
    stabilité était mathématiquement impossible à satisfaire. Correctif : la
    purge conserve désormais un échantillon au-delà de la fenêtre. Vérifié
    par simulation (couverture ≥ 15 min, stable=True) + tests unitaires.
    Diagnostic de la nuit du 4 au 5 : Tin stable à 0,016 °C/15 min (seuil
    0,25 °C), pompe à l'arrêt sur 22:00-22:45 et 23:30-00:00, auto activé —
    seuls le bug bloquait ; aucune trace `REETALONNAGE_AUTO` dans les logs
    ni d'entrée AUTO dans `i2c-FL-calibration.json` (que des MANUEL).
  - Panne emails de synthèse résolue (hors dépôt) : le changement du mot de
    passe Apple ID a révoqué le mot de passe d'application iCloud utilisé
    par msmtp (`535 5.7.8 authentication failed` depuis 03:15). Nouveau mot
    de passe d'app installé dans `/root/.config/msmtp/icloud_pass`, rapport
    partiel renvoyé aux destinataires, `HC3_MAIL_ALERT_VAR` remise à 0.

- **2026-08-02** :
  - Ré-étalonnage MANUEL du pH corrigé : il ne recalait auparavant que Tout,
    pas le pH (seul l'AUTO nocturne le faisait). `_perform_ph_recalibration()`
    accepte désormais un paramètre `reason` ("AUTO"/"MANUEL") et est appelée
    dans les deux branches avec les mêmes garde-fous (pH dans la plage sûre).
  - Fenêtre de ré-étalonnage automatique nocturne élargie `23:30-00:00` →
    `22:00-07:00` (`I2C_FL_RECAL_NIGHT_START`/`END`).
  - Quick App "i2c-fl Dashboard" : ajout de l'état de la pompe (`lblPumpState`,
    lecture de l'accessoire HC3 `HC3_PUMP_DEVICE_ID`), suppression des unités
    sur les mesures, et alertes remplacées par 5 lignes de texte simples
    ("Alerte X : Pas d'alerte" / "Seuil dépassé") au lieu de
    boutons ON/OFF par alerte (perte du contrôle d'activation individuel
    depuis le dashboard, toujours possible via les variables globales HC3).
  - Découverte et sauvegarde en git de 4 Quick Apps HC3 jusqu'ici non suivies
    et pourtant en production : `deploy/fibaro/prog-pompe.lua` (pilotage
    réel du planning de la pompe de filtration) et
    `deploy/fibaro/sondes-tin-tout-ph.lua` (mirroirs Tin/Tout/PH pour
    historique HC3). Ajout d'un correctif de fiabilité dans "Prog. POMPE" :
    vérification de `HC3_ALERT_VAR` (watchdog capteur) avant de calculer le
    créneau nocturne, pour éviter qu'une panne silencieuse de `i2c-fl.service`
    laisse la pompe tourner indéfiniment sur une mesure Tin obsolète.
  - Notifications push HC3 natives (`send_hc3_push()`, API
    `POST /api/notificationCenter`) déclenchées à l'activation et à la levée
    des 5 alertes (capteur, pH, écart Tin/Tout, dérive de ré-étalonnage), en
    complément du canal mail (fragile, cf. panne DNS du 01/08) et des
    variables globales `HC3_*_ALERT_VAR`. Destinataires configurables via
    `HC3_PUSH_RECIPIENTS` (identifiants utilisateur HC3 séparés par des
    virgules).

- **2026-07-31** :
  - Seuil de stabilité de Tin (déclencheur du ré-étalonnage auto) piloté
    depuis Fibaro : `HC3_RECAL_STABLE_VAR`, même principe que l'étalonnage
    global (source de vérité HC3 si présente, relue toutes les
    `I2C_FL_HC3_CONFIG_REFRESH_S`, sinon publiée depuis
    `I2C_FL_RECAL_STABLE_C`, défaut passé de 0.2 à 0.25°C).
  - Plage de pH sûre, seuil d'écart Tin/Tout et garde-fou de correction max
    également pilotables depuis Fibaro : `HC3_PH_MIN_VAR`/`HC3_PH_MAX_VAR`/
    `HC3_DELTA_MAX_VAR`/`HC3_RECAL_MAX_DELTA_VAR` (nouveaux helpers génériques
    `_init_hc3_float_param()`/`_refresh_hc3_float_param()`).
  - Tampon de rejeu des mesures (`pending_hc3_sends`, 200 entrées max) : en
    cas d'échec d'envoi HC3 (coupure réseau), la mesure est rejouée en début
    de cycle suivant dès que possible, sans marteler une HC3 injoignable.
  - Toutes les mesures envoyées à la HC3 sont désormais arrondies à 2
    décimales (`send_HC3`), pour un affichage propre côté Fibaro (fin du bruit
    flottant type `7.579999999999999`).
  - Quick App "i2c-fl Dashboard" : tableau des alertes restructuré en liste
    2 colonnes (nature + état fusionnés à gauche, bouton Actif/Désactivé à
    droite), nouvelle section "Seuils d'alerte" (pH min/max, écart max
    Tin/Tout, garde-fou correction, seuil de stabilité), affichage du pH à
    2 décimales. Script `deploy/fibaro/deploy_quickapp.py` ajouté pour
    redéployer le Quick App depuis l'API HC3 sans édition manuelle (régénère
    systématiquement l'UI depuis les directives `--%%u:` du `.lua`).
  - Ébauche de scène HC3 de notification push sur alerte
    (`deploy/fibaro/i2c-fl-notify-scene.lua`), à créer manuellement dans
    l'éditeur de scènes Fibaro (déclencheurs "Variable change" sur les 4
    variables d'alerte).
  - Refactor (partiel, volontairement prudent sur ce système en prod) :
    extraction de `_check_captor_alert()`, `_check_ph_range_alert()` et
    `_check_delta_alert()` hors de la boucle principale de `main()`.
  - Tests unitaires de la logique de ré-étalonnage
    (`tests/test_recalibration.py` : `_in_night_window`, `_is_tin_stable`,
    `_perform_recalibration`), 52 tests au total avec `test_parsing.py`.

- **2026-07-30** :
  - Seuil de sensibilité (dead-band) avant envoi HC3 : une mesure n'est
    renvoyée que si elle a varié d'au moins `I2C_FL_SEND_DELTA_PH` /
    `I2C_FL_SEND_DELTA_TIN` / `I2C_FL_SEND_DELTA_TOUT` depuis le dernier envoi
    effectivement transmis (défauts 0.3 / 0.25°C / 0.25°C). Objectif : éviter
    de spammer la HC3 à chaque cycle (~15s) pour du bruit de mesure ; observé
    en prod, réduction d'environ 114 à 3 envois HC3 sur 10 minutes en régime
    stable. N'affecte que l'envoi HC3 (alertes, ré-étalonnage, fichier de
    mesures continuent d'utiliser la mesure locale de chaque cycle).
  - Fenêtre de ré-étalonnage automatique nocturne changée de `01:00-05:00` à
    `23:30-00:00` (`I2C_FL_RECAL_NIGHT_START`/`I2C_FL_RECAL_NIGHT_END`).
  - Étalonnage global unique par sonde (PH/Tin/Tout) : la HC3 devient la
    source de vérité (`HC3_CAL_PH_VAR`/`HC3_CAL_TIN_VAR`/`HC3_CAL_TOUT_VAR`),
    visible et modifiable depuis Fibaro, relue toutes les
    `I2C_FL_HC3_CONFIG_REFRESH_S` secondes (défaut 60s) sans redémarrage du
    service ; repli sur le cache local (`i2c-FL-calibration.json`) puis sur
    `I2C_FL_CAL_PH`/`TIN`/`TOUT` si la HC3 est injoignable.
  - Publication de suivi côté HC3 : `HC3_RECAL_TYPE_VAR` (type AUTO/MANUEL du
    dernier ré-étalonnage appliqué), `HC3_RECAL_NIGHT_START_VAR`/
    `HC3_RECAL_NIGHT_END_VAR` (fenêtre horaire configurée).
  - Activation/désactivation à chaud depuis Fibaro de chaque alerte
    (`HC3_ALERT_ENABLE_CAPTOR_VAR`/`DELTA_VAR`/`PH_VAR`/`RECAL_VAR`) et du
    ré-étalonnage AUTOMATIQUE nocturne (`HC3_RECAL_AUTO_ENABLE_VAR` ; le
    ré-étalonnage MANUEL reste toujours disponible).
  - Quick App Fibaro "i2c-fl Dashboard" (`deploy/fibaro/i2c-fl-dashboard.lua`) :
    tableau de bord visuel (mesures en lecture seule, étalonnage avec boutons
    +/-, ré-étalonnage manuel/auto, 4 alertes avec bouton ON/OFF).

- **2026-07-29** :
  - Alerte d'écart Tin/Tout anormal, active uniquement pompe en marche
    (`I2C_FL_DELTA_MAX_C`, `HC3_DELTA_ALERT_VAR`, `HC3_PUMP_DEVICE_ID`).
  - Ré-étalonnage automatique nocturne de Tout (Tin = référence), avec
    déclenchement manuel via variable HC3 (`HC3_MANUAL_RECAL_VAR`), offset
    persisté dans `/root/i2c-FL-calibration.json`.
  - Garde-fou : avertissement si un ré-étalonnage manuel est déclenché sans
    confirmation que la pompe est à l'arrêt.
  - Détection de corrections de calibrage répétées anormalement importantes
    (`I2C_FL_RECAL_NOTABLE_C` / `I2C_FL_RECAL_NOTABLE_STREAK` /
    `HC3_RECAL_ISSUE_VAR`) — signale un probable problème matériel plutôt
    qu'une dérive normale.
  - Alerte pH hors plage sûre (`I2C_FL_PH_MIN`/`I2C_FL_PH_MAX` /
    `HC3_PH_ALERT_VAR`).
  - Mise en place du suivi de version git local du dépôt (`/root/whitebox-raspberry-ezo`).


