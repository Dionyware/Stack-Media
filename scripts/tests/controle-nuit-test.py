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
  6. erreur interne d'un contrôle « à voir » : jamais urgente (lib_commun.CONTROLES_NON_URGENTS) ;
  7. (chaine-nuit-perf-20261228) imports en attente avec avertissement depuis plus de 6 h (cas réel « Série Fictive - Film.mkv ») ;
  9. (chaine-nuit-perf-20261228) racine du montage AllDebrid lue dans un sous-processus borné : un montage figé ne fige plus le contrôle ;
  8. (chaine-nuit-perf-20261228) fournisseurs Bazarr en pause (faux Bazarr) : « à voir », nom et statut seulement, jamais d'identifiant ;
 11. (audit-arr-20261229) avertissements utiles de la santé Radarr/Sonarr (indexeur en pause, client, dossier racine) en « à voir »,
     UpdateCheck ignoré ; définitions Prowlarr au même id dans deux fichiers (cas réel torrentleech.avant-agent-20261226.yml) en « à voir » ;
 12. (controles-episodes-profils-20261229) épisodes rattachés à un autre épisode que celui de leur nom et profils Bazarr contraires à la
     langue des épisodes : deux lignes « à voir », jamais une anomalie ; rapport demandé seulement avec --appliquer ;
 10. (fiabilite-suite-20261228) sonde restée bloquée après le rapport : l'unité a KillMode=process et l'enveloppe fait « exec » (le
     programme principal vu par systemd est python3) ; avec --systemd (root, à la main) : preuve par exécution dans deux unités
     transitoires (systemd-run, rien d'installé) d'une copie de l'enveloppe et d'un faux contrôle qui laisse un sous-processus sourd à
     SIGTERM : KillMode=control-group attend TimeoutStopSec, KillMode=process finit tout de suite.
usage : python3 -I controle-nuit-test.py [--systemd]"""
import importlib.util, json, os, re, shutil, signal, subprocess, sys, tempfile, time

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
VRAI_FOURNISSEURS = cn.fournisseurs_bazarr   # la partie 4 remplace les contrôles de main() par des faux
VRAI_DEFINITIONS = cn.definitions_prowlarr   # idem (audit-arr-20261229)
VRAI_EPISODES_PROFILS = cn.episodes_et_profils   # idem (controles-episodes-profils-20261229)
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
              "automatismes_sautes", "essais_muets", "secrets_journaux", "corbeille_arr", "fournisseurs_bazarr", "definitions_prowlarr",
              "episodes_et_profils"):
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

# ---------------------------------------------------------------- 7. imports en attente avec avertissement (chaine-nuit-perf-20261228)
T7 = 1798466400                                    # 28/12/2026 14:00 UTC
iso = lambda h: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(T7 - h * 3600))
IMPORT_FICTIF = {"title": "Série Fictive - Film.mkv", "trackedDownloadState": "importPending", "trackedDownloadStatus": "warning", "added": iso(11.75),
          "statusMessages": [{"title": "Série Fictive - Film.mkv", "messages": ["Unable to parse file"]}]}
b = cn.imports_bloques([IMPORT_FICTIF], T7)
verifier("imports : importPending + warning depuis plus de 6 h -> bloqué (cas réel, titre inventé)", len(b) == 1 and b[0].startswith("Série Fictive - Film.mkv"), b)
verifier("imports : la raison de Radarr est dite", "Unable to parse file" in b[0], b)
verifier("imports : importPending + warning depuis 2 h -> pas encore", cn.imports_bloques([dict(IMPORT_FICTIF, added=iso(2))], T7) == [])
verifier("imports : importPending sans avertissement (ok), même vieux -> pas bloqué",
         cn.imports_bloques([dict(IMPORT_FICTIF, trackedDownloadStatus="ok")], T7) == [])
verifier("imports : téléchargement en cours avec avertissement (downloading) -> pas bloqué",
         cn.imports_bloques([dict(IMPORT_FICTIF, trackedDownloadState="downloading")], T7) == [])
verifier("imports : importBlocked, importFailed, failedPending et statut error toujours vus (comme avant)",
         len(cn.imports_bloques([dict(IMPORT_FICTIF, trackedDownloadState=e, trackedDownloadStatus="ok", title=e) for e in cn.ETATS_BLOQUES]
                                + [dict(IMPORT_FICTIF, trackedDownloadState="downloading", trackedDownloadStatus="error", title="err")], T7)) == 4)
verifier("imports : file vide, sans date ou mal formée -> rien, sans erreur",
         cn.imports_bloques([], T7) == [] and cn.imports_bloques(None, T7) == [] and cn.imports_bloques([dict(IMPORT_FICTIF, added=None), "x", {}], T7) == [])
# chaine() n'est pas lancée ici (elle lit le vrai montage et de vrais fichiers) : on vérifie qu'elle passe bien par imports_bloques
src = open(os.path.join(SCRIPTS, "controle-nuit.py"), encoding="utf-8").read().split("def chaine()")[1].split("\ndef ")[0]
verifier("chaîne : la note « Imports » de Radarr et de Sonarr vient de imports_bloques", "bloques = imports_bloques(" in src and '"Imports %s"' in src, src[:200])

# ---------------------------------------------------------------- 8. fournisseurs Bazarr (chaine-nuit-perf-20261228)
NOM_F = "Fournisseurs Bazarr"
SECRET = "MotDePasse-Tres-Secret"
vus = []


def faux_bazarr(url, entetes=None, delai=15):
    vus.append((url, dict(entetes or {})))
    return 200, {"data": [{"name": "gestdown", "status": "Good", "retry": "-"},
                          {"name": "opensubtitlescom", "status": "AuthenticationError", "retry": "in 5 hours", "password": SECRET},
                          {"name": "subf2m", "status": "Good", "retry": "-"}]}


cn.fournisseurs_bazarr = VRAI_FOURNISSEURS
cn.R.clear()
p = cn.fournisseurs_bazarr(faux_bazarr)
r = derniere(NOM_F)
verifier("fournisseurs : opensubtitlescom en AuthenticationError -> « à voir », nommé", not r["ok"] and not r["grave"]
         and "opensubtitlescom (AuthenticationError, nouvel essai dans 5 h)" in r["detail"], r)
verifier("fournisseurs : dit où corriger, sans aucun identifiant", "Réglages, Fournisseurs" in r["detail"] and SECRET not in json.dumps(cn.R) and SECRET not in str(p), r)
verifier("fournisseurs : un seul GET, sur /api/providers", len(vus) == 1 and vus[0][0].endswith("/api/providers"), vus)
cn.R.clear()
cn.fournisseurs_bazarr(lambda *a, **k: (200, {"data": [{"name": "gestdown", "status": "Good", "retry": "-"}]}))
verifier("fournisseurs : tous bons -> rien à voir", derniere(NOM_F)["ok"] and "1 fournisseur(s)" in derniere(NOM_F)["detail"], derniere(NOM_F))
cn.R.clear()
cn.fournisseurs_bazarr(lambda *a, **k: (200, {"data": [{"name": "x<script>$(id)", "status": "Throttled; rm -rf", "retry": "$(reboot)"}]}))
r = derniere(NOM_F)
verifier("fournisseurs : nom et statut filtrés (données, jamais du texte libre)", "<" not in r["detail"] and "$" not in r["detail"] and ";" not in r["detail"].split("en pause : ")[1], r)
for faux, quoi in ((lambda *a, **k: (0, None), "Bazarr injoignable"), (lambda *a, **k: (401, None), "clé refusée"), (lambda *a, **k: (200, ["x"]), "réponse inattendue")):
    cn.R.clear()
    verifier("fournisseurs : %s -> « à voir », jamais une anomalie" % quoi, cn.fournisseurs_bazarr(faux) is None and not derniere(NOM_F)["ok"] and not derniere(NOM_F)["grave"])


def casse(*a, **k):
    raise ValueError("cassé")


cn.R.clear()
verifier("fournisseurs : ne lève jamais", cn.fournisseurs_bazarr(casse) is None and "ValueError" in derniere(NOM_F)["detail"] and not derniere(NOM_F)["grave"])
verifier("fournisseurs : appelé par main()", "fournisseurs_bazarr" in open(os.path.join(SCRIPTS, "controle-nuit.py"), encoding="utf-8").read().split("def main()")[1])

# ---------------------------------------------------------------- 11. santé Arr et définitions Prowlarr (audit-arr-20261229)
sante = [{"source": "UpdateCheck", "type": "warning", "message": "Une nouvelle mise à jour est disponible"},
         {"source": "IndexerStatusCheck", "type": "warning", "message": "Indexers unavailable due to failures:\n C411 (Prowlarr)"},
         {"source": "DownloadClientStatusCheck", "type": "error", "message": "x"}, "pas un dict", {"type": "warning"}]
u = cn.avertissements_utiles(sante)
verifier("santé : indexeur en pause retenu, message sur une ligne", u == ["IndexerStatusCheck : Indexers unavailable due to failures: C411 (Prowlarr)"], u)
verifier("santé : mise à jour disponible ignorée, réponse inattendue sans exception",
         cn.avertissements_utiles([{"source": "UpdateCheck", "type": "warning"}]) == [] and cn.avertissements_utiles(None) == [] and cn.avertissements_utiles({"a": 1}) == [])
verifier("santé : la ligne « Avertissements » est appelée par chaine()", "avertissements_utiles(h)" in open(os.path.join(SCRIPTS, "controle-nuit.py"), encoding="utf-8").read().split("def chaine()")[1].split("def ")[0])
NOM_D = "Définitions Prowlarr en double"
cn.definitions_prowlarr = VRAI_DEFINITIONS
D = TMP + "/Definitions"
os.makedirs(D + "/Custom")
open(D + "/torrentleech.yml", "w").write("---\nid: torrentleech\nname: TorrentLeech\n")
open(D + "/c411.yml", "w").write("---\nid: c411\n")
open(D + "/notes.txt", "w").write("id: torrentleech\n")             # pas un .yml : ignoré
cn.R.clear()
verifier("définitions : un fichier par id -> rien à voir", cn.definitions_prowlarr(D) == {} and derniere(NOM_D)["ok"] and "2 définitions" in derniere(NOM_D)["detail"], derniere(NOM_D))
open(D + "/torrentleech.avant-agent-20261226.yml", "w").write("---\nid: torrentleech\nname: TorrentLeech\n")
open(D + "/Custom/c411.yml", "w").write("---\nid: 'c411'\n")
cn.R.clear()
d = cn.definitions_prowlarr(D)
r = derniere(NOM_D)
verifier("définitions : copie au même id (dossier et Custom/) -> « à voir », fichiers nommés",
         set(d) == {"torrentleech", "c411"} and "torrentleech.avant-agent-20261226.yml" in d["torrentleech"] and "Custom/c411.yml" in d["c411"]
         and not r["ok"] and not r["grave"] and "sauvegardes/" in r["detail"], (d, r))
cn.R.clear()
verifier("définitions : dossier absent -> « à voir », jamais une anomalie", cn.definitions_prowlarr(TMP + "/absent") is None and not derniere(NOM_D)["ok"] and not derniere(NOM_D)["grave"])
verifier("définitions : appelé par main()", "definitions_prowlarr" in open(os.path.join(SCRIPTS, "controle-nuit.py"), encoding="utf-8").read().split("def main()")[1])

# ---------------------------------------------------------------- 9. montage figé : le contrôle ne se fige plus (chaine-nuit-perf-20261228)
os.makedirs(TMP + "/montage/a")
open(TMP + "/montage/b", "w").close()
verifier("montage : entrées de la racine comptées (sans . ni ..)", cn.lister_borne(TMP + "/montage") == 2, cn.lister_borne(TMP + "/montage"))
verifier("montage : dossier absent -> raison courte, pas d'exception", cn.lister_borne(TMP + "/absent") == "dossier introuvable", cn.lister_borne(TMP + "/absent"))
open(TMP + "/mountinfo", "w").write("36 25 0:31 / /srv/media/debrid rw,nosuid - fuse.rclone decypharr rw\n40 25 8:1 / /srv/mon\\040disque rw - ext4 /dev/sda1 rw\n")
verifier("montage : point de montage reconnu dans mountinfo (espace compris), sans rien lire dessus",
         cn.est_monte("/srv/media/debrid", TMP + "/mountinfo") and cn.est_monte("/srv/mon disque", TMP + "/mountinfo")
         and not cn.est_monte("/srv/media", TMP + "/mountinfo") and not cn.est_monte("/x", TMP + "/absent"))
t0 = time.time()
r = cn.lister_borne("/", delai=1, commande=["sleep", "30"])
verifier("montage : lecture figée -> None en environ 1 s, sans attendre le processus", r is None and time.time() - t0 < 5, (r, time.time() - t0))
open(TMP + "/gros", "wb").write(b"x" * 100000)
verifier("lecture : 64 Kio lus, pas plus ; fichier absent -> raison ; lecture figée -> None", cn.lire_borne(TMP + "/gros") == 65536
         and cn.lire_borne(TMP + "/absent") == "dossier introuvable" and cn.lire_borne(TMP + "/gros", delai=1, commande=["sleep", "30"]) is None)
src = open(os.path.join(SCRIPTS, "controle-nuit.py"), encoding="utf-8").read().split("def chaine()")[1].split("\ndef environnement")[0]
verifier("montage : chaine() ne lit plus rien elle-même sur le montage (ni os.listdir, ni os.path.ismount, ni open) et saute le lien si le montage est figé",
         "os.listdir(mnt)" not in src and "os.path.ismount(mnt)" not in src and "lister_borne(mnt)" in src and "open(f, \"rb\")" not in src
         and "non tentée : montage AllDebrid figé" in src)
verifier("montage : c'est le point de montage réel qui est contrôlé (…/debrid/alldebrid), plus son dossier parent",
         cn.MONTAGE_RACINE == "/srv/media/debrid/alldebrid" and "mnt = MONTAGE_RACINE" in src and "est_monte(mnt)" in src)

# ------------------------------------------------------------------ 10. sonde restée bloquée : l'unité n'attend plus (KillMode=process)
unite = open(os.path.join(SCRIPTS, "media-controle-nuit.service"), encoding="utf-8").read()
actif = [l.strip() for l in unite.splitlines() if l.strip() and not l.lstrip().startswith("#")]
enveloppe = open(os.path.join(SCRIPTS, "controle-nuit.sh"), encoding="utf-8").read()
verifier("unité : Type=oneshot, KillMode=process, délai de 15 min gardé, lancée par l'enveloppe en --appliquer",
         "Type=oneshot" in actif and "KillMode=process" in actif and "TimeoutStartSec=15min" in actif
         and "ExecStart=/srv/media-stack/scripts/controle-nuit.sh --appliquer" in actif, actif)
ligne = next((l for l in enveloppe.splitlines() if l.strip().startswith("--simuler|--appliquer)")), "")
verifier("enveloppe : --appliquer remplace le shell par python3 (exec) : KillMode=process vise le contrôle, pas le shell",
         re.search(r"\)\s*exec /usr/bin/python3 -I \"\$S/controle-nuit\.py\" \"\$1\" ;;", ligne) is not None, ligne)
src_cn = open(os.path.join(SCRIPTS, "controle-nuit.py"), encoding="utf-8").read()
sans_delai = [m.group(0)[:80] for m in re.finditer(r"subprocess\.run\([^\n]*", src_cn) if "timeout=" not in m.group(0)]
verifier("contrôle : chaque subprocess.run a un délai (aucun sous-processus n'est laissé à systemd)", not sans_delai, sans_delai)

if "--systemd" in sys.argv[1:]:
    if os.geteuid() != 0 or not shutil.which("systemd-run"):
        verifier("--systemd : root et systemd-run nécessaires", False)
    else:
        D = tempfile.mkdtemp(prefix="controle-nuit-fige-", dir="/var/tmp")
        open(D + "/controle-nuit.py", "w").write(
            "import subprocess, sys\n"
            "p = subprocess.Popen(['bash', '-c', \"trap '' TERM; sleep 40\"], start_new_session=True)   # sonde sourde à SIGTERM\n"
            "open(sys.argv[2], 'w').write(str(p.pid))\n"
            "print('rapport parti')\n")
        # même forme que controle-nuit.sh : shebang bash, set -euo pipefail, case, exec python3 -I
        open(D + "/controle-nuit.sh", "w").write(
            "#!/usr/bin/env bash\nset -euo pipefail\nS=%s\ncase \"${1:-}\" in\n"
            "  --simuler|--appliquer) exec /usr/bin/python3 -I \"$S/controle-nuit.py\" \"$1\" \"$2\" ;;\n  *) exit 2 ;;\nesac\n" % D)
        os.chmod(D + "/controle-nuit.sh", 0o755)
        mesures = {}
        for mode_kill in ("control-group", "process"):
            pidf = "%s/pid-%s" % (D, mode_kill)
            nom = "essai-controle-nuit-fige-%d-%s" % (os.getpid(), mode_kill)
            t0 = time.time()
            r = subprocess.run(["systemd-run", "--quiet", "--wait", "--collect", "--unit=" + nom, "-p", "Type=oneshot", "-p", "KillMode=" + mode_kill,
                                "-p", "TimeoutStopSec=8", "-p", "Nice=19", "-p", "IOSchedulingClass=idle", "-p", "StandardOutput=null",
                                D + "/controle-nuit.sh", "--appliquer", pidf], capture_output=True, text=True, timeout=120)
            duree = time.time() - t0
            pid = int(open(pidf).read()) if os.path.exists(pidf) else 0
            vivant = bool(pid) and os.path.exists("/proc/%d" % pid)
            mesures[mode_kill] = (r.returncode, round(duree, 1), vivant)
            if vivant:                                   # le reste est à nous : on le retire (groupe de la sonde seulement)
                try:
                    os.killpg(pid, signal.SIGKILL)
                except OSError:
                    pass
        print("      mesures (code, durée en s, sonde encore vivante à la fin de l'unité) : %r" % (mesures,))
        cg, pr = mesures["control-group"], mesures["process"]
        verifier("systemd, KillMode=control-group (avant) : l'unité attend la sonde sourde jusqu'à TimeoutStopSec (8 s), puis la tue",
                 cg[1] >= 7 and not cg[2], cg)
        verifier("systemd, KillMode=process (après) : l'unité finit tout de suite, en succès, sans attendre la sonde (laissée en vie)",
                 pr[0] == 0 and pr[1] < 4 and pr[2], pr)
        shutil.rmtree(D, ignore_errors=True)

# ---------------------------------------------------------------- 12. épisodes mal rattachés et profils Bazarr (controles-episodes-profils-20261229)
cn.episodes_et_profils = VRAI_EPISODES_PROFILS
NOM_E, NOM_P = "Épisodes rattachés au bon fichier (Sonarr)", "Profils Bazarr et langue des épisodes"
lances = []


def faux_lancer(reponses):
    def f(args):
        lances.append(args)
        r = reponses["episodes" if "episodes-rattachement.py" in args[0] else "profils"]
        if isinstance(r, Exception):
            raise r
        return r
    return f


def par_nom(nom):
    return [r for r in cn.R if r["nom"] == nom][-1]


cn.R.clear()
cn.episodes_et_profils(appliquer=False, lancer=faux_lancer({"episodes": {"ecarts": 0, "phrase": "40 fichiers de 3 séries, aucun écart"},
                                                             "profils": {"signales": 0, "phrase": "3 séries, profils d'accord"}}))
verifier("épisodes et profils : rien à signaler -> deux lignes « tout va bien »", par_nom(NOM_E)["ok"] and par_nom(NOM_P)["ok"] and len(cn.R) == 2, cn.R)
verifier("épisodes et profils : en simulation, aucune option d'écriture passée aux contrôles voisins",
         lances[0][1:] == ["--simuler", "--json"] and lances[1][1:] == ["--controler", "--json"], lances)
cn.R.clear()
del lances[:]
cn.episodes_et_profils(appliquer=True, lancer=faux_lancer({
    "episodes": {"ecarts": 2, "phrase": "2 fichier(s) rattaché(s) à un autre épisode que celui de leur nom (Série Fictive 2)"},
    "profils": {"signales": 1, "phrase": "1 série(s) en VF dont le profil cherche des sous-titres : Animé Fictif (40/40 épisodes en VF)"}}))
verifier("épisodes : écarts -> « à voir », jamais une anomalie", not par_nom(NOM_E)["ok"] and not par_nom(NOM_E)["grave"] and "Série Fictive" in par_nom(NOM_E)["detail"], par_nom(NOM_E))
verifier("profils : série signalée -> « à voir », jamais une anomalie", not par_nom(NOM_P)["ok"] and not par_nom(NOM_P)["grave"] and "Animé Fictif" in par_nom(NOM_P)["detail"], par_nom(NOM_P))
verifier("épisodes et profils : avec --appliquer, le rapport est demandé (--appliquer, --ecrire)",
         lances[0][1:] == ["--appliquer", "--json"] and lances[1][1:] == ["--controler", "--ecrire", "--json"], lances)
verifier("épisodes et profils : aucune option d'écriture dans Sonarr ou Bazarr n'existe dans les commandes",
         all(not (set(l) & {"--retour", "--inclure-sans-profil"}) and l.count("--appliquer") == ("episodes-rattachement.py" in l[0]) for l in lances), lances)
cn.R.clear()
cn.episodes_et_profils(appliquer=False, lancer=faux_lancer({"episodes": {"erreur": "URLError"}, "profils": subprocess.TimeoutExpired("x", 1)}))
verifier("épisodes et profils : Sonarr injoignable ou délai dépassé -> « à voir », jamais une anomalie, jamais d'exception",
         all(not r["ok"] and not r["grave"] and "vérification impossible" in r["detail"] for r in cn.R) and len(cn.R) == 2, cn.R)
cn.R.clear()
cn.episodes_et_profils(appliquer=False, lancer=faux_lancer({"episodes": {"ecarts": 0, "phrase": "aucun écart"},
    "profils": {"signales": 0, "decisions": 0, "alerte": "exceptions illisibles", "phrase": "fichier d'exceptions illisible (JSON invalide) : le passage de 30 min ne change plus aucun profil ; 3 séries, profils d'accord"}}))
verifier("profils : fichier d'exceptions illisible -> « à voir » même sans série signalée, jamais une anomalie",
         not par_nom(NOM_P)["ok"] and not par_nom(NOM_P)["grave"] and "illisible" in par_nom(NOM_P)["detail"] and par_nom(NOM_E)["ok"], par_nom(NOM_P))
cn.R.clear()
cn.episodes_et_profils(appliquer=False, lancer=faux_lancer({"episodes": {"ecarts": 0, "phrase": "aucun écart"},
    "profils": {"signales": 0, "decisions": 2, "phrase": "3 séries, profils d'accord avec la langue des épisodes ; 2 décision(s) du propriétaire hors compte"}}))
verifier("profils : des décisions du propriétaire (exceptions) seules -> « tout va bien », dites dans le détail",
         par_nom(NOM_P)["ok"] and "décision(s) du propriétaire" in par_nom(NOM_P)["detail"], par_nom(NOM_P))
del lances[:]
cn.episodes_et_profils(appliquer=True, lancer=faux_lancer({"episodes": {"ecarts": 0, "phrase": "x"}, "profils": {"signales": 0, "phrase": "x"}}))
verifier("épisodes et profils : seuls ces deux contrôles sont lancés (Sonarr et séries Bazarr ; aucun ne lit les films ni leurs .srt)",
         [os.path.basename(a[0]) for a in lances] == ["episodes-rattachement.py", "bazarr-profil-audio.py"] and lances[1][1] == "--controler", lances)
verifier("épisodes et profils : appelé par main()", "episodes_et_profils" in open(os.path.join(SCRIPTS, "controle-nuit.py"), encoding="utf-8").read().split("def main()")[1])

shutil.rmtree(TMP, ignore_errors=True)
print("%d vérifications, %d échec(s)" % (OK + KO, KO))
sys.exit(1 if KO else 0)
