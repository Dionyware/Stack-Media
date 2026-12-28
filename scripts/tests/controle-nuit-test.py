#!/usr/bin/env python3
"""controle-nuit-test.py (audits-20261227) : contrôles ajoutés au contrôle de la nuit et au bilan du matin. Hors ligne, aucun envoi,
aucun vrai service joint (faux cgroups, faux journaux, faux Radarr/Sonarr, faux ntfy), tout dans un dossier temporaire.
  1. secrets en clair dans les journaux : nom du fichier et nombre seulement, jamais la valeur ; valeurs masquées et bases ignorées ; vieux
     journaux encore sur le disque toujours lus (reprise du 27/12) ;
  2. mémoire des conteneurs : premier relevé, saturation stable redite chaque jour, cache de pages (peu d'anon) sans « à voir », processus
     tué, recréation (compteurs remis à zéro), état écrit seulement avec --appliquer ;
  3. corbeille de Radarr/Sonarr comparée à corbeille.JOURS (faux Arr) ;
  4. code de sortie : anomalies et notification non partie -> 1 (après la tuile Homepage) ; partie, ou rien à signaler -> 0 ;
  5. bilan du matin : lancements par jour des minuteries à intervalle court (fausse sortie de systemctl show), dits seulement si neufs,
     changés ou une fois par semaine ; « à voir » des contrôles du 27/12 repris pour l'administrateur ;
  6. erreur interne d'un contrôle « à voir » : jamais urgente (lib_commun.CONTROLES_NON_URGENTS).
usage : python3 -I controle-nuit-test.py"""
import importlib.util, json, os, shutil, sys, tempfile, time

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="controle-nuit-test-")
sys.dont_write_bytecode = True
sys.path.insert(0, SCRIPTS)
os.environ["NTFY_ESSAI"] = "1"
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    OK, KO = OK + bool(cond), KO + (not cond)
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond else " : %s" % (detail,)))


def charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


cn = charger("controle_nuit_audits", os.path.join(SCRIPTS, "controle-nuit.py"))
cn.ETAT = TMP + "/etat"
MAINTENANT = time.time()


def derniere(nom):
    return [r for r in cn.R if r["nom"] == nom][-1]


# ---------------------------------------------------------------- 1. secrets en clair dans les journaux
CLE = "abcdef0123456789abcdef0123456789"          # fausse clé
J = TMP + "/pile"
for d in cn.JOURNAUX_APPS:
    os.makedirs(os.path.join(J, d))
open(J + "/config/bazarr/log/bazarr.log", "w").write(
    "GET http://sonarr:8989/api/v3/series?apikey=%s HTTP/1.1\nGET /api/x?apikey=%s&b=1\nrien ici\n" % (CLE, CLE))
open(J + "/config/sonarr/logs/sonarr.txt", "w").write("Authorization: Bearer %s\nhttp://x/?apikey=(removed)\ntoken=***\n" % CLE)
open(J + "/config/radarr/logs/radarr.txt", "w").write("Radarr démarré, rien de secret ; my_token=%s ne compte pas\n" % CLE)
open(J + "/config/radarr/logs/logs.db", "w").write("apikey=%s\n" % CLE)                         # base : jamais lue
vieux = J + "/config/bazarr/log/bazarr.log.2026-12-22"
open(vieux, "w").write("apikey=%s\n" % CLE)
os.utime(vieux, (MAINTENANT - 5 * 86400, MAINTENANT - 5 * 86400))                             # journal renommé, vieux de 5 jours, toujours là
NOM_S = "Secrets en clair dans les journaux"
t = cn.secrets_journaux(J)
r = derniere(NOM_S)
verifier("secrets : fichiers et nombre d'occurrences, vieux journal compris", t == {"bazarr/log/bazarr.log": 2, "bazarr/log/bazarr.log.2026-12-22": 1,
                                                                                  "sonarr/logs/sonarr.txt": 1}, t)
verifier("secrets : la valeur n'est jamais remontée", CLE not in json.dumps(cn.R) and CLE[:8] not in r["detail"], r)
verifier("secrets : « à voir », jamais une anomalie", not r["ok"] and not r["grave"], r)
for f in ("bazarr/log/bazarr.log", "sonarr/logs/sonarr.txt"):
    os.remove(J + "/config/" + f)
