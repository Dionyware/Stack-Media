#!/usr/bin/env python3
"""Tests hors ligne du chantier bilan-sante-20261227 (scripts/bilan-sante.py) : juges purs sur faits fabriqués, masquage des clés,
anti-répétition des notifications (faux envoi), page HTML (échappement, CSP), serveur en lecture seule (port local libre), --retour.
Aucun service réel, aucun réseau hors boucle locale, rien d'écrit hors d'un dossier temporaire. Code 0 si tout passe, 1 sinon."""
import importlib.util, json, os, sys, tempfile, threading, time, urllib.request, urllib.error

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
sys.path.insert(0, SCRIPTS)
sys.dont_write_bytecode = True
TMP = tempfile.mkdtemp(prefix="bilan-sante-test-")
os.environ["BILAN_SANTE_DOSSIER"] = TMP + "/b"
os.environ["BILAN_SANTE_ECOUTE"] = "127.0.0.1:0"
os.environ["CORBEILLE_DELAI_ETAT"] = TMP + "/corbeille-delai.json"   # corbeille-delai-lu-20261229 : ni API ni état réels
os.environ["CORBEILLE_DELAI_SANS_API"] = "1"
ECHECS, N = [], [0]


def verifier(nom, cond):
    N[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + nom)
    if not cond:
        ECHECS.append(nom)


spec = importlib.util.spec_from_file_location("bilan_sante", SCRIPTS + "/bilan-sante.py")
bs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bs)
M = 1_800_000_000

# 1. masquage
cle = "A" * 40
verifier("propre masque une clé de 40 caractères", cle not in bs.propre("jeton " + cle))
verifier("propre masque une adresse avec paramètres", "apikey" not in bs.propre("voir https://x.fr/a?apikey=abc"))
verifier("ligne : phrase masquée", cle not in bs.ligne("x", "T", "vert", "ok " + cle, M)["phrase"])

# 2. juges
verifier("conteneurs : rien -> vert", bs.juger_conteneurs("pannes : rien\n", 0, ["a", "b"], False, M)["etat"] == "vert")
verifier("conteneurs : service essentiel -> rouge", bs.juger_conteneurs("pannes : media-radarr:arrete\n", 0, [], False, M)["etat"] == "rouge")
verifier("conteneurs : secondaire -> orange", bs.juger_conteneurs("pannes : media-autre:arrete\n", 0, [], False, M)["etat"] == "orange")
verifier("conteneurs : sortie illisible -> orange", bs.juger_conteneurs("", None, [], False, M)["etat"] == "orange")
verifier("échecs : aucun -> vert, un -> rouge", bs.juger_echecs([], M)["etat"] == "vert" and bs.juger_echecs(["media-x.service"], M)["etat"] == "rouge")
ok = {n: (M - 60, True, "success") for n, _, _ in bs.MINUTERIES}
verifier("minuteries : à l'heure -> vert", bs.juger_minuteries(ok, M, M - 10 * 86400)["etat"] == "vert")
vieux = dict(ok); vieux["integrite"] = (M - 40 * 3600, True, "success")
verifier("minuteries : retard -> orange", bs.juger_minuteries(vieux, M, M - 10 * 86400)["etat"] == "orange")
arret = dict(ok); arret["sauvegarde"] = (0, False, "")
verifier("minuteries : minuterie arrêtée -> orange", bs.juger_minuteries(arret, M, M - 10 * 86400)["etat"] == "orange")
verifier("pool : non monté -> rouge", bs.juger_pool(False, 0, 0, {}, False, {}, M)["etat"] == "rouge")
verifier("pool : large -> vert", bs.juger_pool(True, 3e12, 6e12, {}, False, {}, M)["etat"] == "vert")
verifier("pool : presque plein -> rouge", bs.juger_pool(True, 1e11, 6e12, {}, False, {}, M)["etat"] == "rouge")
verifier("pool : quarantaine -> rouge", bs.juger_pool(True, 3e12, 6e12, {}, True, {}, M)["etat"] == "rouge")
verifier("tests : sans relevé -> orange", bs.juger_tests(None, M)["etat"] == "orange")
verifier("tests : tout vert -> vert", bs.juger_tests({"quand": M - 3600, "total": 5, "vertes": 5, "rouges": []}, M)["etat"] == "vert")
verifier("tests : rouges -> orange", bs.juger_tests({"quand": M - 3600, "total": 5, "vertes": 4, "rouges": ["a"]}, M)["etat"] == "orange")
verifier("tests : trop vieux -> orange", bs.juger_tests({"quand": M - 40 * 3600, "total": 5, "vertes": 5, "rouges": []}, M)["etat"] == "orange")
verifier("contrôle : point grave -> rouge", bs.juger_controle({"quand": M - 60, "controles": [{"nom": "a", "ok": False, "grave": True}]}, M)["etat"] == "rouge")
verifier("contrôle : tout bon -> vert", bs.juger_controle({"quand": M - 60, "controles": [{"nom": "a", "ok": True}]}, M)["etat"] == "vert")
verifier("github : arrêtée -> rouge", bs.juger_github(False, "", 0, "", M)["etat"] == "rouge")
verifier("github : échec -> rouge", bs.juger_github(True, "exit-code", M - 3600, "", M)["etat"] == "rouge")
verifier("github : récente -> vert", bs.juger_github(True, "success", M - 3600, "", M)["etat"] == "vert")
verifier("github : 40 h -> orange", bs.juger_github(True, "success", M - 40 * 3600, "", M)["etat"] == "orange")
verifier("github : 60 h -> rouge", bs.juger_github(True, "success", M - 60 * 3600, "", M)["etat"] == "rouge")
verifier("clé : phrase absente -> rouge", bs.juger_cle(False, False, False, M)["etat"] == "rouge")
verifier("clé : non confirmée -> orange", bs.juger_cle(False, False, True, M)["etat"] == "orange")
verifier("clé : confirmée -> vert", bs.juger_cle(True, True, True, M)["etat"] == "vert")
verifier("clé : le détail ne contient aucune valeur de phrase", "touch" in " ".join(bs.juger_cle(False, False, True, M)["details"]))
verifier("locale : aucune archive -> rouge", bs.juger_locale(None, "", M)["etat"] == "rouge")
verifier("locale : archive trop vieille -> rouge", bs.juger_locale(50 * 3600, "x OK", M)["etat"] == "rouge")
verifier("box : pong -> vert", bs.juger_box(False, "pong", bs.lc.KODI_HOTE_DEFAUT, M)["etat"] == "vert")
verifier("box : silence -> rouge", bs.juger_box(False, "", "h", M)["etat"] == "rouge")
verifier("box : absence -> orange, pas d'interrogation", bs.juger_box(True, None, None, M)["etat"] == "orange")

# 2b. bilan-sante-v2-20261228 : AllDebrid (rafraîchissement / lecture / montage)
import calendar, time as _t


def horo(t, niveau, etiquette, texte):
    return "%s.123456789Z %s | %s | [%s] %s" % (_t.strftime("%Y-%m-%dT%H:%M:%S", _t.gmtime(t)), _t.strftime("%Y-%m-%d %H:%M:%S", _t.localtime(t)),
                                                niveau, etiquette, texte)


RC_OK = {"core/stats": {"bytes": 316 * 10**9, "speed": 12e6, "errors": 0, "transferring": [], "lastError": "GET http://x/dl?apikey=" + "D" * 40},
         "vfs/stats": {"diskCache": {"bytesUsed": 536 * 10**9, "files": 939, "outOfSpace": False, "erroredFiles": 0}, "opt": {"CacheMaxSize": 536870912000}},
         "mount/listmounts": {"mountPoints": [{"Fs": "decypharr:", "MountPoint": "/mnt/debrid/alldebrid"}]}}
CT_OK = {"etat": "running", "sante": "healthy", "demarre": M - 7200, "redemarrages": 0}


def faits(**k):
    f = {"conteneur": dict(CT_OK), "monte": True, "rc": dict(RC_OK), "sonde": {"resultat": "ok", "entrees": 3, "duree": 0.2}}
    f.update(k)
    return f


