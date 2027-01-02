#!/usr/bin/env python3
"""reperes-historique-illisible-20261231 : passe « nouveaux » de reperes-calcul.py quand l'historique de Sonarr ou de Radarr est illisible.
Le passage compte alors comme incomplet : historique_depuis n'avance pas, et les imports de la période sont relus au passage suivant
(avant : le curseur avançait quand même et ces imports n'étaient repris que par la passe de nuit).
Hors ligne : base en mémoire, faux Sonarr/Radarr (exception ou réponse), titres inventés, ni box ni réseau.
usage : python3 -I scripts/tests/reperes-historique-illisible-test.py   (code 0 = tout passe)"""
import atexit, importlib.util, json, os, shutil, sqlite3, sys, tempfile, time, types

R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
REP = R + "/scripts/reperes"
sys.dont_write_bytecode = True
TMP = tempfile.mkdtemp(prefix="reperes-histo-")
atexit.register(shutil.rmtree, TMP, True)
ECHECS = []


def ok(c, m, detail=""):
    print(("ok     " if c else "ÉCHEC  ") + m + ("" if c else "  " + repr(detail)[:300]), flush=True)
    if not c:
        ECHECS.append(m)


def charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    m = importlib.util.module_from_spec(spec)
    sys.modules[nom] = m
    spec.loader.exec_module(m)
    return m


sys.path.insert(0, REP)
sys.modules["lib_commun"] = types.SimpleNamespace(lire_env=lambda nom: {}, box_absente=lambda: True,
                                                  kodi_rpc=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("box interdite")),
                                                  chemin_lisible=lambda p, **k: p)
sys.modules["verrous"] = types.SimpleNamespace(sigterm=lambda: None)
C = charger("reperes_calcul", REP + "/reperes-calcul.py")
C.PUBLIE = os.path.join(TMP, "publie", "reperes.db")
C.NUIT["actif"] = False
C.lecture_en_cours = lambda: False
C.urllib.request.urlopen = lambda *a, **k: (_ for _ in ()).throw(OSError("réseau interdit dans l'essai"))

ETAT = {"sonarr": [], "radarr": []}      # liste = réponse ; exception = historique illisible
APPELS = []


def faux_arr(app, chemin, params=None, delai=120):
    APPELS.append((app, dict(params or {}).get("date")))
    if chemin != "/history/since":
        raise AssertionError("appel Arr inattendu : %s %s" % (app, chemin))
    r = ETAT[app]
    if isinstance(r, Exception):
        raise r
    return list(r)


C.arr = faux_arr
c = sqlite3.connect(":memory:")
C.base(c)
DEPART = "2026-12-30T00:00:00Z"
C.meta_ecrire(c, "historique_depuis", DEPART)
c.commit()


def passage():
    """Le passage « nouveaux » tel que main() le monte (rien à lire ici : seul le curseur compte)."""
    taches = C.plan(c, "nouveaux")
    if taches:
        b = C.Budget(c, None, 40, attendre=False)
        b.derniere_verif = 1e18
        faits = C.executer(c, taches, b)
        if hasattr(C, "fin_nouveaux"):
            C.fin_nouveaux(c, faits >= len(taches) and not getattr(b, "sautes", None))
    return taches


curseur = lambda: C.meta_lire(c, "historique_depuis")

ETAT.update(sonarr=OSError("Sonarr injoignable (essai)"), radarr=[])
passage()
ok(curseur() == DEPART, "Sonarr illisible : historique_depuis n'avance pas", curseur())
ok(any("illisible" in t and "curseur gardé" in t for (t,) in c.execute("SELECT texte FROM journal")), "Sonarr illisible : noté au journal de la base")

ETAT.update(sonarr=[], radarr=ValueError("réponse Radarr illisible (essai)"))
del APPELS[:]
passage()
ok(("sonarr", DEPART) in APPELS and ("radarr", DEPART) in APPELS, "passage suivant : historique relu depuis l'ancien curseur", APPELS)
ok(curseur() == DEPART, "Radarr illisible : historique_depuis n'avance pas", curseur())

ETAT.update(sonarr=OSError("x"), radarr=OSError("y"))
passage()
ok(curseur() == DEPART, "les deux illisibles : historique_depuis n'avance pas", curseur())

ETAT.update(sonarr=[], radarr=[])
passage()
ok(curseur() and curseur() != DEPART, "les deux lisibles : historique_depuis avance", curseur())

print("\n%s" % ("TOUT PASSE" if not ECHECS else "%d ÉCHEC(S)" % len(ECHECS)))
sys.exit(1 if ECHECS else 0)