t = cn.secrets_journaux(J)
r = derniere(NOM_S)
verifier("secrets : clé restée dans un journal de 5 jours -> toujours « à voir » (reprise du 27/12)",
         t == {"bazarr/log/bazarr.log.2026-12-22": 1} and not r["ok"] and not r["grave"], (t, r))
os.remove(vieux)
cn.secrets_journaux(J)
r = derniere(NOM_S)
verifier("secrets : rien de clair -> OK", r["ok"] and "aucun" in r["detail"], r)

# ---------------------------------------------------------------- 2. mémoire des conteneurs
CG = TMP + "/cgroup"


def cgroup(nom, mx, oom_kill=0, full_us=0, anon=100 * 2 ** 20, limite=2 * 2 ** 30):
    d = os.path.join(CG, nom)
    os.makedirs(d, exist_ok=True)
    open(d + "/memory.stat", "w").write("anon %d\nfile %d\nkernel 0\n" % (anon, 500 * 2 ** 20))
    open(d + "/memory.max", "w").write("%s\n" % (limite or "max"))
    open(d + "/memory.events", "w").write("low 0\nhigh 0\nmax %d\noom 0\noom_kill %d\noom_group_kill 0\n" % (mx, oom_kill))
    open(d + "/memory.pressure", "w").write("some avg10=0.00 avg60=0.00 avg300=0.00 total=%d\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=%d\n" % (full_us, full_us))
    return d


ETAT_M = TMP + "/etat/memoire.json"
NOM_M = "Mémoire des conteneurs (depuis le dernier contrôle)"   # audits-20261227 (remarques) : plus « depuis la veille »
cont = {"media-radarr": ("id1", cgroup("radarr", 100000)), "media-sonarr": ("id2", cgroup("sonarr", 0))}
cn.memoire_conteneurs(cont, ecrire=False, maintenant=MAINTENANT, etat=ETAT_M)
verifier("mémoire : sans --appliquer, rien écrit", not os.path.exists(ETAT_M))
pb = cn.memoire_conteneurs(cont, ecrire=True, maintenant=MAINTENANT, etat=ETAT_M)
r = derniere(NOM_M)
verifier("mémoire : premier relevé, rien à comparer", pb == [] and r["ok"] and "premier relevé" in r["detail"] and os.path.exists(ETAT_M), r)
GO2 = 2 * 2 ** 30
cgroup("radarr", 160000, anon=int(GO2 * 0.9))                             # +60 000 « max » en un jour, mémoire propre à 90 % de la limite
pb = cn.memoire_conteneurs(cont, ecrire=True, maintenant=MAINTENANT + 86400, etat=ETAT_M)
r = derniere(NOM_M)
verifier("mémoire : limite atteinte, mémoire propre près de la limite -> « à voir », jamais grave",
         len(pb) == 1 and "radarr" in pb[0] and "60000" in pb[0] and "90 %" in pb[0] and not r["ok"] and not r["grave"], (pb, r))
cgroup("radarr", 190000, anon=int(GO2 * 0.9))                             # +30 000 : moins que la veille, saturation toujours là
pb = cn.memoire_conteneurs(cont, ecrire=True, maintenant=MAINTENANT + 2 * 86400, etat=ETAT_M)
r = derniere(NOM_M)
verifier("mémoire : saturation stable (moins que la veille) -> toujours « à voir » (reprise du 27/12)", len(pb) == 1 and "30000" in pb[0] and not r["ok"], (pb, r))
cgroup("radarr", 6190000, anon=260 * 2 ** 20)                             # cas de Bazarr : 6 millions de « max », anon 13 % : cache de pages
pb = cn.memoire_conteneurs(cont, ecrire=True, maintenant=MAINTENANT + 2.5 * 86400, etat=ETAT_M)
r = derniere(NOM_M)
verifier("mémoire : millions de « max » avec peu d'anon (cache de pages) -> dit, sans « à voir »", pb == [] and r["ok"] and "radarr 6000000" in r["detail"]
         and "cache récupérable" in r["detail"], (pb, r))
