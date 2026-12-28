#!/usr/bin/env python3
"""st-suite-20261228 : budget de temps de st-traduire-nuit.py sous le verrou commun de nuit (/run/media-nuit-gpu.lock).
Passé l'heure limite (02:30 par défaut, --jusqua HH:MM), la traduction ne PREND plus rien ; l'élément en cours se termine ; le verrou est
rendu avant 02:50, fin de l'attente de l'OCR de 02:10. Hors ligne : Bazarr, relais, box et Lingarr sont simulés, horloge fabriquée (elle
avance de la durée de chaque fausse traduction), état en dossier temporaire. La mémoire des échecs (derniere_nuit) n'est pas changée.
usage : python3 -I st-traduire-budget-test.py"""
import datetime, importlib.util, os, sys, tempfile
for _v in ("NOTIFS_POLITIQUE", "NTFY_ESSAI", "NTFY_SIMULER", "ST_TRADUIRE_JUSQUA"):
    os.environ.pop(_v, None)
os.environ["ST_TRADUIRE_ETAT"] = tempfile.mkdtemp(prefix="st-traduire-budget-")
ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ICI)
sp = importlib.util.spec_from_file_location("st", os.path.join(ICI, "st-traduire-nuit.py"))
st = importlib.util.module_from_spec(sp); sp.loader.exec_module(st)
ko = 0


def verif(nom, ok, detail=""):
    global ko
    ko += not ok
    print(("ok    " if ok else "ÉCHEC ") + nom + ("" if ok or detail == "" else "   %s" % (str(detail)[:500],)))


J = datetime.datetime(2026, 12, 29)
H = lambda h, m, s=0: (J + datetime.timedelta(hours=h, minutes=m, seconds=s)).timestamp()
hm = lambda t: datetime.datetime.fromtimestamp(t).strftime("%H:%M")
FILM, EP = {"type": "movie"}, {"type": "episode"}

# ---------------------------------------------------------------- réglage
verif("défaut : 02:30, 20 min laissées à l'élément en cours, pas de film dans le quart d'heure d'avant",
      (st.HEURE_LIMITE, st.DUREE_ELEMENT_MAX_MIN, st.MARGE_FILM_LIMITE_MIN, st.limite_texte()) == ("02:30", 20, 15, "02:30"))
verif("lire_limite : 02:30, 2:05, 06:30 acceptés", [st.lire_limite(x) for x in ("02:30", "2:05", "06:30", "01:00")] == [150, 125, 390, 60])
verif("lire_limite : hors de la nuit ou illisible refusé", [st.lire_limite(x) for x in ("00:30", "06:31", "07:00", "25:00", "02:61", "2h30", "", None)] == [None] * 8)
verif("02:29 : on prend encore ; 02:30 : plus rien", not st.limite_passee(H(2, 29, 59)) and st.limite_passee(H(2, 30)) and st.limite_passee(H(5, 0)))
verif("02:14 : un film est permis ; 02:15 : plus de film", st.film_refuse(FILM, 0, H(2, 14)) is None and "heure limite 02:30" in (st.film_refuse(FILM, 0, H(2, 15)) or ""))
verif("02:20 : un épisode est encore permis", st.film_refuse(EP, 0, H(2, 20)) is None and not st.limite_passee(H(2, 20)))
verif("--hors-nuit : l'heure limite ne compte pas pour un film", st.film_refuse(FILM, 0, H(15, 0), True) is None)

# ---------------------------------------------------------------- passage de nuit, horloge fabriquée
st.BILAN_TIMER = tempfile.NamedTemporaryFile(delete=False, suffix=".timer").name
st.Bazarr = lambda: None
st.station_libre = lambda: (True, "")
st.lecture_en_cours = lambda: (False, "")
st.source_anglaise = lambda subs, chemin: ({}, "s", None)
st.notifier = lambda *a, **k: None
st.de_nuit = lambda *a: True
_avant_fin, _limite_passee = st.avant_fin, st.limite_passee
HORLOGE = [0.0]
st.avant_fin = lambda m=None, marge=None: _avant_fin(m or HORLOGE[0], marge)
st.limite_passee = lambda m=None, marge=0: _limite_passee(m or HORLOGE[0], marge)
PRIS = []
DUREES = {"episode": 6 * 60, "movie": 30 * 60}


def faux_traduire(bz, c, etat):
    PRIS.append((c["titre"], hm(HORLOGE[0])))
    HORLOGE[0] += DUREES[c["type"]]                 # l'élément en cours va jusqu'au bout
    return "echec" if c["titre"] in ECHECS else "ok"


st.traduire = faux_traduire
ECHECS = set()
episodes = lambda n: [{"titre": "Épisode %02d" % k, "cle": "e%d" % k, "chemin": "/e%d" % k, "subs": 1, "type": "episode", "palier": 0, "raison": "essai"}
                      for k in range(1, n + 1)]
film = lambda k: {"titre": "Film %d" % k, "cle": "m%d" % k, "chemin": "/m%d" % k, "subs": 1, "type": "movie", "palier": 1, "raison": "essai"}
NUIT = {"quand": 1798418244, "echecs": ["Série Fictive 3x07"], "arret": "station occupée"}


def nuit(depart, liste, n=20, hors_nuit=False):
    del PRIS[:]
    HORLOGE[0] = depart
    st.sauver({"tentatives": {}, "faits": [], "derniere_nuit": dict(NUIT)})
    st.candidats = lambda bz, etat, m: (list(liste), [])
    st.passage(n, hors_nuit)
    return list(PRIS), hm(HORLOGE[0]), (st.charger().get("derniere_nuit") or {})