F_OK = faits()
CLE_URL = "http://x:5572/vfs/forget?token=" + "B" * 40
rafr = lambda t: [horo(t, "ERROR", "rclone", 'Failed to refresh directory error="POST %s giving up after 4 attempt(s): timeout"' % CLE_URL),
                  horo(t, "ERROR", "manager", 'Mount refresh failed error="failed to refresh directory [__all__]"')]
c = bs.classer_decypharr("\n".join(rafr(M - 600)), M)
verifier("decypharr : vfs/forget classé rafraîchissement, pas lecture", len(c["rafraichi"]) == 2 and c["lecture"] == 0)
verifier("decypharr : 2 lignes d'un même échec = 1 échec de suite", bs.echecs_de_suite(c["rafraichi"], M)[0] == 1)
deux = "\n".join(rafr(M - 2400) + rafr(M - 1200))
trois = "\n".join(rafr(M - 3600) + rafr(M - 2400) + rafr(M - 1200))
verifier("alldebrid : 2 rafraîchissements ratés de suite -> vert", bs.juger_alldebrid(F_OK, deux, M)["etat"] == "vert")
verifier("alldebrid : 3 rafraîchissements ratés de suite -> orange", bs.juger_alldebrid(F_OK, trois, M)["etat"] == "orange")
coupe = "\n".join(rafr(M - 9000) + rafr(M - 7800) + rafr(M - 1200))   # trou de plus de 30 min : la série repart de 1
verifier("alldebrid : série coupée par un trou -> vert", bs.juger_alldebrid(F_OK, coupe, M)["etat"] == "vert")
verifier("alldebrid : 3 échecs mais le dernier il y a 40 min -> vert (rafraîchi depuis)",
         bs.juger_alldebrid(F_OK, "\n".join(rafr(M - 6000) + rafr(M - 4800) + rafr(M - 3600 + 1200)), M + 1200)["etat"] == "vert")
lect = horo(M - 300, "ERROR", "webdav", "read failed: link expired http://x/dl?apikey=" + "C" * 40)
verifier("alldebrid : une erreur de lecture -> orange", bs.juger_alldebrid(F_OK, lect, M)["etat"] == "orange")
verifier("alldebrid : erreur de lecture de plus d'1 h ignorée", bs.juger_alldebrid(F_OK, horo(M - 5000, "ERROR", "webdav", "read failed"), M)["etat"] == "vert")
mont = horo(M - 300, "ERROR", "rclone", 'Force unmount failed error="all force unmount attempts failed"')
verifier("alldebrid : démontage raté (relance) -> vert, en détail", bs.juger_alldebrid(F_OK, mont, M)["etat"] == "vert"
         and any("démontage" in d for d in bs.juger_alldebrid(F_OK, mont, M)["details"]))
tout = bs.juger_alldebrid(F_OK, trois + "\n" + lect, M)
verifier("alldebrid : aucun message, aucune clé, aucune adresse recopiés", "B" * 32 not in json.dumps(tout) and "C" * 32 not in json.dumps(tout) and "vfs/forget?" not in json.dumps(tout)
         and "expired" not in json.dumps(tout))

# 2b1. bilan-streaming-20261228 : « Streaming AllDebrid » sans lister le montage (API rc, docker inspect, mountinfo, racine bornée)
J = lambda **k: bs.juger_alldebrid(faits(**k), "", M)
v_ = J()
verifier("streaming : tout bon -> vert, durée de lecture de la racine dans la phrase", v_["etat"] == "vert" and "0,2 s" in v_["phrase"])
verifier("streaming : détails conteneur, rclone, cache (sans lastError)", any("sain" in d for d in v_["details"]) and any("cache VFS" in d for d in v_["details"])
         and any("déclaré" in d for d in v_["details"]) and "D" * 32 not in json.dumps(v_) and "apikey" not in json.dumps(v_))
verifier("streaming : lectures en cours dans la phrase", "2 lecture(s) en cours" in J(rc=dict(RC_OK, **{"core/stats": {"transferring": [{"name": "a"}, {"name": "b"}]}}))["phrase"])
f_ = J(sonde={"resultat": "fige", "duree": None})
verifier("streaming : racine figée -> rouge « figé », compréhensible", f_["etat"] == "rouge" and "figé" in f_["phrase"] and "5 s" in f_["phrase"]
         and "streaming" in f_["phrase"])
d_ = J(sonde={"resultat": "deja-fige", "depuis": 1900, "n": 2})
verifier("streaming : contrôle précédent bloqué -> rouge « figé depuis »", d_["etat"] == "rouge" and "figé depuis 31 min" in d_["phrase"])
verifier("streaming : transport coupé -> rouge", J(sonde={"resultat": "erreur", "erreur": "transport coupé"})["etat"] == "rouge"
         and "transport coupé" in J(sonde={"resultat": "erreur", "erreur": "transport coupé"})["phrase"])
verifier("streaming : racine vide -> rouge", J(sonde={"resultat": "vide", "entrees": 0, "duree": 0.1})["etat"] == "rouge")
verifier("streaming : montage absent -> rouge, racine non lue", J(monte=False, sonde={"resultat": "non-tente"})["etat"] == "rouge"
         and any("non lue" in d for d in J(monte=False, sonde={"resultat": "non-tente"})["details"]))
a_ = J(conteneur=dict(CT_OK, etat="exited"))
verifier("streaming : Decypharr arrêté -> rouge, dit en clair", a_["etat"] == "rouge" and "Decypharr est arrêté" in a_["phrase"])
verifier("streaming : lent (4 s) -> orange", J(sonde={"resultat": "lent", "entrees": 3, "duree": 4.0})["etat"] == "orange"
         and "4,0 s" in J(sonde={"resultat": "lent", "entrees": 3, "duree": 4.0})["phrase"])
verifier("streaming : API rc muette -> orange", J(rc=None)["etat"] == "orange" and "API" in J(rc=None)["phrase"])
verifier("streaming : docker muet -> orange (pas rouge si la racine répond)", J(conteneur=None, rc=None)["etat"] == "orange")
verifier("streaming : unhealthy -> orange", J(conteneur=dict(CT_OK, sante="unhealthy"))["etat"] == "orange")
verifier("streaming : montage non déclaré par rclone -> orange", J(rc=dict(RC_OK, **{"mount/listmounts": {"mountPoints": []}}))["etat"] == "orange")
verifier("streaming : cache plein -> orange", J(rc=dict(RC_OK, **{"vfs/stats": {"diskCache": {"outOfSpace": True}}}))["etat"] == "orange")
o_ = bs.juger_alldebrid(faits(sonde={"resultat": "lent", "entrees": 3, "duree": 4.0}), lect, M)
verifier("streaming : plusieurs raisons réunies dans une phrase", o_["etat"] == "orange" and "lent" in o_["phrase"] and "erreur(s) de lecture" in o_["phrase"])

# sonde réelle bornée (dossier temporaire, faux /proc, commande qui ne répond pas)
R_ = TMP + "/montage"
os.makedirs(R_ + "/__all__/sous")
open(R_ + "/version.txt", "w").close()
s_ = bs.sonder_montage(R_, delai=5)
verifier("sonde : racine lue sans récursion (2 entrées)", s_["resultat"] == "ok" and s_["entrees"] == 2)
verifier("sonde : commande = readdir de la racine seulement", bs.commande_sonde(R_) == ["ls", "-1", "-f", "--", R_])
os.makedirs(TMP + "/vide")
verifier("sonde : dossier vide -> vide", bs.sonder_montage(TMP + "/vide", delai=5)["resultat"] == "vide")
verifier("sonde : dossier absent -> erreur classée", bs.sonder_montage(TMP + "/absent", delai=5) == dict(bs.sonder_montage(TMP + "/absent", delai=5),
         resultat="erreur", erreur="dossier introuvable"))
