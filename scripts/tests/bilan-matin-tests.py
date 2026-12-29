#!/usr/bin/env python3
"""Tests hors ligne du chantier bilan-matin-20261223 (série « bilan-matin » des tests de la nuit, réseau privé).

Couvre : heures calmes (scripts/nuit_calme.py), aiguillage des notifications de qualite_lib.ntfy (sujet media-nuit la nuit, rien d'envoyé :
lib_commun.ntfy est remplacé par une fonction qui note l'appel), partage du budget des indexeurs (soirée), composition du bilan du matin
(scripts/bilan-matin.py, fonction pure composer() sur des faits fabriqués), calendrier des automatismes (scripts/calendrier-automatismes.py :
lecture des horaires et détection des collisions sur des minuteries fabriquées). Aucun service réel, aucun réseau, rien d'écrit hors d'un
dossier temporaire. Code 0 si tout passe, 1 sinon.
"""
import datetime, importlib.util, os, re, sys, tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
sys.path.insert(0, SCRIPTS)
sys.path.insert(0, SCRIPTS + "/qualite")
sys.dont_write_bytecode = True
os.environ["NUIT_CALME"] = "1"

ECHECS, N = [], [0]


def verifier(nom, cond):
    N[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + nom)
    if not cond:
        ECHECS.append(nom)


def charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# ------------------------------------------------------------------ 1. heures calmes
import nuit_calme as nc
D = lambda h, m=0: datetime.datetime(2026, 12, 23, h, m)
verifier("22:59 : sujet habituel", nc.sujet(maintenant=D(22, 59)) is None)
verifier("23:00 : sujet de nuit", nc.sujet(maintenant=D(23, 0)) == "media-nuit")
verifier("03:00 : sujet de nuit", nc.sujet(maintenant=D(3)) == "media-nuit")
verifier("07:29 : sujet de nuit", nc.sujet(maintenant=D(7, 29)) == "media-nuit")
verifier("07:30 (heure du bilan) : sujet habituel", nc.sujet(maintenant=D(7, 30)) is None)
verifier("urgent la nuit : sujet habituel", nc.sujet(urgent=True, maintenant=D(3)) is None)
os.environ["NUIT_CALME"] = "0"
verifier("NUIT_CALME=0 : sujet habituel", nc.sujet(maintenant=D(3)) is None)
os.environ["NUIT_CALME"] = "1"
with tempfile.TemporaryDirectory() as t:
    ancien = nc.INTERRUPTEUR
    nc.INTERRUPTEUR = os.path.join(t, "nuit-calme.off")
    open(nc.INTERRUPTEUR, "w").close()
    verifier("interrupteur config/nuit-calme.off : sujet habituel", nc.sujet(maintenant=D(3)) is None)
    nc.INTERRUPTEUR = ancien
verifier("fin des heures calmes = heure de la minuterie du bilan (07:30)",
         "OnCalendar=*-*-* %s:00" % nc.FIN_CALME in open(SCRIPTS + "/media-bilan-matin.timer", encoding="utf-8").read())

# ------------------------------------------------------------------ 2. aiguillage de qualite_lib.ntfy (rien n'est envoyé)
import lib_commun as lc
import qualite_lib as Q
appels = []
lc.ntfy = lambda *a, **k: appels.append(k) or True
nc_heures = nc.heures_calmes
nc.heures_calmes = lambda maintenant=None: True
Q.ntfy("Remplacements de langue : nuit du 22/12", "11 remplacés", 3, "sparkles")
verifier("la nuit, qualite_lib.ntfy -> sujet media-nuit", appels and appels[-1].get("topic") == "media-nuit")
Q.ntfy("Disque presque plein", "Trident", 4, urgent=True)
verifier("la nuit, urgent=True -> sujet habituel (et « urgent » n'est pas transmis à lib_commun)", appels[-1].get("topic") is None and "urgent" not in appels[-1])
Q.ntfy("X", "Y", 3, topic="autre")
verifier("sujet imposé par l'appelant conservé", appels[-1].get("topic") == "autre")
nc.heures_calmes = lambda maintenant=None: False
Q.ntfy("Meilleure qualité : Dune", "ok", 3)
verifier("le jour, qualite_lib.ntfy -> sujet habituel", appels[-1].get("topic") is None)
nc.heures_calmes = nc_heures

# ------------------------------------------------------------------ 3. partage du budget des indexeurs
verifier("budget de fond 100/h à 20:00 (soirée réservée aux demandes)", Q.plafond_fond(D(20)) == 100)
verifier("budget de fond 100/h à 17:00", Q.plafond_fond(D(17)) == 100)
verifier("budget de fond 150/h à 23:00", Q.plafond_fond(D(23)) == 150)
verifier("budget de fond 150/h à 03:00", Q.plafond_fond(D(3)) == 150)
verifier("réserve des demandes le soir >= 170/h", Q.BUDGET_INTERACTIF - Q.BUDGET_FOND_SOIR >= 170)

# ------------------------------------------------------------------ 4. composition du bilan (faits fabriqués)
B = charger("bilan_matin", SCRIPTS + "/bilan-matin.py")
t0 = datetime.datetime(2026, 12, 22, 21).timestamp()