cgroup("radarr", 6190000, anon=int(GO2 * 0.95), limite=0)                 # sans limite (memory.max « max ») : jamais de « à voir » sur les « max »
verifier("mémoire : sans limite lisible -> pas de pourcentage inventé", cn.lire_memoire_cgroup(CG + "/radarr")["limite"] == 0)
# audits-20261227 (remarques) : la garantie va jusqu'au contrôle lui-même : +100 000 « max », anon énorme, mais aucune limite -> aucun « à voir »
cgroup("radarr", 6290000, anon=int(GO2 * 0.95), limite=0)
pb = cn.memoire_conteneurs(cont, ecrire=True, maintenant=MAINTENANT + 2.7 * 86400, etat=ETAT_M)
r = derniere(NOM_M)
verifier("mémoire : sans limite lisible, +100 000 « max » -> aucun « à voir » (dit en information)", pb == [] and r["ok"] and "radarr 100000" in r["detail"], (pb, r))
cgroup("sonarr", 0, oom_kill=1, full_us=45 * 10 ** 6)
pb = cn.memoire_conteneurs(cont, ecrire=True, maintenant=MAINTENANT + 3 * 86400, etat=ETAT_M)
verifier("mémoire : processus tué et attente de la mémoire signalés", any("tué" in x for x in pb) and any("45 s" in x for x in pb), pb)
cont["media-radarr"] = ("id-neuf", cgroup("radarr-neuf", 500))         # recréation : nouvel identifiant, compteurs repartis de zéro
pb = cn.memoire_conteneurs(cont, ecrire=True, maintenant=MAINTENANT + 4 * 86400, etat=ETAT_M)
e = json.load(open(ETAT_M))
verifier("mémoire : recréation -> compté depuis zéro, pas de faux recul", e["media-radarr"]["id"] == "id-neuf" and e["media-radarr"]["delta_max"] == 500 and not any("radarr" in x for x in pb), (pb, e))
verifier("mémoire : cgroup illisible ignoré, jamais d'exception", cn.memoire_conteneurs({"media-x": ("z", TMP + "/absent")}, ecrire=False, etat=ETAT_M) == [])

# ---------------------------------------------------------------- 3. corbeille de Radarr et Sonarr (faux Arr)
JOURS = charger("corbeille_essai", os.path.join(os.path.dirname(SCRIPTS), "config/demandes/app/corbeille.py")).JOURS


def faux_arr(reglages):
    vus = []

    def get(app, chemin):
        vus.append((app, chemin))
        return (200, reglages[app]) if app in reglages else (0, None)
    return get, vus


get, vus = faux_arr({"radarr": {"recycleBin": "/data/library/.corbeille/films", "recycleBinCleanupDays": JOURS},
                     "sonarr": {"recycleBin": "/data/library/.corbeille/series", "recycleBinCleanupDays": 0}})
pb = cn.corbeille_arr(get)
r = derniere("Corbeille de Radarr et Sonarr")
verifier("corbeille : délais suffisants -> OK, lecture seule (GET mediamanagement)", pb == [] and r["ok"] and set(vus) == {("radarr", "/config/mediamanagement"), ("sonarr", "/config/mediamanagement")}, (r, vus))
get, _ = faux_arr({"radarr": {"recycleBin": "/c", "recycleBinCleanupDays": JOURS - 1}, "sonarr": {"recycleBin": "", "recycleBinCleanupDays": 30}})
pb = cn.corbeille_arr(get)
r = derniere("Corbeille de Radarr et Sonarr")
verifier("corbeille : plus courte que la page, ou absente -> « à voir »", len(pb) == 2 and "Radarr vide sa corbeille après %d j" % (JOURS - 1) in pb[0] and "pas de corbeille" in pb[1]
         and not r["ok"] and not r["grave"], (pb, r))
get, _ = faux_arr({})
pb = cn.corbeille_arr(get)
verifier("corbeille : Arr injoignables -> dit, jamais grave", len(pb) == 2 and not derniere("Corbeille de Radarr et Sonarr")["grave"], pb)

# ---------------------------------------------------------------- 4. code de sortie du contrôle de la nuit
import lib_commun as lc
appels = {"ntfy": 0, "homepage": 0}
vrai_ntfy = lc.ntfy