t0_ = time.monotonic()
g_ = bs.sonder_montage(R_, delai=1, commande=["sh", "-c", "sleep 30 & sleep 30"])
verifier("sonde : pas de réponse -> « fige » en ~1 s, groupe tué (petit-enfant compris)", g_["resultat"] == "fige" and time.monotonic() - t0_ < 3)
FP = TMP + "/proc"
os.makedirs(FP + "/4242")
open(FP + "/uptime", "w").write("10000.00 1.00\n")
open(FP + "/4242/cmdline", "wb").write(("\0".join(bs.commande_sonde(R_)) + "\0").encode())
open(FP + "/4242/stat", "w").write("4242 (ls) D 1 1 1 0 -1 0 0 0 0 0 0 0 0 0 20 0 1 0 %d 0 0\n" % ((10000 - 1800) * os.sysconf("SC_CLK_TCK")))
verifier("sonde : contrôle précédent bloqué vu dans /proc", bs.sondes_bloquees(R_, FP) == [(4242, 1800)])
b_ = bs.sonder_montage(R_, delai=5, proc=FP)
verifier("sonde : contrôle précédent bloqué -> pas de nouvel essai", b_["resultat"] == "deja-fige" and b_["depuis"] == 1800)
MI = TMP + "/mountinfo"
open(MI, "w").write("4002 44 0:238 / /srv/media/debrid/alldebrid rw,nosuid - fuse.rclone decypharr rw,allow_other\n"
                    "315 44 0:45 / /srv/media/library rw - fuse.mergerfs media-pool rw\n")
verifier("montage : présent / absent d'après mountinfo", bs.monte_sur("/srv/media/debrid/alldebrid", MI) is True and bs.monte_sur("/srv/autre", MI) is False
         and bs.monte_sur("/x", TMP + "/pas-de-fichier") is None)
verifier("bilan-sante : plus de « ls » récursif ni sans délai sur le montage", "\"timeout\", \"15\", \"ls\"" not in open(SCRIPTS + "/bilan-sante.py").read())
verifier("alldebrid : ligne sans horodatage comptée comme récente", bs.classer_decypharr("x | ERROR | [webdav] read failed", M)["lecture"] == 1)

# 2b2. releve-debrid-20261228 : « Lectures AllDebrid » (24 h glissantes, vert sous 150 Go, premier lecteur nommé)
G = 10**9
def res_lect(octets, lecteurs, dernier=M - 60, **k):
    return dict({"octets": octets, "dernier": dernier, "par_heure": {"2026-12-28 09": octets}, "erreurs_rc": 0, "relus": [],
                 "fichiers": [{"nom": "__all__/X/Film.Invente.1997.MULTI.VFF.2160p.BluRay.REMUX.mkv", "octets": octets}],
                 "lecteurs": [{"qui": q, "octets": o, "vu": 5, "pairs": p} for q, o, p in lecteurs]}, **k)
verifier("lectures : relevé absent -> orange", bs.juger_lectures_debrid(None, None, M)["etat"] == "orange")
v = bs.juger_lectures_debrid(res_lect(42 * G, [("non attribué", 30 * G, []), ("media-bazarr (ffmpeg)", 12 * G, [])]), None, M)
verifier("lectures : 42 Go -> vert, premier lecteur NOMMÉ (pas « non attribué »)", v["etat"] == "vert" and "media-bazarr (ffmpeg)" in v["phrase"]
         and "42" in v["phrase"])
o = bs.juger_lectures_debrid(res_lect(316 * G, [("media-samba (smbd)", 300 * G, ["10.0.0.50"])]), {"octets": 80 * G}, M)
verifier("lectures : 316 Go -> orange avec le premier lecteur", o["etat"] == "orange" and "media-samba (smbd)" in o["phrase"] and "316 Go" in o["phrase"])
verifier("lectures : seuil 150 Go (149 vert, 150 orange)", bs.juger_lectures_debrid(res_lect(149 * G, []), None, M)["etat"] == "vert"
         and bs.juger_lectures_debrid(res_lect(150 * G, []), None, M)["etat"] == "orange")
verifier("lectures : détails (pair, veille, nom de fichier lisible, non masqué)", any("10.0.0.50" in d for d in o["details"])
         and any("hier : 80" in d for d in o["details"]) and any("Film Invente 1997" in d for d in o["details"]))
verifier("lectures : relevé arrêté depuis 30 min -> orange", bs.juger_lectures_debrid(res_lect(1 * G, [], dernier=M - 1800), None, M)["etat"] == "orange")
verifier("lectures : rien téléchargé -> vert", bs.juger_lectures_debrid(res_lect(0, []), None, M)["etat"] == "vert")
DR = TMP + "/debrid-releve"
os.makedirs(DR)
os.environ["DEBRID_RELEVE_DOSSIER"] = DR
verifier("sonde lectures : dossier vide -> orange « pas installé »", "installé" in bs.sonde_lectures_debrid(M)["phrase"])
maint = int(time.time())
with open(DR + "/%s.jsonl" % time.strftime("%Y-%m-%d", time.localtime(maint)), "w") as h:
    h.write(json.dumps({"t": maint - 120, "d": 200 * G, "f": {"__all__/F/a.mkv": 200 * G}, "a": {"media-porte (node)": 200 * G}}) + "\n")
s_ = bs.sonde_lectures_debrid(maint)
verifier("sonde lectures : relevés relus -> orange, lecteur nommé", s_["etat"] == "orange" and "media-porte (node)" in s_["phrase"])
del os.environ["DEBRID_RELEVE_DOSSIER"]

# 2b3. durees-taches-20261228 : « Tâches de nuit » (échec, durée > 3 fois la médiane, deux tâches lourdes en même temps ; sinon la plus longue)
NT = lambda **k: dict({"debut": M - 8 * 3600, "fin": M - 3600, "executions": 12, "echecs": [], "lentes": [], "lourdes": [],
                       "plus_longue": ("son-animation", 1800, M - 5 * 3600)}, **k)
verifier("tâches de nuit : relevé absent -> orange « pas installé »", bs.juger_taches_nuit(None, None, M)["etat"] == "orange"
         and "installé" in bs.juger_taches_nuit(None, None, M)["phrase"])
# menage-systeme-20261228 : ligne « Ménage système »
verifier("ménage : jamais passé -> vert", bs.juger_menage(None, M)["etat"] == "vert")
_m = {"fin": M - 3600, "total_octets": 2.5e9, "par_type": {"apt": 2e9, "worktree": 5e8}, "retires": ["/x/w1"], "erreurs": []}
verifier("ménage : passé -> vert avec Go libérés", bs.juger_menage(_m, M)["etat"] == "vert" and "2,5 Go" in bs.juger_menage(_m, M)["phrase"])
verifier("ménage : erreur -> orange", bs.juger_menage(dict(_m, erreurs=["étape apt : x"]), M)["etat"] == "orange")
verifier("ménage : plus de 8 jours -> orange", bs.juger_menage(dict(_m, fin=M - 9 * 86400), M)["etat"] == "orange")
# bilan-chaine-20261228 : ligne « Demandes en route » (scripts/demandes-en-route.py --json)
def DR(bloques=(), lents=(), erreurs=(), attente=0, ligne_=None):
    et = {e: {"n": 0, "plus_ancienne": None} for e in ("recherche", "attente", "telechargement", "import", "bloque")}
    et["attente"]["n"], et["bloque"]["n"] = attente, len(bloques)
    return {"etapes": et, "bloques": list(bloques), "lents": list(lents), "erreurs": list(erreurs), "appels": 4,
            "ligne": ligne_ or "Demandes en route : aucune."}


def BQ(age, nom="Série Fictive (2015)"):
    return {"app": "radarr", "nom": nom, "age_s": age, "raison": "nom de fichier illisible : le débrideur a rendu un autre nom",
            "quoi_faire": "voir la proposition d'import : scripts/qualite/import-noms-debrid.py --simuler", "download_id": "A" * 40}