def faits(**k):
    d = {"debut": t0, "fin": t0 + 10.5 * 3600, "erreurs": [],
         "messages": [{"time": t0 + 5 * 3600, "title": "Sur le disque : Attack on Titan", "message": "89 épisode(s) rapatrié(s), 0 en échec ou refusé(s).",
                       "tags": [], "topic": "media-nuit"},
                      {"time": t0 + 6 * 3600, "title": "2 points à voir", "tags": ["à voir", "regroupé"], "topic": "media-nuit",
                       "message": "• Grey's Anatomy S23E01-E06 (3 episodes) : version de repli : Aucune version conforme\n• Santé des fichiers : 114 nouveaux : désynchronisés"},
                      {"time": t0 + 9 * 3600, "title": "Échec : restauration-essai", "message": "L'unité a échoué", "tags": ["problème"], "topic": "media"}],
         "arr": {"films": [(1, "Dune")], "films_ameliores": [(774, "My Cousin Rachel")],
                 "episodes": {(5, 1, "Lost"): {1, 2, 3}}, "episodes_ameliores": {(9, 2, "Game of Thrones"): {7, 8}, (72, 1, "Iron Fist"): {11}}},
         "langue": {"faits": [{"cle": "film:774", "titre": "My Cousin Rachel", "statut": "fait"}, {"cle": "film:720", "statut": "fait"},
                              {"cle": "serie:72:1", "titre": "Iron Fist S01", "statut": "fait"}],
                    "annules": [{"titre": "The Innocent S01", "message": "vérification en échec : durée 51 min au lieu de 45 min"}], "a_part": [],
                    "tuile": {"v1": "11 / 113", "v2": "3 / 55", "arret": None}},
         "sante": {"tests": (18, 0, []), "sauvegarde_age_h": 3.0, "test_sauvegarde": "ok",
                   "restaurations": [(t0 + 8.9 * 3600, False), (t0 + 11.4 * 3600, True)], "pool": (25, 9000.0), "trident": (95, 1062.0),
                   "controle": {"controles": [{"nom": "Conteneurs", "ok": True, "detail": "19 en marche", "grave": True}]}, "unites_ko": []}}
    d.update(k)
    return d


b = B.composer(faits())
txt = b["texte"]
print("--- bilan fabriqué ---\n" + txt + "\n---")
verifier("tout va bien : « Rien à faire », catégorie rapport (priorité 2), bouton vers la PWA",
         txt.rstrip().splitlines()[-2 if "repris ici" in txt else -1] == "Rien à faire." and b["categorie"] == "nuit" and b["lien"].startswith(lc.PWA_PUBLIC))
verifier("titre reconnu par la table des familles (rapports)", lc.famille(b["titre"]) is not None and lc.famille(b["titre"])[0] == "rapports")
verifier("arrivées : 1 film et 3 épisodes", "1 film (Dune)" in txt and "3 épisodes (Lost)" in txt)
verifier("copie sur le disque, avec élision", "89 épisodes d'Attack on Titan copiés sur le disque" in txt)
verifier("remplacements : 2 films et 1 saison, avancement", "2 films et 1 saison remplacés" in txt and "11 / 113" in txt)
verifier("meilleures versions hors remplacements de langue (Iron Fist S01 exclu)", "Meilleures versions : 2 épisodes (Game of Thrones)" in txt)
verifier("repli lu dans un message regroupé", "Versions de repli prises : 1 (Grey's Anatomy S23E01-E06)" in txt)
verifier("annulé tout seul : titre et raison courte", "The Innocent S01 (durée des épisodes différente)" in txt)
verifier("restauration : en échec puis réussie", re.search(r"essai de restauration en échec à \d\d:\d\d puis réussi à \d\d:\d\d", txt) is not None)
verifier("santé : disques et conteneurs", "Trident 95 %" in txt and "pool 25 %" in txt and "19 conteneurs en marche" in txt)
verifier("messages de la nuit comptés", "2 messages de la nuit repris ici" in txt)
verifier("aucun nom d'unité ni de script", not re.search(r"media-|\.service|\.py|\.sh\b|systemd", txt))
verifier("aucun émoji", not any(ord(c) >= 0x2190 and c not in "…•" for c in txt + b["titre"]))
verifier("court : 12 lignes au plus", len(txt.splitlines()) <= 12)

b = B.composer(faits(sante=dict(faits()["sante"], trident=(99, 30.0), unites_ko=["media-sauvegarde.service"], tests=(18, 2, ["vus", "notes"]))))
verifier("problèmes : UNE seule action, la plus importante (disque presque plein)",
         b["texte"].count("À regarder") == 1 and "Trident est presque plein" in b["texte"] and b["categorie"] == "avoir")
