#!/usr/bin/env python3
"""Essai HORS LIGNE de bazarr-prioritaires.py (sous-titres-20261227) : relance espacee apres echecs, compteur d'echecs, couverture.
Aucun appel reseau : seules les fonctions pures sont appelees (module charge sans executer le main)."""
import importlib.util, os, sys, time
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
spec = importlib.util.spec_from_file_location("bp", os.path.join(os.path.dirname(ICI), "bazarr-prioritaires.py"))
bp = importlib.util.module_from_spec(spec); spec.loader.exec_module(bp)
ok = ko = 0
def verifier(nom, cond):
    global ok, ko
    if cond: ok += 1
    else: ko += 1; print("ECHEC :", nom)

H = 3600; t0 = 1_800_000_000
x = {"eid": 7, "serie": "S", "code": "S01E01", "role": "suivant"}
verifier("jamais cherche : candidat", bp.candidats([x], {"ep": {}}, t0)[0] == [x])
verifier("ancien etat sans compteur, 2 h : ignore", bp.candidats([x], {"ep": {"7": {"t": t0 - 2 * H, "res": "rien"}}}, t0)[1] == 1)
verifier("ancien etat sans compteur, 25 h : relance", bp.candidats([x], {"ep": {"7": {"t": t0 - 25 * H, "res": "rien"}}}, t0)[0] == [x])
verifier("2 echecs, 25 h : relance", bp.candidats([x], {"ep": {"7": {"t": t0 - 25 * H, "res": "rien", "n": 2}}}, t0)[0] == [x])
verifier("3 echecs, 25 h : ignore (7 j)", bp.candidats([x], {"ep": {"7": {"t": t0 - 25 * H, "res": "rien", "n": 3}}}, t0)[1] == 1)
verifier("3 echecs, 8 j : relance", bp.candidats([x], {"ep": {"7": {"t": t0 - 8 * 24 * H, "res": "rien", "n": 3}}}, t0)[0] == [x])
verifier("trouve, 25 h : relance possible (24 h)", bp.candidats([x], {"ep": {"7": {"t": t0 - 25 * H, "res": "trouve", "n": 0}}}, t0)[0] == [x])

e = {"ep": {}}
bp.noter(e, x, False); verifier("1er echec n=1", e["ep"]["7"]["n"] == 1)
bp.noter(e, x, False); bp.noter(e, x, False); verifier("3e echec n=3", e["ep"]["7"]["n"] == 3)
bp.noter(e, x, True); verifier("trouve remet a zero", e["ep"]["7"]["n"] == 0 and e["ep"]["7"]["res"] == "trouve")
bp.noter(e, x, False); verifier("echec apres trouve n=1", e["ep"]["7"]["n"] == 1)
e2 = {"ep": {"7": {"t": 0, "res": "rien"}}}; bp.noter(e2, x, False); verifier("ancien etat sans n : n=2", e2["ep"]["7"]["n"] == 2)

eps = [{"subtitles": [{"code2": "fr", "forced": False, "path": "/a.fr.srt"}, {"code2": "en", "forced": False, "path": None}]},
       {"subtitles": [{"code2": "fr", "forced": False, "path": None}]},
       {"subtitles": [{"code2": "fr", "forced": True, "path": None}, {"code2": "en", "forced": False, "path": None}]},
       {"subtitles": []}]
c = bp.compter(eps)
verifier("couverture", c == {"episodes": 4, "fr_externe": 1, "fr_integre": 1, "sans_fr": 2, "en": 2})
print("%d essais, %d reussis, %d en echec" % (ok + ko, ok, ko))
sys.exit(1 if ko else 0)
