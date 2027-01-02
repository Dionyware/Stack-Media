#!/usr/bin/env python3
"""reperes-nuit-20261231 : rattrapage de la scène cachée (index Matroska du lot A) dans la passe de nuit de reperes-calcul.py.
Au premier passage du lot A, tous les films déjà analysés reviennent en file pour leur seul index. Vérifié ici :
  - reperes-scenes-sans-plafond-20261231 : sans plafond par défaut (REPERES_SCENES_PAR_NUIT = 0) ; avec N > 0 (150 ici), au plus N
    lectures d'index par nuit ; films locaux d'abord, puis AllDebrid ;
  - arrêt à l'heure de fin de la passe, même au milieu d'un lot de 150, sans arrêter le reste du calcul ;
  - reprise la nuit suivante sans refaire ni sauter un seul film ;
  - un film illisible ne bloque pas la file nuit après nuit : 3 essais (un tous les 3 jours au plus) puis abandon, les autres avancent ;
  - aucune lecture d'index entre 02:30 (compris) et 04:45 (exclu) : le rattrapage ATTEND 04:45 et reprend dans la même passe
    (reperes-scenes-sans-plafond-20261231), sauf si l'heure de fin tombe avant : alors les films restent pour la nuit suivante ;
  - un film neuf analysé pendant la plage 02:30-04:45 : info et images lues, index laissé à la nuit suivante.
Hors ligne : base en mémoire, lectures (R.info, R.cues, R.generique_image) remplacées par des faux, horloge simulée, titres inventés,
aucun accès à la box, au réseau ni à la base réelle.
usage : python3 -I scripts/tests/reperes-scenes-rattrapage-test.py   (code 0 = tout passe)"""
import atexit, importlib.util, json, os, shutil, sqlite3, sys, tempfile, time, types

R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
REP = R + "/scripts/reperes"
sys.dont_write_bytecode = True
os.environ.pop("REPERES_SCENES_PAR_NUIT", None)
TMP = tempfile.mkdtemp(prefix="reperes-scenes-")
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
C.series_regardees = lambda jours=60: {}
C.lecture_en_cours = lambda: False
C.urllib.request.urlopen = lambda *a, **k: (_ for _ in ()).throw(OSError("réseau interdit dans l'essai"))

ok(getattr(C, "SCENES_PAR_NUIT", None) == 0, "REPERES_SCENES_PAR_NUIT : 0 (sans plafond) par défaut", getattr(C, "SCENES_PAR_NUIT", None))
PLAFOND = 150          # plafond explicite (REPERES_SCENES_PAR_NUIT=150) pour les nuits 1 à 4

# ------------------------------------------------------------------ horloge simulée et faux lecteurs
T = [0.0]
C.horloge = lambda: T[0]
DODO = []              # attentes demandées (secondes simulées)


def faux_dormir(sec):
    DODO.append(sec)
    T[0] += sec


C.dormir = faux_dormir
DISPARUS = set()       # reperes-fichier-apres-pause-20261231 : fichiers partis (pendant l'attente de 04:45)
DISPARAIT_PENDANT_PAUSE = set()


def faux_dormir_disparition(sec):
    faux_dormir(sec)
    DISPARUS.update(DISPARAIT_PENDANT_PAUSE)


C.dormir = faux_dormir_disparition


def faux_stat(p):
    if p in DISPARUS:
        raise FileNotFoundError(p)
    return os.stat_result((0o100644, 0, 0, 1, 0, 0, 10, 0, 10, 0))


C.stat_fichier = faux_stat
LECTURES = []          # (chemin, début, fin) de chaque lecture d'index
AUTRES = []            # (genre de lecture, chemin, heure)
ILLISIBLE = "/srv/media/library/Films/Aaa Illisible (2001)/Aaa Illisible (2001).mkv"


