# -*- coding: utf-8 -*-
"""pertinence.py (pertinence-20261228) : règles de choix communes à « Pour toi » (pour_toi.py) et « Ce soir » (ce_soir.py). Pur, sans réseau.

  Volets(sagas_res)       suite d'une saga : jamais proposée tant que le volet juste avant n'est pas vu ; à sa place, le premier volet pas encore vu
  sel(jour, cle, n)       petit écart de classement (0 à n points) qui change chaque jour et reste le même dans la journée : l'écran se renouvelle
  varier(L, cles, maxi)   garde l'ordre, mais au plus « maxi » éléments par clé (genre, titre cité dans la raison) ; le reste passe derrière"""
import hashlib

LONGUE = 8                # à partir de 8 volets (James Bond…), chaque film se regarde seul


class Volets:
    def __init__(self, sagas_res):
        self.saga = {}
        for s in (sagas_res or {}).get("sagas") or []:
            o = s.get("ordre_sortie") or []
            if not s.get("univers") and len(o) >= 2:
                for i in o:
                    self.saga.setdefault(i, (s["id"], o))

    def id(self, tmdb):
        return (self.saga.get(tmdb) or (None,))[0]

    def tardif(self, tmdb, vu):
        """Vrai si le volet juste avant n'est pas vu (vu : fonction tmdb -> bool)."""
        x = self.saga.get(tmdb)
        if not x or len(x[1]) >= LONGUE:
            return False
        k = x[1].index(tmdb)
        return k > 0 and not vu(x[1][k - 1])

    def sans_tardifs(self, tmdbs, vu, permis):
        """[tmdb] -> [tmdb] : une suite trop avancée est remplacée par le premier volet pas vu s'il est permis (chez toi, pas refusé), sinon
        retirée ; un seul volet par saga. L'ordre est gardé."""
        out, sagas = [], set()
        for t in tmdbs:
            s = self.id(t)
            if s and self.tardif(t, vu):
                t = next((i for i in self.saga[t][1] if not vu(i)), None)
                if t not in permis:
                    continue
            if t in out or (s and s in sagas):
                continue
            if s:
                sagas.add(s)
            out.append(t)
        return out


def sel(jour, cle, n):
    return int(hashlib.md5(("%s:%s" % (jour, cle)).encode()).hexdigest()[:8], 16) / 0xffffffff * n


def varier(L, cles, maxi, taille):
    """taille : longueur montrée ; les éléments au-delà du quota ne reviennent que s'il manque du monde."""
    n, bons, reste = {}, [], []
    for x in L:
        ks = cles(x)
        if len(bons) < taille and all(n.get(k, 0) < maxi for k in ks):
            bons.append(x)
            for k in ks:
                n[k] = n.get(k, 0) + 1
        else:
            reste.append(x)
    return bons + reste
