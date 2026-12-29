#!/usr/bin/env python3
"""Essai hors ligne (qualite-lot-20261225) : bazarr-series-vo.py (choix et ordre des épisodes en VO sans sous-titre français, relances,
épisodes à sous-titre recalé écartés, file prioritaire respectée, rythme 30 par jour, minuterie hors 17:00-23:00 et hors nuit ;
audits-20261227 : liste des introuvables après ESSAIS_MAX recherches et rendement par passage, faux Sonarr/Bazarr en mémoire).
Aucun réseau : fonctions pures seulement, faux épisodes Sonarr / Bazarr, dossier d'état temporaire."""
import importlib.util, json, os, re, sys, tempfile
PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")   # essais-racine-20261227 : racine essayable (arbre de travail), défaut inchangé
os.environ["BAZARR_SERIES_VO_ETAT"] = tempfile.mkdtemp(prefix="bazarr-series-vo-")
os.environ["BAZARR_ARRIVEES_ETAT"] = os.environ["BAZARR_SERIES_VO_ETAT"] + "/arrivees"   # contre-lecture-st-20261229 : jamais le vrai état de bazarr-arrivees
sys.path.insert(0, PILE + "/scripts")
sp = importlib.util.spec_from_file_location("bsv", PILE + "/scripts/bazarr-series-vo.py"); B = importlib.util.module_from_spec(sp); sp.loader.exec_module(B)
ok = ko = 0


def verifier(nom, c, detail=""):
    global ok, ko
    ok, ko = (ok + 1, ko) if c else (ok, ko + 1)
    print(("  ok  " if c else "  KO  ") + nom + ("" if c else "   %s" % (detail,)))


def serie(i, orig="Japanese", tmdb=None):
    return {"id": i, "title": "S%d" % i, "tmdbId": tmdb or 100 + i, "originalLanguage": {"name": orig}}


def ep(eid, s=1, e=1):
    return {"id": eid, "seasonNumber": s, "episodeNumber": e}


def fic(path, audio="jpn"):
    return {"path": path, "mediaInfo": {"audioLanguages": audio}}


FR_EXT = {"code2": "fr", "forced": False, "path": "/x.fr.srt"}
FR_INT = {"code2": "fr", "forced": False, "path": None}
SER = [serie(1), serie(2, "French"), serie(3, tmdb=555)]
EPS = {1: [(ep(11, 1, 2), fic("/data/trident/series/A/a2.mkv")), (ep(10, 1, 1), fic("/data/trident/series/A/a1.mkv")),
           (ep(12, 1, 3), fic("/data/trident/series/A/a3.mkv", "fre")), (ep(13, 1, 4), fic("/data/trident/series/A/a4.mkv")),
           (ep(14, 1, 5), fic("/data/trident/series/A/a5.mkv")), (ep(15, 1, 6), None), (ep(16, 1, 7), fic("/data/trident/series/A/a7.mkv")),
           (ep(17, 1, 8), fic("/data/trident/series/A/a8.mkv")), (ep(18, 1, 9), fic("/data/trident/series/A/a9.mkv", "und"))],
       2: [(ep(20), fic("/data/trident/series/F/f1.mkv", "fre"))],
       3: [(ep(30), fic("/data/trident/series/B/b1.mkv"))]}
BZ = {10: {"subtitles": []}, 11: {"subtitles": []}, 12: {"subtitles": []}, 13: {"subtitles": [FR_EXT]}, 14: {"subtitles": [FR_INT]},
      16: {"subtitles": []}, 17: {"subtitles": []}, 18: {"subtitles": []}, 20: {"subtitles": []}, 30: {"subtitles": []}}
journal = [json.dumps({"lot": "shippuden-st-fr-20261225", "action": "ecrit", "cible": "/srv/media/trident/Séries/A/a7.mkv"}), "pas du json",
           json.dumps({"lot": "naruto-dvd", "action": "ecrit", "cible": "/var/tmp/dvd-8.wav", "sortie": "/srv/media/trident/Séries/A/a8.fr.srt"})]
rec = B.recales(journal)
verifier("journal du recalage : chemin hôte traduit en chemin Sonarr ; vidéo retrouvée par le .srt posé quand la cible est un .wav", {"/data/trident/series/A/a7.mkv", "/data/trident/series/A/a8"} <= rec, rec)
T = 2e9
etat = {"episodes": {"11": {"t": T - 86400, "essais": 1}}}
prio = {"18": T - 3600}
rangs = B.rangs_series({"titres": [{"cle": "serie-555"}]}, {})
c, cpt = B.candidats(SER, EPS, BZ, etat, rangs, maintenant=T, recale=rec, prio=prio)
ids = [x["eid"] for x in c]
verifier("série française et VF seule : écartées", 20 not in ids and 12 not in ids and cpt["vf_seule"] == 1, (ids, cpt))
verifier("sous-titre français externe OU intégré : jamais recherché (rien d'écrasé ni doublé)", 13 not in ids and 14 not in ids and cpt["avec_fr"] == 2, cpt)
verifier("épisode sans fichier : écarté", 15 not in ids, ids)
verifier("épisodes à sous-titre recalé (par la vidéo ou par le .srt) : écartés et comptés", 16 not in ids and 17 not in ids and cpt["recale"] == 2, cpt)
verifier("épisode cherché par la file prioritaire il y a moins de 14 jours : laissé", 18 not in ids and cpt["prio"] == 1, cpt)
verifier("épisode cherché par cette file il y a moins de 14 jours : en attente", 11 not in ids and cpt["attente"] == 1, cpt)
verifier("ordre : série bientôt regardée d'abord, puis saisons et épisodes dans l'ordre", ids == [30, 10], ids)
c2, cpt2 = B.candidats(SER, EPS, BZ, {"episodes": {"10": {"t": T - 20 * 86400, "essais": 3}}}, rangs, maintenant=T, recale=rec, prio={})
verifier("trois essais sans résultat : abandonné", 10 not in [x["eid"] for x in c2] and cpt2["abandon"] == 1, cpt2)
verifier("rythme : 30 recherches par jour (accord du 25/12)", B.PAR_PASSAGE * B.PASSAGES_JOUR == 30, (B.PAR_PASSAGE, B.PASSAGES_JOUR))
heures = re.findall(r"OnCalendar=\*-\*-\* (\d\d):(\d\d)", open(PILE + "/scripts/media-bazarr-series-vo.timer", encoding="utf-8").read())
verifier("minuterie : %d passages, hors 17:00-23:00 et hors nuit (07:00-17:00)" % len(heures),
         len(heures) == B.PASSAGES_JOUR and all(7 <= int(h) < 17 for h, _ in heures), heures)
