#!/usr/bin/env python3

"""i2c-FL.py

But
---
Ce script interroge des modules Atlas Scientific EZO en I2C (pH + températures),
envoie les mesures vers une Fibaro HC2 (variables globales) et journalise.

Cadences
--------
- Mesure + envoi HC2 : toutes les `I2C_FL_INTERVAL_S` secondes (défaut: 10s)
- Écriture du fichier : toutes les `I2C_FL_FILE_INTERVAL_S` secondes (défaut: 600s)

Fichiers
--------
- /root/OutputTinTout.txt : mesures (une ligne toutes les X minutes)
- /root/i2c-FL.log : logs applicatifs (rotation)

Variables d'environnement (via /etc/default/i2c-fl en systemd)
-----------------------------------------------------------
- HC2_HOST, HC2_USERNAME, HC2_PASSWORD : accès à la Fibaro HC2
- I2C_FL_INTERVAL_S : intervalle mesure/envoi HC2 (secondes)
- I2C_FL_FILE_INTERVAL_S : intervalle écriture fichier (secondes)
- I2C_FL_EZO_WAIT_S : temps d'attente conversion EZO (secondes, optionnel)

Note
----
Le script est conçu pour tourner en service systemd (redémarrage auto,
logs consultables via `journalctl -u i2c-fl.service -f`).
"""

import logging
import logging.handlers
import os
import re
import sys
import time
import datetime
from typing import Optional, Tuple

import requests

from AtlasI2C import (
	 AtlasI2C
)

_FLOAT_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")


logger = logging.getLogger("i2c-fl")
_missing_env_logged = set()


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


def send_HC2(variable_id, nouvelle_valeur, offset):
    # print("-------------------------------------------------")

    Etat_transfert = "ECHEC"

    # Informations d'authentification pour Fibaro HC2
    # (variables d'environnement obligatoires, plus de valeurs "en dur" dans le code)
    username = os.getenv("HC2_USERNAME")
    password = os.getenv("HC2_PASSWORD")

    # ID de la variable globale à mettre à jour
    # variable_id = "sensorTin"

    # Nouvelle valeur de la variable globale
    # nouvelle_valeur3 = "14"

    # Adresse/Hôte de votre Fibaro HC2
    adresse_ip = os.getenv("HC2_HOST")

    # URL de l'API Fibaro HC2 pour mettre à jour la variable globale
    url = f"http://{adresse_ip}/api/globalVariables/{variable_id}"

    # Données de la requête avec la nouvelle valeur de la variable globale
    valeur = _extract_float(str(nouvelle_valeur))
    if valeur is None:
        print(f"Erreur: valeur non numerique pour {variable_id}: {nouvelle_valeur!r}")
        return ["ECHEC", None]

    nouvelle_valeur2 = float(valeur) + offset
    nouvelle_valeur3 = str(nouvelle_valeur2)
    donnees = {"value": nouvelle_valeur3 }

    # Vérifie la configuration HC2 (évite spam: log une fois par variable manquante)
    missing = []
    if not adresse_ip:
        missing.append("HC2_HOST")
    if not username:
        missing.append("HC2_USERNAME")
    if not password:
        missing.append("HC2_PASSWORD")
    if missing:
        msg = f"Configuration HC2 manquante: {', '.join(missing)} (voir /etc/default/i2c-fl)"
        print(msg)
        for name in missing:
            if name not in _missing_env_logged:
                logger.error("%s", msg)
                _missing_env_logged.add(name)
        return ["ECHEC", nouvelle_valeur2]

    # Envoi de la requête PUT pour mettre à jour la variable globale.
    # Timeout pour éviter un blocage si la HC2 ou le réseau ne répond pas.
    try:
        response = requests.put(
            url,
            auth=(username, password),
            json=donnees,
            timeout=(3.0, 5.0),
        )
    except requests.RequestException as exc:
        print(f"Erreur reseau HC2 ({variable_id}): {exc}")
        logger.warning("Erreur reseau HC2 (%s): %s", variable_id, exc)
        return ["ECHEC", nouvelle_valeur2]

    # Vérification de la réponse
    if response.status_code == 200:
        # print("La variable globale a été mise à jour avec succès.")
        Etat_transfert = "OK"
    else:
        print("Erreur lors de la mise à jour de la variable globale:", response.text)
        logger.warning(
            "HC2 status=%s variable=%s body=%s",
            response.status_code,
            variable_id,
            (response.text or "")[:500],
        )
        Etat_transfert = "ECHEC"

    # print("-------------------------------------------------")
    return [Etat_transfert, nouvelle_valeur2]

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
                    response = device.query("name,?").split(",")[1]
                    device_list.append(AtlasI2C(address=i, moduletype=moduletype, name=response))
        return device_list
    finally:
        device.close()

