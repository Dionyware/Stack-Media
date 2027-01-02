# -*- coding: utf-8 -*-
"""Côté Kodi de « Supprimer après lecture » : repère une vidéo lue jusqu'au bout, pose la question. Toutes les décisions sont dans apres_lecture.py."""
import time

import xbmc
import xbmcgui

import apres_lecture as A
import commun as C

DELAI = 30                              # secondes ; fenêtre fermée seule = Garder
FIN = 0.9                               # part du film réellement vue : un disque arraché peut aussi faire dire « fini » à Kodi


class Suivi(xbmc.Player):
    def __init__(self):
        super().__init__()
        self.fichier, self.vu, self.fini = "", 0.0, ""

    def onAVStarted(self):
        self.vu, self.fini = 0.0, ""    # une autre vidéo démarre : la question de la précédente n'a plus lieu d'être
        try:
            self.fichier = self.getPlayingFile()
        except RuntimeError:
            self.fichier = ""

    def onPlayBackStopped(self):
        self.fichier, self.fini = "", ""

    def onPlayBackError(self):
        self.fichier, self.fini = "", ""

    def onPlayBackEnded(self):
        self.fini, self.fichier = self.fichier if self.vu >= FIN else "", ""

    def pas(self):
        """Appelé par le service toutes les 5 s."""
        try:
            if self.isPlaying():
                total = self.getTotalTime()
                self.vu = self.getTime() / total if total > 0 else 0.0
            elif self.fini:
                fichier, self.fini = self.fini, ""
                demander(fichier)
        except Exception as e:
            C.journal("après lecture : %r" % (e,), xbmc.LOGWARNING)


def demander(fichier):
    """-> Vrai si le fichier a été effacé ou si l'on a essayé ; Faux : gardé."""
    if C.garde():
        return False
    copie, raison = A.proposer(fichier, True, C.enfant())
    if not copie:
        C.journal("après lecture : pas de question (%s)" % raison)
        return False
    debut = time.monotonic()
    oui = xbmcgui.Dialog().yesno("Supprimer après lecture ?", "Supprimer « %s » du disque « %s » ? La copie de la station reste." % (A.titre(copie), copie["nom_disque"]),
                                 nolabel="Garder", yeslabel="Supprimer", autoclose=DELAI * 1000, defaultbutton=xbmcgui.DLG_YESNO_NO_BTN)
    if oui is not True or time.monotonic() - debut >= DELAI - 0.5:      # une fermeture automatique ne vaut jamais « oui »
        return False
    if C.garde():
        xbmcgui.Dialog().ok("Supprimer après lecture", "Rien n'est effacé : une lecture, une analyse ou une copie est en cours.")
        return False
    phrase = A.supprimer(fichier, copie, C.enfant())
    C.journal("après lecture : " + phrase)
    xbmcgui.Dialog().ok("Supprimer après lecture", phrase)
    return True