d_ = bs.juger_demandes(DR(), M)
verifier("demandes : rien en route -> vert « Aucune demande en route »", d_["etat"] == "vert" and d_["phrase"] == "Aucune demande en route."
         and d_["id"] == "demandes" and d_["titre"] == "Demandes en route")
d_ = bs.juger_demandes(DR(attente=1, ligne_="Demandes en route : 1 en attente (Film Inventé (2026), 17 min)."), M)
verifier("demandes : en attente, rien de bloqué -> vert, la ligne du relevé reprise", d_["etat"] == "vert"
         and d_["phrase"] == "Rien de bloqué : 1 en attente (Film Inventé (2026), 17 min)." and "en attente : 1" in d_["details"])
d_ = bs.juger_demandes(DR(bloques=[BQ(3600)], ligne_="Demandes en route : 1 bloquée (Série Fictive (2015), 1 h : nom de fichier illisible)."), M)
verifier("demandes : bloqué depuis 1 h -> encore vert (moins de 2 h)", d_["etat"] == "vert" and "depuis plus de 2 h" in d_["phrase"])
verifier("demandes : bloqué depuis 2 h pile -> vert, 2 h 01 -> orange", bs.juger_demandes(DR(bloques=[BQ(7200)]), M)["etat"] == "vert"
         and bs.juger_demandes(DR(bloques=[BQ(7260)]), M)["etat"] == "orange")
d_ = bs.juger_demandes(DR(bloques=[BQ(47089)]), M)
verifier("demandes : bloqué depuis 13 h -> orange, titre, durée et raison courte", d_["etat"] == "orange"
         and d_["phrase"] == "1 élément bloqué depuis 13 h : Série Fictive (2015) (nom de fichier illisible).")
verifier("demandes : détail lisible (quoi faire non masqué, identifiant de téléchargement absent)",
         "à faire : voir la proposition d'import : import-noms-debrid.py --simuler" in d_["details"][0] and "…" not in d_["details"][0]
         and "AAAA" not in json.dumps(d_))
verifier("demandes : 24 h pile -> orange, au-delà -> rouge", bs.juger_demandes(DR(bloques=[BQ(86400)]), M)["etat"] == "orange"
         and bs.juger_demandes(DR(bloques=[BQ(86460)]), M)["etat"] == "rouge")
d_ = bs.juger_demandes(DR(bloques=[BQ(3 * 3600, "Récent"), BQ(3 * 86400, "Ancien (2020)")]), M)
verifier("demandes : deux bloqués -> le plus ancien décide (rouge) et est nommé", d_["etat"] == "rouge"
         and d_["phrase"].startswith("2 éléments bloqués, le plus ancien depuis 3 j : Ancien (2020)") and len(d_["details"]) == 2)
d_ = bs.juger_demandes(DR(lents=[{"app": "sonarr", "nom": "Série Inventée S01E02", "age_s": 5 * 3600}]), M)
verifier("demandes : import sans fin depuis 5 h -> orange", d_["etat"] == "orange" and "Série Inventée S01E02 (import sans fin)" in d_["phrase"])
d_ = bs.juger_demandes(DR(erreurs=["Radarr illisible (URLError)"]), M)
verifier("demandes : Radarr ne répond pas -> orange « relevé incomplet »", d_["etat"] == "orange" and "Radarr illisible" in d_["phrase"])
verifier("demandes : relevé absent ou illisible -> orange « état inconnu »", all(
    bs.juger_demandes(x, M)["etat"] == "orange" and "inconnu" in bs.juger_demandes(x, M)["phrase"] for x in (None, {}, [], "x", {"etapes": None})))
_sh = bs.sh
bs.sh = lambda *a, **k: (None, "")                      # délai dépassé : sh() rend (None, "")
verifier("sonde demandes : délai dépassé -> orange, sans exception", bs.sonde_demandes(M)["etat"] == "orange")
bs.sh = lambda *a, **k: (2, "usage")                    # le script échoue
verifier("sonde demandes : script en échec -> orange", bs.sonde_demandes(M)["etat"] == "orange")
bs.sh = lambda *a, **k: (0, "pas du JSON")
verifier("sonde demandes : sortie illisible -> orange", bs.sonde_demandes(M)["etat"] == "orange")
_vu = []
bs.sh = lambda *a, **k: (_vu.append((a, k)), (1, json.dumps(DR(bloques=[BQ(90000)], erreurs=["Sonarr illisible (URLError)"]))))[1]
d_ = bs.sonde_demandes(M)
verifier("sonde demandes : code 1 (une application muette) lu quand même ; le blocage de plus de 24 h l'emporte (rouge)", d_["etat"] == "rouge"
         and any("Sonarr illisible" in x for x in d_["details"]))
verifier("sonde demandes : appelle demandes-en-route.py --json en lecture seule, délai borné à 30 s",
         _vu[0][0][-2].endswith("/demandes-en-route.py") and _vu[0][0][-1] == "--json" and _vu[0][1] == {"delai": 30} and "-I" in _vu[0][0])
bs.sh = _sh
verifier("bilan : la sonde « demandes » est branchée", '("demandes", lambda: [sonde_demandes(maintenant)])' in open(SCRIPTS + "/bilan-sante.py", encoding="utf-8").read())
v = bs.juger_taches_nuit(NT(), M - 300, M)
verifier("tâches de nuit : nuit normale -> vert avec la plus longue", v["etat"] == "vert" and "son-animation" in v["phrase"] and "30 min" in v["phrase"])
o = bs.juger_taches_nuit(NT(echecs=[("remux-file", M - 6 * 3600, "exit-code", 1)]), M - 300, M)
verifier("tâches de nuit : échec -> orange, tâche nommée, code en détail", o["etat"] == "orange" and "remux-file en échec" in o["phrase"]
         and any("code 1" in d for d in o["details"]))
o = bs.juger_taches_nuit(NT(lentes=[("dv-cm", 2700, 600, M - 4 * 3600)]), M - 300, M)
verifier("tâches de nuit : durée > 3 fois la médiane -> orange (45 min au lieu de 10 min)", o["etat"] == "orange"
         and "dv-cm a duré 45 min au lieu de 10 min" in o["phrase"])
o = bs.juger_taches_nuit(NT(lourdes=[{"a": "dv-cm", "b": "pwa-garde", "debut": M - 3 * 3600, "fin": M - 3 * 3600 + 900, "duree": 900,
                                      "lourdes": True}]), M - 300, M)
verifier("tâches de nuit : deux tâches lourdes en même temps -> orange", o["etat"] == "orange" and "dv-cm et pwa-garde" in o["phrase"]
         and any("en même temps" in d for d in o["details"]))
verifier("tâches de nuit : relevé arrêté depuis 2 h -> orange", bs.juger_taches_nuit(NT(), M - 7200, M)["etat"] == "orange")
verifier("tâches de nuit : aucune exécution -> vert", bs.juger_taches_nuit(NT(executions=0, plus_longue=None), M - 300, M)["etat"] == "vert")
DT = TMP + "/durees"
os.makedirs(DT)
os.environ["DUREES_TACHES_DOSSIER"] = DT
verifier("sonde tâches de nuit : dossier vide -> orange « pas installé »", "installé" in bs.sonde_taches_nuit(M)["phrase"])
# bilan-sante-nuit-datee-20261229 : nuit FIXE, celle du 28/12 (avant la pose du verrou commun de nuit, 28/12 14:17). L'essai prenait la
# nuit du jour : à partir du 29/12, dv-cm et pwa-garde, toutes deux sous ce verrou, ne comptent plus comme chevauchement (l'une attend
# l'autre, voulu, durees-taches.attente) et l'essai rougissait tout seul (suite du 29/12 00:50).
ex_ = lambda t, d, f, res="success": {"unite": "media-%s.service" % t, "tache": t, "debut": d, "fin": f, "duree": f - d, "resultat": res, "code": 0}


