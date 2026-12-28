#!/usr/bin/env python3
"""audit-6-7-20261228 (point 6) : seul le passage de NUIT écrit la mémoire des échecs (derniere_nuit) que lit rythme() ;
un essai à la main (--hors-nuit) la lit sans la modifier. Hors ligne : Bazarr, relais, box et Lingarr sont simulés, état en dossier temporaire."""
import importlib.util, os, sys, tempfile
for _v in ("NOTIFS_POLITIQUE", "NTFY_ESSAI", "NTFY_SIMULER"):
    os.environ.pop(_v, None)
os.environ["ST_TRADUIRE_ETAT"] = tempfile.mkdtemp(prefix="st-nuit-memoire-")
ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ICI)
sp = importlib.util.spec_from_file_location("st", os.path.join(ICI, "st-traduire-nuit.py"))
st = importlib.util.module_from_spec(sp); sp.loader.exec_module(st)
ko = 0


def verif(nom, ok):
    global ko
    ko += not ok
    print(("ok    " if ok else "ÉCHEC ") + nom)


# minuterie du bilan « posée » (fichier témoin temporaire) : le passage écrit alors derniere_nuit au lieu de notifier
st.BILAN_TIMER = tempfile.NamedTemporaryFile(delete=False, suffix=".timer").name
st.Bazarr = lambda: None
st.station_libre = lambda: (True, "")
st.lecture_en_cours = lambda: (False, "")
st.avant_fin = lambda *a, **k: True
st.limite_passee = lambda *a, **k: False   # st-suite-20261228 : l'heure limite de prise (02:30) a son essai, st-traduire-budget-test.py
st.film_refuse = lambda *a, **k: False
st.source_anglaise = lambda subs, chemin: ({}, "s", None)
st.notifier = lambda *a, **k: None
RESULTAT = ["ok"]


def faux_traduire(bz, c, etat):
    etat["tentatives"][c["cle"]] = {"essais": 1}
    st.sauver(etat)                       # comme traduire() : sauve l'état chargé au début du passage
    return RESULTAT[0]


st.traduire = faux_traduire
st.candidats = lambda bz, etat, m: ([{"titre": "Épisode A", "cle": "e1", "chemin": "/a", "subs": 1, "type": "episode", "palier": 0,
                                      "raison": "essai"}], [])
NUIT = {"quand": 1798418244, "echecs": ["Série Fictive 3x07"], "arret": "station occupée"}


def depart():
    # 5 traductions contrôlées bonnes : sans l'échec de la nuit, rythme() passerait à 20
    st.sauver({"tentatives": {}, "faits": [{"quand": NUIT["quand"] - 60, "controle": "ok"}] * 5, "derniere_nuit": dict(NUIT)})


# 1. essai de jour réussi : la mémoire de la nuit reste
depart(); RESULTAT[0] = "ok"; st.de_nuit = lambda *a: False
st.passage(1, True)
e = st.charger()
verif("essai de jour réussi : échecs de la nuit gardés", e.get("derniere_nuit") == NUIT)
verif("essai de jour : rythme reste à 6", st.rythme(e, NUIT["quand"] + 3600)[0] == 6)
verif("essai de jour : sa tentative est bien notée", "e1" in e["tentatives"])
# 2. essai de jour en échec : n'ajoute rien non plus
depart(); RESULTAT[0] = "echec"
st.passage(1, True)
verif("essai de jour en échec : mémoire inchangée", st.charger().get("derniere_nuit") == NUIT)
# 3. passage de nuit (minuterie, sans --hors-nuit) : écrit la mémoire, propre ou non
depart(); RESULTAT[0] = "ok"; st.de_nuit = lambda *a: True
st.passage(1, False)
d = st.charger().get("derniere_nuit") or {}
verif("passage de nuit propre : mémoire remise à vide", d.get("echecs") == [] and d.get("quand") != NUIT["quand"])
depart(); RESULTAT[0] = "echec"
st.passage(1, False)
verif("passage de nuit en échec : échec retenu", (st.charger().get("derniere_nuit") or {}).get("echecs") == ["Épisode A"])
# 4. essai à la main pendant la nuit (--hors-nuit) : c'est un essai, il ne touche pas la mémoire
depart(); RESULTAT[0] = "ok"
st.passage(1, True)
verif("essai --hors-nuit de nuit : mémoire inchangée", st.charger().get("derniere_nuit") == NUIT)
os.unlink(st.BILAN_TIMER)
print("RÉSULTAT : %d échec(s)" % ko)
sys.exit(1 if ko else 0)
