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
    try:
        import question_effacer
        lecteur = question_effacer.Suivi()
    except Exception as e:                                    # le suivi des disques ne dépend pas de cette fonction
        lecteur = None
        C.journal("« Supprimer après lecture » inactif : %r" % (e,), xbmc.LOGWARNING)
    accorder = False                                          # au démarrage et à chaque changement : une coupure en plein effacement est reprise
    while not moniteur.abortRequested():
        try:
            s = signature()
            if s != vu:
                accorder = True
                C.publier()
                vu = s
        except Exception as e:
            C.effacer()                                       # état inconnu : aucun titre n'est marqué « débranché »
            if vu != "erreur":
                C.journal("disques illisibles : %r" % (e,), xbmc.LOGWARNING)
            vu = "erreur"
        if lecteur:
            lecteur.pas()
            if accorder and not C.garde():
                try:
                    accorder = not question_effacer.A.accorder()
                except Exception as e:
                    accorder = False
                    C.journal("retrait interrompu non repris : %r" % (e,), xbmc.LOGWARNING)
        if moniteur.waitForAbort(5):
            break
    C.effacer()


if __name__ == "__main__":
    main()