def nuit_taches(jour):
    """Écrit dv-cm et pwa-garde qui se recouvrent vers 05:00 la nuit de `jour` (a, m, j) ; -> heure à laquelle juger (07:00 ce jour-là)."""
    minuit = int(time.mktime(jour + (0, 0, 0, 0, 0, -1)))
    for f in os.listdir(DT):
        os.unlink(os.path.join(DT, f))
    with open(DT + "/%04d-%02d.jsonl" % jour[:2], "w") as h:
        for e in [ex_("dv-cm", minuit + 5 * 3600, minuit + 5 * 3600 + 1380), ex_("pwa-garde", minuit + 5 * 3600 - 540, minuit + 5 * 3600 + 1620)]:
            h.write(json.dumps(e) + "\n")
    json.dump({"dernier": minuit + 7 * 3600 - 60, "vu": {}}, open(DT + "/etat.json", "w"))
    return minuit + 7 * 3600


s_ = bs.sonde_taches_nuit(nuit_taches((2026, 12, 28)))
verifier("sonde tâches de nuit : relevés relus -> orange, dv-cm et pwa-garde ensemble", s_["etat"] == "orange" and "dv-cm" in s_["phrase"]
         and "pwa-garde" in s_["phrase"])
s_ = bs.sonde_taches_nuit(nuit_taches((2026, 12, 29)))
verifier("sonde tâches de nuit : après la pose du verrou commun, l'une attend l'autre -> pas de chevauchement signalé",
         s_["etat"] == "vert" and "ensemble" not in s_["phrase"] and "même temps" not in s_["phrase"])
del os.environ["DUREES_TACHES_DOSSIER"]

# 2c. sous-titres convertis pour le téléphone (OCR)
iso = lambda t: _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(t))
ent = lambda k, statut, t: {"cle": k, "serie": "Série", "saison": 1, "episode": int(k.split(":")[1]), "date": iso(t), "qualite": {"statut": statut}}
INDEX = {"mis_a_jour": iso(M - 3600), "entrees": {"episode:%d" % i: ent("episode:%d" % i, "a-revoir" if i == 3 else "ok", M - 3600) for i in range(1, 6)}}
INV = {"date": iso(M - 7200), "a_traiter": [{"cle": "episode:%d" % i} for i in range(1, 31)]}
NUIT = {"date": _t.strftime("%Y-%m-%d", _t.localtime(M)), "faits": 5}
o = bs.juger_ocr(INDEX, INV, NUIT, (True, M - 3000, "success"), 10, M)
verifier("ocr : faits / restants / à revoir / nuits -> vert", o["etat"] == "vert" and "5 épisode" in o["phrase"] and "25 restant" in o["phrase"]
         and "3 nuit" in o["phrase"] and "1 à revoir" in o["phrase"] and "Dernier passage, le " in o["phrase"] and ": 5 fait" in o["phrase"])
verifier("ocr : minuterie arrêtée -> orange", bs.juger_ocr(INDEX, INV, NUIT, (False, 0, ""), 10, M)["etat"] == "orange")
verifier("ocr : dernier passage en échec -> orange", bs.juger_ocr(INDEX, INV, NUIT, (True, M - 3000, "exit-code"), 10, M)["etat"] == "orange")
verifier("ocr : rien de converti depuis 4 nuits -> orange", bs.juger_ocr(INDEX, INV, NUIT, (True, M - 3600 + 4 * 86400, "success"), 10, M + 4 * 86400)["etat"] == "orange")
verifier("ocr : aucun fichier -> orange", bs.juger_ocr(None, None, None, (True, 0, ""), 10, M)["etat"] == "orange")
fini = {"date": iso(M), "a_traiter": [{"cle": "episode:%d" % i} for i in range(1, 6)]}
verifier("ocr : tout fait -> 0 restant, vert même sans passage récent", bs.juger_ocr(INDEX, fini, NUIT, (True, M + 9 * 86400, "success"), 10, M + 9 * 86400)["etat"] == "vert"
         and "0 restant" in bs.juger_ocr(INDEX, fini, NUIT, (True, M, "success"), 10, M)["phrase"])
verifier("ocr : sans inventaire, restants inconnus mais pas d'erreur", "inconnus" in " ".join(bs.juger_ocr(INDEX, None, None, (True, M, ""), 10, M)["details"]))

# 2d. notifications
msg = lambda tags: {"tags": tags, "title": "t"}
TEL = [msg(["problème"]), msg(["problème", "regroupé"]), msg(["ajout"]), msg(["white_check_mark"])]
PRET = {"actif": True, "envoyes": 2, "notifs": 1, "ratees": 0, "passage": M - 600}
n_ = bs.juger_notifications(TEL, [msg(["rapport"])], PRET, [], M)
verifier("notifications : comptées par catégorie -> vert", n_["etat"] == "vert" and "4 notification" in n_["phrase"]
         and any("problème 2" in d and "ajout 1" in d and "autres 1" in d for d in n_["details"]) and "2 épisode" in n_["phrase"])
verifier("notifications : catégorie par étiquette lisible ou clé interne", bs.categorie_message(msg(["avoir"])) == "à voir" and bs.categorie_message(msg([])) == "autres")
verifier("notifications : message urgent raté -> orange", bs.juger_notifications(TEL, [], PRET, ["disques, 03:10"], M)["etat"] == "orange")
verifier("notifications : ntfy illisible -> orange", bs.juger_notifications(None, None, PRET, [], M)["etat"] == "orange")
verifier("notifications : Prêt à regarder arrêté -> orange", bs.juger_notifications(TEL, [], dict(PRET, actif=False), [], M)["etat"] == "orange")
verifier("notifications : envoi raté de Prêt à regarder (non urgent) -> vert, en détail",
         bs.juger_notifications(TEL, [], dict(PRET, ratees=1), [], M)["etat"] == "vert"
         and any("raté" in d for d in bs.juger_notifications(TEL, [], dict(PRET, ratees=1), [], M)["details"]))
verifier("lignes_24h : garde les dernières 24 h", [l for _, l in bs.lignes_24h("%s a\n%s b\nsans date" % (
    _t.strftime("%Y-%m-%d %H:%M:%S", _t.localtime(M - 90000)), _t.strftime("%Y-%m-%d %H:%M:%S", _t.localtime(M - 60))), M)] == ["b"])

# 2e bis. remise en route automatique (autonomie-locale-20261228)
SU = {"maj": M - 60, "pile": {"etat": "active"}, "code": [], "ephemeres": [], "erreurs": []}
CP = {"nom": "media-mobile-flux", "depuis": M - 2 * 86400, "suite": "redémarrage automatique non activé"}
verifier("remise en route : tout à jour -> vert", bs.juger_suites(SU, M)["etat"] == "vert")
verifier("remise en route : aucun relevé, ou garde arrêtée -> orange", bs.juger_suites(None, M)["etat"] == "orange" and "ne passe plus" in bs.juger_suites(dict(SU, maj=M - 7200), M)["phrase"])
verifier("remise en route : pile à terre -> rouge", bs.juger_suites(dict(SU, pile={"etat": "echec", "motif": "démarrage en échec", "attente": "il manque : ip"}), M)["etat"] == "rouge")
verifier("remise en route : ancien code depuis 2 jours -> orange, nommé", bs.juger_suites(dict(SU, code=[CP]), M)["etat"] == "orange" and "media-mobile-flux" in bs.juger_suites(dict(SU, code=[CP]), M)["phrase"])
verifier("remise en route : pose du jour -> vert, en détail", bs.juger_suites(dict(SU, code=[dict(CP, depuis=M - 3600)]), M)["etat"] == "vert" and bs.juger_suites(dict(SU, code=[dict(CP, depuis=M - 3600)]), M)["details"])
verifier("remise en route : surveillance perdue au redémarrage -> orange", "perdue" in bs.juger_suites(dict(SU, ephemeres=[{"nom": "st-x.timer", "vue": M, "perdue": M}]), M)["phrase"])
verifier("remise en route : contrôle en échec -> orange", bs.juger_suites(dict(SU, erreurs=["code : KeyError"]), M)["etat"] == "orange")