verifier("problèmes : bouton vers la page d'accueil (tuiles Santé)", b["lien"] == lc.HOMEPAGE_PUBLIC)
b = B.composer(faits(sante=dict(faits()["sante"], unites_ko=["media-sauvegarde.service"])))
verifier("unité en échec : dite en langage simple", "À regarder : la sauvegarde en échec." in b["texte"])
# nuit-suites-20261223 : messages de Sonarr / Radarr eux-mêmes (connexion ntfy, sujet media-nuit la nuit : scripts/arr-ntfy-nuit.py)
mi = [{"time": t0 + 7 * 3600 + i, "title": "Sonarr - Manual Interaction", "tags": ["tv"], "topic": "media-nuit",
       "message": "Game of Thrones - %dx01x02 - The North Remembers + The Night Lands [Bluray-1080p]" % s} for i, s in enumerate((2, 3, 5, 6))]
sante_mi = [{"time": t0 + 8 * 3600, "title": "Radarr - Health Issue", "tags": ["movie_camera"], "topic": "media-nuit", "message": "Indexer unavailable"}]
b = B.composer(faits(messages=faits()["messages"] + mi + sante_mi))
verifier("Sonarr « Manual Interaction » de la nuit : à regarder (série nommée une fois, 4 arrivées, sans nom d'outil ; notifs-20261223)",
         "À regarder : Game of Thrones : 4 arrivées bloquées avant la médiathèque, à trancher à ton retour." in b["texte"] and b["categorie"] == "avoir"
         and "Sonarr" not in b["texte"])
verifier("Radarr « Health Issue » de la nuit : à voir sans urgence (notifs-20261223 : sans nom d'outil)",
         "le gestionnaire de films signale un problème" in b["texte"] and "Radarr" not in b["texte"])
verifier("messages de Sonarr / Radarr comptés dans la nuit", "7 messages de la nuit repris ici" in b["texte"])
b = B.composer(faits(messages=faits()["messages"] + mi[:1], sante=dict(faits()["sante"], unites_ko=["media-sauvegarde.service"])))
verifier("action plus urgente : l'import à la main reste dit (à voir sans urgence)",
         "À regarder : la sauvegarde en échec." in b["texte"] and "Game of Thrones : 1 arrivée bloquée avant la médiathèque" in b["texte"])
diun = [{"time": t0 + 6.5 * 3600, "title": "Nouvelle version : binwiederhier/ntfy v2.39.0", "tags": ["mise à jour"], "topic": "media", "message": "…"},
        {"time": t0 + 6.5 * 3600 + 4, "title": "Nouvelle version : cleanuparr/cleanuparr 2.11.5", "tags": ["mise à jour"], "topic": "media", "message": "…"}]
b = B.composer(faits(messages=faits()["messages"] + diun))
verifier("Diun : mises à jour d'images = machinerie, absentes du bilan (notifs-20261223)", "versions d'images" not in b["texte"] and "ntfy" not in b["texte"])
# qualite-decisions-20261224 : garde d'espace des remplacements « meilleure version » : une ligne claire, aucune action ni notification à part
b = B.composer(faits(sante=dict(faits()["sante"], garde_espace={"quand": t0 + 3 * 3600, "libre_go": 280, "seuil_go": 300})))
verifier("garde d'espace : une ligne claire (Go libres et seuil), sans « À regarder »",
         "Remplacements « meilleure version » suspendus cette nuit : le Trident n'avait que 280 Go libres (seuil 300 Go)." in b["texte"]
         and "À regarder" not in b["texte"])
verifier("garde d'espace : rien quand elle n'a pas bloqué", "suspendus" not in B.composer(faits())["texte"])
# qualite-decisions-20261224 : rythme des remplacements (3 par nuit de 12:00 à 12:00) et garde d'espace, sur données fabriquées
import sqlite3
verifier("nuit : vendredi 21:00 et samedi 03:10 sont la même nuit",
         Q.debut_nuit(datetime.datetime(2026, 12, 25, 21, 0)) == Q.debut_nuit(datetime.datetime(2026, 12, 26, 3, 10)) == datetime.datetime(2026, 12, 25, 12, 0))
_db = sqlite3.connect(":memory:")
_db.execute("CREATE TABLE remplacements(date TEXT, statut TEXT)")
_db.executemany("INSERT INTO remplacements VALUES (?,?)", [("2026-12-25 11:59:00", "ok"), ("2026-12-25 21:05:00", "ok"),
                                                             ("2026-12-26 03:12:00", "grabbed"), ("2026-12-26 03:20:00", "annule")])
verifier("remplacements de la nuit : annulés et nuit d'avant exclus", Q.remplacements_nuit(_db, datetime.datetime(2026, 12, 26, 4, 0)) == 2)
with tempfile.TemporaryDirectory() as t:
    _anc = (Q.TRIDENT, Q.RYTHME, Q.RYTHME_ETAT)
    Q.TRIDENT, Q.RYTHME, Q.RYTHME_ETAT = t + "/pas-monte", t + "/rythme.json", t + "/rythme-etat.json"
    verifier("réglages par défaut : 3 par nuit, 300 Go", Q.rythme() == {"par_nuit": 3, "trident_libre_min_go": 300})
    open(Q.RYTHME, "w").write('{"trident_libre_min_go": 500}')
    ok_, libre_, seuil_ = Q.garde_espace_trident("test")
    verifier("Trident non monté : aucun remplacement, seuil réglable lu", not ok_ and seuil_ == 500)
    e_ = __import__("json").load(open(Q.RYTHME_ETAT))
    verifier("blocage noté pour le bilan du matin", e_["bloque"] and e_["dernier_blocage"]["seuil_go"] == 500)
    Q.TRIDENT = t                                        # dossier ordinaire : pas un point de montage -> refus aussi (prudence)
    verifier("dossier non monté refusé", not Q.garde_espace_trident("test", ecrire=False)[0])
    Q.TRIDENT, Q.RYTHME, Q.RYTHME_ETAT = _anc
