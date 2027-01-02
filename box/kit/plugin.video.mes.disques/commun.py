# -*- coding: utf-8 -*-
"""Ce que main.py et service.py partagent côté Kodi."""
import json

import xbmc
import xbmcgui

import apres_lecture as A
import registre as R

PREFIXE = "MesDisques."


def journal(texte, niveau=xbmc.LOGINFO):
    xbmc.log("[plugin.video.mes.disques] " + texte, niveau)


def rpc(m, **p):
    """Résultat, ou exception : une réponse illisible n'est jamais prise pour « rien »."""
    return json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": m, "params": p})))["result"]


def enfant():
    nom = xbmc.getInfoLabel("System.ProfileName").lower()
    return "enfant" in nom or "kids" in nom or xbmcgui.Window(10000).getProperty("QuiRegarde.Enfant") == "1"


def garde():
    """'' si rien n'empêche une éjection, sinon 'lecture' (pause comprise), 'analyse' ou 'copie' (la station écrit sur un disque). Kodi muet = lecture."""
    try:
        if rpc("Player.GetActivePlayers") != [] or xbmc.Player().isPlaying() or xbmc.getCondVisibility("Player.HasMedia"):
            return "lecture"
    except Exception as e:
        journal("lecteur illisible : %r" % (e,), xbmc.LOGWARNING)
        return "lecture"
    if any(xbmc.getCondVisibility("Library." + c) for c in ("IsScanning", "IsScanningVideo", "IsScanningMusic")):
        return "analyse"
    return "copie" if A.copie_en_cours() else ""


def effacer():
    f = xbmcgui.Window(10000)
    f.clearProperty(PREFIXE + "Suivi")


def publier():
    """« Suivi » est coupé pendant la mise à jour et remis en dernier : le skin ne voit jamais un état à moitié écrit."""
    f = xbmcgui.Window(10000)
    f.clearProperty(PREFIXE + "Suivi")
    p = R.proprietes()
    suivi = p.pop("Suivi")
    for k, v in p.items():
        f.setProperty(PREFIXE + k, v)
    if suivi:
        f.setProperty(PREFIXE + "Suivi", suivi)
