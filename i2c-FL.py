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
- /root/OutputTinTout.txt : mesures (une ligne toutes les X minutes)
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
- I2C_FL_CAL_PH, I2C_FL_CAL_TIN, I2C_FL_CAL_TOUT : offsets d'étalonnage
  (optionnels ; défauts: -3.551 / -1.82 / 1.03)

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
        print(f"Erreur: valeur non numerique pour {variable_id}: {nouvelle_valeur!r}")
        return HC3Result("ECHEC", None)

    nouvelle_valeur2 = float(valeur) + offset
    donnees = {"value": str(nouvelle_valeur2)}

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
        print(msg)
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
            print(f"Erreur reseau HC3 ({variable_id}) tentative {attempt}/{attempts}: {exc}")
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

        print("Erreur lors de la mise à jour de la variable globale:", response.text)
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

    logger.info(
        "Polling configure interval=%ss ezo_wait=%ss file_interval=%ss samples=%d fail_alert=%d",
        poll_interval_s,
        ezo_wait_s,
        file_interval_s,
        samples,
        fail_alert,
    )
    if poll_interval_s < ezo_wait_s:
        print(
            "Polling time is shorter than timeout, setting polling time to %0.2f" % ezo_wait_s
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

    # Signale a systemd que le service est pret (Type=notify).
    _sd_notify("READY=1")

    try:
        while not _stop_requested:
            print("-------press ctrl-c to stop the polling")
            try:
                cycle_start = time.time()
                # Ping watchdog systemd : preuve que la boucle tourne (evite un
                # blocage silencieux sur une lecture I2C figee).
                _sd_notify("WATCHDOG=1")
                last_reads = []
                last_hc3 = []

                heure_actuelle = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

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
                    else:
                        if alert_active[compteur]:
                            logger.info(
                                "Sonde %s de nouveau operationnelle apres %d cycles",
                                probe_names[compteur],
                                fail_streak[compteur],
                            )
                            if alert_var:
                                send_HC3(alert_var, "0", 0)
                        fail_streak[compteur] = 0
                        alert_active[compteur] = False


                # --- Etape 3 : envoi vers la HC3 dans l'ordre PH -> Tin -> Tout ---
                a = None
                b = None
                c = None
                for compteur in sorted(readings):
                    ID_Sonde, ChaineLue, ok, raw, value = readings[compteur]
                    print("\n")
                    print(raw, "\n\t-----> Voici la mesure de la sonde '%s'" % ID_Sonde)
                    if not ok or value is None:
                        print("\t-----> Lecture invalide, envoi HC3 ignore")
                        logger.warning(
                            "Lecture invalide compteur=%s sonde=%s raw=%r",
                            compteur,
                            ID_Sonde,
                            ChaineLue,
                        )
                        continue

                    print("\t-----> Valeur: %s" % value)

                    if compteur == 1:
                        print("\t-----> Transmission de la mesure de la sonde PH a la FIBARO HC3")
                        resp = send_HC3("sensorPH", str(value), etalonnage[compteur - 1])
                        last_hc3.append(("sensorPH", resp.status, resp.value))
                        if resp.value is not None:
                            print("\t-----> Etat du transfert de %f : %s" % (resp.value, resp.status))
                        else:
                            print("\t-----> Etat du transfert: %s" % resp.status)
                        a = resp.value
                    elif compteur == 2:
                        print(
                            "\t-----> Transmission de la mesure de la temperature n°1 a la FIBARO HC3"
                        )
                        resp = send_HC3("sensorTin", str(value), etalonnage[compteur - 1])
                        last_hc3.append(("sensorTin", resp.status, resp.value))
                        if resp.value is not None:
                            print("\t-----> Etat du transfert de %f : %s" % (resp.value, resp.status))
                        else:
                            print("\t-----> Etat du transfert: %s" % resp.status)
                        b = resp.value
                    elif compteur == 3:
                        print(
                            "\t-----> Transmission de la mesure de la temperature n°2 a la FIBARO HC3"
                        )
                        resp = send_HC3("sensorTout", str(value), etalonnage[compteur - 1])
                        last_hc3.append(("sensorTout", resp.status, resp.value))
                        if resp.value is not None:
                            print("\t-----> Etat du transfert de %f : %s" % (resp.value, resp.status))
                        else:
                            print("\t-----> Etat du transfert: %s" % resp.status)
                        c = resp.value
                    else:
                        print("\t-----> Sonde trouvee non referencee '%s' !?!" % ID_Sonde)

                # Ecrit dans le fichier uniquement toutes les X secondes
                now_ts = time.time()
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
                        line = f"{heure_actuelle} MESURE_INCOMPLETE"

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
