# -*- coding: utf-8 -*-
"""Service : garde en place les réécritures de TMDb Helper qui renvoient les vidéos YouTube vers cet add-on.
Au démarrage puis toutes les 10 minutes : si une réécriture manque (mise à jour de TMDb Helper), elle est remise en reconnaissant le motif
d'origine (jamais le fichier entier), copie « .avant-bandes-annonces » conservée ; motif introuvable = rien modifié, une ligne au journal.
Liste des réécritures : reecritures.py (bande-annonce principale depuis le 14/12 ; « Autres vidéos » depuis 1.0.7, 27/12/2026)."""
import os
import sys

import xbmc
import xbmcaddon
import xbmcvfs

sys.path.insert(0, xbmcvfs.translatePath(xbmcaddon.Addon().getAddonInfo("path")))
import reecritures  # noqa: E402

RACINE = "special://home/addons/plugin.video.themoviedb.helper/"


def log(m):
    xbmc.log("[plugin.video.bandes.annonces] " + m, xbmc.LOGINFO)


def verifier(refus_signales):
    racine = xbmcvfs.translatePath(RACINE)
    if not os.path.isdir(racine):
        return
    poses, refus = reecritures.appliquer(racine, log=lambda m: None)
    for nom in poses:
        log("TMDb Helper : réécriture « %s » remise" % nom)
    for nom in refus:
        if nom not in refus_signales:          # une seule ligne par démarrage, pas toutes les 10 minutes
            refus_signales.add(nom)
            log("TMDb Helper : réécriture « %s » : motif introuvable (nouvelle version ?), rien modifié" % nom)
    if poses:
        log("réécritures posées : la liste « Autres vidéos » les prend tout de suite ; la bande-annonce principale au PROCHAIN REDÉMARRAGE "
            "de Kodi (le service de TMDb Helper garde ses modules en mémoire)")


if __name__ == "__main__":
    m = xbmc.Monitor()
    signales = set()
    while not m.abortRequested():
        try:
            verifier(signales)
        except Exception as e:  # noqa
            log("vérification : %s" % type(e).__name__)
        if m.waitForAbort(600):
            break