def lancer(anomalie, envoi):
    cn.R.clear()
    for f in ("pages", "chaine", "environnement", "adresses_tailscale", "coherence", "lecture_telephone", "calendrier",
              "automatismes_sautes", "essais_muets", "secrets_journaux", "corbeille_arr"):
        setattr(cn, f, (lambda: cn.note("Pages", "Ombi 3579", False, "HTTP injoignable")) if anomalie and f == "pages" else (lambda: None))
    cn.sh = lambda *a, **k: appels.__setitem__("homepage", appels["homepage"] + ("homepage-etat" in " ".join(a))) or ""

    def faux(*a, **k):
        appels["ntfy"] += 1
        return envoi
    lc.ntfy = faux
    argv, sys.argv = sys.argv, ["controle-nuit.py", "--appliquer"]
    try:
        return cn.main()
    finally:
        sys.argv = argv


avant = dict(appels)
rc = lancer(True, False)
verifier("sortie : anomalie et notification non partie -> 1, après la tuile Homepage et l'état",
         rc == 1 and appels["ntfy"] == avant["ntfy"] + 1 and appels["homepage"] == avant["homepage"] + 1 and os.path.exists(cn.ETAT + "/dernier.json"), (rc, appels))
verifier("sortie : anomalie notifiée -> 0", lancer(True, True) == 0)
n = appels["ntfy"]
verifier("sortie : rien à signaler -> 0, aucune notification", lancer(False, False) == 0 and appels["ntfy"] == n)
lc.ntfy = vrai_ntfy

# ---------------------------------------------------------------- 5. bilan du matin : lancements des minuteries
bm = charger("bilan_matin_audits", os.path.join(SCRIPTS, "bilan-matin.py"))
SHOW = """Id=media-vus.timer
ActiveState=active
TimersMonotonic={ OnUnitActiveUSec=1min ; next_elapse=1w 10h 30min 56.098932s }
TimersMonotonic={ OnBootUSec=3min ; next_elapse=3min }

Id=media-garde-devnull.timer
ActiveState=active
TimersMonotonic={ OnUnitActiveUSec=10min ; next_elapse=1w }

Id=media-ecran-noir.timer
ActiveState=active
TimersMonotonic={ OnUnitInactiveUSec=30s ; next_elapse=1w }

Id=media-sauvegarde.timer
ActiveState=active
TimersMonotonic={ OnUnitActiveUSec=1d ; next_elapse=1w }

Id=media-box-sonde.timer
ActiveState=inactive
TimersMonotonic={ OnUnitActiveUSec=1min ; next_elapse=0 }
"""
lf = bm.lancements_fond(SHOW)
verifier("bilan : lancements par jour (actives, 15 min au plus)", lf["unites"] == {"media-vus": 1440, "media-garde-devnull": 144, "media-ecran-noir": 2880}
         and lf["total"] == 4464 and lf["minute"] == ["media-ecran-noir", "media-vus"], lf)
ligne = bm.ligne_lancements(lf)
verifier("bilan : une ligne courte pour l'administrateur", ligne and "4\u202f464 lancements par jour" in ligne and "2 chaque minute : ecran-noir, vus" in ligne, ligne)
verifier("bilan : rien de lisible -> pas de ligne", bm.ligne_lancements(bm.lancements_fond("")) is None and bm.ligne_lancements(None) is None)
# reprise du 27/12 : information fixe -> dite le premier jour, quand le compte change, puis une fois par semaine
import datetime
mem, dits = {}, []
for i in range(13):
    jour = datetime.date(2026, 12, 1) + datetime.timedelta(days=i)
    texte = ligne if i != 4 else ligne.replace("4\u202f464", "4\u202f465")      # le 5e jour, le compte change, puis revient
    nouv = {}
    dits.append(bm.dire_lancements(texte, mem, nouv, str(jour - datetime.timedelta(days=1)), str(jour)))
    mem = nouv
verifier("bilan : lancements dits le 1er jour, au changement, au retour, puis 7 jours après", dits == [True, False, False, False, True, True] + [False] * 6 + [True], dits)
nouv = {}
verifier("bilan : deuxième passage le même jour -> même réponse", bm.dire_lancements(ligne, {"fond:" + ligne: {"premier": "x", "dernier": "2026-12-09", "n": 1}},
                                                                                     nouv, "2026-12-08", "2026-12-09") and nouv)