# 2e. unités hors dépôt
CL = {"media-a.service", "media-a.timer", "media-b.service"}
verifier("unités : tout suivi et classé -> vert", bs.juger_unites(["media-a.service", "media-a.timer"], {"media-a.service", "media-a.timer", "media-z.timer"}, CL, M)["etat"] == "vert")
u = bs.juger_unites(["media-a.service", "media-x.service", "media-x.timer"], {"media-a.service", "media-b.service"}, CL, M)
verifier("unités : installées hors dépôt -> orange avec la liste", u["etat"] == "orange" and "media-x.service" in u["phrase"] and "media-x.timer" in u["phrase"])
u = bs.juger_unites(["media-c.service"], {"media-c.service"}, CL, M)
verifier("unités : suivie mais non classée dans kit.py -> orange", u["etat"] == "orange" and any("kit.py" in d for d in u["details"]))
verifier("unités : dépôt ou kit illisible -> orange", bs.juger_unites([], None, CL, M)["etat"] == "orange" and bs.juger_unites([], set(), None, M)["etat"] == "orange")
KIT = TMP + "/kit.py"
open(KIT, "w").write('import os\nos.system("false")\nESSENTIEL = ["media-e@.service", "media-s.timer"]\nCOMPLET = {"media-c.path": "toujours"}\n'
                     'PROPRES_STATION = {"media-p.timer": "raison"}\n')
k = bs.unites_classees_kit(KIT)
verifier("kit.py lu sans être exécuté ; services des minuteries et chemins ajoutés",
         k >= {"media-e@.service", "media-s.timer", "media-s.service", "media-c.path", "media-c.service", "media-p.service", "media-stack.service"})
verifier("kit.py absent -> None", bs.unites_classees_kit(TMP + "/absent.py") is None)
v = bs.unites_versionnees(os.path.dirname(SCRIPTS))
verifier("unités suivies par git, sous-dossiers compris, sans archives ni tests", v is None or ("media-bilan-sante.timer" in v and all(x.startswith("media") for x in v)))

# 2f. place à venir (place-disques-20261228)
J = 86400
serie = lambda libre_go, conso_go, jours: [(M - (jours - i) * J, (libre_go + conso_go * (jours - i)) * 1e9) for i in range(jours + 1)]
verifier("rythme : 10 Go/j sur 7 j", abs(bs.rythme(serie(1000, 10, 10), 7)[0] - 10) < 0.01 and abs(bs.rythme(serie(1000, 10, 10), 7)[1] - 7) < 0.01)
verifier("rythme : 30 j sur un historique de 10 j -> 10 j couverts", abs(bs.rythme(serie(1000, 10, 10), 30)[1] - 10) < 0.01)
verifier("rythme : moins de 1,5 jour -> None", bs.rythme([(M - J, 5e11), (M, 4e11)], 7) is None and bs.rythme([(M, 4e11)], 7) is None)
verifier("rythme : la place qui augmente donne un rythme négatif", bs.rythme(serie(1000, -20, 5), 7)[0] < 0)
mi = [(M - 30 * J, 2000e9), (M - 7 * J, 1930e9), (M, 1860e9)]        # 30 j : 4,7 Go/j ; 7 j : 10 Go/j
verifier("rythme : moyennes 7 j et 30 j distinctes", abs(bs.rythme(mi, 7)[0] - 10) < 0.01 and abs(bs.rythme(mi, 30)[0] - 140 / 30) < 0.01)
vol = lambda libre_go, pts, seuil=300, palier=None: {"id": "pool", "nom": "le pool", "libre": libre_go * 1e9, "total": 6000e9, "seuil_go": seuil,
                                                     "points": pts, "palier": palier}
p = bs.prevoir(vol(2300, serie(2300, 10, 10)), M)          # (2300 - 300) / 10 = 200 j
verifier("prévision : plein dans plus de 90 j -> vert", p["etat"] == "vert" and round(p["jours"]) == 200)
p = bs.prevoir(vol(1300, serie(1300, 20, 10)), M)          # 50 j
verifier("prévision : plein dans 50 j -> orange, phrase simple avec la date",
         p["etat"] == "orange" and "le pool sera plein vers le %s au rythme actuel" % _t.strftime("%d/%m", _t.localtime(M + 50 * J)) in p["phrase"])
p = bs.prevoir(vol(500, serie(500, 20, 10)), M)            # 10 j
verifier("prévision : plein dans 10 j -> rouge", p["etat"] == "rouge" and round(p["jours"]) == 10)
verifier("prévision : déjà sous la marge -> rouge", bs.prevoir(vol(200, serie(200, 1, 5)), M)["etat"] == "rouge")
p = bs.prevoir(vol(1860, mi), M)
verifier("prévision : le rythme le plus rapide (7 j) est retenu", abs(p["jours"] - (1860 - 300) / 10) < 0.5)
p = bs.prevoir(vol(1000, serie(1000, -30, 6)), M)
verifier("prévision : volume qui se libère -> vert, sans date", p["etat"] == "vert" and p["jours"] is None and "ne se remplit pas" in p["phrase"])
p = bs.prevoir(vol(1000, [(M, 1e12)]), M)
verifier("prévision : sans historique -> vert, en attente de relevés", p["etat"] == "vert" and p["sans_releves"] and "2 jours de relevés" in p["phrase"])
p = bs.prevoir(vol(1300, serie(1300, 20, 10), palier=(800, "premiers arrêts")), M)
verifier("prévision : palier des premiers arrêts en détail", "premiers arrêts sous 800 Go : vers le %s" % _t.strftime("%d/%m", _t.localtime(M + 25 * J)) in p["detail"])
verifier("prévision : date lointaine avec l'année", bs.date_fr(M + 400 * J, M).count("/") == 2 and bs.date_fr(M + 4000 * J, M).startswith("pas avant"))
V = [vol(2300, serie(2300, 10, 10)), dict(vol(3000, serie(3000, -5, 10)), id="trident", nom="le Trident"),
     dict(vol(150, serie(150, 1, 10), seuil=50), id="systeme", nom="le NVMe système")]
l = bs.juger_place(V, [], M)
verifier("place : tout au-delà de 90 j -> vert, phrase « aucun disque »", l["id"] == "place" and l["titre"] == "Place à venir" and l["etat"] == "vert"
         and l["phrase"].startswith("Aucun disque ne sera plein avant 90 jours") and "le NVMe système" not in l["phrase"].split("proche")[0]
         and len(l["details"]) == 4)
l = bs.juger_place(V[:2] + [dict(V[2], points=serie(150, 4, 10))], [], M)          # (150 - 50) / 4 = 25 j
verifier("place : un volume sous 90 j -> orange, phrase de ce volume", l["etat"] == "orange" and l["phrase"].startswith("Le NVMe système sera plein vers le"))
l = bs.juger_place([vol(500, serie(500, 20, 10))] + V[1:], [], M)
verifier("place : sous 14 j -> rouge (notifié comme toute ligne rouge)", l["etat"] == "rouge" and bs.a_notifier([l], {}, M)[0])
l = bs.juger_place([vol(1000, [(M, 1e12)])], [], M)
verifier("place : aucun historique -> vert « en préparation »", l["etat"] == "vert" and "2 jours de relevés" in l["phrase"])
verifier("place : aucun volume relevé -> orange", bs.juger_place([], ["le pool : non monté"], M)["etat"] == "orange")
# séries : disques-veille prioritaire pour une même date, déplacement pool -> Trident neutralisé, relevé de l'instant en dernier
RD = [{"quand": M - 3 * J, "date": "d1", "pool": {"libre": 4000e9}, "trident": {"libre": 1000e9}},
      {"quand": M - 2 * J, "date": "d2", "pool": {"libre": 1990e9}, "trident": {"libre": 3000e9}},     # 2 000 Go déplacés + 10 Go consommés
      {"quand": M - J, "date": "d3", "pool": {"libre": 1980e9}, "trident": {"libre": 3000e9}}]
