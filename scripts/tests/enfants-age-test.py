#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lot-page-3 (28/12/2026) : l'âge d'un film absent de la médiathèque vient de Radarr quand Ombi n'en donne pas. Hors ligne, sans service."""
import os, sys
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
import portail as P

ko = n = 0
base, appels = {}, []


class Dispo:
    fiche = {}

    @staticmethod
    def lire(t, cle, ttl):
        return base.get(cle)

    @staticmethod
    def ecrire(t, cle, v):
        base[cle] = v

    @classmethod
    def ombi(cls, chemin):
        if cls.fiche is None:
            raise OSError("muet")
        return cls.fiche


def v(nom, bon):
    global ko, n
    n += 1
    ko += not bon
    print("%s %s" % ("ok   " if bon else "ÉCHEC", nom))


def radarr(rep):
    def f(genre, chemin):
        appels.append(chemin)
        if rep is None:
            raise OSError("muet")
        return {"certification": rep}
    P.CTX.update(dispo=Dispo, arr=f)


def passe(rep, tmdb):
    radarr(rep)
    try:
        return P.certif_ok_enfants(P.certif_film(tmdb))
    except Exception:
        return False


for i, (c, bon) in enumerate((("TP", True), ("U", True), ("10", True), ("12", True), ("16", False), ("18", False), ("PG", True), ("PG-13", True), ("G", True),
                              ("R", False), ("NC-17", False), ("TV-MA", False), ("TV-14", False), ("NR", True), ("", True)), 1):
    v("Radarr dit « %s » -> %s" % (c or "rien", "permis" if bon else "refusé"), passe(c, i) == bon)
v("Radarr muet -> refusé", not passe(None, 100))
v("Radarr muet -> rien gardé en cache", "cert2:movie:100" not in base)
Dispo.fiche = None
v("Ombi muet, Radarr répond 16 -> refusé", not passe("16", 101))
Dispo.fiche = {"releaseDates": {"results": [{"isoCode": "FR", "releaseDate": [{"certification": "12"}]}]}}
del appels[:]
v("Ombi répond -> Radarr n'est pas demandé", passe("18", 102) and not appels)
base["cert:movie:103"] = {"c": ""}
Dispo.fiche = {}
v("ancienne réponse vide en cache -> redemandée", not passe("18", 103))
del appels[:]
v("seconde fois -> cache, aucun appel", not passe("TP", 103) and not appels)
print("enfants-age : %d vérifications, %d échec(s)" % (n, ko))
sys.exit(1 if ko else 0)