def faux_cues(p):
    t0 = T[0]
    T[0] += 30                                    # une lecture d'index : 30 s simulées
    LECTURES.append((p, t0, T[0]))
    if p == ILLISIBLE:
        raise C.R.LectureErreur("index illisible : essai")
    return [{"lang": "fre", "name": "Full", "forced": False, "deaf": False, "at": [float(x) for x in range(100, 5000, 20)]}], 300000


def faux_info(p):
    AUTRES.append(("info", p, T[0]))
    return {"duree": 6000.0, "debit": 0, "taille": 10, "chapitres": [], "audio": 1, "video": 1}


def faux_image(p, duree, fenetre=900.0, pas=6.0):
    AUTRES.append(("image", p, T[0]))
    return None, 1000, {"raison": "essai"}


C.R.cues, C.R.info, C.R.generique_image = faux_cues, faux_info, faux_image
C.R.audio = lambda *a, **k: (_ for _ in ()).throw(AssertionError("aucun son à lire dans cet essai"))

# ------------------------------------------------------------------ base : 160 films locaux, 40 liés à AllDebrid, 1 illisible
c = sqlite3.connect(":memory:")
C.base(c)
LOCAUX = ["/srv/media/library/Films/Film Local %03d (2010)/Film Local %03d (2010).mkv" % (i, i) for i in range(160)]
DEBRID = ["/srv/media/library/Films/Film Lien %03d (2011)/Film Lien %03d (2011).mkv" % (i, i) for i in range(40)]
for k, (p, deb) in enumerate([(x, 0) for x in LOCAUX + [ILLISIBLE]] + [(x, 1) for x in DEBRID]):
    c.execute("INSERT INTO fichier (chemin, genre, serie, titre, tmdb, radarr, taille, mtime, debrid, prio) VALUES (?,?,?,?,?,?,?,?,?,?)",
              (p, "film", "film:%d" % k, os.path.basename(os.path.dirname(p)), 1000 + k, k, 10, 10, deb, 6))
    c.execute("INSERT INTO analyse (chemin, taille, mtime, duree, info, image, etat, algo, scenes) VALUES (?,?,?,?,?,?,?,?,?)",
              (p, 10, 10, 6000.0, json.dumps({"chapitres": [], "audio": 1}), json.dumps({"res": None}), "fait", C.VERSION_ALGO, None))
c.commit()
LISIBLES = set(LOCAUX + DEBRID)
ORDRE = sorted([ILLISIBLE] + LOCAUX) + sorted(DEBRID)          # locaux d'abord, puis AllDebrid, chacun par chemin


def scenes(p):
    r = c.execute("SELECT scenes FROM analyse WHERE chemin=?", (p,)).fetchone()[0]
    return json.loads(r) if r else None


def nuit(debut, jusqua, plafond=PLAFOND):
    """Une passe de nuit comme main() la monte : plan, budget (quota, plage), exécution, publication."""
    T[0] = debut
    avant = len(LECTURES)
    C.NUIT["actif"] = True
    try:
        taches = C.plan(c, "nuit")
        b = C.Budget(c, jusqua, None, attendre=True, scenes_max=plafond, scenes_pause=True)
        b.derniere_verif = 1e18
        C.executer(c, taches, b)
        C.publier(c)
    finally:
        C.NUIT["actif"] = False
    return [x[0] for x in LECTURES[avant:]], taches


def heure(j, h, m=0, s=0):
    return time.mktime((2027, 1, 10 + j, h, m, s, 0, 0, -1))


# ------------------------------------------------------------------ 0. plage 02:30-04:45 (02:30 compris, 04:45 exclu ; marge d'une lecture)
H = C.scenes_hors_pause
ok(not H(heure(0, 2, 30)) and not H(heure(0, 3, 30)) and not H(heure(0, 4, 44, 59)), "plage : 02:30, 03:30, 04:44:59 refusés")
ok(H(heure(0, 4, 45)) and H(heure(0, 1, 0)) and H(heure(0, 12, 0)), "plage : 04:45, 01:00, 12:00 permis")
ok(H(heure(0, 2, 27, 59)) and not H(heure(0, 2, 28, 1)), "plage : une lecture (120 s au plus) qui finirait après 02:30 n'est pas commencée")

