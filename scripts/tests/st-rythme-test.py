#!/usr/bin/env python3
"""st-rythme-20261228 : rythme de la traduction de nuit (6, puis 20 par nuit) et fichier à deux épisodes. Hors ligne, aucun service."""
import importlib.util, os, sys, tempfile
# st-films-20261228 : environnement propre au départ (politique isolée, NTFY_ESSAI… de la suite) et état de l'essai hors de /var/lib
for _v in ("NOTIFS_POLITIQUE", "NTFY_ESSAI", "NTFY_SIMULER"):
    os.environ.pop(_v, None)
os.environ["ST_TRADUIRE_ETAT"] = tempfile.mkdtemp(prefix="st-rythme-")
ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ICI)
sp = importlib.util.spec_from_file_location("st", os.path.join(ICI, "st-traduire-nuit.py"))
st = importlib.util.module_from_spec(sp); sp.loader.exec_module(st)
T = 1_800_000_000
ko = 0


def verif(nom, ok):
    global ko
    ko += not ok
    print(("ok    " if ok else "ÉCHEC ") + nom)


def f(c, j=0):
    return {"quand": T - j * 86400 - 60, "controle": c}


R = lambda e: st.rythme(e, T)[0]
verif("première nuit : 6", R({"faits": []}) == 6 and R({}) == 6)
verif("4 bonnes : encore 6", R({"faits": [f("ok")] * 4}) == 6)
verif("5 bonnes : 20", R({"faits": [f("ok")] * 5}) == 20)
verif("une ratée récente : 6", R({"faits": [f("ok")] * 30 + [f("rate", 2)]}) == 6)
verif("ratée ancienne oubliée : 20", R({"faits": [f("ok")] * 5 + [f("rate", 9)]}) == 20)
verif("pas encore contrôlées : 6", R({"faits": [f(None)] * 10}) == 6)
verif("preuves trop anciennes : 6", R({"faits": [f("ok", 9)] * 10}) == 6)
verif("échec la nuit d'avant : 6", R({"faits": [f("ok")] * 9, "derniere_nuit": {"echecs": ["x"]}}) == 6)
# st-source-20261228 : source anglaise d'une autre version (vidéo de 1210 s)
S = lambda *fins: "\n\n".join("1\n00:00:01,000 --> %02d:%02d:%02d,500\nx" % (f // 3600, f // 60 % 60, f % 60) for f in fins)
verif("source qui finit avec la vidéo : gardée", not st.autre_version(S(5, 1190), 1210) and not st.autre_version(S(1213), 1210))
verif("source 62 s trop longue : écartée", st.autre_version(S(5, 1272), 1210))
verif("source tronquée : écartée", st.autre_version(S(5, 408), 1390))
verif("durée inconnue ou fichier sans horodatage : gardée", not st.autre_version(S(5), None) and not st.autre_version("texte", 1210))
st.source_anglaise = lambda subs, chemin: None if subs is None else ({}, "s", None)
L = [{"titre": t, "chemin": c, "subs": s} for t, c, s in (("a", "/1", 1), ("b", "/1", 1), ("c", "/2", None), ("d", "/3", 1), ("e", "/4", 1))]
verif("fichier double compté une fois", [c["titre"] for c in st.avec_source(L, 2)] == ["a", "d"])
# st-vf-20261228 : fichier déjà doublé en français
import tempfile
t = tempfile.NamedTemporaryFile(suffix=".avi"); t.write(b"x" * 10); t.flush()
P = lambda lg, conf="haute": {"n": 0, "langue": lg, "confiance": conf}
V = lambda *ps, taille=10: st.deja_vf({t.name: {"taille": taille, "pistes": list(ps)}}, t.name)
verif("VF entendue : écartée", V(P("fre")) is True)
verif("japonais entendu : gardé", V(P("jpn")) is False)
verif("français + japonais : gardé", V(P("fre"), P("jpn")) is False)
verif("français douteux : gardé", V(P("fre", "basse")) is False)
verif("fichier changé depuis l'écoute : gardé", V(P("fre"), taille=11) is False)
verif("jamais écouté ou absent : gardé", st.deja_vf({}, t.name) is False and st.deja_vf({}, "/n/existe/pas") is False)
# st-integres-20261228 : panne de la nuit du 28/12, piste intégrée traduite mais comptée en échec


class FauxBazarr:
    """Chaque étape : (nom, état) du travail 9 ; None = pas encore dans la file. Le travail 5 est une traduction précédente."""
    def __init__(self, *etapes):
        self.etapes, self.i = etapes, 0

    def get(self, chemin):
        e = self.etapes[min(self.i, len(self.etapes) - 1)]
        self.i += 1
        d = [{"job_id": 5, "job_name": "Translated from EN to FR using Lingarr", "status": "completed"}]
        return {"data": d + ([{"job_id": 9, "job_name": e[0], "status": e[1], "progress_message": ""}] if e else [])}


import time
st.SONDE_S, st.ATTENTE_MAX_S = 0, 2
VID = "/data/x/S11E01 [EN+JA].mkv"
EX, XT = "Extracting and translating from EN to FR", "Extracted /data/x/S11E01 [EN+JA].en.ass"      # noms relevés le 28/12 à 10:24
TR, FIN = "Translating from EN to FR using Lingarr", "Translated from EN to FR using Lingarr"
A = lambda *e: st.attendre_travail(FauxBazarr(*e), time.time(), 5, VID)[0]
verif("piste intégrée, séquence réelle", A(None, (EX, "pending"), (EX, "running"), (XT, "running"), (FIN, "completed")) == "completed")
verif("extraction déjà faite à la 1re lecture", A((XT, "running"), (XT, "running"), (FIN, "completed")) == "completed")
verif("piste intégrée en échec vue", A((XT, "running"), (FIN, "failed")) == "failed")
verif("extraction impossible : fin vue", A((EX, "running"), (EX, "completed")) == "completed")
verif("fichier externe comme avant", A((TR, "running"), (FIN, "completed")) == "completed")
verif("traduction finie entre deux lectures", A(None, (FIN, "completed")) == "completed")
verif("traduction précédente jamais prise pour la nôtre", A(None) == "délai")
verif("extraction d'une autre vidéo ignorée", A(("Extracted /data/x/S11E02.en.ass", "running")) == "délai")
sys.exit(1 if ko else 0)