def print_help_text():
    print('''
>> Atlas Scientific I2C sample code
>> Any commands entered are passed to the default target device via I2C except:
  - Help
      brings up this menu
  - List
      lists the available I2C circuits.
      the --> indicates the target device that will receive individual commands
  - xxx:[command]
      sends the command to the device at I2C address xxx
      and sets future communications to that address
      Ex: "102:status" will send the command status to address 102
  - all:[command]
      sends the command to all devices
  - Poll[,x.xx]
      command continuously polls all devices
      the optional argument [,x.xx] lets you set a polling time
      where x.xx is greater than the minimum %0.2f second timeout.
      by default it will poll every %0.2f seconds
>> Pressing ctrl-c will stop the polling
    ''' % (AtlasI2C.LONG_TIMEOUT, AtlasI2C.LONG_TIMEOUT))

def main():

    _setup_logging()
    _install_excepthook()
    logger.info("Demarrage i2c-FL")

    device_list = get_devices()

    # ------------------------------------
    etalonnage    = [0., 0., 0.]
    etalonnage[0] = 5.55 - 11.07
    etalonnage[1] = -1.72
    etalonnage[2] = -0.49
    # ------------------------------------

    if len(device_list) == 0:
        print ("No EZO devices found")
        exit()

    device = device_list[0]

    print_help_text()

    print_devices(device_list, device)

    real_raw_input = vars(__builtins__).get('raw_input', input)

    try:
        while True:

            ##user_cmd = real_raw_input(">> Enter command: ")
            user_cmd = "POLL"

        # show all the available devices
            if user_cmd.upper().strip().startswith("LIST"):
                print_devices(device_list, device)

        # print the help text
            # print the help text
            elif user_cmd.upper().startswith("HELP"):
                print_help_text()

        # continuous polling command automatically polls the board
            # continuous polling command automatically polls the board
            elif user_cmd.upper().strip().startswith("POLL"):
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

                logger.info(
                    "Polling configure interval=%ss ezo_wait=%ss file_interval=%ss",
                    poll_interval_s,
                    ezo_wait_s,
                    file_interval_s,
                )
                if poll_interval_s < ezo_wait_s:
                    print(
                        "Polling time is shorter than timeout, setting polling time to %0.2f" % ezo_wait_s
                    )
                    poll_interval_s = ezo_wait_s

                try:
                    last_file_write_ts = 0.0
                    while True:
                        print("-------press ctrl-c to stop the polling")

                        cycle_start = time.time()
                        last_reads = []
                        last_hc2 = []

                        # 1) trigger measurement on all devices
                        for dev in device_list:
                            dev.write("R")

                        # 2) wait for EZO conversion
                        time.sleep(ezo_wait_s)

                        compteur = 0
                        a = None
                        b = None
                        c = None

                        heure_actuelle = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        for dev in device_list:
                            print("\n")
                            compteur += 1
                            ID_Sonde = str(dev.get_device_info())
                            ChaineLue = dev.read()

                            last_reads.append((compteur, ID_Sonde, ChaineLue))

                            ok, raw, value = _parse_ezo_reading_line(ChaineLue)
                            print(raw, "\n\t-----> Voici la mesure de la sonde '%s'" % ID_Sonde)
                            if not ok or value is None:
                                print("\t-----> Lecture invalide, envoi HC2 ignore")
                                logger.warning(
                                    "Lecture invalide compteur=%s sonde=%s raw=%r",
                                    compteur,
                                    ID_Sonde,
                                    ChaineLue,
                                )
                                continue

                            print("\t-----> Valeur: %s" % value)

                            if compteur == 1:
                                print("\t-----> Transmission de la mesure de la sonde PH a la FIBARO HC2")
                                resp = send_HC2("sensorPH", str(value), etalonnage[compteur - 1])
                                last_hc2.append(("sensorPH", resp[0], resp[1]))
                                if resp[1] is not None:
                                    print("\t-----> Etat du transfert de %f : %s" % (resp[1], resp[0]))
                                else:
                                    print("\t-----> Etat du transfert: %s" % resp[0])
                                a = resp[1]
                            elif compteur == 2:
                                print(
                                    "\t-----> Transmission de la mesure de la temperature n°1 a la FIBARO HC2"
                                )
                                resp = send_HC2("sensorTin", str(value), etalonnage[compteur - 1])
                                last_hc2.append(("sensorTin", resp[0], resp[1]))
                                if resp[1] is not None:
                                    print("\t-----> Etat du transfert de %f : %s" % (resp[1], resp[0]))
                                else:
                                    print("\t-----> Etat du transfert: %s" % resp[0])
                                b = resp[1]
                            elif compteur == 3:
                                print(
                                    "\t-----> Transmission de la mesure de la temperature n°2 a la FIBARO HC2"
                                )
                                resp = send_HC2("sensorTout", str(value), etalonnage[compteur - 1])
                                last_hc2.append(("sensorTout", resp[0], resp[1]))
                                if resp[1] is not None:
                                    print("\t-----> Etat du transfert de %f : %s" % (resp[1], resp[0]))
                                else:
                                    print("\t-----> Etat du transfert: %s" % resp[0])
                                c = resp[1]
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
                                line = f"{heure_actuelle} {contenu} \n"
                            else:
                                line = f"{heure_actuelle} MESURE_INCOMPLETE\n"

                            with open("/root/OutputTinTout.txt", "a") as fichier:
                                fichier.write(line)
                            last_file_write_ts = now_ts

                        # 3) wait remaining time to keep a 10s cadence
                        elapsed = time.time() - cycle_start
                        remaining = poll_interval_s - elapsed
                        if remaining > 0:
                            time.sleep(remaining)

                except Exception:
                    # Catch-all to keep process alive and log root cause
                    logger.exception(
                        "Erreur dans la boucle POLL (dernieres_lectures=%r dernier_hc2=%r)",
                        last_reads[-5:],
                        last_hc2[-5:],
                    )
                    time.sleep(2.0)

                except KeyboardInterrupt:  # catches the ctrl-c command, which breaks the loop above
                    print("Continuous polling stopped")
                    print_devices(device_list, device)
                    logger.info("Polling stoppe (KeyboardInterrupt)")

        # send a command to all the available devices
            # send a command to all the available devices
            elif user_cmd.upper().strip().startswith("ALL:"):
                cmd_list = user_cmd.split(":")
                for dev in device_list:
                    dev.write(cmd_list[1])

                # figure out how long to wait before reading the response
                timeout = device_list[0].get_command_timeout(cmd_list[1].strip())
                # if we dont have a timeout, dont try to read, since it means we issued a sleep command
                if timeout:
                    time.sleep(timeout)
                    for dev in device_list:
                        print(dev.read())

        # if not a special keyword, see if we change the address, and communicate with that device
            # if not a special keyword, see if we change the address, and communicate with that device
            else:
                try:
                    cmd_list = user_cmd.split(":")
                    if len(cmd_list) > 1:
                        addr = cmd_list[0]

                        # go through the devices to figure out if its available
                        # and swith to it if it is
                        switched = False
                        for i in device_list:
                            if i.address == int(addr):
                                device = i
                                switched = True
                        if switched:
                            print(device.query(cmd_list[1]))
                        else:
                            print("No device found at address " + addr)
                    else:
                        # if no address change, just send the command to the device
                        print(device.query(user_cmd))
                except IOError:
                    print(
                        "Query failed \n - Address may be invalid, use list command to see available addresses"
                    )
    finally:
        for dev in device_list:
            try:
                dev.close()
            except Exception:
                pass
        logger.info("Arret i2c-FL")

if __name__ == '__main__':
    main()