b = B.composer(faits(arr=None, messages=[], erreurs=["arr : URLError"]))
verifier("historique illisible : dit sans planter", "illisible" in b["texte"] and "Lecture incomplète" in b["texte"])

# ------------------------------------------------------------------ 5. calendrier des automatismes
C = charger("calendrier", SCRIPTS + "/calendrier-automatismes.py")
lundi = datetime.datetime(2026, 12, 28)
verifier("horaire hebdomadaire : 1 passage", len(C.occurrences("Fri *-*-* 22:15:00", lundi)) == 1)
verifier("toutes les 2 h à :47 : 84 passages", len(C.occurrences("*-*-* 00/2:47:00", lundi)) == 84)
verifier("plage 06..22 à :15 : 119 passages", len(C.occurrences("*-*-* 06..22:15:00", lundi)) == 119)
verifier("deux jours (mer, jeu)", len(C.occurrences("Wed,Thu *-*-* 06:30:00", lundi)) == 2)


def m(nom, cal, res, alea=0):
    return {"nom": nom, "service": "media-%s.service" % nom, "calendrier": cal, "alea_s": alea, "ressources": res.split(), "debut": "", "fin": ""}


runs = {"media-a.service": [(0, 3600, False)], "media-b.service": [(0, 1800, False)], "media-c.service": [(0, 1800, False)],
        "media-d.service": [(0, 20, False)]}
M = [m("a", ["*-*-* 01:00:00"], "indexeurs"), m("b", ["*-*-* 01:30:00"], "indexeurs"), m("c", ["*-*-* 01:30:00"], "box"),
     m("d", ["*-*-* 01:10:00"], "indexeurs")]
col = C.collisions(M, runs, lundi)
verifier("collision détectée (indexeurs, tous les jours)", any(r["a"] == "a" and r["b"] == "b" and r["jours"] == "tous" for r in col))
verifier("pas de collision sans ressource commune", not any({r["a"], r["b"]} == {"a", "c"} for r in col))
verifier("tâche de moins d'une minute ignorée", not any("d" in (r["a"], r["b"]) for r in col))

# nuit-suites-20261223 : la bascule du sujet ntfy de Sonarr / Radarr passe exactement au début et à la fin des heures calmes
cal = re.search(r"^OnCalendar=(.+)$", open(SCRIPTS + "/media-arr-ntfy-nuit.timer").read(), re.M).group(1)
heures = {datetime.datetime.fromtimestamp(t).strftime("%H:%M") for t in C.occurrences(cal, lundi)}
verifier("bascule Sonarr / Radarr à %s et à %s (minuterie media-arr-ntfy-nuit)" % (nc.DEBUT_CALME, nc.FIN_CALME),
         nc.DEBUT_CALME in heures and nc.FIN_CALME in heures)

# environnement-20261225 : le journal des échecs des unités n'entre au bilan que s'il reste un échec non corrigé ni attendu (24 h)
import json as _json, time as _time
with tempfile.TemporaryDirectory() as t:
    f, now = os.path.join(t, "erreurs.json"), _time.time()
    def ej(groupes, quand=None):
        _json.dump({"quand": quand or now, "ligne_bilan": "Échecs des tâches (24 h) : x", "groupes": groupes}, open(f, "w"))
        return B.erreurs_unites(now, f)
    g = lambda st, age=3600, cl="tache": {"unite": "media-x.service", "classe": cl, "statut": st, "dernier": now - age}
    verifier("erreurs des unités : échec non corrigé -> ligne", ej([g("corrigé"), g("non corrigé")]) == "Échecs des tâches (24 h) : x")
    verifier("erreurs des unités : expliquées ou attendues -> rien", ej([g("corrigé"), g("attendu"), g("repassé au vert")]) is None)
    verifier("erreurs des unités : essai (classe essai) -> rien", ej([g("non corrigé", cl="essai")]) is None)
    verifier("erreurs des unités : non corrigé de plus de 24 h -> rien", ej([g("non corrigé", age=90000)]) is None)
    verifier("erreurs des unités : journal de plus de 30 h -> rien", ej([g("non corrigé")], quand=now - 31 * 3600) is None)
    verifier("erreurs des unités : journal absent -> rien", B.erreurs_unites(now, os.path.join(t, "absent.json")) is None)

