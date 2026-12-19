#!/usr/bin/env python3

"""i2c-FL.py

But
---
Ce script interroge des modules Atlas Scientific EZO en I2C (pH + températures),
envoie les mesures vers une Fibaro HC3 (variables globales) et journalise.

Cadences
--------
- Mesure + envoi HC3 : toutes les `I2C_FL_INTERVAL_S` secondes (défaut: 10s)
- Écriture du fichier : toutes les `I2C_FL_FILE_INTERVAL_S` secondes (défaut: 600s)

Fichiers
--------
- /root/OutputTinTout.txt : mesures (une ligne toutes les X minutes).
  Format: "AAAA-MM-JJ HH:MM:SS pH Tin Tout delta". Si une sonde est en panne,
  sa valeur est remplacee par "N/A" et la ligne se termine par
  "MESURE_INCOMPLETE [diagnostic par sonde en panne]" : les mesures des
  sondes encore valides restent ainsi exploitables.
- /root/i2c-FL.log : logs applicatifs (rotation)

Variables d'environnement (via /etc/default/i2c-fl en systemd)
-----------------------------------------------------------
- HC3_HOST, HC3_USERNAME, HC3_PASSWORD : accès à la Fibaro HC3
- I2C_FL_INTERVAL_S : intervalle mesure/envoi HC3 (secondes)
- I2C_FL_FILE_INTERVAL_S : intervalle écriture fichier (secondes)
- I2C_FL_EZO_WAIT_S : temps d'attente conversion EZO (secondes, optionnel)
- I2C_FL_SAMPLES : nombre d'echantillons par sonde et par cycle, moyenne
  tronquee (optionnel ; defaut: 5)
- I2C_FL_FAIL_ALERT : nb de cycles consecutifs sans mesure valide avant alerte
  (optionnel ; defaut: 3)
- HC3_ALERT_VAR : nom d'une variable globale HC3 mise a 1 en alerte, 0 au retour
  a la normale (optionnel ; si absent, alerte seulement dans les logs)
- I2C_FL_CAL_PH, I2C_FL_CAL_TIN, I2C_FL_CAL_TOUT : offsets d'étalonnage par
  defaut au tout premier demarrage (optionnels ; défauts: -3.551 / -1.82 / 1.03).
  Etalonnage global unique par sonde : une fois HC3_CAL_PH_VAR/TIN_VAR/TOUT_VAR
  (voir plus bas) configurees, la HC3 devient la source de verite (visible et
  modifiable depuis Fibaro) ; ces I2C_FL_CAL_* ne servent plus alors qu'au tout
  premier demarrage (avant creation des variables HC3).
- HC3_CAL_PH_VAR, HC3_CAL_TIN_VAR, HC3_CAL_TOUT_VAR : noms de variables
  globales HC3 contenant l'etalonnage courant (un seul jeu de 3 valeurs,
  source de verite unique) ; relues periodiquement (I2C_FL_HC3_CONFIG_REFRESH_S)
  pour permettre une modification depuis Fibaro sans redemarrer le service
  (optionnels ; si absents, seuls I2C_FL_CAL_* et le cache local sont utilises).
- I2C_FL_DELTA_MAX_C : ecart maximal normal |Tout - Tin| en degres C,
  pompe en marche, avant alerte (optionnel ; defaut: 5.0)
- HC3_DELTA_MAX_VAR : nom d'une variable globale HC3 numerique, source de
  verite de I2C_FL_DELTA_MAX_C si presente (meme principe que
  HC3_RECAL_STABLE_VAR). Optionnel.
- HC3_DELTA_ALERT_VAR : nom d'une variable globale HC3 mise a 1 quand
  l'ecart Tin/Tout depasse I2C_FL_DELTA_MAX_C pendant I2C_FL_FAIL_ALERT
  cycles consecutifs (pompe en marche), 0 au retour a la normale
  (optionnel ; si absent, alerte seulement dans les logs)
- HC3_PUMP_DEVICE_ID : ID de l'accessoire HC3 de la pompe de filtration
  (optionnel ; defaut: 273). Utilise pour ne verifier l'ecart Tin/Tout
  que lorsque la pompe est effectivement en marche.
- I2C_FL_RECAL_NIGHT_START, I2C_FL_RECAL_NIGHT_END : fenetre horaire "HH:MM"
  pendant laquelle un re-etalonnage automatique de Tout (et du pH, voir
  I2C_FL_RECAL_PH_TARGET plus bas) peut avoir lieu (optionnels ; defauts:
  01:00 / 05:00).
- I2C_FL_RECAL_PH_TARGET : valeur cible (defaut: 7.2) sur laquelle le pH est
  recale lors d'un re-etalonnage (AUTO nocturne ou MANUEL, contrairement a
  Tout qui est recale sur Tin, le pH n'a pas de sonde de reference : on
  force l'offset pour que la lecture calibree corresponde a cette cible).
  Ignore si la lecture pH courante est hors de la plage sure
  (I2C_FL_PH_MIN/MAX).
- HC3_RECAL_PH_TARGET_VAR : nom d'une variable globale HC3 numerique, source
  de verite de I2C_FL_RECAL_PH_TARGET si presente (meme principe que
  HC3_RECAL_STABLE_VAR : modifiable depuis Fibaro, relue toutes les
  I2C_FL_HC3_CONFIG_REFRESH_S). Optionnelle.
- I2C_FL_RECAL_STABLE_C, I2C_FL_RECAL_STABLE_MIN : variation maximale de Tin
  toleree (degres C) sur la duree (minutes) requise avant de considerer Tin
  stable (optionnels ; defauts: 0.2 / 15).
- HC3_RECAL_STABLE_VAR : nom d'une variable globale HC3 numerique qui, si
  presente, devient la source de verite du seuil I2C_FL_RECAL_STABLE_C
  (modifiable depuis Fibaro, relue toutes les I2C_FL_HC3_CONFIG_REFRESH_S ;
  sinon la valeur locale y est publiee). Optionnel.
- I2C_FL_RECAL_MAX_DELTA_C : garde-fou, correction maximale (degres C) qu'un
  re-etalonnage AUTOMATIQUE peut appliquer a Tout ; au-dela, refuse et logue
  une erreur au lieu de masquer une sonde potentiellement en panne
  (optionnel ; defaut: 8.0). Ne s'applique pas au re-etalonnage manuel.
- I2C_FL_RECAL_MAX_ABS_OFFSET_C : garde-fou, offset ABSOLU maximal (degres C)
  que l'offset de Tout peut atteindre apres un re-etalonnage AUTOMATIQUE ;
  au-dela, refuse et logue une erreur (une sonde saine n'a jamais besoin d'un
  offset aussi grand : des corrections quotidiennes "raisonnables" peuvent
  sinon s'accumuler et masquer une sonde en panne pendant des jours).
  Ne s'applique pas au re-etalonnage manuel (optionnel ; defaut: 6.0).
- I2C_FL_RECAL_PH_MAX_ABS_OFFSET : meme garde-fou pour le pH : offset ABSOLU
  maximal que l'offset du pH peut atteindre apres un re-etalonnage
  AUTOMATIQUE (une electrode pH saine a un offset de l'ordre de +/-1) ;
  au-dela, refuse et logue une erreur. Ne s'applique pas au re-etalonnage
  manuel (optionnel ; defaut: 2.0).
- HC3_RECAL_MAX_DELTA_VAR : nom d'une variable globale HC3 numerique, source
  de verite de I2C_FL_RECAL_MAX_DELTA_C si presente. Optionnel.
- HC3_MANUAL_RECAL_VAR : nom d'une variable globale HC3 (bouton/scene Fibaro)
  qui, mise a 1, declenche un re-etalonnage manuel immediat de Tout et, si la
  lecture pH est dans la plage sure, du pH (remise a 0 automatique apres
  traitement). Optionnel ; si absent, le re-etalonnage manuel est desactive.
- HC3_RECAL_AUTO_ENABLE_VAR : nom d'une variable globale HC3 (booleenne,
  '1'/'0') permettant de desactiver a chaud le re-etalonnage AUTOMATIQUE
  nocturne de Tout (le re-etalonnage MANUEL via HC3_MANUAL_RECAL_VAR reste
  toujours disponible). Optionnelle ; absente ou a 1 => auto actif.
- HC3_RECAL_TYPE_VAR : nom d'une variable globale HC3 mise a jour avec le type
  ('AUTO' ou 'MANUEL') du dernier re-etalonnage de Tout applique (optionnel).
- HC3_RECAL_NIGHT_START_VAR, HC3_RECAL_NIGHT_END_VAR : noms de variables
  globales HC3 sur lesquelles sont publiees (au demarrage) les valeurs de
  I2C_FL_RECAL_NIGHT_START / I2C_FL_RECAL_NIGHT_END, pour affichage/suivi
  cote Fibaro (optionnels).
- I2C_FL_RECAL_NOTABLE_C, I2C_FL_RECAL_NOTABLE_STREAK : une correction AUTO
  d'amplitude superieure a I2C_FL_RECAL_NOTABLE_C est consideree "notable" ;
  si I2C_FL_RECAL_NOTABLE_STREAK nuits consecutives necessitent une
  correction notable, ce n'est plus une derive normale mais probablement un
  probleme materiel (sonde deplacee/hors de l'eau) -> alerte dediee
  (optionnels ; defauts: 2.0 / 3).
- HC3_RECAL_ISSUE_VAR : nom d'une variable globale HC3 mise a 1 quand cette
  alerte de corrections repetees se declenche, 0 au retour a la normale
  (optionnel ; si absent, alerte seulement dans les logs).
- I2C_FL_PH_MIN, I2C_FL_PH_MAX : plage de pH consideree sure ; une lecture
  valide mais hors plage pendant I2C_FL_FAIL_ALERT cycles consecutifs
  declenche une alerte (optionnels ; defauts: 6.8 / 8.0).
- HC3_PH_MIN_VAR, HC3_PH_MAX_VAR : noms de variables globales HC3 numeriques,
  source de verite de I2C_FL_PH_MIN / I2C_FL_PH_MAX si presentes. Optionnels.
- HC3_PH_ALERT_VAR : nom d'une variable globale HC3 mise a 1 quand le pH
  sort de la plage sure, 0 au retour a la normale (optionnel ; si absent,
  alerte seulement dans les logs).
- HC3_ALERT_ENABLE_CAPTOR_VAR, HC3_ALERT_ENABLE_DELTA_VAR, HC3_ALERT_ENABLE_PH_VAR,
  HC3_ALERT_ENABLE_RECAL_VAR : noms de variables globales HC3 (booleennes,
  '1'/'0') permettant d'activer/desactiver a chaud (depuis Fibaro) chacune des
  4 alertes (panne capteur, ecart Tin/Tout, pH hors plage, derive de
  re-etalonnage repetee). Optionnels ; absente ou a 1 => alerte active
  (comportement historique). Relues toutes les I2C_FL_HC3_CONFIG_REFRESH_S.
- I2C_FL_HC3_CONFIG_REFRESH_S : periode (secondes) a laquelle les variables
  HC3 de calibration et d'activation d'alertes ci-dessus sont relues
  (optionnel ; defaut: 60 — compromis entre reactivite d'une modification
  faite dans Fibaro et volume de requetes vers la HC3).
- HC3_STATUS_VAR : nom d'une variable globale HC3 (creee automatiquement si
  absente) publiant l'etat de sante du systeme : "OK" ou "PANNE <diagnostic
  par sonde>", prefixe par l'horodatage de la derniere verification. Mise a
  jour a chaque changement d'etat et au minimum toutes les
  I2C_FL_FILE_INTERVAL_S secondes (heartbeat de fraicheur : permet de voir
  depuis Fibaro qu'une valeur sensorPH/Tin/Tout est figee). Optionnelle.
- HC3_PUSH_RECIPIENTS : liste d'identifiants utilisateur HC3 (separes par des
  virgules) recevant une notification push native (centre de notifications
  Fibaro, relayee vers l'application mobile) a chaque activation/levee d'une
  des 5 alertes (capteur, ecart Tin/Tout, pH, derive de re-etalonnage). Envoi
  best-effort : une erreur reseau/HC3 est journalisee mais n'interrompt jamais
  le cycle de mesure (optionnel ; si absent, pas de push, alertes toujours
  disponibles via les variables globales HC3_*_ALERT_VAR ci-dessus).
- I2C_FL_SEND_DELTA_PH, I2C_FL_SEND_DELTA_TIN, I2C_FL_SEND_DELTA_TOUT : seuils
  de sensibilite (dead-band) ; une mesure n'est envoyee a la HC3 que si elle
  varie d'au moins ce delta depuis le dernier envoi effectivement transmis
  (evite les envois HC3 redondants a chaque cycle pour du simple bruit de
  mesure). Ne s'applique qu'a l'envoi HC3 : alertes, re-etalonnage et fichier
  de mesures continuent d'utiliser la mesure locale de chaque cycle
  (optionnels ; defauts: 0.3 / 0.25 / 0.25).

Re-etalonnage de Tout (Tin reste toujours la reference, jamais modifie)
------------------------------------------------------------------------
Le re-etalonnage ajuste l'offset de calibration de Tout pour qu'il colle a
Tin, en supposant qu'a l'arret de la pompe et Tin stable, l'eau est
stagnante et devrait presenter une temperature identique aux deux sondes.
L'offset resultant est persiste dans /root/i2c-FL-calibration.json (survit
aux redemarrages) et chaque evenement est trace dans /root/OutputTinTout.txt
(lignes "REETALONNAGE_AUTO"/"REETALONNAGE_MANUEL").

Re-etalonnage du pH (cible fixe, AUTO ou MANUEL)
------------------------------------------------------------------------
Le pH n'a pas de sonde de reference comme Tin/Tout : lors de chaque
evenement de re-etalonnage (AUTO nocturne ou MANUEL), si la lecture pH
courante est dans la plage sure, son offset est ajuste pour que la valeur
calibree corresponde a I2C_FL_RECAL_PH_TARGET (defaut 7.2). Trace dans
/root/OutputTinTout.txt (ligne "REETALONNAGE_AUTO_PH" ou
"REETALONNAGE_MANUEL_PH").

Note
----
Le script est conçu pour tourner en service systemd (redémarrage auto,
logs consultables via `journalctl -u i2c-fl.service -f`).
"""