# ------------------------------------------------------------------ 1. nuit 1 : arrêt à l'heure de fin au milieu du lot de 150
lus1, taches1 = nuit(heure(0, 1, 0), heure(0, 1, 0) + 40 * 30 + C.SCENES_DELAI_S)
ok(0 < len(lus1) < 150, "nuit 1 : heure de fin atteinte au milieu du lot (%d index lus sur 150 permis)" % len(lus1), len(lus1))
ok(all(t1 <= heure(0, 1, 0) + 40 * 30 + C.SCENES_DELAI_S for _, _, t1 in LECTURES), "nuit 1 : aucune lecture ne finit après l'heure de fin")
ok(lus1 == ORDRE[:len(lus1)], "nuit 1 : films locaux d'abord, dans l'ordre fixe", lus1[:3])
ok(all(t[0] == "film" for t in taches1) and [t[1] for t in taches1] == ORDRE, "plan : rattrapage de tous les films, locaux puis AllDebrid", len(taches1))
ok(scenes(ILLISIBLE) and scenes(ILLISIBLE).get("essais") == 1 and not scenes(ILLISIBLE).get("abandon"), "nuit 1 : film illisible, 1er essai noté",
   scenes(ILLISIBLE))
ok(all(scenes(p) is None for p in ORDRE[len(lus1):]), "nuit 1 : films non lus laissés à faire (scenes vide)")
ok(all(C.a_faire(c, C.fichiers_de(c, "chemin=?", (p,))[0]) for p in ORDRE[len(lus1):]), "nuit 1 : films non lus encore à faire")
ok(sqlite3.connect(C.PUBLIE).execute("SELECT COUNT(*) FROM r").fetchone()[0] == 201, "nuit 1 : publication faite malgré l'arrêt des index")

# ------------------------------------------------------------------ 2. nuit 2 (4 jours après) : 150 au plus, reprise exacte, illisible réessayé
lus2, _ = nuit(heure(4, 1, 0), heure(4, 19, 0))
ok(len(lus2) == 150, "nuit 2 : quota de 150 index atteint, pas plus", len(lus2))
ok(lus2[0] == ILLISIBLE and lus2[1:] == [p for p in ORDRE if p not in lus1 and p != ILLISIBLE][:149],
   "nuit 2 : illisible réessayé (3 jours passés), puis reprise exacte après le dernier film de la nuit 1", lus2[:2])
ok(not (set(lus1) & set(lus2)) - {ILLISIBLE}, "nuit 2 : aucun film lu deux fois")
ok(scenes(ILLISIBLE).get("essais") == 2, "nuit 2 : film illisible, 2e essai", scenes(ILLISIBLE))
ok(any("quota de 150" in t for (t,) in c.execute("SELECT texte FROM journal")), "nuit 2 : arrêt des index noté au journal")

# ------------------------------------------------------------------ 3. nuit 3 (le lendemain) : illisible pas réessayé (moins de 3 jours), les autres avancent
lus3, _ = nuit(heure(5, 1, 0), heure(5, 19, 0))
ok(ILLISIBLE not in lus3 and len(lus3) > 0, "nuit 3 : illisible attend 3 jours, la file avance quand même (%d lus)" % len(lus3))
tous = [p for p in lus1 + lus2 + lus3 if p != ILLISIBLE]
ok(len(tous) == len(set(tous)) and set(tous) == LISIBLES, "nuits 1 à 3 : chaque film lisible lu exactement une fois, aucun sauté",
   (len(tous), len(set(tous)), len(LISIBLES - set(tous))))
ok(all(scenes(p) and scenes(p).get("at") for p in LISIBLES), "nuits 1 à 3 : heures des répliques gardées pour chaque film lisible")