# bilan-chaine-20261228 : paragraphe « Chaîne » (délai médian rangé / sous-titres français sur 7 jours, semaine précédente, couverture)
import subprocess as _sp
CV = {"film": {"conforme": 775, "repli": 114, "manque": 4}, "episode": {"conforme": 3036, "repli": 1392, "manque": 71}}
l_ = B.ligne_chaine({"delais": {"mediane_s": 77381, "n": 24, "avant": None}, "couverture": CV})
verifier("chaîne : une ligne, délai médian et couverture, sans comparaison tant qu'il n'y a pas de trace",
         l_ == "Chaîne : sous-titres français 21 h après l'arrivée (médiane de 24 titres sur 7 jours) ; couverture : films 775 conformes, "
               "114 en repli, 4 en manque ; épisodes 3036 conformes, 1392 en repli, 71 en manque." and "\n" not in l_)
l_ = B.ligne_chaine({"delais": {"mediane_s": 77381, "n": 24, "avant": {"mediane_s": 30 * 3600, "n": 12, "jour": "20261221"}}, "couverture": None})
verifier("chaîne : semaine précédente dite quand la trace existe ; couverture absente -> délai seul",
         l_ == "Chaîne : sous-titres français 21 h après l'arrivée (médiane de 24 titres sur 7 jours ; 30 h la semaine précédente).")
verifier("chaîne : aucun sous-titre mesuré -> couverture seule", B.ligne_chaine({"delais": {"mediane_s": None, "n": 0, "avant": None}, "couverture": CV})
         .startswith("Chaîne : couverture : films 775 conformes"))