pris, fin, dn = nuit(H(1, 30), episodes(30))
verif("départ 01:30, épisodes de 6 min, plafond 20 : 10 pris, le dernier commencé à 02:24", len(pris) == 10 and pris[-1][1] == "02:24", pris)
verif("l'élément en cours se termine (fin 02:30), verrou rendu avant 02:50", fin == "02:30", fin)
verif("la raison de l'arrêt dit l'heure limite et ce qui reste", "heure limite 02:30 passée" in dn.get("arret", "") and "20 candidat(s)" in dn["arret"], dn)
verif("mémoire des échecs (derniere_nuit) écrite comme avant : nuit propre, aucun échec", dn.get("echecs") == [] and dn.get("quand") != NUIT["quand"], dn)
ECHECS = {"Épisode 02"}
pris, fin, dn = nuit(H(1, 30), episodes(30))
verif("un échec reste retenu dans derniere_nuit (logique inchangée)", dn.get("echecs") == ["Épisode 02"] and "heure limite" in dn.get("arret", ""), dn)
ECHECS = set()
DUREES["episode"] = st.DUREE_ELEMENT_MAX_MIN * 60
pris, fin, dn = nuit(H(2, 9), episodes(30))
verif("pire cas compté (épisode de 20 min commencé à 02:29) : fini à 02:49, avant la fin de l'attente de l'OCR (02:50)",
      [h for _t, h in pris] == ["02:09", "02:29"] and fin == "02:49", (pris, fin))
DUREES["episode"] = 6 * 60
pris, fin, dn = nuit(H(1, 30), episodes(5))
verif("file courte : tout est fait bien avant la limite, aucun arrêt", len(pris) == 5 and fin == "02:00" and dn.get("arret") == "", (pris, dn))
pris, fin, dn = nuit(H(2, 35), episodes(5))
verif("verrou obtenu après la limite (02:35) : rien n'est pris, c'est dit", pris == [] and "heure limite 02:30 passée" in dn.get("arret", ""), (pris, dn))
pris, fin, dn = nuit(H(1, 30), [film(1), film(2)] + episodes(30))
verif("films d'abord : 2 films (01:30, 02:00) puis plus rien après 02:30", [t for t, _h in pris] == ["Film 1", "Film 2"] and fin == "02:30", pris)
pris, fin, dn = nuit(H(2, 10), [film(1), film(2)] + episodes(30))
verif("02:10 : un film encore (fini 02:40, avant 02:50), plus de film ni rien ensuite", pris == [("Film 1", "02:10")] and fin == "02:40", (pris, fin))
pris, fin, dn = nuit(H(2, 16), [film(1), film(2)] + episodes(30))
verif("02:16 : plus de film, les épisodes passent jusqu'à 02:30", [t for t, _h in pris] == ["Épisode 01", "Épisode 02", "Épisode 03"] and fin == "02:34", (pris, fin))
pris, fin, dn = nuit(H(15, 0), episodes(4), n=3, hors_nuit=True)
verif("--hors-nuit (essai à la main, 15:00) : l'heure limite ne compte pas, mémoire de la nuit laissée", len(pris) == 3 and dn == NUIT, (pris, dn))

# ---------------------------------------------------------------- réglage par --jusqua et par l'environnement
appels = []
st.passage = lambda n, hors_nuit: appels.append((n, hors_nuit, st.limite_texte())) or 0
verif("--jusqua 03:10 : limite réglée", st.main(["--appliquer", "--jusqua", "03:10"]) == 0 and appels[-1] == (None, False, "03:10"), appels)
verif("03:10 : films jusqu'à 02:54", st.film_refuse(FILM, 0, H(2, 54)) is None and st.film_refuse(FILM, 0, H(2, 55)) is not None)
verif("--jusqua 06:30 : comportement d'avant (06:00 films, 06:30 tout)", st.main(["--appliquer", "--jusqua", "06:30"]) == 0
      and not _limite_passee(H(6, 29)) and st.film_refuse(FILM, 0, H(5, 59)) is None and st.film_refuse(FILM, 0, H(6, 0)) is not None)
n_av = len(appels)
verif("--jusqua 00:30, 07:00, sans valeur : refus (code 2), aucun passage",
      [st.main(["--appliquer", "--jusqua", "00:30"]), st.main(["--appliquer", "--jusqua", "07:00"]), st.main(["--appliquer", "--jusqua"])] == [2, 2, 2]
      and len(appels) == n_av)
os.environ["ST_TRADUIRE_JUSQUA"] = "02:10"
sp2 = importlib.util.spec_from_file_location("st2", os.path.join(ICI, "st-traduire-nuit.py"))
st2 = importlib.util.module_from_spec(sp2); sp2.loader.exec_module(st2)
verif("ST_TRADUIRE_JUSQUA=02:10 : pris en compte", st2.limite_texte() == "02:10")
os.environ["ST_TRADUIRE_JUSQUA"] = "n'importe quoi"
sp3 = importlib.util.spec_from_file_location("st3", os.path.join(ICI, "st-traduire-nuit.py"))
st3 = importlib.util.module_from_spec(sp3); sp3.loader.exec_module(st3)
verif("ST_TRADUIRE_JUSQUA illisible : défaut 02:30", st3.limite_texte() == "02:30")
src = open(os.path.join(ICI, "media-st-traduire.service"), encoding="utf-8").read()
verif("unité de nuit : même verrou commun, lancée sans --hors-nuit (la limite s'applique)", "/run/media-nuit-gpu.lock" in src and "--hors-nuit" not in src)
os.unlink(st.BILAN_TIMER)
print("RÉSULTAT : %d échec(s)" % ko)
sys.exit(1 if ko else 0)