# ------------------------------------------------------------------ 4. abandon après 3 essais (aad9e16) inchangé
lus4, _ = nuit(heure(9, 1, 0), heure(9, 19, 0))
ok(lus4 == [ILLISIBLE] and scenes(ILLISIBLE).get("essais") == 3 and scenes(ILLISIBLE).get("abandon") is True, "nuit 4 : 3e essai, abandon",
   (lus4, scenes(ILLISIBLE)))
ok(any("abandon" in t for (t,) in c.execute("SELECT texte FROM journal")), "abandon noté au journal")
lus5, t5 = nuit(heure(20, 1, 0), heure(20, 19, 0))
ok(lus5 == [] and t5 == [], "après l'abandon : plus jamais relu, plus rien en file", (lus5, t5))

# ------------------------------------------------------------------ 5. plage 02:30-04:45 : aucune lecture d'index, le reste du calcul continue
c.execute("UPDATE analyse SET scenes=NULL WHERE chemin IN (%s)" % ",".join("?" * 20), sorted(LOCAUX)[:20])
c.commit()
del LECTURES[:]
del AUTRES[:]
del DODO[:]
lus6, t6 = nuit(heure(21, 2, 20), heure(21, 19, 0))
debut_plage, fin_plage = heure(21, 2, 30), heure(21, 4, 45)
avant_pl = [p for p, t0, t1 in LECTURES if t1 <= debut_plage]
ok(0 < len(avant_pl) < 20, "02:20 : quelques index lus avant la plage (%d)" % len(avant_pl), len(avant_pl))
ok(all(t1 <= debut_plage or t0 >= fin_plage for _, t0, t1 in LECTURES), "aucune lecture d'index dans la plage 02:30-04:45",
   [time.strftime("%H:%M:%S", time.localtime(t0)) for _, t0, _ in LECTURES])
ok(sorted(lus6) == sorted(LOCAUX)[:20] and len(lus6) == 20, "même passe : attente de 04:45 puis reprise, les 20 films lus cette nuit", len(lus6))
apres_pl = [t0 for p, t0, t1 in LECTURES if p not in avant_pl]
ok(sum(DODO) > 0 and apres_pl and min(apres_pl) >= fin_plage and min(apres_pl) < fin_plage + 600,
   "attente faite (%d s simulées), reprise dès 04:45" % sum(DODO), [time.strftime("%H:%M:%S", time.localtime(x)) for x in apres_pl[:2]])
ok(any("reprise à 04:45" in t for (t,) in c.execute("SELECT texte FROM journal")), "pause de la plage notée au journal")
ok(AUTRES == [], "02:20 : rien d'autre à lire", AUTRES)
NEUF = "/srv/media/library/Films/Film Neuf (2026)/Film Neuf (2026).mkv"
c.execute("INSERT INTO fichier (chemin, genre, serie, titre, tmdb, radarr, taille, mtime, debrid, prio) VALUES (?,?,?,?,?,?,?,?,?,?)",
          (NEUF, "film", "film:999", "Film Neuf (2026)", 999, 999, 10, 10, 0, 1))
c.commit()
del LECTURES[:]
lus7, _ = nuit(heure(22, 2, 40), heure(22, 19, 0))
ok(lus7 == [] and [x[0] for x in AUTRES] == ["info", "image"], "02:40 : film neuf analysé (info, images), aucun index lu", (lus7, AUTRES))
ok(scenes(NEUF) is None and C.a_faire(c, C.fichiers_de(c, "chemin=?", (NEUF,))[0]), "02:40 : index du film neuf laissé à la nuit suivante")
ok(c.execute("SELECT etat FROM analyse WHERE chemin=?", (NEUF,)).fetchone()[0] == "fait", "02:40 : reste du calcul fait (analyse « fait »)")
lus8, _ = nuit(heure(23, 4, 45), heure(23, 19, 0))
ok(lus8 == [NEUF], "04:45 : index du film neuf lu la nuit suivante", lus8)

