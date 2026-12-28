#!/usr/bin/env python3
"""Essai hors ligne de la lecture de la base Prowlarr par scripts/hors-cache.py (chaine-import-20261228) : une base verrouillée un
instant ne fait plus sauter la garde du quota. Aucun réseau, aucune base réelle, rien d'écrit : prises_heure() et le journal sont
remplacés, et le quota relevé reste sous le seuil (aucun réglage d'indexeur n'est donc tenté). Code 0 si tout passe, 1 sinon."""
import importlib.util, os, sqlite3, sys
SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ["MEDIA_STACK_RACINE"] = os.path.dirname(SCRIPTS)
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("hors_cache", os.path.join(SCRIPTS, "hors-cache.py"))
hc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hc)
ECHECS, N, JOURNAL, APPELS = [], [0], [], [0]


def verifier(nom, cond):
    N[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + nom)
    if not cond:
        ECHECS.append(nom)


def interdit(*a, **k):
    raise AssertionError("aucun réglage d'indexeur ne doit être tenté dans cet essai")


hc.log = lambda m, ecrire=True: JOURNAL.append(m)
hc.regler_rss = interdit
hc.PAUSE_BASE = 0


def lecture(pannes, erreur=sqlite3.OperationalError("database is locked")):
    APPELS[0] = 0

    def f():
        APPELS[0] += 1
        if APPELS[0] <= pannes:
            raise erreur
        return {"C411": 1, "TorrentLeech": 0}
    return f


hc.prises_heure = lecture(0)
verifier("base lisible : un seul appel", hc.prises_heure_sure() == {"C411": 1, "TorrentLeech": 0} and APPELS[0] == 1)
hc.prises_heure = lecture(2)
e = {"pauses": {}}
hc.garde_quota(e, False)
verifier("verrouillée deux fois puis lisible : la garde passe au 3e essai, sans ligne d'erreur", APPELS[0] == 3 and JOURNAL == [] and e["pauses"] == {})
hc.prises_heure = lecture(9)
hc.garde_quota(e, False)
verifier("toujours verrouillée : 3 essais, une ligne au journal, rien changé",
         APPELS[0] == 3 and len(JOURNAL) == 1 and "illisible (OperationalError) apres 3 essais" in JOURNAL[0] and e["pauses"] == {})
del JOURNAL[:]
hc.prises_heure = lecture(9, sqlite3.DatabaseError("file is not a database"))
hc.garde_quota(e, False)
verifier("autre erreur de base (fichier abîmé) : pas de nouvel essai, dite au journal", APPELS[0] == 1 and len(JOURNAL) == 1)
print("\n%d essai(s), %d échec(s)" % (N[0], len(ECHECS)))
sys.exit(1 if ECHECS else 0)