import logging
import logging.handlers
import os
import re
import signal
import socket
import sys
import time
import datetime
import json
from collections import deque
from typing import NamedTuple, Optional, Tuple

import requests

from AtlasI2C import (
	 AtlasI2C
)

_FLOAT_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")

# Plages physiquement plausibles : toute lecture hors de ces bornes est
# rejetee avant moyenne (protege la HC3 d'une valeur absurde si une sonde deraille).
_PH_RANGE = (0.0, 14.0)
_TEMP_RANGE = (-5.0, 60.0)
# compteur -> (nom, plage) ; 1=pH, 2=Tin, 3=Tout
_PROBE_RANGES = {1: ("pH", _PH_RANGE), 2: ("temperature", _TEMP_RANGE), 3: ("temperature", _TEMP_RANGE)}



logger = logging.getLogger("i2c-fl")
# Logger dedie au fichier de mesures (rotation pour borner la taille).
measure_logger = logging.getLogger("i2c-fl-measures")
_missing_env_logged = set()

# Session HTTP reutilisee pour tous les envois HC3 (keep-alive : evite de
# rouvrir une connexion TCP a chaque appel, 3x par cycle).
_HC3_SESSION = requests.Session()

# Passe a True quand un signal d'arret est recu (systemd envoie SIGTERM).
# Permet de sortir proprement de la boucle de polling au prochain tour.
_stop_requested = False


class HC3Result(NamedTuple):
    """Resultat d'un envoi vers la HC3."""

    status: str  # "OK" ou "ECHEC"
    value: Optional[float]  # valeur envoyee (brut + offset) ou None


def _request_stop(signum, _frame) -> None:
    # Handler SIGTERM/SIGINT : demande un arret propre de la boucle.
    global _stop_requested
    _stop_requested = True
    logger.info("Signal %s recu, arret demande", signum)


def _install_signal_handlers() -> None:
    # SIGTERM est envoye par systemd lors d'un `stop`/`restart`.
    signal.signal(signal.SIGTERM, _request_stop)
    signal.signal(signal.SIGINT, _request_stop)


def _sd_notify(state: str) -> None:
    # Notifie systemd (Type=notify + watchdog). No-op si lance hors systemd
    # (variable NOTIFY_SOCKET absente).
    addr = os.getenv("NOTIFY_SOCKET")
    if not addr:
        return
    try:
        # Socket abstraite : '@' -> octet nul en tete.
        if addr.startswith("@"):
            addr = "\0" + addr[1:]
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.connect(addr)
            sock.sendall(state.encode("utf-8"))
    except OSError as exc:
        logger.debug("sd_notify(%s) echec: %s", state, exc)


def _setup_logging(log_path: str = "/root/i2c-FL.log") -> None:
    # Logs applicatifs :
    # - niveau INFO+ vers un fichier avec rotation
    # - niveau WARNING+ vers stderr (utile si lancé en console)
    logger.setLevel(logging.INFO)

    log_format = logging.Formatter(
        fmt="%(asctime)s %(levelname)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = logging.handlers.RotatingFileHandler(
        log_path,
        maxBytes=1_000_000,
        backupCount=5,
    )
    file_handler.setFormatter(log_format)
    file_handler.setLevel(logging.INFO)

    stderr_handler = logging.StreamHandler()
    stderr_handler.setFormatter(log_format)
    stderr_handler.setLevel(logging.WARNING)

    # Évite les handlers doublés si main() est relancé.
    if not logger.handlers:
        logger.addHandler(file_handler)
        logger.addHandler(stderr_handler)


def _setup_measure_logging(
    path: str = "/root/OutputTinTout.txt",
    max_bytes: int = 1_000_000,
    backups: int = 5,
) -> None:
    # Fichier de mesures avec rotation : borne la taille (max_bytes x backups)
    # pour eviter une croissance illimitee. Format brut (pas de prefixe log).
    measure_logger.setLevel(logging.INFO)
    measure_logger.propagate = False
    if not measure_logger.handlers:
        handler = logging.handlers.RotatingFileHandler(
            path,
            maxBytes=max_bytes,
            backupCount=backups,
        )
        handler.setFormatter(logging.Formatter("%(message)s"))
        measure_logger.addHandler(handler)


def _install_excepthook() -> None:
    # Capture les exceptions non interceptées pour avoir une stacktrace complète
    # dans /root/i2c-FL.log.
    def _hook(exc_type, exc, tb):
        logger.critical("Exception non interceptee", exc_info=(exc_type, exc, tb))

    sys.excepthook = _hook


def _extract_float(text: str) -> Optional[float]:
    # Extrait le premier nombre (int/float) trouvé dans une chaîne.
    match = _FLOAT_RE.search(text)
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


def _parse_ezo_reading_line(line: str) -> Tuple[bool, str, Optional[float]]:
    # AtlasI2C.read() renvoie des chaînes du type :
    #   "Success <module addr name>: <valeur>"
    #   "Error <module addr name>: <code>"
    if not line:
        return False, "empty", None
    line = line.strip()
    if not line.startswith("Success"):
        return False, line, None

    parts = line.split(":", 1)
    value_text = parts[1] if len(parts) == 2 else ""
    value = _extract_float(value_text)
    if value is None:
        return False, line, None
    return True, line, value


def _aggregate(values) -> Optional[float]:
    # Moyenne "robuste" d'un echantillon : on retire la valeur min et la valeur
    # max (rejet des spikes ponctuels des sondes EZO) puis on moyenne le reste.
    # En dessous de 4 echantillons, moyenne simple.
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    if len(vals) >= 4:
        vals = vals[1:-1]  # trimmed mean : 1 extreme rejete de chaque cote
    return sum(vals) / len(vals)


def _in_range(value: Optional[float], bounds) -> bool:
    # True si value est dans [lo, hi] (bornes incluses). None -> False.
    if value is None:
        return False
    lo, hi = bounds
    return lo <= value <= hi


def _should_send_to_hc3(calibree: Optional[float], last_sent: Optional[float], delta: float) -> bool:
    # Seuil de sensibilite (dead-band) : evite de renvoyer une valeur a la HC3
    # a chaque cycle pour du simple bruit de mesure. Premier envoi (last_sent
    # inconnu) toujours autorise.
    if calibree is None:
        return False
    if last_sent is None:
        return True
    return abs(calibree - last_sent) >= delta




def send_HC3(variable_id, nouvelle_valeur, offset):
    # print("-------------------------------------------------")

    # Informations d'authentification pour Fibaro HC3
    # (variables d'environnement obligatoires, plus de valeurs "en dur" dans le code)
    username = os.getenv("HC3_USERNAME")
    password = os.getenv("HC3_PASSWORD")

    # Adresse/Hôte de votre Fibaro HC3
    adresse_ip = os.getenv("HC3_HOST")

    # URL de l'API Fibaro HC3 pour mettre à jour la variable globale
    # (HTTP volontairement conserve : reseau local de confiance)
    url = f"http://{adresse_ip}/api/globalVariables/{variable_id}"

    # Données de la requête avec la nouvelle valeur de la variable globale
    valeur = _extract_float(str(nouvelle_valeur))
    if valeur is None:
        logger.warning("Valeur non numerique pour %s: %r", variable_id, nouvelle_valeur)
        return HC3Result("ECHEC", None)

    nouvelle_valeur2 = float(valeur) + offset
    # Arrondi a 2 decimales : c'est la valeur affichee telle quelle cote HC3
    # (dashboard Fibaro), pas de bruit flottant (ex: 7.579999999999999).
    donnees = {"value": "%.2f" % nouvelle_valeur2}

    # Vérifie la configuration HC3 (évite spam: log une fois par variable manquante)
    missing = []
    if not adresse_ip:
        missing.append("HC3_HOST")
    if not username:
        missing.append("HC3_USERNAME")
    if not password:
        missing.append("HC3_PASSWORD")
    if missing:
        msg = f"Configuration HC3 manquante: {', '.join(missing)} (voir /etc/default/i2c-fl)"
        for name in missing:
            if name not in _missing_env_logged:
                logger.error("%s", msg)
                _missing_env_logged.add(name)
        return HC3Result("ECHEC", nouvelle_valeur2)

    # Envoi de la requête PUT pour mettre à jour la variable globale.
    # Timeout pour éviter un blocage si la HC3 ou le réseau ne répond pas.
    # Petit retry : reessaie en cas d'aleatoire reseau (Wi-Fi qui hoquette).
    attempts = 3
    for attempt in range(1, attempts + 1):
        try:
            response = _HC3_SESSION.put(
                url,
                auth=(username, password),
                json=donnees,
                timeout=(3.0, 5.0),
            )
        except requests.RequestException as exc:
            logger.warning(
                "Erreur reseau HC3 (%s) tentative %d/%d: %s",
                variable_id,
                attempt,
                attempts,
                exc,
            )
            if attempt < attempts:
                time.sleep(0.5 * attempt)
                continue
            return HC3Result("ECHEC", nouvelle_valeur2)

        # Vérification de la réponse
        if response.status_code == 200:
            # print("La variable globale a été mise à jour avec succès.")
            return HC3Result("OK", nouvelle_valeur2)

        logger.warning(
            "HC3 status=%s variable=%s tentative=%d/%d body=%s",
            response.status_code,
            variable_id,
            attempt,
            attempts,
            (response.text or "")[:500],
        )
        # Ne pas reessayer sur une erreur "cliente" (4xx) : ce n'est pas transitoire.
        if 400 <= response.status_code < 500:
            return HC3Result("ECHEC", nouvelle_valeur2)
        if attempt < attempts:
            time.sleep(0.5 * attempt)

    # print("-------------------------------------------------")
    return HC3Result("ECHEC", nouvelle_valeur2)