verifier("chaîne : rien de lisible -> pas de ligne", B.ligne_chaine(None) is None and B.ligne_chaine({"delais": None, "couverture": None}) is None)
verifier("chaîne : ni émoji ni flèche, ni nom d'outil", not any(ord(c) >= 0x2190 and c not in "…•" for c in l_) and not re.search(r"\.py|media-|Bazarr", l_))
verifier("chaîne : durées lisibles", [B.duree_chaine(x) for x in (40, 2700, 5400, 77381, 3 * 86400)] == ["1 min", "45 min", "2 h", "21 h", "3 j"])
with tempfile.TemporaryDirectory() as t:
    faux = os.path.join(t, "faux-delais.py")           # faux delais-chaine.py : mêmes options, même sortie, --ecrire écrit DELAIS_CHAINE_SORTIE
    open(faux, "w").write("import json, os, sys, time\n"
                          "if os.environ.get('FAUX_LENT'): time.sleep(5)\n"
                          "r = {'fenetre_j': 7, 'erreurs': json.loads(os.environ.get('FAUX_ERREURS', '[]')),\n"
                          "     'resume': {'arrivee_st_s': {'n': 24, 'mediane': 77381, 'max': 385025}}}\n"
                          "assert sys.argv[1:4] == ['--jours', '7', '--json']\n"
                          "if '--ecrire' in sys.argv: json.dump(r, open(os.environ['DELAIS_CHAINE_SORTIE'], 'w'))\n"
                          "print(json.dumps(r)); sys.exit(1 if r['erreurs'] else 0)\n")
    cmd, dos, T = [sys.executable, faux], os.path.join(t, "chaine"), datetime.datetime(2026, 12, 28, 7, 30).timestamp()
    os.makedirs(dos)
    r_ = B.chaine_delais(T, False, dos, cmd)
    verifier("délais : médiane et nombre lus ; sans écriture, rien n'est posé (simulation)", r_ == {"mediane_s": 77381, "n": 24, "avant": None} and not os.listdir(dos))
    ecr = lambda jour, n=12, med=108000, err=(), fen=7: _json.dump(
        {"fenetre_j": fen, "erreurs": list(err), "resume": {"arrivee_st_s": {"n": n, "mediane": med}}}, open(os.path.join(dos, "delais-%s.json" % jour), "w"))
    ecr("20261221"); ecr("20261101")
    r_ = B.chaine_delais(T, True, dos, cmd)
    verifier("délais : à l'envoi, trace du jour posée (pour la semaine suivante) et mesure d'il y a 7 jours relue",
             r_["avant"] == {"mediane_s": 108000, "n": 12, "jour": "20261221"} and B.chaine_trace("20261228", dos) == {"mediane_s": 77381, "n": 24, "jour": "20261228"})
    verifier("délais : traces de plus de 40 jours retirées, les autres gardées", sorted(os.listdir(dos)) == ["delais-20261221.json", "delais-20261228.json"])
    os.remove(dos + "/delais-20261221.json"); ecr("20261219")
    verifier("délais : matin manqué il y a 7 jours -> mesure d'il y a 9 jours", B.chaine_delais(T, False, dos, cmd)["avant"]["jour"] == "20261219")
    ecr("20261221", err=["Bazarr illisible (URLError)"]); ecr("20261220", n=0, med=None); os.remove(dos + "/delais-20261219.json")
    verifier("délais : trace incomplète ou sans mesure ignorée", B.chaine_delais(T, False, dos, cmd)["avant"] is None)
    os.environ["FAUX_ERREURS"] = '["Bazarr illisible (URLError)"]'
    verifier("délais : une source muette -> pas de médiane dite", B.chaine_delais(T, False, dos, cmd) is None)
    del os.environ["FAUX_ERREURS"]
    verifier("délais : script absent -> None, sans exception", B.chaine_delais(T, False, dos, [sys.executable, t + "/absent.py"]) is None
             and B.chaine_delais(T, False, dos, [t + "/pas-un-programme"]) is None)
    os.environ["FAUX_LENT"], _delai = "1", B.CHAINE_DELAI_S
    B.CHAINE_DELAI_S = 1
    verifier("délais : relevé trop long -> None (sous-processus borné)", B.chaine_delais(T, False, dos, cmd) is None)
    B.CHAINE_DELAI_S = _delai
    del os.environ["FAUX_LENT"]
    fc = os.path.join(t, "couverture.json")
    _json.dump({"date": "x", "lignes": [{"genre": "film", "niveau": "conforme"}, {"genre": "film", "niveau": "manque"}, {"genre": "episode", "niveau": "repli"},
                                        {"genre": "autre", "niveau": "conforme"}, {"genre": "film", "niveau": "?"}, "x"]}, open(fc, "w"))
    verifier("couverture : comptes par genre et par niveau ; rapport du jour : pas de mention", B.chaine_couverture(_time.time(), fc) == {
        "film": {"conforme": 1, "repli": 0, "manque": 1}, "episode": {"conforme": 0, "repli": 1, "manque": 0}, "veille": None})
    # bilan-juste-20261229 : un rapport qui n'est pas du jour (passage du matin manqué) est daté dans la ligne, jamais présenté comme neuf
    _hier = datetime.datetime(2026, 12, 28, 7, 40).timestamp()
    os.utime(fc, (_hier, _hier))
    cv_h = B.chaine_couverture(datetime.datetime(2026, 12, 29, 7, 30).timestamp(), fc)
    verifier("couverture : rapport de la veille (07:40) lu à 07:30 -> daté « relevé du 28/12 »", cv_h and cv_h["veille"] == "28/12"
             and B.ligne_chaine({"delais": None, "couverture": cv_h}) == "Chaîne : couverture (relevé du 28/12) : films 1 conformes, 0 en repli, 1 en manque ; "
             "épisodes 0 conformes, 1 en repli, 0 en manque.")
    _matin = datetime.datetime(2026, 12, 29, 7, 16).timestamp()
    os.utime(fc, (_matin, _matin))
    cv_j = B.chaine_couverture(datetime.datetime(2026, 12, 29, 7, 30).timestamp(), fc)
    verifier("couverture : rapport de 07:16 lu à 07:30 -> du jour, sans mention", cv_j and cv_j["veille"] is None
             and "relevé" not in B.ligne_chaine({"delais": None, "couverture": cv_j}))
    verifier("minuterie de la couverture : avant celle du bilan du matin (fichiers du dépôt)",
             re.search(r"OnCalendar=\*-\*-\* (\d\d:\d\d)", open(SCRIPTS + "/media-st-couverture.timer", encoding="utf-8").read()).group(1)
             < re.search(r"OnCalendar=\*-\*-\* (\d\d:\d\d)", open(SCRIPTS + "/media-bilan-matin.timer", encoding="utf-8").read()).group(1))
    os.utime(fc)
    verifier("couverture : rapport de plus de 36 h, absent ou illisible -> None", B.chaine_couverture(_time.time() + 37 * 3600, fc) is None
             and B.chaine_couverture(_time.time(), t + "/absent.json") is None
             and (open(fc, "w").write("pas du JSON"), B.chaine_couverture(_time.time(), fc))[1] is None)
    # composition par profil : la ligne ne va qu'à l'administrateur, et un jeu figé sans la clé « chaine » ne change pas
    jour_ = datetime.date(2026, 12, 23)
    La, *_ = B.partie_admin(faits(chaine={"delais": {"mediane_s": 77381, "n": 24, "avant": None}, "couverture": CV}), "2026-12-22", str(jour_))
    Lb, *_ = B.partie_admin(faits(), "2026-12-22", str(jour_))
    verifier("bilan de l'administrateur : une ligne « Chaîne », une seule ; au-delà de 10 lignes elle part après « Déjà signalé » (8) et avant « Aussi » (7)", [l for l, _ in La if l.startswith("Chaîne : ")]
             and sum(l.startswith("Chaîne") for l, _ in La) == 1 and 7 < dict(La)[next(l for l, _ in La if l.startswith("Chaîne"))] < 8)
    verifier("bilan sans faits « chaine » (jeux figés d'avant) : inchangé", not any(l.startswith("Chaîne") for l, _ in Lb)
             and [x for x in La if not x[0].startswith("Chaîne")] == Lb)
    verifier("bilan unique d'avant : inchangé (pas de ligne « Chaîne »)", "Chaîne" not in B.composer(faits(chaine={"delais": None, "couverture": CV}))["texte"])
    verifier("simulation : la trace n'est demandée qu'à un vrai envoi", 'CHAINE_ECRIRE[0] = a[0] == "--envoyer" and "--essai" not in a'
             in open(SCRIPTS + "/bilan-matin.py", encoding="utf-8").read() and B.CHAINE_ECRIRE == [False])

