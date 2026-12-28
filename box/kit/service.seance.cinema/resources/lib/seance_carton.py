# -*- coding: utf-8 -*-
"""Carton de séance (27/12/2026) : heure de fin et compte à rebours, AVANT la première image. OK = commencer tout de suite ; Retour = annuler
(rien n'est lancé, la séance de la semaine reste à voir). Si la fenêtre ne peut pas s'afficher, la séance part comme avant."""
import math
import os
import threading
import time

import xbmc
import xbmcgui

from seance_commun import PROP, log

DOSSIER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
COMMENCER, ANNULER, OCCUPE = "commencer", "annuler", "occupe"
A_OK, A_ANNULER = (7, 79), (92, 10, 13)          # OK, lecture ; Retour, menu précédent, Stop
REBOND = 0.7                                      # s : un double appui sur « Lecture » ne saute pas le carton


class Carton(xbmcgui.WindowXMLDialog):
    resultat = None
    duree = 8
    debut = None
    video_avant = False
    fil = None

    def onInit(self):
        if self.debut is not None:
            return
        self.debut = time.monotonic()
        try:
            self.setFocusId(10)
        except Exception:
            pass
        self.fil = threading.Thread(target=self.decompter)
        self.fil.start()

    def finir(self, r):
        if self.resultat is None:
            self.resultat = r
            self.close()

    def onClick(self, cid):
        if cid == 10:
            self.commencer()

    def onAction(self, action):
        a = action.getId()
        if a in A_ANNULER:
            self.finir(ANNULER)
        elif a in A_OK:
            self.commencer()

    def commencer(self):
        if self.debut is not None and time.monotonic() - self.debut >= REBOND:
            self.finir(COMMENCER)

    def decompter(self):
        mon = xbmc.Monitor()
        try:
            while self.resultat is None:
                reste = self.duree - (time.monotonic() - self.debut)
                if reste <= 0:
                    return self.finir(COMMENCER)
                if not self.video_avant and xbmc.getCondVisibility("Player.HasVideo"):   # lecture lancée d'ailleurs (téléphone) : elle passe avant
                    return self.finir(OCCUPE)
                self.setProperty("Reste", "Début dans %d s" % math.ceil(reste))
                self.getControl(20).setPercent(100.0 * reste / self.duree)
                if mon.waitForAbort(0.2):
                    return self.finir(ANNULER)
        except Exception as e:                                    # jamais de carton bloqué à l'écran
            log("carton : %s" % e, xbmc.LOGWARNING)
            self.finir(COMMENCER)


def deja_ouvert():
    try:
        return time.time() - float(xbmcgui.Window(10000).getProperty(PROP + "Carton") or 0) < 30
    except ValueError:
        return False


def demander(titre, fin, detail, fond="", duree=8):
    """-> COMMENCER, ANNULER ou OCCUPE."""
    w = xbmcgui.Window(10000)
    w.setProperty(PROP + "Carton", str(time.time()))
    try:
        c = Carton("seance-carton.xml", DOSSIER, "default", "1080i")
        c.duree = max(3, min(20, int(duree)))
        for k, v in (("Titre", titre), ("Fin", fin), ("Detail", detail), ("Fond", fond), ("Reste", "Début dans %d s" % c.duree)):
            c.setProperty(k, v or "")
        c.video_avant = xbmc.getCondVisibility("Player.HasVideo")
        ouvert = time.monotonic()
        c.doModal()
        if c.resultat is None:                                    # fenêtre fermée par Kodi : aussitôt = incident, la séance part ; sinon (accueil, arrêt) rien
            c.resultat = COMMENCER if time.monotonic() - ouvert < 1 else ANNULER
        if c.fil:
            c.fil.join(2)
        return c.resultat
    except Exception as e:
        log("carton impossible (%s) : la séance commence sans lui" % e, xbmc.LOGWARNING)
        return COMMENCER
    finally:
        w.clearProperty(PROP + "Carton")
