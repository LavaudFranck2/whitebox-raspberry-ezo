#!/usr/bin/env python3
"""Redeploie i2c-fl-dashboard.lua sur une Fibaro HC3.

Necessaire car remplacer uniquement files[].content d'un Quick App existant
(export puis reimport) NE regenere PAS l'UI : viewLayout/uiView/uiCallbacks
restent perimes, copies tels quels du device source. Ce script reconstruit
ces 3 champs a partir des directives --%%u: du fichier .lua, importe un
NOUVEAU device, supprime l'ancien puis reprend son nom/emplacement (room).

ATTENTION : l'ID du device change (ancien supprime, nouveau cree). Toute
scene/LUA HC3 referencant l'ancien ID en dur doit etre mise a jour.

Usage:
    source /etc/default/i2c-fl   # fournit HC3_HOST/HC3_USERNAME/HC3_PASSWORD
    python3 deploy_quickapp.py <device_id_existant>
"""
import json
import os
import re
import sys
import time

import requests

LUA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "i2c-fl-dashboard.lua")


def _lua_table_to_json(text):
    # Convertit une table Lua simplifiee (cle=valeur, sans guillemets) en JSON.
    converted = re.sub(r'([{\[,]\s*)(\w+)=', r'\1"\2":', text)
    return json.loads(converted)


def _parse_ui_directives(lua_source):
    rows = []
    for line in lua_source.splitlines():
        line = line.strip()
        if not line.startswith("--%%u:"):
            continue
        payload = line[len("--%%u:"):]
        parsed = _lua_table_to_json(payload)
        rows.append(parsed if isinstance(parsed, list) else [parsed])
    return rows


def _build_ui(rows):
    view_rows = []
    ui_view_rows = []
    callbacks = []
    for row_id, components in enumerate(rows):
        weight = "1.0" if len(components) == 1 else "%.2f" % (1.0 / len(components))
        view_components = []
        ui_components = []
        for comp in components:
            is_button = "button" in comp
            name = comp.get("button") or comp.get("label")
            base = {
                "name": name,
                "text": comp.get("text", ""),
                "type": "button" if is_button else "label",
                "visible": True,
                "style": {"weight": weight},
            }
            view_components.append(dict(base))
            ui_comp = dict(base)
            if is_button:
                # Generique pour tous les boutons : le vrai routage se fait via
                # initialProperties.uiCallbacks, pas via eventBinding.
                ui_comp["eventBinding"] = {
                    event_type: [
                        {"params": {"actionName": "UIAction", "args": [event_type, name]}, "type": "deviceAction"}
                    ]
                    for event_type in ("onLongPressDown", "onLongPressReleased", "onReleased")
                }
            ui_components.append(ui_comp)
            if comp.get("onReleased"):
                callbacks.append({"callback": comp["onReleased"], "eventType": "onReleased", "name": name})

        row = {"components": None, "id": row_id, "style": {"dynamic": False}, "type": "vertical"}
        view_rows.append({**row, "components": view_components})
        ui_view_rows.append({**row, "components": ui_components})
    return view_rows, ui_view_rows, callbacks


def deploy(device_id):
    host = os.environ["HC3_HOST"]
    auth = (os.environ["HC3_USERNAME"], os.environ["HC3_PASSWORD"])
    base = "http://%s/api" % host

    with open(LUA_PATH, "rb") as f:
        lua_source = f.read().decode("utf-8", errors="replace")
    view_rows, ui_view_rows, callbacks = _build_ui(_parse_ui_directives(lua_source))

    old_device = requests.get("%s/devices/%s" % (base, device_id), auth=auth, timeout=10).json()
    name, room_id = old_device.get("name"), old_device.get("roomID")

    resp = requests.get("%s/quickApp/export/%s" % (base, device_id), auth=auth, timeout=15)
    resp.raise_for_status()
    # HC3 sert cet export en Latin-1 (pas UTF-8, malgre le Content-Type JSON) :
    # decoder en utf-8 corromprait tout caractere non-ASCII deja stocke (ex: °).
    fqa = json.loads(resp.content.decode("latin-1"))

    for entry in fqa.get("files", []):
        if entry.get("name") == "main":
            entry["content"] = lua_source

    props = fqa.setdefault("initialProperties", {})
    props["viewLayout"] = {
        "$jason": {
            "body": {
                "header": {"style": {"height": "0"}, "title": "quickApp_device_new"},
                "sections": {"items": view_rows},
            }
        }
    }
    props["uiView"] = ui_view_rows
    props["uiCallbacks"] = callbacks

    before_ids = {d["id"] for d in requests.get("%s/devices" % base, auth=auth, timeout=15).json()}

    resp = requests.post(
        "%s/quickApp/import" % base,
        auth=auth,
        files={"file": ("dashboard.fqa", json.dumps(fqa), "application/json")},
        timeout=30,
    )
    print("import status:", resp.status_code, resp.text[:300])
    resp.raise_for_status()

    time.sleep(2)
    after = requests.get("%s/devices" % base, auth=auth, timeout=15).json()
    new_ids = sorted(d["id"] for d in after if d["id"] not in before_ids)
    if not new_ids:
        print("ERREUR: aucun nouveau device detecte apres import", file=sys.stderr)
        sys.exit(1)
    print("nouveaux devices crees:", new_ids)

    new_id = new_ids[0]
    for dup_id in new_ids[1:]:
        print("suppression doublon", dup_id)
        requests.delete("%s/devices/%s" % (base, dup_id), auth=auth, timeout=10)

    requests.delete("%s/devices/%s" % (base, device_id), auth=auth, timeout=10)
    requests.put("%s/devices/%s" % (base, new_id), auth=auth, json={"name": name, "roomID": room_id}, timeout=10)

    print("OK: device %s -> %s (name=%r room=%r)" % (device_id, new_id, name, room_id))
    print("Pensez a cliquer 'Restart Quick App' depuis l'UI HC3 (le refresh() automatique ne se declenche pas toujours apres import via API).")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: deploy_quickapp.py <device_id_existant>", file=sys.stderr)
        sys.exit(2)
    deploy(int(sys.argv[1]))