svc = open(PILE + "/scripts/media-bazarr-series-vo.service", encoding="utf-8").read()
verifier("service : --appliquer sans autre nombre (PAR_PASSAGE)", "bazarr-series-vo.py --appliquer\n" in svc, svc)
B.sauver({"episodes": {"1": {"res": "trouve"}}, "passages": []})
verifier("état : écrit puis relu", B.charger()["episodes"]["1"]["res"] == "trouve")
# audits-20261227 : épisodes sans sous-titre après ESSAIS_MAX recherches -> liste « introuvables » ; rendement par passage
import io, contextlib
SER2 = [serie(1)]
EPS2 = {1: [(ep(10, 1, 1), fic("/data/trident/series/A/a1.mkv")), (ep(11, 1, 2), fic("/data/trident/series/A/a2.mkv")),
            (ep(13, 1, 4), fic("/data/trident/series/A/a4.mkv"))]}
BZ2 = {10: {"subtitles": []}, 11: {"subtitles": []}, 13: {"subtitles": [FR_EXT]}}
appels = []
def faux_http(base, k, chemin, entete, methode="GET", delai=300):
    appels.append((methode, chemin))
    if methode == "PATCH": return None
    if chemin.startswith("/api/episodes?episodeid"): return {"data": [{"subtitles": []}]}
    raise AssertionError(chemin)
B.BFV.http, B.PAUSE, B.ATTENTE = faux_http, 0, -1
B.collecter = lambda: (SER2, EPS2, BZ2, {}, "cle-essai")
B.charger_recales, B.charger_prio = (lambda: set()), (lambda: {})
B.BFV.lc.ntfy = lambda *a, **k: True
B.sauver({"episodes": {"10": {"t": 1, "essais": 2, "res": "rien", "serie": "S1", "code": "S01E01"},
                       "11": {"t": 1, "essais": 3, "res": "rien", "serie": "S1", "code": "S01E02"},
                       "13": {"t": 1, "essais": 3, "res": "rien", "serie": "S1", "code": "S01E04"}}, "passages": []})
# st-suite-20261228 : --simuler dit tout sur la sortie standard et n'écrit NI le journal de production (series-vo.log) NI l'état
open(B.JOURNAL, "w").write("TEMOIN\n")
etat_av = open(B.ETAT, encoding="utf-8").read()
sortie = io.StringIO()
with contextlib.redirect_stdout(sortie):
    code_s = B.main(["--simuler"])
verifier("--simuler : lignes « [simulation] », « chercherait » et « simulation seulement » sur la sortie standard",
         "[simulation]" in sortie.getvalue() and "chercherait S" in sortie.getvalue() and "simulation seulement" in sortie.getvalue(), sortie.getvalue())
verifier("--simuler : series-vo.log intact, état intact, aucune requête d'écriture",
         open(B.JOURNAL, encoding="utf-8").read() == "TEMOIN\n" and open(B.ETAT, encoding="utf-8").read() == etat_av and [m for m, _ in appels if m != "GET"] == [],
         (open(B.JOURNAL, encoding="utf-8").read()[:300], appels))
code = B.main(["--appliquer"])
jr = open(B.JOURNAL, encoding="utf-8").read()
verifier("après une simulation, le vrai passage écrit de nouveau series-vo.log, sans « [simulation] »", "épisodes en VO : " in jr and "[simulation]" not in jr, jr[:300])
li = json.load(open(B.INTROUVABLES, encoding="utf-8"))
verifier("passage : 3e échec -> introuvable avec son chemin ; ancien gardé (chemin repris de Sonarr) ; résolu depuis (S01E04) retiré",
         code == 0 and sorted((x["cle"], x["chemin"]) for x in li["elements"]) == [("10", "/data/trident/series/A/a1.mkv"), ("11", "/data/trident/series/A/a2.mkv")], li)
der = B.charger()["passages"][-1]
verifier("rendement du passage et nombre d'introuvables dans l'état", der.get("rendement") == 0.0 and der.get("introuvables") == 2 and der["cherches"] == 1, der)
verifier("une seule recherche Bazarr (PATCH), rien d'autre en écriture", [m for m, _ in appels if m != "GET"] == ["PATCH"], appels)
sortie = io.StringIO()
with contextlib.redirect_stdout(sortie):
    B.bilan()
verifier("--etat : introuvables présentés dans le bilan de --etat (pas le Bilan du matin)",   # audits-20261227 (remarques) : intitulé précisé
         "sous-titres introuvables après 3 recherches : 2" in sortie.getvalue() and "S1 S01E02" in sortie.getvalue(),
         sortie.getvalue())
print("bazarr-series-vo : %d ok, %d KO" % (ok, ko))
sys.exit(1 if ko else 0)