RP = [{"quand": M - 3 * J + 60, "date": "d1", "volumes": {"pool": {"libre": 1}, "systeme": {"libre": 200e9}}},
      {"quand": M - J + 60, "date": "d3", "volumes": {"systeme": {"libre": 190e9}}}]
ACT = {"quand": M, "date": "d4", "volumes": {"pool": {"libre": 1970e9, "total": 6e12}, "trident": {"libre": 3000e9, "total": 22e12},
                                            "systeme": {"libre": 185e9, "total": 1e12}}}
S = bs.series_place(RD, RP, ACT, bs._sans_transferts())
verifier("séries : relevés de disques-veille prioritaires pour une même date", S["pool"][0][1] != 1)
verifier("séries : déplacement entre disques neutralisé (le jour du déplacement compte pour 0 : 20 Go sur 3 j)",
         bs._sans_transferts() is None or abs(bs.rythme(S["pool"], 7)[0] - 20 / 3) < 0.1)
verifier("séries : NVMe lu dans les relevés du bilan + l'instant", [f for _, f in S["systeme"]] == [200e9, 190e9, 185e9])
verifier("relevé quotidien : une seule fois par jour", bs.releve_du_jour(RP, dict(ACT, date="d3")) is None and len(bs.releve_du_jour(RP, ACT)) == 3
         and bs.releve_du_jour(RP, None) is None)
verifier("relevé quotidien : historique borné", len(bs.releve_du_jour([{"date": str(i)} for i in range(bs.PLACE_GARDE)], ACT)) == bs.PLACE_GARDE)
verifier("tailles : part de /srv/media-stack avec sa croissance", any("media-stack : 22 Go (+1,0 Go/j" in d for d in bs.details_tailles(
    [{"quand": M - 2 * J, "tailles": {"media-stack": 20e9}}, {"quand": M, "tailles": {"media-stack": 22e9, "docker": None}}])))
# place-corbeille-20261228 : corbeille Radarr/Sonarr et cache Decypharr hors du rythme du pool
verifier("prévision : historique de 10 j -> « estimation sur 10 jours »", "estimation sur 10 jours seulement" in bs.prevoir(vol(2300, serie(2300, 10, 10)), M)["detail"])
verifier("prévision : historique de 20 j -> pas de mention", "estimation sur" not in bs.prevoir(vol(2300, serie(2300, 10, 20)), M)["detail"])
verifier("prévision : la réserve apparaît dans le détail", "913 Go en corbeille" in bs.prevoir(dict(vol(2300, serie(2300, 10, 10)), reserves_det=["913 Go en corbeille"]), M)["detail"])
DQ = TMP + "/wd"
os.makedirs(DQ + "/.corbeille/radarr/Film (2001)"); os.makedirs(DQ + "/.cache-debrid/vfs"); os.makedirs(TMP + "/ailleurs")
open(DQ + "/.corbeille/radarr/Film (2001)/f.mkv", "wb").write(b"x" * 262144)
open(TMP + "/ailleurs/gros.mkv", "wb").write(b"y" * 1048576)
os.symlink(TMP + "/ailleurs/gros.mkv", DQ + "/.corbeille/radarr/lien.mkv")       # lien (comme vers AllDebrid) : jamais suivi
os.symlink(TMP + "/ailleurs", DQ + "/.corbeille/sonarr")
open(DQ + "/.cache-debrid/vfs/c", "wb").write(b"z" * 131072)
rv_ = bs.mesurer_reserves(DQ)
verifier("réserves : corbeille mesurée sans suivre les liens", rv_["corbeille"] is not None and 262144 <= rv_["corbeille"] < 1048576
         and len(rv_["fichiers"]) == 1)
verifier("réserves : cache mesuré (du)", rv_["cache"] is not None and 131072 <= rv_["cache"] < 1048576)
verifier("réserves : jamais sous le montage AllDebrid ni à travers mergerfs", not bs._sur_le_disque("/srv/media/debrid/alldebrid")
         and not bs._sur_le_disque("/srv/media/library/.corbeille") and bs._sur_le_disque(DQ))
verifier("réserves : disque absent -> rien de mesuré", bs.mesurer_reserves(TMP + "/pas-de-disque") == {"corbeille": None, "fichiers": [], "cache": None})
jour = lambda t: _t.strftime("%Y-%m-%d", _t.localtime(t))
# 5 jours : 150 Go/j de moins, dont 100 Go/j arrivés dans la corbeille (purgés au bout de 7 j) -> 50 Go/j durables
P5 = [(M - (5 - i) * J, (2750 - 150 * i) * 1e9) for i in range(6)]
H5 = [{"date": jour(t), "quand": t, "reserves": {"corbeille": 100e9 * i, "cache": 537e9}} for i, (t, _) in enumerate(P5[:-1])]
RV5 = {"corbeille": 500e9, "cache": 537e9, "fichiers": [(M - 3 * J, 500e9)]}
pts_, det_ = bs.sans_reserves(P5, RV5, H5, M)
verifier("réserves : rythme sans la corbeille (150 -> 50 Go/j)", abs(bs.rythme(pts_, 7)[0] - 50) < 0.01 and abs(bs.rythme(P5, 7)[0] - 150) < 0.01)
verifier("réserves : détail « X Go en corbeille, rendus sous 7 jours » et cache plafonné",
         any("500 Go en corbeille Radarr/Sonarr, rendus sous 7 jours" in d for d in det_) and any("cache Decypharr : 537 Go (plafonné)" in d for d in det_)
         and any("rythme sans la corbeille" in d for d in det_))
# corbeille-delai-lu-20261229 : le délai vient de scripts/corbeille_delai.py ; API muette et aucun état -> 7 jours « valeur supposée »
verifier("réserves : API muette, aucun état -> « rendus sous 7 jours (valeur supposée) »",
         any("rendus sous 7 jours (valeur supposée) (réserve qui se libérera)" in d for d in det_))
lu_ = lambda r, s, src="api": {a: {"jours": j, "source": src, "supposee": False, "lu": M - 3600, "prochain": None} for a, j in (("radarr", r), ("sonarr", s))}
verifier("réserves : délai lu 14 jours -> « rendus sous 14 jours », sans mention",
         any("500 Go en corbeille Radarr/Sonarr, rendus sous 14 jours (réserve qui se libérera)" in d for d in bs.sans_reserves(P5, RV5, H5, M, lu_(14, 14))[1]))
verifier("réserves : délais différents -> les deux sont dits",
         any("rendus sous 14 jours pour les films, 7 jours pour les séries (réserve" in d for d in bs.sans_reserves(P5, RV5, H5, M, lu_(14, 7))[1]))
verifier("réserves : dernière valeur connue -> date de lecture dite",
         any("rendus sous 14 jours (dernière valeur connue, lue le " in d for d in bs.sans_reserves(P5, RV5, H5, M, lu_(14, 14, "etat"))[1]))
verifier("réserves : purge coupée d'un côté -> dit, pas de « rendus sous »",
         any("purge automatique coupée (jamais vidée pour les films, 14 jours pour les séries)" in d for d in bs.sans_reserves(P5, RV5, H5, M, lu_(0, 14))[1]))
verifier("réserves : le rythme ne dépend pas du délai", bs.sans_reserves(P5, RV5, H5, M, lu_(14, 14))[0] == pts_)
verifier("plus de CORBEILLE_JOURS en dur dans bilan-sante.py", not hasattr(bs, "CORBEILLE_JOURS"))
pb_, db_ = bs.sans_reserves(P5, RV5, [], M)
verifier("réserves : corbeille pas encore relevée -> rythme brut, dit en clair", pb_ == P5 and any("rythme brut" in d for d in db_))
verifier("réserves : corbeille non mesurée -> rythme brut", bs.sans_reserves(P5, {"corbeille": None, "cache": None}, H5, M)[0] == P5)
pv_ = bs.prevoir(dict(vol(2000, pts_), reserves_det=det_), M)
verifier("réserves : date « plein » sur la place réellement libre (1700 Go / 50 Go/j = 34 j, pas 11 j)", round(pv_["jours"]) == 34)
# sonde réelle en lecture seule (aucune écriture : garder=None)
avant = sorted(os.listdir(bs.DOSSIER)) if os.path.isdir(bs.DOSSIER) else []
l = bs.sonde_place(M, None)
verifier("sonde place : ligne produite sans rien écrire", l["id"] == "place" and l["etat"] in bs.ORDRE
         and (sorted(os.listdir(bs.DOSSIER)) if os.path.isdir(bs.DOSSIER) else []) == avant)

