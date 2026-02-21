# Déploiement systemd (Raspberry Pi)

Ces fichiers permettent de lancer `i2c-FL.py` en tant que service systemd.

## Installation

1. Copier le service :

   `sudo cp deploy/systemd/i2c-fl.service /etc/systemd/system/i2c-fl.service`

2. Copier l'environnement (⚠️ contient des secrets) :

   `sudo cp deploy/systemd/i2c-fl.env.example /etc/default/i2c-fl`

3. Éditer `/etc/default/i2c-fl` et renseigner `HC2_HOST`, `HC2_USERNAME`, `HC2_PASSWORD`.

4. Protéger le fichier :

   `sudo chmod 600 /etc/default/i2c-fl`

5. Activer et démarrer :

   `sudo systemctl daemon-reload`

   `sudo systemctl enable --now i2c-fl.service`

## Diagnostic

- Statut : `systemctl status i2c-fl.service`
- Logs live : `journalctl -u i2c-fl.service -f`
- Logs appli (rotation) : `/root/i2c-FL.log`
- Mesures (1 ligne / X minutes) : `/root/OutputTinTout.txt`

## Notes

- Le script lit ses paramètres via variables d'environnement.
- Ne versionne jamais le vrai `/etc/default/i2c-fl` (secrets). Utilise un fichier d'exemple.