# ------------------------------------------------------------------ bilan-juste-20261229 : essais rouges (une nuit, plusieurs nuits, données réelles)
H, A, AV = "2026-12-28", "2026-12-29", "2026-12-27"
e = lambda premier, dernier, n: {"premier": premier, "dernier": dernier, "n": n}
SV = {B.ESSAIS_SUIVIS: e(AV, H, 2)}                 # les essais ont été lus la veille : le bilan peut dire « seulement »
er = B.essais_rouges((246, 1, ["pwa-lotd"]), {}, H, A)
verifier("essai rouge, aucune mémoire : une nuit ; mémoire du jour posée (n = 1) avec le témoin de lecture",
         er["nuit"] == ["pwa-lotd"] and not er["suite"] and not er["donnees"] and not er["veille_lue"]
         and er["memoire"] == {"essai:pwa-lotd": e(A, A, 1), B.ESSAIS_SUIVIS: e(A, A, 1)})
verifier("premier matin (veille jamais lue) : « rouge cette nuit », sans « seulement » ; aucun point",
         B.essais_textes(er, A) == ("rouge cette nuit : pwa-lotd", None))
er = B.essais_rouges((246, 1, ["pwa-lotd"]), SV, H, A)
verifier("veille lue et verte : « rouge cette nuit seulement », aucun point ; témoin prolongé",
         er["veille_lue"] and B.essais_textes(er, A) == ("rouge cette nuit seulement : pwa-lotd", None) and er["memoire"][B.ESSAIS_SUIVIS] == e(AV, A, 3))
verifier("témoin vieux de deux jours (nuit sans passage) : pas de « seulement », témoin reparti",
         B.essais_textes(B.essais_rouges((9, 1, ["a"]), {B.ESSAIS_SUIVIS: e(AV, AV, 1)}, H, A), A)[0] == "rouge cette nuit : a"
         and B.essais_rouges((9, 1, ["a"]), {B.ESSAIS_SUIVIS: e(AV, AV, 1)}, H, A)["memoire"][B.ESSAIS_SUIVIS] == e(A, A, 1))
verifier("tout vert : le témoin de lecture est posé quand même", B.essais_rouges((9, 0, []), {}, H, A)["memoire"] == {B.ESSAIS_SUIVIS: e(A, A, 1)})
er = B.essais_rouges((246, 3, ["a", "b", "c"]), dict(SV, **{"essai:a": e(AV, H, 2), "essai:b": e(H, H, 1), "essai:c": e(AV, AV, 1), "essai:parti": e(AV, H, 2)}), H, A)
verifier("rouge la veille aussi : suite (3 et 2 matins, le plus ancien d'abord) ; rouge avant-hier mais pas hier : repart d'une nuit",
         er["suite"] == [("a", 3, AV), ("b", 2, H)] and er["nuit"] == ["c"] and er["memoire"]["essai:c"] == e(A, A, 1))
verifier("un essai redevenu vert quitte la mémoire du jour", "essai:parti" not in er["memoire"] and set(er["memoire"]) == {"essai:a", "essai:b", "essai:c", B.ESSAIS_SUIVIS})
verifier("plusieurs essais en suite : point nommé avec les nuits de chacun ; celui d'une nuit reste une mention",
         B.essais_textes(er, A) == ("rouge cette nuit seulement : c", "tests en rouge plusieurs nuits de suite : a (3 nuits), b (2 nuits)"))
verifier("un seul essai en suite : « N nuits de suite : nom »",
         B.essais_textes(B.essais_rouges((9, 1, ["a"]), {"essai:a": e(AV, H, 2)}, H, A), A) == ("", "tests en rouge 3 nuits de suite : a"))
verifier("deuxième passage le même jour (--forcer) : même réponse, la suite n'avance pas",
         B.essais_rouges((9, 1, ["a"]), {"essai:a": e(H, A, 2)}, H, A)["memoire"]["essai:a"] == e(H, A, 2)
         and B.essais_rouges((9, 1, ["a"]), {"essai:a": e(A, A, 1)}, H, A)["nuit"] == ["a"])
er = B.essais_rouges((246, 2, ["listes-regles", "vus"], ["listes-regles"]), {"essai:listes-regles": e(AV, H, 2), "essai:vus": e(H, H, 1)}, H, A)
verifier("données réelles : jamais dans la suite, même au 3e matin ; un essai du code à côté suit sa règle",
         er["donnees"] == [("listes-regles", AV)] and er["suite"] == [("vus", 2, H)] and er["memoire"]["essai:listes-regles"]["n"] == 3)
verifier("données réelles : dites à part avec la date du premier matin ; premier matin : sans date",
         B.essais_textes(er, A) == ("listes-regles : écart dans la médiathèque réelle, pas dans le code (depuis le 27/12)", "tests en rouge 2 nuits de suite : vus")
         and B.essais_textes(B.essais_rouges((9, 1, ["listes-regles"], ["listes-regles"]), {}, H, A), A)
         == ("listes-regles : écart dans la médiathèque réelle, pas dans le code", None))
verifier("pas de passage des essais : rien, pas même le témoin ; tout vert : aucun essai", B.essais_rouges(None, {"essai:a": e(H, H, 1)}, H, A)["memoire"] == {}
         and {k: v for k, v in B.essais_rouges((9, 0, []), SV, H, A).items() if k not in ("memoire", "veille_lue")} == {"suite": [], "nuit": [], "donnees": []})