def get_pump_state(device_id):
    # Interroge l'etat marche/arret de la pompe de filtration sur la HC3
    # (accessoire com.fibaro.binarySwitch). Retourne True/False, ou None
    # si l'etat n'a pas pu etre determine (config/reseau/reponse invalide).
    username = os.getenv("HC3_USERNAME")
    password = os.getenv("HC3_PASSWORD")
    adresse_ip = os.getenv("HC3_HOST")
    if not (username and password and adresse_ip and device_id):
        return None

    url = f"http://{adresse_ip}/api/devices/{device_id}"
    try:
        response = _HC3_SESSION.get(url, auth=(username, password), timeout=(3.0, 5.0))
    except requests.RequestException as exc:
        logger.warning("Erreur reseau HC3 (etat pompe %s): %s", device_id, exc)
        return None

    if response.status_code != 200:
        logger.warning(
            "Etat pompe HC3: status=%s device=%s body=%s",
            response.status_code,
            device_id,
            (response.text or "")[:300],
        )
        return None

    try:
        data = response.json()
    except ValueError:
        logger.warning("Etat pompe HC3: reponse non-JSON (device=%s)", device_id)
        return None

    value = (data.get("properties") or {}).get("value")
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "on")
    logger.warning("Etat pompe HC3: valeur inattendue (device=%s): %r", device_id, value)
    return None


def get_global_variable(name: str) -> Optional[str]:
    # Lit la valeur (texte brut) d'une variable globale HC3. Utilise pour le
    # declencheur de re-etalonnage manuel (HC3_MANUAL_RECAL_VAR).
    username = os.getenv("HC3_USERNAME")
    password = os.getenv("HC3_PASSWORD")
    adresse_ip = os.getenv("HC3_HOST")
    if not (username and password and adresse_ip and name):
        return None

    url = f"http://{adresse_ip}/api/globalVariables/{name}"
    try:
        response = _HC3_SESSION.get(url, auth=(username, password), timeout=(3.0, 5.0))
    except requests.RequestException as exc:
        logger.warning("Erreur reseau HC3 (lecture variable %s): %s", name, exc)
        return None

    if response.status_code != 200:
        logger.warning("Lecture variable HC3 %s: status=%s", name, response.status_code)
        return None

    try:
        data = response.json()
    except ValueError:
        logger.warning("Lecture variable HC3 %s: reponse non-JSON", name)
        return None

    return data.get("value")


def _read_hc3_bool(name: str) -> bool:
    value = get_global_variable(name)
    if value is None:
        return False
    return str(value).strip().lower() in ("1", "true", "on")


def _read_hc3_float(name: str) -> Optional[float]:
    # Lit une variable globale HC3 numerique (offset de calibration). None si
    # absente/injoignable/non numerique.
    value = get_global_variable(name)
    if value is None:
        return None
    return _extract_float(str(value))


def _init_hc3_float_param(local_default: float, hc3_var_name: Optional[str]) -> float:
    # Meme principe que cal_var_names pour un parametre numerique isole
    # (seuil, plage...) : la HC3 devient source de verite si la variable est
    # deja presente, sinon la valeur locale (env/defaut) y est publiee.
    if not hc3_var_name:
        return local_default
    hc3_val = _read_hc3_float(hc3_var_name)
    if hc3_val is not None:
        return hc3_val
    set_hc3_variable(hc3_var_name, "%.3f" % local_default)
    return local_default


def _refresh_hc3_float_param(hc3_var_name: Optional[str], current: float, label: str) -> float:
    # Relit periodiquement un parametre HC3 isole (voir _init_hc3_float_param) :
    # permet un ajustement depuis Fibaro sans redemarrer le service.
    if not hc3_var_name:
        return current
    hc3_val = _read_hc3_float(hc3_var_name)
    if hc3_val is not None and hc3_val != current:
        logger.info("%s mis a jour depuis HC3 (%s): %.3f -> %.3f", label, hc3_var_name, current, hc3_val)
        return hc3_val
    return current


def _hc3_alert_enabled(enable_var: Optional[str]) -> bool:
    # Une alerte est active par defaut (comportement historique) : elle n'est
    # desactivee que si sa variable HC3 dediee vaut explicitement 0/false/off.
    if not enable_var:
        return True
    value = get_global_variable(enable_var)
    if value is None:
        return True
    return str(value).strip().lower() not in ("0", "false", "off", "non")


def set_hc3_variable(variable_id: str, value: str) -> bool:
    # Ecrit une valeur texte brute dans une variable globale HC3 (sans offset
    # ni conversion numerique, contrairement a send_HC3). Utilise pour publier
    # des informations non numeriques (type de re-etalonnage, horaires...).
    username = os.getenv("HC3_USERNAME")
    password = os.getenv("HC3_PASSWORD")
    adresse_ip = os.getenv("HC3_HOST")
    if not (username and password and adresse_ip and variable_id):
        return False

    url = f"http://{adresse_ip}/api/globalVariables/{variable_id}"
    try:
        response = _HC3_SESSION.put(
            url, auth=(username, password), json={"value": str(value)}, timeout=(3.0, 5.0)
        )
    except requests.RequestException as exc:
        logger.warning("Erreur reseau HC3 (ecriture %s): %s", variable_id, exc)
        return False

    if response.status_code == 200:
        return True
    if response.status_code == 404:
        # La variable globale n'existe pas encore sur la HC3 : creation a la
        # volee (evite une etape manuelle cote Fibaro pour chaque variable).
        try:
            create = _HC3_SESSION.post(
                f"http://{adresse_ip}/api/globalVariables",
                auth=(username, password),
                json={"name": variable_id, "value": str(value)},
                timeout=(3.0, 5.0),
            )
        except requests.RequestException as exc:
            logger.warning("Erreur reseau HC3 (creation %s): %s", variable_id, exc)
            return False
        if create.status_code in (200, 201):
            logger.info("Variable globale HC3 %s creee", variable_id)
            return True
        logger.warning(
            "Creation variable HC3 %s: status=%s body=%s",
            variable_id,
            create.status_code,
            (create.text or "")[:500],
        )
        return False
    logger.warning(
        "Ecriture variable HC3 %s: status=%s body=%s",
        variable_id,
        response.status_code,
        (response.text or "")[:500],
    )
    return False


def send_hc3_push(title: str, text: str) -> None:
    # Notification push native HC3 (centre de notifications, relaye vers
    # l'application mobile des destinataires configures). Best-effort : ne
    # doit jamais interrompre le cycle de mesure (erreurs seulement journalisees).
    username = os.getenv("HC3_USERNAME")
    password = os.getenv("HC3_PASSWORD")
    adresse_ip = os.getenv("HC3_HOST")
    if not (username and password and adresse_ip):
        return
    recipients = [r.strip() for r in os.getenv("HC3_PUSH_RECIPIENTS", "").split(",") if r.strip()]
    if not recipients:
        return
    # Le type "GenericDeviceNotification" exige un deviceId associe (erreur 400
    # sinon) : on rattache toutes les notifications i2c-fl a la pompe de
    # filtration, seul accessoire HC3 representatif du systeme piscine.
    try:
        pump_device_id = int(os.getenv("HC3_PUMP_DEVICE_ID", "273"))
    except ValueError:
        pump_device_id = 273

    url = f"http://{adresse_ip}/api/notificationCenter"
    for recipient in recipients:
        try:
            recipient_id = int(recipient)
        except ValueError:
            logger.warning("HC3_PUSH_RECIPIENTS: identifiant invalide ignore: %r", recipient)
            continue
        payload = {
            "type": "GenericDeviceNotification",
            "priority": "warning",
            "recipient": recipient_id,
            "data": {"deviceId": pump_device_id, "title": title, "text": text},
        }
        try:
            response = _HC3_SESSION.post(url, auth=(username, password), json=payload, timeout=(3.0, 5.0))
        except requests.RequestException as exc:
            logger.warning("Erreur reseau HC3 (push %r destinataire=%s): %s", title, recipient_id, exc)
            continue
        if response.status_code != 200:
            logger.warning(
                "Push HC3 echec (status=%s) destinataire=%s: %s",
                response.status_code,
                recipient_id,
                (response.text or "")[:300],
            )


def print_devices(device_list, device):
    for i in device_list:
        if(i == device):
            print("--> " + i.get_device_info())
        else:
            print(" - " + i.get_device_info())
    #print("")

def get_devices():
    device = AtlasI2C()
    try:
        device_address_list = device.list_i2c_devices()
        device_list = []

        for i in device_address_list:
            device.set_i2c_address(i)
            response = device.query("i")

            # check if the device is an EZO device
            checkEzo = response.split(",")
            if len(checkEzo) > 0:
                if checkEzo[0].endswith("?I"):
                    # yes - this is an EZO device
                    moduletype = checkEzo[1]
                    # Le nom renvoye par la sonde peut contenir du bourrage \x00 :
                    # on le nettoie pour des logs lisibles (fichier non "binaire").
                    response = device.query("name,?").split(",")[1]
                    response = response.replace("\x00", "").strip()
                    device_list.append(AtlasI2C(address=i, moduletype=moduletype, name=response))
        return device_list
    finally:
        device.close()


def _load_etalonnage() -> list:
    # Etalonnage (offsets appliques avant envoi HC3), configurable via
    # variables d'environnement pour eviter de modifier le code a chaque
    # recalibrage. Ordre: [PH, Tin, Tout].
    defaults = [-3.551, -1.82, 1.03]
    env_names = ("I2C_FL_CAL_PH", "I2C_FL_CAL_TIN", "I2C_FL_CAL_TOUT")
    etalonnage = list(defaults)
    for idx, name in enumerate(env_names):
        raw = os.getenv(name)
        if raw is None:
            continue
        value = _extract_float(raw)
        if value is None:
            logger.warning(
                "Calibration %s invalide (%r), valeur par defaut %.3f conservee",
                name,
                raw,
                defaults[idx],
            )
            continue
        etalonnage[idx] = value
    logger.info(
        "Etalonnage PH=%.3f Tin=%.3f Tout=%.3f",
        etalonnage[0],
        etalonnage[1],
        etalonnage[2],
    )
    return etalonnage


