_this code has been forked from https://github.com/AtlasScientific/Raspberry-Pi-sample-code and is maintained here separately, optimised for Whitebox carrier boards_ 

This is example code for Whitebox carrier boards for the Raspberry Pi platform to be used with Atlas Scientific EZO devices and third-party devices. This code is compatible with Whitebox T3 and Whitebox T5.

Full hardware documentation, quickstart guide 
- for the Whitebox Tentacle T3 for Raspberry Pi: here https://www.whiteboxes.ch/docs/tentacle/t3
- for the Whitebox Tentacle T5 for Raspberry Pi: here https://www.whiteboxes.ch/docs/tentacle/t5

# Preparing the Raspberry Pi #
### Install the latest Raspberry Pi OS
Follow the instructions on this page to get Raspberry Pi OS running
https://www.raspberrypi.org/downloads/raspberry-pi-os/

# Download sample code.
    
    cd ~
    git clone https://github.com/whitebox-labs/whitebox-raspberry-ezo.git


# I2C MODE #

### Enable I2C bus on the Raspberry Pi ###

Enable I2C bus on the Raspberry Pi by following this:

https://learn.adafruit.com/adafruits-raspberry-pi-lesson-4-gpio-setup/configuring-i2c

You can confirm that the setup worked and sensors are present with the `sudo i2cdetect -y 1` command.

### Test Sensor ###
    
Run the sample code below:
    
    cd ~/Raspberry-Pi-sample-code
    sudo python i2c.py

When the code starts up a list of commands will be shown.

For more details on the commands & responses, please refer to the Datasheets of the Atlas Scientific Sensors.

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
| `I2C_FL_FAIL_ALERT` | cycles sans mesure valide avant alerte | 3 |
| `HC3_ALERT_VAR` | variable HC3 mise à 1/0 en alerte | — (logs seuls) |
| `I2C_FL_CAL_PH` | offset d'étalonnage pH | -3.551 |
| `I2C_FL_CAL_TIN` | offset d'étalonnage Tin | -1.82 |
| `I2C_FL_CAL_TOUT` | offset d'étalonnage Tout | 1.03 |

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