FIN29 = datetime.datetime(2026, 12, 29, 7, 30).timestamp()
san = lambda *t: dict(faits()["sante"], tests=t)
b = B.composer(faits(fin=FIN29, sante=san(246, 1, ["listes-regles"], ["listes-regles"]), memoire={"essai:listes-regles": e(AV, H, 2)}))
verifier("bilan : le rouge de listes-regles (3 films réels, 27 et 28/12) n'est plus le point à regarder",
         b["action"] is None and "Rien à faire." in b["texte"] and "rien à faire" in b["titre"]
         and "Santé : tests 245/246 (listes-regles : écart dans la médiathèque réelle, pas dans le code (depuis le 27/12)), sauvegarde OK" in b["texte"])
b = B.composer(faits(fin=FIN29, sante=san(246, 5, ["garder-trident", "notifs-20261227", "c", "d", "e"]), memoire=SV))
verifier("bilan : cinq essais rouges d'une seule nuit (matin du 28/12) : nommés en bref dans la santé, aucun point",
         b["action"] is None and "tests 241/246 (rouges cette nuit seulement : garder-trident, notifs-20261227, c et 2 autres)" in b["texte"])
b = B.composer(faits(fin=FIN29, sante=san(246, 2, ["kit-suite", "x"]), memoire=dict(SV, **{"essai:kit-suite": e(H, H, 1)})))
verifier("bilan : essai rouge deux nuits de suite : point nommé ; l'autre reste une mention",
         b["action"] == "tests en rouge 2 nuits de suite : kit-suite" and "À regarder : tests en rouge 2 nuits de suite : kit-suite." in b["texte"]
         and "tests 244/246 (rouge cette nuit seulement : x)" in b["texte"] and b["titre"] == "Bilan du matin : 1 point à regarder")
verifier("bilan : ancien état à trois éléments (jeux figés) toujours lu", "tests 16/18 (rouges cette nuit : vus, notes)"
         in B.composer(faits(sante=san(18, 2, ["vus", "notes"])))["texte"])
verifier("bilan : pas de passage des essais -> toujours un point", "les tests de la nuit n'ont pas tourné" in B.composer(faits(sante=dict(faits()["sante"], tests=None)))["texte"])
# lecture de l'état du lanceur : séries rouges de la catégorie « données-réelles » ; état d'avant (sans cette catégorie) : aucune
_lire, _now = B.lire_json, _time.time()
_etat = {"quand": _now - 3600, "total": 3, "rouges": ["listes-regles", "vus"],
         "series": [{"nom": "listes-regles", "ok": False, "code": 1, "categorie": "données-réelles"}, {"nom": "vus", "ok": False, "code": 1, "categorie": "faux-services"},
                    {"nom": "notes", "ok": True, "code": 0, "categorie": "persistance"}, "x"]}
try:
    B.lire_json = lambda f: _etat if f == "/var/lib/media-tests-nuit/dernier.json" else _lire(f)
    verifier("santé : 4e élément = séries rouges « données-réelles » de l'état du lanceur", B.sante(_now - 86400, _now)["tests"] == (3, 2, ["listes-regles", "vus"], ["listes-regles"]))
    _etat["series"][0]["categorie"] = "unitaire"
    verifier("santé : état écrit par l'ancien lanceur (listes-regles « unitaire ») : aucune série « données réelles »", B.sante(_now - 86400, _now)["tests"][3] == [])
    _etat["quand"] = _now - 31 * 3600
    verifier("santé : passage de plus de 30 h : pas de passage", B.sante(_now - 86400, _now)["tests"] is None)
finally:
    B.lire_json = _lire
with tempfile.TemporaryDirectory() as t:
    _anc, B.ETAT = B.ETAT, t
    try:
        _json.dump({"un point": e(H, H, 1), "essai:parti": e(H, H, 1), B.ESSAIS_SUIVIS: e(H, H, 1)}, open(t + "/points.json", "w"))
        B.memoire_essais_ecrire({"essai:a": e(H, A, 2), B.ESSAIS_SUIVIS: e(H, A, 2)})
        verifier("bilan unique : mémoire des essais rangée sans toucher aux autres points ; essai redevenu vert retiré",
                 _json.load(open(t + "/points.json")) == {"un point": e(H, H, 1), "essai:a": e(H, A, 2), B.ESSAIS_SUIVIS: e(H, A, 2)} and os.listdir(t) == ["points.json"])
    finally:
        B.ETAT = _anc
src_bm = open(SCRIPTS + "/bilan-matin.py", encoding="utf-8").read()
verifier("mémoire des essais : écrite seulement à un vrai envoi réussi (jamais en simulation ni en essai)",
         'if ok and "--essai" not in a:' in src_bm and src_bm.index("(simulation : rien envoyé, rien écrit ; bilan unique") < src_bm.index("memoire_essais_ecrire(b["))

print("=> %d vérifications, %d échec(s)" % (N[0], len(ECHECS)))
sys.exit(1 if ECHECS else 0)
