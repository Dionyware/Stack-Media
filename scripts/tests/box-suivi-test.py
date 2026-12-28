#!/usr/bin/env python3
"""suivi-20261226 : service « Mes demandes » de la box après une longue veille (KeyError('tv:104') du 26/12). Hors ligne, modules de Kodi simulés.
usage : python3 -I box-suivi-test.py"""
import os, sys, types
sys.dont_write_bytecode = True
K = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../plan/am6b/kit/plugin.video.mes.demandes")
sys.path.insert(0, K)
for n in ("xbmc", "xbmcaddon", "xbmcgui", "xbmcvfs"):
    sys.modules[n] = types.ModuleType(n)


class Rien:
    def __init__(self, *a, **k): pass
    def __getattr__(self, n): return lambda *a, **k: ""


class Moniteur(Rien):          # service.py lance sa boucle à l'import : arrêt demandé tout de suite
    def abortRequested(self): return True
    def waitForAbort(self, *a): return True


sys.modules["xbmc"].Monitor, sys.modules["xbmc"].Player = Moniteur, Rien
sys.modules["xbmc"].getCondVisibility = lambda c: True      # écran de veille : la boucle ne demande rien à la station
sys.modules["xbmc"].log = lambda *a, **k: None
sys.modules["xbmc"].LOGWARNING = sys.modules["xbmc"].LOGERROR = sys.modules["xbmc"].LOGINFO = 2
sys.modules["xbmcaddon"].Addon = sys.modules["xbmcgui"].Window = Rien
sys.modules["xbmcvfs"].translatePath = lambda p: p
import demandes_etat as E
import service as S
ko = n = 0


def v(nom, ok):
    global ko, n
    n += 1; ko += not ok
    print("%s %s" % ("ok   " if ok else "ECHEC", nom))


T = 1_800_000_000
S.time = types.SimpleNamespace(time=lambda: T); E.time = S.time
d = {"type": "tv", "id": 104, "code": "disponible", "titre": "Essai", "progres": 100, "tmdb": 1}
magasin = {"tv:104": {"vu": T - 4 * 86400}, "movie:9": {"vu": T - 4 * 86400}}
E.charger_suivi = lambda: {k: dict(x) for k, x in magasin.items()}
def sauver(s): magasin.clear(); magasin.update(s)
E.sauver_suivi = sauver
E.trouver_bibliotheque = lambda x: 42
etat = {}
try:
    S.traiter(etat, [d]); v("demande arrivée pendant 4 jours de veille : pas d'exception", True)
except KeyError as e:
    v("demande arrivée pendant 4 jours de veille : pas d'exception (%r)" % e, False)
v("sa fiche de bibliothèque est retenue", magasin.get("tv:104", {}).get("dbid") == 42)
v("une vieille demande qui n'est plus affichée est bien oubliée", "movie:9" not in magasin)
T += E.PRET_MINUTES * 60 + 1
S.traiter(etat, [d]); v("le délai « Prêt ! » passé, elle quitte le suivi", "tv:104" not in magasin)
print("box-suivi : %d vérifications, %d échec(s)" % (n, ko)); sys.exit(bool(ko))
