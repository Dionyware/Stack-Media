# -*- coding: utf-8 -*-
"""Disques connus : uniquement ceux du service usb-bibliotheque (disques.json par UUID, etat.json par nom), lus et jamais écrits."""
import json
import os
import subprocess

import systeme as S

DOSSIER = "/storage/.config/usb-bibliotheque"
PLACES = 6                              # disques nommés dans le skin ; au-delà : « Débranché » sans nom


def _lire(nom):
    try:
        with open(os.path.join(DOSSIER, nom), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def connus():
    """{nom: {uuid, ...}}. Un disque refusé, ou dont la question est restée sans réponse, n'a rien dans la bibliothèque : il n'est pas « connu »."""
    d = _lire("disques.json")
    if not isinstance(d.get("volumes"), dict):
        d = _lire("disques.json.bak")
    out = {}
    for uuid, v in (d.get("volumes") or {}).items():
        if isinstance(v, dict) and v.get("label") and v.get("statut") in ("connu", "choix"):
            out.setdefault(v["label"], set()).add(uuid)
    for nom in list(d.get("a_adopter") or []) + list(_lire("etat.json")):
        out.setdefault(nom, set())
    return {n: u for n, u in out.items() if not n.startswith(".")}      # dossiers d'essai cachés


def copies(uuid):
    """Ce volume est-il autorisé à recevoir les copies de la station ? Le choix est écrit par usb-bibliotheque.py, jamais ici."""
    for nom in ("disques.json", "disques.json.bak"):
        v = _lire(nom).get("volumes")
        if isinstance(v, dict):
            f = next((x for k, x in v.items() if uuid and k.casefold() == uuid.casefold()), None)
            return isinstance(f, dict) and f.get("copies") is True
    return False


def regler_copies(uuid, oui):
    """Demande au service d'écrire le choix. -> '' si c'est fait, sinon la raison."""
    try:
        r = subprocess.run(["python3", "-B", os.path.join(DOSSIER, "usb-bibliotheque.py"), "copies", uuid, "oui" if oui else "non"], capture_output=True, text=True, timeout=90)
        d = json.loads(r.stdout.splitlines()[-1])
        return "" if d["fait"] is True else str(d["raison"])
    except (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError):
        return "le service des disques de la box n'a pas répondu, ou est trop ancien"


def debranches(presents=None):
    """Noms des disques connus qui ne sont pas là. Un volume monté sous un autre nom n'est pas débranché."""
    p = S.presents() if presents is None else presents
    la = set(p.values()) - {""}
    return sorted(n for n, u in connus().items() if n not in p and not (u & la))


def nom_du_fichier(chemin):
    """Nom du disque absent qui porte ce fichier, '' s'il est branché ou si le fichier est ailleurs."""
    if not chemin.startswith(S.MEDIA + "/"):
        return ""
    nom = chemin[len(S.MEDIA) + 1:].split("/")[0]
    return "" if nom in S.presents() else nom


# Idée de tell() (Moonlight 4.1.1, lum/disks.py), réécrite : le skin reconnaît un disque absent par ceux qui sont LÀ, donc sans plafond d'absents
def proprietes():
    """Propriétés pour le skin (patch-disque-absent.py). '-' ne commence aucun chemin."""
    p = S.presents()
    la, loin = sorted(p), debranches(p)[:PLACES]
    out = {"Suivi": "1" if len(la) <= PLACES else ""}                   # plus de disques branchés que de places : ne rien signaler à tort
    for i in range(PLACES):
        out["Present%d" % (i + 1)] = "%s/%s/" % (S.MEDIA, la[i]) if i < len(la) else "-"
        out["Absent%d" % (i + 1)] = "%s/%s/" % (S.MEDIA, loin[i]) if i < len(loin) else "-"
        out["Nom%d" % (i + 1)] = loin[i] if i < len(loin) else ""
    return out
