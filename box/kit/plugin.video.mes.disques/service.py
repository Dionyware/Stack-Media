# -*- coding: utf-8 -*-
"""Dit au skin quels disques sont débranchés. Relit les montages toutes les 5 s (mémoire du noyau, aucun disque réveillé) ; ne recalcule que si quelque chose a changé."""
import os

import xbmc

import commun as C
import registre as R
import systeme as S


def signature():
    def date(p):
        try:
            return os.stat(p).st_mtime_ns
        except OSError:
            return 0
    return ([m for m in S.montages() if S.sous_media(m[1])], date(S.MEDIA), date(R.DOSSIER + "/disques.json"), date(R.DOSSIER + "/etat.json"))


def main():
    moniteur, vu = xbmc.Monitor(), None
    while not moniteur.abortRequested():
        try:
            s = signature()
            if s != vu:
                C.publier()
                vu = s
        except Exception as e:
            C.effacer()                                       # état inconnu : aucun titre n'est marqué « débranché »
            if vu != "erreur":
                C.journal("disques illisibles : %r" % (e,), xbmc.LOGWARNING)
            vu = "erreur"
        if moniteur.waitForAbort(5):
            break
    C.effacer()


if __name__ == "__main__":
    main()