verifier("bilan : pas de ligne -> rien dit, rien noté", bm.dire_lancements(None, {}, {}, "a", "b") is False)
CTRL = {"controles": [
    {"nom": "Mémoire des conteneurs (depuis le dernier contrôle)", "ok": False, "grave": False, "detail": "radarr : limite atteinte 60000 fois, mémoire propre à 90 % de la limite (limites : compose.yaml, décision de jmorin)"},
    {"nom": "Secrets en clair dans les journaux", "ok": False, "grave": False, "detail": "bazarr/log/bazarr.log.2026-12-22 : 2 (constat)"},
    {"nom": "Corbeille de Radarr et Sonarr", "ok": True, "grave": False, "detail": "Radarr 7 j"},
    {"nom": "Essais muets (24 h)", "ok": False, "grave": False, "detail": "autre « à voir », déjà traité ailleurs"},
    {"nom": "Ombi 3579", "ok": False, "grave": True, "detail": "HTTP injoignable"}]}
av = bm.avoir_controles(CTRL)
verifier("bilan : « à voir » mémoire et secrets repris pour l'administrateur, sans la valeur ni la parenthèse",
         av == ["mémoire des conteneurs : radarr : limite atteinte 60000 fois, mémoire propre à 90 % de la limite",
                "clé écrite en clair dans un journal (bazarr/log/bazarr.log.2026-12-22 : 2) : constat"], av)
verifier("bilan : contrôle absent -> rien", bm.avoir_controles(None) == [] and bm.avoir_controles({}) == [])
# audits-20261227 (remarques) : de bout en bout dans partie_admin : « À voir » le premier jour, puis « Déjà signalé » le lendemain même si
# les chiffres ont changé (cle_point remplace les chiffres par #), et redit comme neuf quand le texte change vraiment.
def admin(ctrl, jour, mem):
    d = {"messages": [], "erreurs": [], "memoire": mem, "sante": {"controle": ctrl}}
    L, _, _, nouv, _ = bm.partie_admin(d, str(jour - datetime.timedelta(days=1)), str(jour))
    return "\n".join(l for l, _ in L), nouv


J1 = datetime.date(2026, 12, 27)
t1, m1 = admin(CTRL, J1, {})
CTRL2 = json.loads(json.dumps(CTRL).replace("60000", "31234").replace("90 %", "88 %"))
t2, m2 = admin(CTRL2, J1 + datetime.timedelta(days=1), m1)
verifier("bilan : mémoire des conteneurs « À voir » le 1er jour", "À voir sans urgence" in t1 and "mémoire des conteneurs : radarr" in t1 and "Déjà signalé" not in t1, t1)
verifier("bilan : le lendemain, autres chiffres -> « Déjà signalé » (depuis le 27/12), plus « À voir »",
         "Déjà signalé, rien de neuf" in t2 and "(depuis le 27/12)" in t2 and "mémoire des conteneurs" not in t2.split("Déjà signalé")[0], t2)
CTRL3 = json.loads(json.dumps(CTRL))
CTRL3["controles"][0]["detail"] = "radarr : 1 processus tué(s) faute de mémoire (limites : compose.yaml, décision de jmorin)"
t3, _ = admin(CTRL3, J1 + datetime.timedelta(days=2), m2)
verifier("bilan : autre constat le surlendemain -> redit en « À voir »", "À voir sans urgence" in t3 and "processus tué" in t3.split("Déjà signalé")[0], t3)

# ---------------------------------------------------------------- 6. erreur interne d'un contrôle « à voir » : jamais urgente (reprise du 27/12)
msg = "\n".join("• %s : erreur interne du contrôle (ValueError)" % f for f in ("automatismes_sautes", "essais_muets", "secrets_journaux", "corbeille_arr"))
verifier("politique : erreur interne de secrets_journaux, corbeille_arr, automatismes_sautes, essais_muets -> pas urgente", lc.controles_urgents(msg) == [], lc.controles_urgents(msg))
verifier("politique : une vraie panne reste urgente", lc.controles_urgents("• Ombi 3579 : HTTP injoignable\n• secrets_journaux : x") == ["Ombi 3579"])

shutil.rmtree(TMP, ignore_errors=True)
print("%d vérifications, %d échec(s)" % (OK + KO, KO))
sys.exit(1 if KO else 0)