# 3. résumé et ordre
L = [bs.ligne("a", "A", "vert", "x", M), bs.ligne("b", "B", "rouge", "y", M), bs.ligne("c", "C", "orange", "z", M)]
verifier("résumé : rouge l'emporte", bs.resume(L)[0] == "rouge" and bs.resume(L[:1])[0] == "vert" and bs.resume([L[0], L[2]])[0] == "orange")
verifier("résumé : phrases simples", bs.resume(L[:1])[1] == "Tout va bien" and bs.resume([L[0], L[2], L[2]])[1] == "2 points à regarder"
         and bs.resume([L[2]])[1] == "1 point à regarder" and bs.resume(L)[1] == "1 problème et 1 point à regarder")
verifier("texte : une ligne par sujet", bs.texte(L, M).count("[") >= 3)

# 4. notification : une fois par passage au rouge, anti-répétition
rouge = [bs.ligne("b", "B", "rouge", "panne", M)]
n1, e1 = bs.a_notifier(rouge, {}, M)
verifier("1er passage au rouge : notifié", [l["id"] for l in n1] == ["b"])
envois = []
faux = lambda titre, corps, **kw: envois.append((titre, corps, kw)) or True
bs.notifier(n1, e1, M, envoyer=faux)
verifier("un seul envoi, texte sans secret", len(envois) == 1 and "panne" in envois[0][1])
n2, e2 = bs.a_notifier(rouge, e1, M + 900)
verifier("toujours rouge : pas de répétition", n2 == [])
n3, e3 = bs.a_notifier([bs.ligne("b", "B", "vert", "ok", M)], e2, M + 1800)
verifier("retour au vert : état oublié", n3 == [] and "b" not in e3["rouges"])
n4, e4 = bs.a_notifier(rouge, e3, M + 3600)
verifier("clignote avant 6 h : pas de nouvel envoi", n4 == [])
n5, e5 = bs.a_notifier(rouge, e3, M + 7 * 3600)
verifier("nouveau passage après 6 h : notifié", [l["id"] for l in n5] == ["b"])
n6, e6 = bs.a_notifier([bs.ligne("o", "O", "orange", "x", M)], {}, M)
verifier("orange : jamais de notification", n6 == [])
verifier("envoi raté : retenté", bs.notifier(n5, e5, M, envoyer=lambda *a, **k: False) is False and e5["rouges"]["b"]["notifie"] is None)

# 5. page
piege = [bs.ligne("p", "<b>T</b>", "rouge", "<script>alert(1)</script>", M, ["<i>d</i>"])]
h = bs.page_html(piege, M)
verifier("page : balises échappées", "<script>alert(1)" not in h and "&lt;script&gt;" in h and "<i>d</i>" not in h)
verifier("page : sombre, mobile, CSP sans source externe", "color-scheme:dark" in h and "viewport" in h and "default-src 'none'" in h and "http://" not in h.replace("http://www", ""))
h2 = bs.page_html(L, M)
verifier("page : résumé en haut et heure du relevé visible", h2.index('class="resume"') < h2.index('class="carte')
         and "Dernier relevé : <b>%s</b>" % _t.strftime("%H:%M", _t.localtime(M)) in h2 and "1 problème et 1 point à regarder" in h2)
verifier("page : JavaScript léger (un seul petit script, aucune source externe)", h2.count("<script") == 1 and "src=" not in h2
         and len(h2.split("<script>")[1].split("</script>")[0]) < 300)

# 6. fichiers, serveur lecture seule, --retour
www = os.path.join(bs.DOSSIER, "www")
bs.produire(www, L, M)
verifier("produire : JSON et HTML écrits", json.load(open(www + "/bilan.json"))["etat"] == "rouge" and os.path.exists(www + "/index.html"))
open(www + "/secret.txt", "w").write("non")
serveurs = []
import http.server, socketserver
vrai_forever = http.server.HTTPServer.serve_forever
http.server.HTTPServer.serve_forever = lambda self, *a, **k: (serveurs.append(self), time.sleep(0.2) and None, vrai_forever(self, *a, **k))[-1]
t = threading.Thread(target=bs.servir, daemon=True)
t.start()
for _ in range(50):
    if serveurs:
        break
    time.sleep(0.1)
port = serveurs[0].server_address[1] if serveurs else 0
base = "http://127.0.0.1:%d" % port


def appel(chemin, methode="GET"):
    try:
        r = urllib.request.urlopen(urllib.request.Request(base + chemin, method=methode, data=b"x" if methode == "POST" else None), timeout=5)
        return r.status, r.read(), r.headers
    except urllib.error.HTTPError as e:
        return e.code, b"", e.headers


s, corps, ent = appel("/")
verifier("serveur : GET / -> la page", s == 200 and b"<html" in corps and ent["Cache-Control"] == "no-store")
verifier("serveur : GET /bilan.json", appel("/bilan.json")[0] == 200)
verifier("serveur : HEAD sans corps", appel("/", "HEAD")[0] == 200 and appel("/", "HEAD")[1] == b"")
verifier("serveur : autre fichier du dossier -> 404", appel("/secret.txt")[0] == 404)
verifier("serveur : remontée de dossier -> 404", appel("/../etat.json")[0] == 404 and appel("/%2e%2e/etat.json")[0] == 404)
verifier("serveur : liste de dossier refusée", appel("/www/")[0] == 404)
verifier("serveur : POST -> 405", appel("/", "POST")[0] == 405)
for s_ in serveurs:
    s_.shutdown()

open(bs.DOSSIER + "/etat.json", "w").write("{}")
os.remove(www + "/secret.txt")
sortie = os.popen("%s -I %s/bilan-sante.py --retour" % (sys.executable, SCRIPTS)).read()
verifier("--retour : tout enlevé", not os.path.exists(bs.DOSSIER) and "supprimé" in sortie)

# publication-hygiene-20261229 : disque du pool lu dans compose.yaml et .env, plus aucun chemin de montage de disque dans le script
PD = os.path.join(TMP, "pile-disque")
os.makedirs(PD)
open(os.path.join(PD, ".env"), "w").write("# essai\nLIBRARY_ROOT=/essai/pool\n")
open(os.path.join(PD, "compose.yaml"), "w").write("      - type: bind   # cache : commentaire\n        source: /essai/disques/grand/.cache-debrid\n")
verifier("disque du pool : dossier du cache VFS de compose.yaml", bs.pool_disque_defaut(PD) == "/essai/disques/grand")
open(os.path.join(PD, "compose.yaml"), "w").write("        source: ${LIBRARY_ROOT}/.cache-debrid\n")
verifier("disque du pool : ${LIBRARY_ROOT} remplacé par la valeur de .env (copie publique)", bs.pool_disque_defaut(PD) == "/essai/pool")
os.remove(os.path.join(PD, "compose.yaml"))
verifier("disque du pool : compose.yaml absent -> LIBRARY_ROOT", bs.pool_disque_defaut(PD) == "/essai/pool")
os.remove(os.path.join(PD, ".env"))
verifier("disque du pool : aucune configuration -> dossier du pool par défaut", bs.pool_disque_defaut(PD) == "/srv/media/library")
verifier("disque du pool : plus aucun chemin de disque dans le script", "/mnt/media" not in open(SCRIPTS + "/bilan-sante.py", encoding="utf-8").read())

import shutil
shutil.rmtree(TMP, ignore_errors=True)
print("\n%d vérifications, %d échec(s)" % (N[0], len(ECHECS)))
sys.exit(1 if ECHECS else 0)