def _order_devices(device_list: list) -> list:
    # Ordonne les sondes de facon robuste : la sonde pH est identifiee par son
    # type de module (pas par sa position I2C), puis les sondes de temperature
    # (RTD) sont classees par adresse croissante -> Tin (adresse basse), Tout.
    # Cela evite un decalage silencieux si l'ordre des adresses I2C change.
    ph_devices = [d for d in device_list if "ph" in (d.moduletype or "").lower()]
    temp_devices = [d for d in device_list if d not in ph_devices]
    temp_devices.sort(key=lambda d: d.address if d.address is not None else 0)

    if not ph_devices:
        logger.warning(
            "Aucune sonde pH detectee (types: %s). Ordre I2C conserve.",
            [d.moduletype for d in device_list],
        )
        return list(device_list)
    if len(ph_devices) > 1:
        logger.warning("Plusieurs sondes pH detectees, la premiere est utilisee.")

    ordered = [ph_devices[0]] + temp_devices
    logger.info(
        "Sondes ordonnees: PH=%s temperatures=%s",
        ph_devices[0].get_device_info(),
        [d.get_device_info() for d in temp_devices],
    )
    return ordered


_CALIBRATION_STATE_PATH = "/root/i2c-FL-calibration.json"


def _load_calibration_state() -> Optional[dict]:
    # Etat de re-etalonnage (offset Tout courant, historique) persiste sur
    # disque : survit aux redemarrages du service/de la machine.
    try:
        with open(_CALIBRATION_STATE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        logger.warning("Etat de calibration illisible (%s): %s", _CALIBRATION_STATE_PATH, exc)
        return None


def _save_calibration_values(etalonnage: list) -> None:
    # Persiste les 3 offsets courants [PH, Tin, Tout] (hors historique de
    # re-etalonnage) : cache local utilise si la HC3 est injoignable au
    # demarrage (source de verite = HC3 quand disponible).
    state = _load_calibration_state() or {}
    state["ph_offset"] = etalonnage[0]
    state["tin_offset"] = etalonnage[1]
    state["tout_offset"] = etalonnage[2]
    tmp_path = _CALIBRATION_STATE_PATH + ".tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
        os.replace(tmp_path, _CALIBRATION_STATE_PATH)
    except OSError as exc:
        logger.error("Impossible d'ecrire l'etat de calibration (%s): %s", _CALIBRATION_STATE_PATH, exc)


def _save_calibration_state(
    tout_offset: float,
    reason: str,
    heure_actuelle: str,
    notable: bool = False,
    track_streak: bool = False,
) -> int:
    # Ecriture atomique (fichier temporaire + remplacement) pour ne jamais
    # laisser un fichier d'etat a moitie ecrit en cas de coupure.
    # `track_streak` (reserve au re-etalonnage AUTOMATIQUE) incremente/reinitialise
    # un compteur de corrections "notables" consecutives, utilise pour detecter
    # une derive anormale et repetee (probable panne materielle).
    state = _load_calibration_state() or {}
    history = state.get("history", [])
    history.append({"date": heure_actuelle, "reason": reason, "tout_offset": tout_offset})
    state["tout_offset"] = tout_offset
    state["last_recal_date"] = datetime.datetime.now().date().isoformat()
    state["history"] = history[-20:]
    if track_streak:
        streak = state.get("notable_streak", 0)
        state["notable_streak"] = streak + 1 if notable else 0
    tmp_path = _CALIBRATION_STATE_PATH + ".tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
        os.replace(tmp_path, _CALIBRATION_STATE_PATH)
    except OSError as exc:
        logger.error("Impossible d'ecrire l'etat de calibration (%s): %s", _CALIBRATION_STATE_PATH, exc)
    return state.get("notable_streak", 0)


def _set_recal_issue_flag(active: bool) -> None:
    # Persiste l'etat (actif/leve) de l'alerte "corrections repetees anormales"
    # pour qu'il survive a un redemarrage du service.
    state = _load_calibration_state() or {}
    state["recal_issue_active"] = active
    tmp_path = _CALIBRATION_STATE_PATH + ".tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
        os.replace(tmp_path, _CALIBRATION_STATE_PATH)
    except OSError as exc:
        logger.error("Impossible d'ecrire l'etat de calibration (%s): %s", _CALIBRATION_STATE_PATH, exc)


def _register_recal_refusal(heure_actuelle: str) -> None:
    # Compte les refus AUTOMATIQUES consecutifs de re-etalonnage de Tout, a
    # raison d'un increment par jour calendaire (et non par cycle de mesure :
    # un refus peut se reproduire toutes les I2C_FL_INTERVAL_S secondes tant
    # que les conditions nocturnes restent reunies, ce qui noierait
    # l'utilisateur sous les notifications si on notifiait a chaque fois).
    # Persiste pour survivre aux redemarrages du service ; remis a zero par
    # _reset_recal_refusal_streak des qu'un re-etalonnage (AUTO ou MANUEL)
    # est a nouveau applique avec succes (cf. appelant dans main() pour
    # l'alerte dediee au-dela d'un certain nombre de jours consecutifs).
    state = _load_calibration_state() or {}
    today = heure_actuelle[:10]  # "YYYY-MM-DD HH:MM:SS" -> "YYYY-MM-DD"
    if state.get("last_refusal_date") == today:
        return
    state["refused_streak"] = state.get("refused_streak", 0) + 1
    state["last_refusal_date"] = today
    tmp_path = _CALIBRATION_STATE_PATH + ".tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
        os.replace(tmp_path, _CALIBRATION_STATE_PATH)
    except OSError as exc:
        logger.error("Impossible d'ecrire l'etat de calibration (%s): %s", _CALIBRATION_STATE_PATH, exc)
    send_hc3_push(
        "Re-etalonnage refuse i2c-fl",
        f"Re-etalonnage AUTOMATIQUE de Tout refuse {state['refused_streak']} jour(s) consecutif(s) "
        "par un garde-fou de securite : verifier la sonde Tout, un re-etalonnage MANUEL "
        "(variable HC3 dediee) est probablement necessaire.",
    )


def _reset_recal_refusal_streak() -> None:
    # Remet a zero le compteur de refus consecutifs : appele des qu'un
    # re-etalonnage de Tout est a nouveau applique avec succes (AUTO ou
    # MANUEL), preuve que le blocage est leve.
    state = _load_calibration_state() or {}
    if not state.get("refused_streak") and "last_refusal_date" not in state:
        return
    state["refused_streak"] = 0
    state.pop("last_refusal_date", None)
    tmp_path = _CALIBRATION_STATE_PATH + ".tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
        os.replace(tmp_path, _CALIBRATION_STATE_PATH)
    except OSError as exc:
        logger.error("Impossible d'ecrire l'etat de calibration (%s): %s", _CALIBRATION_STATE_PATH, exc)


def _parse_hhmm(text: str, default_hour: int, default_minute: int) -> datetime.time:
    try:
        hh, mm = text.strip().split(":")
        return datetime.time(int(hh), int(mm))
    except (ValueError, AttributeError, TypeError):
        return datetime.time(default_hour, default_minute)


def _in_night_window(now_dt: datetime.datetime, start_str: str, end_str: str) -> bool:
    # Fenetre [start, end] ; gere le cas ou elle chevauche minuit (start > end).
    start = _parse_hhmm(start_str, 1, 0)
    end = _parse_hhmm(end_str, 5, 0)
    now_t = now_dt.time()
    if start <= end:
        return start <= now_t <= end
    return now_t >= start or now_t <= end


def _is_tin_stable(history, window_s: float, max_delta_c: float) -> bool:
    # Stable si l'historique couvre au moins `window_s` secondes et que
    # l'ecart max-min sur cette fenetre reste sous `max_delta_c`.
    if not history:
        return False
    oldest_ts = history[0][0]
    newest_ts = history[-1][0]
    if (newest_ts - oldest_ts) < window_s:
        return False
    values = [v for _, v in history]
    return (max(values) - min(values)) <= max_delta_c


def _perform_recalibration(
    etalonnage: list,
    tin_calibree: float,
    tout_calibree: float,
    reason: str,
    max_delta_c: float,
    enforce_max: bool,
    heure_actuelle: str,
    notable_c: float = 2.0,
    pump_on: Optional[bool] = None,
    max_abs_offset_c: Optional[float] = None,
) -> Tuple[bool, Optional[int]]:
    # Recale Tout sur Tin (Tin reste la reference, jamais modifie ici).
    # enforce_max=True (mode auto) : refuse une correction demesuree (garde-fou
    # anti-masquage d'une sonde reellement en panne). enforce_max=False (mode
    # manuel) : applique toujours, l'utilisateur ayant explicitement demande
    # le re-etalonnage a un instant qu'il juge approprie.
    # Retourne (applique, streak_notable) ; streak_notable n'est mis a jour que
    # pour reason=="AUTO" (cf. _save_calibration_state).
    ancien = etalonnage[2]
    correction = tin_calibree - tout_calibree
    nouveau = ancien + correction
    if enforce_max and abs(correction) > max_delta_c:
        logger.error(
            "Re-etalonnage %s refuse: correction %.2f C depasse le seuil de securite %.2f C "
            "(Tin=%.2f Tout=%.2f). Verifier la sonde Tout.",
            reason,
            correction,
            max_delta_c,
            tin_calibree,
            tout_calibree,
        )
        _register_recal_refusal(heure_actuelle)
        return False, None

    # Garde-fou sur l'offset ABSOLU resultant (mode auto uniquement) : des
    # corrections quotidiennes individuellement "raisonnables" peuvent
    # s'accumuler en un offset absurde et masquer une sonde en panne pendant
    # des jours. Une sonde saine n'a jamais besoin d'un offset aussi grand.
    if enforce_max and max_abs_offset_c is not None and abs(nouveau) > max_abs_offset_c:
        logger.error(
            "Re-etalonnage %s refuse: offset resultant %.2f C depasse le plafond absolu %.2f C "
            "(Tin=%.2f Tout=%.2f). Sonde Tout probablement en panne : verifier/remplacer la "
            "sonde puis re-etalonner MANUELLEMENT.",
            reason,
            nouveau,
            max_abs_offset_c,
            tin_calibree,
            tout_calibree,
        )
        _register_recal_refusal(heure_actuelle)
        return False, None

    if reason == "MANUEL" and pump_on is not False:
        logger.warning(
            "Re-etalonnage MANUEL demande alors que la pompe n'est pas confirmee a l'arret "
            "(pump_on=%r) : la correction peut etre faussee (Tin/Tout different normalement "
            "quand l'eau circule). Verifiez que la pompe est bien coupee.",
            pump_on,
        )

    etalonnage[2] = nouveau
    logger.warning(
        "RE-ETALONNAGE %s de Tout: offset %.3f -> %.3f (correction %.2f C, Tin=%.2f Tout_avant=%.2f)",
        reason,
        ancien,
        nouveau,
        correction,
        tin_calibree,
        tout_calibree,
    )
    measure_logger.info(
        "%s REETALONNAGE_%s Tout: %.3f -> %.3f (Tin=%.2f Tout_avant=%.2f correction=%+.2f)"
        % (heure_actuelle, reason, ancien, nouveau, tin_calibree, tout_calibree, correction)
    )
    notable = abs(correction) > notable_c
    streak = _save_calibration_state(
        nouveau, reason, heure_actuelle, notable=notable, track_streak=(reason == "AUTO")
    )
    _reset_recal_refusal_streak()
    return True, streak


def _perform_ph_recalibration(
    etalonnage: list,
    ph_calibree: float,
    ph_target: float,
    heure_actuelle: str,
    reason: str = "AUTO",
    max_abs_offset: Optional[float] = None,
) -> bool:
    # Recale le pH sur une cible fixe (pas de sonde de reference disponible,
    # contrairement a Tout qui est recale sur Tin). Appele depuis le meme
    # evenement de re-etalonnage (AUTO nocturne ou MANUEL) que Tout.
    ancien = etalonnage[0]
    correction = ph_target - ph_calibree
    nouveau = ancien + correction
    # Garde-fou sur l'offset ABSOLU resultant (mode auto uniquement) : une
    # electrode pH saine a un offset de l'ordre de +/-1 ; au-dela, le recalage
    # masquerait une electrode usee/seche/HS au lieu de corriger une derive.
    if reason == "AUTO" and max_abs_offset is not None and abs(nouveau) > max_abs_offset:
        logger.error(
            "Re-etalonnage %s du pH refuse: offset resultant %.3f depasse le plafond absolu "
            "%.2f (cible=%.2f pH_avant=%.2f). Electrode pH probablement usee/HS : verifier "
            "la sonde puis re-etalonner MANUELLEMENT.",
            reason,
            nouveau,
            max_abs_offset,
            ph_target,
            ph_calibree,
        )
        send_hc3_push(
            "Re-etalonnage pH refuse i2c-fl",
            f"Offset pH resultant de {nouveau:.2f} au-dela du plafond absolu "
            f"{max_abs_offset:.2f} : electrode pH probablement usee/HS, verifier "
            f"puis re-etalonner manuellement.",
        )
        return False
    etalonnage[0] = nouveau
    logger.warning(
        "RE-ETALONNAGE %s de pH: offset %.3f -> %.3f (correction %+.2f, cible=%.2f pH_avant=%.2f)",
        reason,
        ancien,
        nouveau,
        correction,
        ph_target,
        ph_calibree,
    )
    measure_logger.info(
        "%s REETALONNAGE_%s_PH: %.3f -> %.3f (cible=%.2f pH_avant=%.2f correction=%+.2f)"
        % (heure_actuelle, reason, ancien, nouveau, ph_target, ph_calibree, correction)
    )
    _save_calibration_values(etalonnage)
    return True


def _check_captor_alert(valid_counts, alert_enabled, fail_streak, alert_active, fail_alert, alert_var, probe_names):
    # Compte les cycles consecutifs sans mesure valide par sonde et declenche
    # une alerte au-dela de fail_alert cycles. fail_streak/alert_active sont
    # des dicts mutes en place (etat persistant entre cycles, tenu par main()).
    if alert_enabled:
        for compteur, nb_valid in valid_counts.items():
            if nb_valid == 0:
                fail_streak[compteur] += 1
                if fail_streak[compteur] >= fail_alert and not alert_active[compteur]:
                    alert_active[compteur] = True
                    logger.error(
                        "ALERTE sonde %s: aucune mesure valide depuis %d cycles",
                        probe_names[compteur],
                        fail_streak[compteur],
                    )
                    if alert_var:
                        send_HC3(alert_var, "1", 0)
                    send_hc3_push(
                        "Alerte capteur i2c-fl",
                        f"Sonde {probe_names[compteur]} : aucune mesure valide depuis {fail_streak[compteur]} cycles.",
                    )
            else:
                if alert_active[compteur]:
                    logger.info(
                        "Sonde %s de nouveau operationnelle apres %d cycles",
                        probe_names[compteur],
                        fail_streak[compteur],
                    )
                    if alert_var:
                        send_HC3(alert_var, "0", 0)
                    send_hc3_push(
                        "Alerte capteur i2c-fl",
                        f"Sonde {probe_names[compteur]} de nouveau operationnelle.",
                    )
                fail_streak[compteur] = 0
                alert_active[compteur] = False
    else:
        for compteur in valid_counts:
            if alert_active[compteur]:
                alert_active[compteur] = False
                if alert_var:
                    send_HC3(alert_var, "0", 0)
            fail_streak[compteur] = 0


def _check_ph_range_alert(a, alert_enabled, state, fail_alert, ph_min, ph_max, ph_alert_var):
    # ALERTE pH hors plage sure (mesure valide mais dangereuse). `state` est un
    # dict {"streak", "active"} mute en place (etat persistant entre cycles).
    if alert_enabled and a is not None:
        if not (ph_min <= a <= ph_max):
            state["streak"] += 1
            if state["streak"] >= fail_alert and not state["active"]:
                state["active"] = True
                logger.error(
                    "ALERTE pH hors plage sure: %.2f (plage attendue %.2f-%.2f)", a, ph_min, ph_max
                )
                if ph_alert_var:
                    send_HC3(ph_alert_var, "1", 0)
                send_hc3_push("Alerte pH i2c-fl", f"pH hors plage sure: {a:.2f} (plage {ph_min:.2f}-{ph_max:.2f}).")
        else:
            if state["active"]:
                logger.info("pH revenu dans la plage normale: %.2f", a)
                if ph_alert_var:
                    send_HC3(ph_alert_var, "0", 0)
                send_hc3_push("Alerte pH i2c-fl", f"pH revenu dans la plage normale: {a:.2f}.")
            state["streak"] = 0
            state["active"] = False
    elif not alert_enabled:
        if state["active"]:
            state["active"] = False
            if ph_alert_var:
                send_HC3(ph_alert_var, "0", 0)
        state["streak"] = 0


def _check_delta_alert(pump_on, b, c, alert_enabled, state, fail_alert, delta_max_c, delta_alert_var):
    # ALERTE ecart Tin/Tout anormal (pompe en marche uniquement) : a l'arret,
    # l'eau ne circule plus, un grand ecart est normal (pas de brassage).
    # `state` est un dict {"streak", "active"} mute en place.
    if not alert_enabled:
        if state["active"]:
            state["active"] = False
            if delta_alert_var:
                send_HC3(delta_alert_var, "0", 0)
        state["streak"] = 0
    elif pump_on and b is not None and c is not None:
        delta_tin_tout = c - b
        if abs(delta_tin_tout) > delta_max_c:
            state["streak"] += 1
            if state["streak"] >= fail_alert and not state["active"]:
                state["active"] = True
                logger.error(
                    "ALERTE ecart Tin/Tout anormal (pompe en marche): %.2f C (seuil %.2f C) Tin=%.2f Tout=%.2f",
                    delta_tin_tout,
                    delta_max_c,
                    b,
                    c,
                )
                if delta_alert_var:
                    send_HC3(delta_alert_var, "1", 0)
                send_hc3_push(
                    "Alerte ecart Tin/Tout i2c-fl",
                    f"Ecart Tin/Tout anormal (pompe en marche): {delta_tin_tout:.2f} C (seuil {delta_max_c:.2f} C).",
                )
        else:
            if state["active"]:
                logger.info("Ecart Tin/Tout revenu dans la plage normale: %.2f C", delta_tin_tout)
                if delta_alert_var:
                    send_HC3(delta_alert_var, "0", 0)
                send_hc3_push(
                    "Alerte ecart Tin/Tout i2c-fl",
                    f"Ecart Tin/Tout revenu dans la plage normale: {delta_tin_tout:.2f} C.",
                )
            state["streak"] = 0
            state["active"] = False
    else:
        # Pompe a l'arret (ou etat inconnu) : ecart non surveille.
        if state["active"]:
            logger.info("Pompe arretee/etat inconnu: alerte ecart Tin/Tout levee")
            if delta_alert_var:
                send_HC3(delta_alert_var, "0", 0)
            send_hc3_push("Alerte ecart Tin/Tout i2c-fl", "Pompe arretee: alerte ecart Tin/Tout levee.")
        state["streak"] = 0
        state["active"] = False


def _build_probe_diags(values_by_compteur, readings, valid_counts, samples, probe_names) -> list:
    # Construit un diagnostic lisible par sonde en panne (aucune valeur agregee
    # ce cycle) : nb d'echantillons valides + cause probable d'apres la
    # derniere lecture brute. Partage entre le fichier de mesures et la
    # variable d'etat HC3 (HC3_STATUS_VAR).
    diags = []
    for compteur, valeur in values_by_compteur:
        if valeur is not None:
            continue
        entry = readings.get(compteur)
        raw = (entry[1] if entry else "").replace("\x00", "").strip()
        diag = (
            f"sonde {probe_names[compteur]} en defaut: "
            f"{valid_counts.get(compteur, 0)}/{samples} lectures valides"
        )
        if "-1023" in raw:
            diag += " (-1023 = circuit ouvert, sonde debranchee/HS)"
        elif raw:
            diag += f" (derniere lecture brute: {raw})"
        else:
            diag += " (aucune reponse du module)"
        diags.append(diag)
    return diags


def main():

    _setup_logging()
    _setup_measure_logging()
    _install_excepthook()
    _install_signal_handlers()
    logger.info("Demarrage i2c-FL")

    device_list = get_devices()

    if len(device_list) == 0:
        print("No EZO devices found")
        sys.exit(1)

    # Ordonne les sondes par type (PH, Tin, Tout) plutot que par position I2C.
    device_list = _order_devices(device_list)

    # Etalonnage [PH, Tin, Tout], surchargeable par variables d'environnement.
    etalonnage = _load_etalonnage()

    # Etat de re-etalonnage persiste (survit aux redemarrages) : si un
    # re-etalonnage (auto ou manuel) a deja eu lieu, l'offset qui en resulte
    # prend le pas sur I2C_FL_CAL_PH/TIN/TOUT (cache local hors-ligne).
    calibration_state = _load_calibration_state()
    if calibration_state:
        for idx, key in enumerate(("ph_offset", "tin_offset", "tout_offset")):
            if calibration_state.get(key) is not None:
                etalonnage[idx] = float(calibration_state[key])
        logger.info(
            "Etalonnage restaure depuis l'etat persiste (%s): PH=%.3f Tin=%.3f Tout=%.3f",
            _CALIBRATION_STATE_PATH,
            etalonnage[0],
            etalonnage[1],
            etalonnage[2],
        )

    # Etalonnage global unique par sonde, source de verite = HC3 (variables
    # globales optionnelles ci-dessous) : si presente et numerique, la valeur
    # HC3 l'emporte sur env/cache local ; sinon la valeur locale y est publiee.
    cal_var_names = {
        0: os.getenv("HC3_CAL_PH_VAR"),
        1: os.getenv("HC3_CAL_TIN_VAR"),
        2: os.getenv("HC3_CAL_TOUT_VAR"),
    }
    for idx, name in cal_var_names.items():
        if not name:
            continue
        hc3_val = _read_hc3_float(name)
        if hc3_val is not None:
            etalonnage[idx] = hc3_val
        else:
            set_hc3_variable(name, "%.4f" % etalonnage[idx])
    if any(cal_var_names.values()):
        _save_calibration_values(etalonnage)
        logger.info(
            "Etalonnage global (HC3) PH=%.3f Tin=%.3f Tout=%.3f",
            etalonnage[0],
            etalonnage[1],
            etalonnage[2],
        )

    device = device_list[0]

    print_devices(device_list, device)

    # cadence: configurable (par defaut 10 secondes)
    try:
        poll_interval_s = float(os.getenv("I2C_FL_INTERVAL_S", "10"))
    except ValueError:
        poll_interval_s = 10.0

    # ecriture fichier: configurable (par defaut 10 minutes)
    try:
        file_interval_s = float(os.getenv("I2C_FL_FILE_INTERVAL_S", "600"))
    except ValueError:
        file_interval_s = 600.0

    # temps de conversion EZO (par defaut: long_timeout)
    try:
        ezo_wait_s = float(os.getenv("I2C_FL_EZO_WAIT_S", str(device.long_timeout)))
    except ValueError:
        ezo_wait_s = device.long_timeout

    # nombre d'echantillons par sonde et par cycle (moyenne tronquee).
    # Defaut 5 : compromis bruit/duree de cycle. Attention : la duree de lecture
    # augmente ~= 2 x samples x ezo_wait (temperatures puis pH).
    try:
        samples = int(float(os.getenv("I2C_FL_SAMPLES", "5")))
    except ValueError:
        samples = 5
    if samples < 1:
        samples = 1

    # seuil d'alerte : nombre de cycles consecutifs sans aucune mesure valide
    # pour une sonde avant de declencher une alerte (log ERROR + variable HC3
    # optionnelle HC3_ALERT_VAR).
    try:
        fail_alert = int(float(os.getenv("I2C_FL_FAIL_ALERT", "3")))
    except ValueError:
        fail_alert = 3
    if fail_alert < 1:
        fail_alert = 1
    alert_var = os.getenv("HC3_ALERT_VAR")  # None => pas d'envoi HC3

    # Seuil d'ecart Tin/Tout (pompe en marche) : au-dela, ce n'est plus du
    # bruit de mesure mais probablement un probleme physique (sonde hors de
    # l'eau, absence de debit, etc.).
    try:
        delta_max_c = float(os.getenv("I2C_FL_DELTA_MAX_C", "5"))
    except ValueError:
        delta_max_c = 5.0
    # Variable globale HC3 optionnelle : source de verite du seuil d'ecart Tin/Tout.
    delta_max_var = os.getenv("HC3_DELTA_MAX_VAR")
    delta_max_c = _init_hc3_float_param(delta_max_c, delta_max_var)
    delta_alert_var = os.getenv("HC3_DELTA_ALERT_VAR")  # None => pas d'envoi HC3
    pump_device_id = os.getenv("HC3_PUMP_DEVICE_ID", "273")

    # --- Re-etalonnage de Tout (Tin reste la reference) ---
    # Fenetre nocturne pendant laquelle un re-etalonnage automatique peut
    # avoir lieu, si la pompe est a l'arret et Tin stable.
    recal_night_start = os.getenv("I2C_FL_RECAL_NIGHT_START", "01:00")
    recal_night_end = os.getenv("I2C_FL_RECAL_NIGHT_END", "05:00")
    try:
        recal_stable_c = float(os.getenv("I2C_FL_RECAL_STABLE_C", "0.2"))
    except ValueError:
        recal_stable_c = 0.2
    try:
        recal_stable_min = float(os.getenv("I2C_FL_RECAL_STABLE_MIN", "15"))
    except ValueError:
        recal_stable_min = 15.0
    # Variable globale HC3 optionnelle : source de verite du seuil de stabilite
    # de Tin (voir cal_var_names plus bas pour le meme principe sur les offsets).
    recal_stable_var = os.getenv("HC3_RECAL_STABLE_VAR")
    recal_stable_c = _init_hc3_float_param(recal_stable_c, recal_stable_var)
    # Garde-fou : une correction plus grande que ce seuil n'est pas appliquee
    # automatiquement (probable panne sonde plutot que derive de calibrage).
    try:
        recal_max_delta_c = float(os.getenv("I2C_FL_RECAL_MAX_DELTA_C", "8"))
    except ValueError:
        recal_max_delta_c = 8.0
    # Variable globale HC3 optionnelle : source de verite du garde-fou ci-dessus.
    recal_max_delta_var = os.getenv("HC3_RECAL_MAX_DELTA_VAR")
    recal_max_delta_c = _init_hc3_float_param(recal_max_delta_c, recal_max_delta_var)
    # Plafond d'offset ABSOLU apres re-etalonnage AUTO (Tout puis pH) : evite
    # qu'une accumulation de corrections quotidiennes "raisonnables" ne masque
    # une sonde en panne pendant des jours (cf. _perform_recalibration).
    try:
        recal_max_abs_offset_c = float(os.getenv("I2C_FL_RECAL_MAX_ABS_OFFSET_C", "6"))
    except ValueError:
        recal_max_abs_offset_c = 6.0
    try:
        recal_ph_max_abs_offset = float(os.getenv("I2C_FL_RECAL_PH_MAX_ABS_OFFSET", "2"))
    except ValueError:
        recal_ph_max_abs_offset = 2.0
    # Variable globale HC3 optionnelle : mise a 1 par l'utilisateur (bouton/
    # scene Fibaro) pour declencher un re-etalonnage manuel immediat.
    manual_recal_var = os.getenv("HC3_MANUAL_RECAL_VAR")
    # Variable globale HC3 optionnelle : type (AUTO/MANUEL) du dernier
    # re-etalonnage de Tout applique.
    recal_type_var = os.getenv("HC3_RECAL_TYPE_VAR")
    # Variables globales HC3 optionnelles : publication (au demarrage) de la
    # fenetre horaire de re-etalonnage automatique nocturne configuree.
    recal_night_start_var = os.getenv("HC3_RECAL_NIGHT_START_VAR")
    recal_night_end_var = os.getenv("HC3_RECAL_NIGHT_END_VAR")

    # Amplitude de correction consideree "notable" (potentiel probleme materiel
    # plutot qu'une derive normale) et nombre de nuits consecutives de
    # corrections notables avant alerte dediee.
    try:
        recal_notable_c = float(os.getenv("I2C_FL_RECAL_NOTABLE_C", "2"))
    except ValueError:
        recal_notable_c = 2.0
    try:
        recal_notable_streak_threshold = int(float(os.getenv("I2C_FL_RECAL_NOTABLE_STREAK", "3")))
    except ValueError:
        recal_notable_streak_threshold = 3
    if recal_notable_streak_threshold < 1:
        recal_notable_streak_threshold = 1
    recal_issue_var = os.getenv("HC3_RECAL_ISSUE_VAR")  # None => pas d'envoi HC3

    # Plage de pH consideree sure ; hors de cette plage (mesure valide) pendant
    # fail_alert cycles consecutifs -> alerte.
    try:
        ph_min = float(os.getenv("I2C_FL_PH_MIN", "6.8"))
    except ValueError:
        ph_min = 6.8
    try:
        ph_max = float(os.getenv("I2C_FL_PH_MAX", "8.0"))
    except ValueError:
        ph_max = 8.0
    # Variables globales HC3 optionnelles : source de verite de la plage pH.
    ph_min_var = os.getenv("HC3_PH_MIN_VAR")
    ph_min = _init_hc3_float_param(ph_min, ph_min_var)
    ph_max_var = os.getenv("HC3_PH_MAX_VAR")
    ph_max = _init_hc3_float_param(ph_max, ph_max_var)
    ph_alert_var = os.getenv("HC3_PH_ALERT_VAR")  # None => pas d'envoi HC3

    # Cible de recalage automatique du pH (voir _perform_ph_recalibration) :
    # contrairement a Tout, le pH n'a pas de sonde de reference, on le force
    # periodiquement sur une valeur connue.
    try:
        ph_target = float(os.getenv("I2C_FL_RECAL_PH_TARGET", "7.2"))
    except ValueError:
        ph_target = 7.2
    ph_target_var = os.getenv("HC3_RECAL_PH_TARGET_VAR")
    ph_target = _init_hc3_float_param(ph_target, ph_target_var)

    # Variables HC3 optionnelles d'activation/desactivation a chaud de chaque
    # alerte (voir _hc3_alert_enabled : absente ou a 1 => alerte active).
    alert_enable_captor_var = os.getenv("HC3_ALERT_ENABLE_CAPTOR_VAR")
    alert_enable_delta_var = os.getenv("HC3_ALERT_ENABLE_DELTA_VAR")
    alert_enable_ph_var = os.getenv("HC3_ALERT_ENABLE_PH_VAR")
    alert_enable_recal_var = os.getenv("HC3_ALERT_ENABLE_RECAL_VAR")
    # Variable HC3 optionnelle : desactive le re-etalonnage AUTOMATIQUE nocturne
    # de Tout (le re-etalonnage MANUEL via HC3_MANUAL_RECAL_VAR reste toujours
    # possible). Absente ou a 1 => auto active (comportement historique).
    recal_auto_enable_var = os.getenv("HC3_RECAL_AUTO_ENABLE_VAR")
    # Variable HC3 optionnelle d'etat de sante (fraicheur + diagnostic),
    # creee automatiquement sur la HC3 si absente.
    status_var = os.getenv("HC3_STATUS_VAR")
    try:
        hc3_config_refresh_s = float(os.getenv("I2C_FL_HC3_CONFIG_REFRESH_S", "60"))
    except ValueError:
        hc3_config_refresh_s = 60.0

    # Seuils de sensibilite (dead-band) : n'envoie une mesure a la HC3 que si
    # elle a varie d'au moins ce delta depuis le dernier envoi effectivement
    # transmis (evite les envois HC3 redondants a chaque cycle pour du bruit
    # de mesure). Ne s'applique qu'a l'envoi HC3 : les autres traitements
    # (alertes, re-etalonnage, fichier de mesures) utilisent toujours la
    # valeur mesuree localement a chaque cycle.
    try:
        send_delta_ph = float(os.getenv("I2C_FL_SEND_DELTA_PH", "0.3"))
    except ValueError:
        send_delta_ph = 0.3
    try:
        send_delta_tin = float(os.getenv("I2C_FL_SEND_DELTA_TIN", "0.25"))
    except ValueError:
        send_delta_tin = 0.25
    try:
        send_delta_tout = float(os.getenv("I2C_FL_SEND_DELTA_TOUT", "0.25"))
    except ValueError:
        send_delta_tout = 0.25
    send_deltas = {1: send_delta_ph, 2: send_delta_tin, 3: send_delta_tout}

    logger.info(
        "Polling configure interval=%ss ezo_wait=%ss file_interval=%ss samples=%d fail_alert=%d delta_max=%.2fC pump_device=%s recal_night=%s-%s recal_stable=%.2fC/%.0fmin recal_max_delta=%.2fC manual_var=%s recal_notable=%.2fC/%d issue_var=%s ph_range=%.2f-%.2f ph_target=%.2f ph_alert_var=%s send_delta_ph=%.2f send_delta_tin=%.2fC send_delta_tout=%.2fC hc3_config_refresh=%.0fs",
        poll_interval_s,
        ezo_wait_s,
        file_interval_s,
        samples,
        fail_alert,
        delta_max_c,
        pump_device_id,
        recal_night_start,
        recal_night_end,
        recal_stable_c,
        recal_stable_min,
        recal_max_delta_c,
        manual_recal_var or "aucune",
        recal_notable_c,
        recal_notable_streak_threshold,
        recal_issue_var or "aucune",
        ph_min,
        ph_max,
        ph_target,
        ph_alert_var or "aucune",
        send_delta_ph,
        send_delta_tin,
        send_delta_tout,
        hc3_config_refresh_s,
    )
    if poll_interval_s < ezo_wait_s:
        logger.info(
            "Intervalle de polling plus court que le temps de conversion EZO, ajuste a %0.2fs",
            ezo_wait_s,
        )
        poll_interval_s = ezo_wait_s

    # Etat conserve entre les cycles. Initialise avant la boucle pour eviter
    # tout NameError dans le gestionnaire d'exception.
    last_reads = []
    last_hc3 = []
    last_file_write_ts = 0.0
    # Compteur d'echecs consecutifs par sonde (compteur -> nb de cycles sans
    # mesure valide) pour l'alerte de panne prolongee.
    fail_streak = {1: 0, 2: 0, 3: 0}
    alert_active = {1: False, 2: False, 3: False}
    # Suivi de l'alerte d'ecart Tin/Tout (cycles consecutifs hors plage,
    # pompe en marche uniquement).
    delta_alert_state = {"streak": 0, "active": False}
    # File d'attente bornee des mesures dont l'envoi HC3 a echoue (coupure
    # reseau/HC3 injoignable) : rejouees au debut de chaque cycle des que
    # possible, dans l'ordre, sans reessayer en boucle si toujours en echec.
    pending_hc3_sends = deque(maxlen=200)
    # Historique glissant de Tin calibree (horodatage, valeur) pour juger de
    # la stabilite avant un re-etalonnage automatique.
    tin_history = deque()
    # Empeche plusieurs re-etalonnages automatiques la meme nuit.
    last_auto_recal_date = calibration_state.get("last_recal_date") if calibration_state else None
    # Alerte "corrections repetees anormales" (streak de re-etalonnages AUTO notables).
    recal_issue_active = bool(calibration_state.get("recal_issue_active")) if calibration_state else False
    # Suivi de l'alerte pH hors plage sure (mesure valide mais dangereuse).
    ph_range_alert_state = {"streak": 0, "active": False}
    # Derniere valeur calibree effectivement envoyee a la HC3 par sonde (1=PH,
    # 2=Tin, 3=Tout), pour le seuil de sensibilite (dead-band) a l'envoi.
    last_sent_value = {1: None, 2: None, 3: None}
    # Etat (active/desactive) courant de chaque alerte, rafraichi depuis HC3
    # toutes les hc3_config_refresh_s secondes (cf. boucle principale).
    alert_enabled = {"captor": True, "delta": True, "ph": True, "recal": True}
    # Active par defaut : le re-etalonnage AUTOMATIQUE nocturne peut etre
    # desactive a chaud depuis HC3 (le MANUEL reste toujours disponible).
    recal_auto_enabled = True
    last_hc3_config_refresh_ts = 0.0
    # Etat de sante publie sur HC3_STATUS_VAR : dernier texte envoye (hors
    # horodatage) et date du dernier envoi (heartbeat toutes les file_interval_s).
    last_status_core = None
    last_status_sent_ts = 0.0

    # Publie (une fois, au demarrage) la fenetre horaire de re-etalonnage
    # automatique configuree, pour affichage/suivi cote Fibaro.
    if recal_night_start_var:
        set_hc3_variable(recal_night_start_var, recal_night_start)
    if recal_night_end_var:
        set_hc3_variable(recal_night_end_var, recal_night_end)

    # Signale a systemd que le service est pret (Type=notify).
    _sd_notify("READY=1")

    try:
        while not _stop_requested:
            try:
                cycle_start = time.time()
                # Ping watchdog systemd : preuve que la boucle tourne (evite un
                # blocage silencieux sur une lecture I2C figee).
                _sd_notify("WATCHDOG=1")
                last_reads = []
                last_hc3 = []

                heure_actuelle = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

                # Rejoue les mesures dont l'envoi HC3 avait echoue (coupure reseau)
                # avant d'envoyer la mesure courante : s'arrete au premier echec
                # pour ne pas marteler une HC3 toujours injoignable.
                while pending_hc3_sends:
                    pending_var, pending_value, pending_offset = pending_hc3_sends[0]
                    resp = send_HC3(pending_var, pending_value, pending_offset)
                    if resp.status != "OK":
                        break
                    pending_hc3_sends.popleft()
                    logger.info("Mesure en attente rejouee avec succes vers HC3: %s", pending_var)

                # Rafraichit periodiquement (par defaut 60s) l'etalonnage et
                # l'activation des alertes depuis la HC3 : permet un ajustement
                # depuis Fibaro sans redemarrer le service.
                if (cycle_start - last_hc3_config_refresh_ts) >= hc3_config_refresh_s:
                    last_hc3_config_refresh_ts = cycle_start
                    cal_changed = False
                    for idx, name in cal_var_names.items():
                        if not name:
                            continue
                        hc3_val = _read_hc3_float(name)
                        if hc3_val is not None and hc3_val != etalonnage[idx]:
                            logger.info(
                                "Etalonnage %s mis a jour depuis HC3 (%s): %.4f -> %.4f",
                                ("PH", "Tin", "Tout")[idx],
                                name,
                                etalonnage[idx],
                                hc3_val,
                            )
                            etalonnage[idx] = hc3_val
                            cal_changed = True
                    if cal_changed:
                        _save_calibration_values(etalonnage)
                    recal_stable_c = _refresh_hc3_float_param(recal_stable_var, recal_stable_c, "Seuil de stabilite Tin")
                    ph_min = _refresh_hc3_float_param(ph_min_var, ph_min, "pH min")
                    ph_max = _refresh_hc3_float_param(ph_max_var, ph_max, "pH max")
                    delta_max_c = _refresh_hc3_float_param(delta_max_var, delta_max_c, "Seuil ecart Tin/Tout")
                    recal_max_delta_c = _refresh_hc3_float_param(
                        recal_max_delta_var, recal_max_delta_c, "Garde-fou correction max Tout"
                    )
                    ph_target = _refresh_hc3_float_param(ph_target_var, ph_target, "Cible de recalage pH")
                    alert_enabled["captor"] = _hc3_alert_enabled(alert_enable_captor_var)
                    alert_enabled["delta"] = _hc3_alert_enabled(alert_enable_delta_var)
                    alert_enabled["ph"] = _hc3_alert_enabled(alert_enable_ph_var)
                    alert_enabled["recal"] = _hc3_alert_enabled(alert_enable_recal_var)
                    recal_auto_enabled = _hc3_alert_enabled(recal_auto_enable_var)
                    if not alert_enabled["recal"] and recal_issue_active:
                        recal_issue_active = False
                        _set_recal_issue_flag(False)
                        if recal_issue_var:
                            send_HC3(recal_issue_var, "0", 0)

                # Lectures indexees par compteur : 1=PH, 2=Tin, 3=Tout
                # compteur -> (ID_Sonde, ChaineLue, ok, raw, value)
                readings = {}

                # --- Etape 1 : lecture des sondes de temperature (Tin, Tout) ---
                # Tin est necessaire pour compenser en temperature la lecture du pH.
                # NB: l'ordre d'ENVOI vers la HC3 (PH -> Tin -> Tout) reste inchange ;
                # seul l'ordre physique des lectures I2C est modifie.
                # On prend `samples` lectures par sonde et on agrege (moyenne
                # tronquee) pour lisser le bruit de mesure.
                temp_devices = list(enumerate(device_list[1:], start=2))
                temp_samples = {compteur: [] for compteur, _ in temp_devices}
                temp_last_line = {compteur: "" for compteur, _ in temp_devices}
                for _ in range(samples):
                    _sd_notify("WATCHDOG=1")  # cycle potentiellement long
                    for _, dev in temp_devices:
                        dev.write("R")
                    time.sleep(ezo_wait_s)
                    for compteur, dev in temp_devices:
                        ChaineLue = dev.read()
                        temp_last_line[compteur] = ChaineLue
                        ok, _raw, value = _parse_ezo_reading_line(ChaineLue)
                        if ok and value is not None:
                            # Rejette les valeurs physiquement impossibles.
                            if _in_range(value, _TEMP_RANGE):
                                temp_samples[compteur].append(value)
                            else:
                                logger.warning(
                                    "Mesure temperature aberrante rejetee: %.3f (hors %s)",
                                    value,
                                    _TEMP_RANGE,
                                )
                for compteur, dev in temp_devices:
                    ID_Sonde = str(dev.get_device_info())
                    ChaineLue = temp_last_line[compteur]
                    value = _aggregate(temp_samples[compteur])
                    ok = value is not None
                    readings[compteur] = (ID_Sonde, ChaineLue, ok, ChaineLue, value)
                    last_reads.append((compteur, ID_Sonde, ChaineLue))
                    calibree = value + etalonnage[compteur - 1] if value is not None else None
                    logger.info(
                        "Sonde %s: %d/%d echantillons valides, brut=%s -> calibree=%s",
                        ID_Sonde,
                        len(temp_samples[compteur]),
                        samples,
                        "%.3f" % value if value is not None else "N/A",
                        "%.3f" % calibree if calibree is not None else "N/A",
                    )


                # Temperature de l'eau (Tin calibree = brut + etalonnage Tin)
                # utilisee pour compenser la mesure de pH.
                tin_entry = readings.get(2)
                if tin_entry is not None and tin_entry[2] and tin_entry[4] is not None:
                    water_temp = tin_entry[4] + etalonnage[1]
                else:
                    water_temp = None

                # --- Etape 2 : lecture du pH avec compensation en temperature ---
                # La sonde EZO pH accepte "RT,<temp>" : elle regle la compensation
                # ET effectue la lecture en une seule commande. N echantillons.
                ph_dev = device_list[0]
                if water_temp is not None:
                    logger.info("Lecture pH compensee a %0.2f C (Tin calibree)", water_temp)
                else:
                    logger.warning(
                        "Tin indisponible: lecture pH sans compensation (25 C par defaut)"
                    )
                ph_samples = []
                ph_last_line = ""
                for _ in range(samples):
                    _sd_notify("WATCHDOG=1")
                    if water_temp is not None:
                        ph_dev.write("RT,%0.2f" % water_temp)
                    else:
                        ph_dev.write("R")
                    time.sleep(ezo_wait_s)
                    ph_last_line = ph_dev.read()
                    ok, _raw, value = _parse_ezo_reading_line(ph_last_line)
                    if ok and value is not None:
                        # Rejette les valeurs de pH physiquement impossibles.
                        if _in_range(value, _PH_RANGE):
                            ph_samples.append(value)
                        else:
                            logger.warning(
                                "Mesure pH aberrante rejetee: %.3f (hors %s)",
                                value,
                                _PH_RANGE,
                            )
                ph_ID = str(ph_dev.get_device_info())
                ph_value = _aggregate(ph_samples)
                ph_ok = ph_value is not None
                readings[1] = (ph_ID, ph_last_line, ph_ok, ph_last_line, ph_value)
                last_reads.append((1, ph_ID, ph_last_line))
                ph_calibree = ph_value + etalonnage[0] if ph_value is not None else None
                logger.info(
                    "Sonde %s: %d/%d echantillons valides, brut=%s -> calibree=%s",
                    ph_ID,
                    len(ph_samples),
                    samples,
                    "%.3f" % ph_value if ph_value is not None else "N/A",
                    "%.3f" % ph_calibree if ph_calibree is not None else "N/A",
                )

                # --- Suivi des pannes : compte les cycles consecutifs sans mesure
                # valide par sonde et declenche une alerte au-dela du seuil. ---
                valid_counts = {
                    1: len(ph_samples),
                    2: len(temp_samples.get(2, [])),
                    3: len(temp_samples.get(3, [])),
                }
                probe_names = {1: "pH", 2: "Tin", 3: "Tout"}
                _check_captor_alert(
                    valid_counts, alert_enabled["captor"], fail_streak, alert_active, fail_alert, alert_var, probe_names
                )

                # --- Etape 3 : envoi vers la HC3 dans l'ordre PH -> Tin -> Tout ---
                a = None
                b = None
                c = None
                for compteur in sorted(readings):
                    ID_Sonde, ChaineLue, ok, raw, value = readings[compteur]
                    if not ok or value is None:
                        logger.warning(
                            "Lecture invalide compteur=%s sonde=%s raw=%r",
                            compteur,
                            ID_Sonde,
                            ChaineLue,
                        )
                        continue

                    calibree = value + etalonnage[compteur - 1]

                    if compteur == 1:
                        var_name, label = "sensorPH", "sonde PH"
                    elif compteur == 2:
                        var_name, label = "sensorTin", "temperature n°1"
                    elif compteur == 3:
                        var_name, label = "sensorTout", "temperature n°2"
                    else:
                        var_name, label = None, None

                    if var_name is None:
                        logger.warning("Sonde trouvee non referencee: %s", ID_Sonde)
                        continue

                    if _should_send_to_hc3(calibree, last_sent_value[compteur], send_deltas[compteur]):
                        resp = send_HC3(var_name, str(value), etalonnage[compteur - 1])
                        last_hc3.append((var_name, resp.status, resp.value))
                        if resp.status == "OK":
                            last_sent_value[compteur] = resp.value if resp.value is not None else calibree
                        else:
                            # HC3 injoignable/en echec : la mesure sera rejouee au
                            # debut d'un prochain cycle (cf. pending_hc3_sends).
                            pending_hc3_sends.append((var_name, str(value), etalonnage[compteur - 1]))
                        valeur_locale = resp.value if resp.value is not None else calibree
                    else:
                        valeur_locale = calibree

                    if compteur == 1:
                        a = valeur_locale
                    elif compteur == 2:
                        b = valeur_locale
                    elif compteur == 3:
                        c = valeur_locale


                # --- Alerte pH hors plage sure (mesure valide mais dangereuse) ---
                _check_ph_range_alert(a, alert_enabled["ph"], ph_range_alert_state, fail_alert, ph_min, ph_max, ph_alert_var)

                # --- Alerte ecart Tin/Tout anormal (pompe en marche uniquement) ---
                # A l'arret, l'eau ne circule plus : un grand ecart est normal (pas
                # de brassage). L'anomalie n'a de sens que pompe en marche.
                pump_on = get_pump_state(pump_device_id)
                _check_delta_alert(pump_on, b, c, alert_enabled["delta"], delta_alert_state, fail_alert, delta_max_c, delta_alert_var)

                # --- Re-etalonnage de Tout (Tin reste la reference) ---
                # Automatique (nuit, pompe a l'arret, Tin stable) ou manuel
                # (variable HC3 dediee), avec garde-fou anti-correction aberrante.
                now_dt = datetime.datetime.now()
                if water_temp is not None:
                    tin_history.append((cycle_start, water_temp))
                cutoff = cycle_start - (recal_stable_min * 60.0)
                # Garde un echantillon au-dela de la fenetre : sinon l'historique
                # couvre toujours < recal_stable_min et _is_tin_stable ne peut
                # jamais etre vrai.
                while len(tin_history) > 1 and tin_history[1][0] < cutoff:
                    tin_history.popleft()

                manual_requested = bool(manual_recal_var) and _read_hc3_bool(manual_recal_var)

                if manual_requested and b is not None and c is not None:
                    applied, _manual_streak = _perform_recalibration(
                        etalonnage,
                        b,
                        c,
                        reason="MANUEL",
                        max_delta_c=recal_max_delta_c,
                        enforce_max=False,
                        heure_actuelle=heure_actuelle,
                        notable_c=recal_notable_c,
                        pump_on=pump_on,
                    )
                    if applied:
                        last_auto_recal_date = now_dt.date().isoformat()
                    if manual_recal_var:
                        send_HC3(manual_recal_var, "0", 0)
                    if applied:
                        if recal_type_var:
                            set_hc3_variable(recal_type_var, "MANUEL")
                        if cal_var_names.get(2):
                            set_hc3_variable(cal_var_names[2], "%.4f" % etalonnage[2])
                        # Recale aussi le pH sur sa cible fixe (pas de sonde de
                        # reference pour le pH).
                        if a is not None and ph_min <= a <= ph_max:
                            _perform_ph_recalibration(etalonnage, a, ph_target, heure_actuelle, reason="MANUEL")
                            if cal_var_names.get(0):
                                set_hc3_variable(cal_var_names[0], "%.4f" % etalonnage[0])
                elif (
                    recal_auto_enabled
                    and b is not None
                    and c is not None
                    and pump_on is False
                    and _in_night_window(now_dt, recal_night_start, recal_night_end)
                    and last_auto_recal_date != now_dt.date().isoformat()
                    and _is_tin_stable(tin_history, recal_stable_min * 60.0, recal_stable_c)
                ):
                    applied, notable_streak = _perform_recalibration(
                        etalonnage,
                        b,
                        c,
                        reason="AUTO",
                        max_delta_c=recal_max_delta_c,
                        enforce_max=True,
                        heure_actuelle=heure_actuelle,
                        notable_c=recal_notable_c,
                        pump_on=pump_on,
                        max_abs_offset_c=recal_max_abs_offset_c,
                    )
                    if applied:
                        last_auto_recal_date = now_dt.date().isoformat()
                        if recal_type_var:
                            set_hc3_variable(recal_type_var, "AUTO")
                        if cal_var_names.get(2):
                            set_hc3_variable(cal_var_names[2], "%.4f" % etalonnage[2])
                        # Recale aussi le pH sur sa cible fixe, lors du meme
                        # evenement nocturne (pas de sonde de reference pour le pH).
                        if a is not None and ph_min <= a <= ph_max:
                            if _perform_ph_recalibration(
                                etalonnage,
                                a,
                                ph_target,
                                heure_actuelle,
                                reason="AUTO",
                                max_abs_offset=recal_ph_max_abs_offset,
                            ) and cal_var_names.get(0):
                                set_hc3_variable(cal_var_names[0], "%.4f" % etalonnage[0])
                        if notable_streak is not None and alert_enabled["recal"]:
                            if (
                                notable_streak >= recal_notable_streak_threshold
                                and not recal_issue_active
                            ):
                                recal_issue_active = True
                                logger.error(
                                    "ALERTE: %d re-etalonnages automatiques consecutifs ont "
                                    "necessite une correction >%.2f C sur Tout : probable "
                                    "probleme materiel (sonde deplacee/hors de l'eau) plutot "
                                    "qu'une derive normale de calibrage.",
                                    notable_streak,
                                    recal_notable_c,
                                )
                                _set_recal_issue_flag(True)
                                if recal_issue_var:
                                    send_HC3(recal_issue_var, "1", 0)
                                send_hc3_push(
                                    "Alerte re-etalonnage i2c-fl",
                                    f"{notable_streak} re-etalonnages AUTO consecutifs ont necessite une "
                                    f"correction >{recal_notable_c:.2f} C sur Tout : probable probleme materiel.",
                                )
                            elif notable_streak == 0 and recal_issue_active:
                                recal_issue_active = False
                                logger.info(
                                    "Corrections de calibrage Tout revenues a une amplitude normale."
                                )
                                _set_recal_issue_flag(False)
                                if recal_issue_var:
                                    send_HC3(recal_issue_var, "0", 0)
                                send_hc3_push(
                                    "Alerte re-etalonnage i2c-fl",
                                    "Corrections de calibrage Tout revenues a une amplitude normale.",
                                )
                    elif alert_enabled["recal"] and not recal_issue_active:
                        # Refuse par un garde-fou (cf. _perform_recalibration) : contrairement
                        # a une correction appliquee mais demesuree (cas ci-dessus), ici AUCUNE
                        # correction n'a lieu, nuit apres nuit, tant qu'une intervention
                        # manuelle ne vient pas debloquer la situation. _register_recal_refusal
                        # persiste un compteur par jour calendaire (et notifie une fois par
                        # jour) ; on l'escalade ici en alerte dediee au-dela du meme seuil que
                        # les corrections notables repetees.
                        refused_streak = (_load_calibration_state() or {}).get("refused_streak", 0)
                        if refused_streak >= recal_notable_streak_threshold:
                            recal_issue_active = True
                            logger.error(
                                "ALERTE: re-etalonnage AUTOMATIQUE de Tout refuse %d jours "
                                "consecutifs par un garde-fou de securite : intervention "
                                "MANUELLE probablement necessaire.",
                                refused_streak,
                            )
                            _set_recal_issue_flag(True)
                            if recal_issue_var:
                                send_HC3(recal_issue_var, "1", 0)
                            send_hc3_push(
                                "Alerte re-etalonnage i2c-fl",
                                f"{refused_streak} nuits consecutives sans re-etalonnage "
                                "automatique reussi (refuse par un garde-fou de securite) : "
                                "verifier la sonde Tout et envisager un re-etalonnage MANUEL.",
                            )

                # --- Etat de sante publie sur HC3 (fraicheur + diagnostic) ---
                # Mis a jour a chaque changement d'etat et au minimum toutes les
                # file_interval_s secondes (heartbeat : montre cote Fibaro que
                # le systeme est vivant et si une valeur sensor* est figee).
                diags = _build_probe_diags(
                    ((1, a), (2, b), (3, c)), readings, valid_counts, samples, probe_names
                )
                status_core = "OK" if not diags else "PANNE " + "; ".join(diags)
                now_ts = time.time()
                if status_var and (
                    status_core != last_status_core
                    or (now_ts - last_status_sent_ts) >= file_interval_s
                ):
                    if set_hc3_variable(status_var, f"{heure_actuelle} {status_core}"):
                        last_status_core = status_core
                        last_status_sent_ts = now_ts

                # Ecrit dans le fichier uniquement toutes les X secondes
                should_write_file = (
                    last_file_write_ts == 0.0
                    or (now_ts - last_file_write_ts) >= file_interval_s
                )
                if should_write_file:
                    if a is not None and b is not None and c is not None:
                        delta = float(c - b)
                        contenu = f"{a:.2f} {b:.2f} {c:.2f} {delta:.2f}"
                        line = f"{heure_actuelle} {contenu} "
                    else:
                        # Mesure incomplete : conserve quand meme les valeurs des
                        # sondes valides ("N/A" pour les manquantes) et ajoute le
                        # diagnostic par sonde en panne pour faciliter le depannage.
                        def _fmt(v: Optional[float]) -> str:
                            return f"{v:.2f}" if v is not None else "N/A"

                        delta_txt = f"{(c - b):.2f}" if (b is not None and c is not None) else "N/A"
                        line = (
                            f"{heure_actuelle} {_fmt(a)} {_fmt(b)} {_fmt(c)} {delta_txt} "
                            f"MESURE_INCOMPLETE [{'; '.join(diags)}]"
                        )

                    # Ecriture via un logger rotatif : borne la taille du fichier
                    # et ne casse pas la boucle en cas de probleme disque
                    # (le module logging gere les erreurs sans lever d'exception).
                    measure_logger.info(line)
                    last_file_write_ts = now_ts

                # 3) wait remaining time to keep a 10s cadence.
                # Sommeil fractionne pour rester reactif a une demande d'arret.
                elapsed = time.time() - cycle_start
                remaining = poll_interval_s - elapsed
                while remaining > 0 and not _stop_requested:
                    time.sleep(min(0.5, remaining))
                    remaining = poll_interval_s - (time.time() - cycle_start)

            except KeyboardInterrupt:  # ctrl-c : arrete proprement le polling
                print("Continuous polling stopped")
                print_devices(device_list, device)
                logger.info("Polling stoppe (KeyboardInterrupt)")
                break

            except Exception:
                # Catch-all pour garder le process en vie et journaliser la cause
                logger.exception(
                    "Erreur dans la boucle POLL (dernieres_lectures=%r dernier_hc3=%r)",
                    last_reads[-5:],
                    last_hc3[-5:],
                )
                time.sleep(2.0)
    finally:
        if _stop_requested:
            logger.info("Polling stoppe (signal d'arret)")
        _sd_notify("STOPPING=1")
        for dev in device_list:
            try:
                dev.close()
            except Exception:
                pass
        _HC3_SESSION.close()
        logger.info("Arret i2c-FL")

if __name__ == '__main__':
    main()