# ------------------------------------------------------------------ 5 bis. plage, heure de fin avant 04:45 : pas d'attente, films gardés pour la nuit suivante
c.execute("UPDATE analyse SET scenes=NULL WHERE chemin IN (%s)" % ",".join("?" * 5), sorted(LOCAUX)[20:25])
c.commit()
del LECTURES[:]
del DODO[:]
lus9, _ = nuit(heure(24, 2, 40), heure(24, 4, 0))
ok(lus9 == [] and DODO == [], "02:40, fin de passe à 04:00 : aucune attente, aucun index lu", (lus9, DODO))
ok(all(scenes(p) is None for p in sorted(LOCAUX)[20:25]), "02:40, fin à 04:00 : les 5 films restent à faire")

# ------------------------------------------------------------------ 5 quater. fichier parti pendant l'attente de 04:45 : ni lu, ni essai compté
PARTI = sorted(LOCAUX)[30]
c.execute("UPDATE analyse SET scenes=NULL WHERE chemin IN (?,?)", (PARTI, sorted(LOCAUX)[31]))
c.commit()
del LECTURES[:]
DISPARAIT_PENDANT_PAUSE.add(PARTI)
lus11, _ = nuit(heure(26, 2, 29), heure(26, 19, 0))
ok(PARTI not in lus11 and sorted(LOCAUX)[31] in lus11, "fichier parti pendant la pause : index pas lu, le suivant l'est", lus11)
ok(scenes(PARTI) is None, "fichier parti : aucun essai compté (scenes vide)", scenes(PARTI))
ok(any("introuvable au moment de lire son index" in t for (t,) in c.execute("SELECT texte FROM journal")), "fichier parti : noté au journal")
DISPARAIT_PENDANT_PAUSE.clear()
DISPARUS.clear()
c.execute("UPDATE analyse SET scenes=NULL WHERE chemin=?", (PARTI,))   # revenu : repris plus tard, avec les autres (5 ter)
c.commit()

# ------------------------------------------------------------------ 5 ter. défaut sans plafond : toute la file lue en une nuit
c.execute("UPDATE analyse SET scenes=NULL WHERE chemin IN (%s)" % ",".join("?" * 180), sorted(LISIBLES)[:180])
c.commit()
del LECTURES[:]
lus10, _ = nuit(heure(25, 1, 0), heure(25, 19, 0), plafond=C.SCENES_PAR_NUIT)
attendus = set(sorted(LISIBLES)[:180]) | set(sorted(LOCAUX)[20:25]) | {PARTI}
ok(len(lus10) == len(attendus) and set(lus10) == attendus, "défaut (0 = illimité) : les %d films en attente lus en une seule nuit" % len(attendus),
   (len(lus10), len(attendus)))
ok(not any("quota de" in t for (t,) in c.execute("SELECT texte FROM journal WHERE texte LIKE '%quota de 0%'")), "défaut : jamais de « quota de 0 »")

# ------------------------------------------------------------------ 6. sans quota ni plage (essais, à la demande) : comportement d'avant
c.execute("UPDATE analyse SET scenes=NULL WHERE chemin=?", (LOCAUX[0],))
T[0] = heure(30, 3, 0)
b = C.Budget(c, None, None, attendre=False)
b.derniere_verif = 1e18
del LECTURES[:]
C.analyser_fichier(c, C.fichiers_de(c, "chemin=?", (LOCAUX[0],))[0], b)
ok([x[0] for x in LECTURES] == [LOCAUX[0]], "Budget sans quota ni plage : index lu même à 03:00 (essais et calculs à la demande)")

print("\n%s" % ("TOUT PASSE" if not ECHECS else "%d ÉCHEC(S)" % len(ECHECS)))
sys.exit(1 if ECHECS else 0)
