#!/usr/bin/env python3
"""Essai hors ligne de scripts/alertes-veille.py (alertes-veille-20261228) : faux Radarr et faux Sonarr (serveur HTTP sur la boucle
locale, GET seulement : toute autre méthode est un échec), fausse corbeille (fichiers vides datés, lien symbolique piège), faux JSONL
du relevé AllDebrid, faux ntfy (aucun envoi réel). Rien d'écrit hors d'un dossier temporaire. L'environnement est nettoyé au départ
(NOTIFS_POLITIQUE, NTFY_ESSAI, variables ALERTES_VEILLE_* d'une autre session) et MEDIA_STACK_RACINE fixé sur le dépôt qui contient cet
essai (arbre de travail compris). Code 0 si tout passe, 1 sinon."""
import builtins, email.header, http.server, importlib.util, json, os, subprocess, sys, tempfile, threading, time, urllib.parse

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
SCRIPT = os.path.join(SCRIPTS, "alertes-veille.py")
for k in list(os.environ):
    if k.startswith("ALERTES_VEILLE_") or k in ("NOTIFS_POLITIQUE", "NTFY_ESSAI", "NTFY_TOKEN", "NTFY_TOPIC"):
        del os.environ[k]
os.environ["MEDIA_STACK_RACINE"] = os.path.dirname(SCRIPTS)
sys.dont_write_bytecode = True
TMP = tempfile.mkdtemp(prefix="alertes-veille-test-")
CORB, RELEVE = TMP + "/corbeille", TMP + "/releve"
CLE_R, CLE_S = "cle-radarr-fictive-" + "R" * 20, "cle-sonarr-fictive-" + "S" * 20
CLE_INDEXEUR = "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6"      # fausse clé d'indexeur cachée dans l'historique : ne doit sortir nulle part
JETON = "jeton-ntfy-fictif"
ECHECS, N = [], [0]


def verifier(nom, cond):
    N[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + nom)
    if not cond:
        ECHECS.append(nom)


def lt(y, mo, d, h, mi):
    return int(time.mktime((y, mo, d, h, mi, 0, 0, 0, -1)))


def utc_iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


T = lt(2026, 12, 28, 18, 5)            # passage de 18:05
PROCHAIN = lt(2026, 12, 29, 17, 37)    # prochain ménage de la corbeille
DU = T - int(6.5 * 86400)              # en corbeille depuis 6,5 j : purgé au prochain passage
PAS_DU = T - 5 * 86400                 # 5 j : pas encore

# ---------------------------------------------------------------- faux Radarr / Sonarr
METHODES, CHEMINS = [], []
HISTO = {"radarr": [], "sonarr": []}
PANNE = {"radarr": False}


def film(tmdb, titre, nom, taille, edition="", res=2160, modif="none", qnom="Bluray-2160p"):
    return {"id": tmdb, "title": titre, "path": "/data/library/films/%s" % nom.split(" [")[0],
            "movieFile": None if nom is None else {"relativePath": nom, "size": taille, "edition": edition,
                                                   "quality": {"quality": {"name": qnom, "resolution": res, "modifier": modif}}}}


FILMS = {
    "168259": film(168259, "Furious 7", "Furious 7 (2015) {tmdb-168259} {edition-Theatrical} [Remux-2160p][x265].mkv", 65_000_000_000, "THEATRICAL", 2160, "remux", "Remux-2160p"),
    "100": film(100, "Film Long", "Film Long (2001) {tmdb-100} [Bluray-1080p].mkv", 12_000_000_000, "", 1080, "none", "Bluray-1080p"),
    "200": film(200, "Film Petit", "Film Petit (2002) {tmdb-200} [Bluray-2160p].mkv", 40_000_000_000, "", 2160, "none", "Bluray-2160p"),
    "300": film(300, "Film Quatre", "Film Quatre (2003) {tmdb-300} [Bluray-2160p].mkv", 40_000_000_000, "", 2160, "none", "Bluray-2160p"),
    "400": film(400, "Film Gros", "Film Gros (2004) {tmdb-400} [Bluray-1080p].mkv", 8_000_000_000, "", 1080, "none", "Bluray-1080p"),
    "500": film(500, "Film Pareil", "Film Pareil (2005) {tmdb-500} [Bluray-1080p].mkv", 10_000_000_000, "", 1080, "none", "Bluray-1080p"),
    "600": film(600, "Film Imax", "Film Imax (2006) {tmdb-600} {edition-IMAX} [Bluray-2160p].mkv", 50_000_000_000, "IMAX", 2160, "none", "Bluray-2160p"),
    "700": film(700, "Film Sans Fichier", "Film Sans Fichier (2007) {tmdb-700} [x].mkv", 1, "", 1080),
}
FILMS["700"]["movieFile"] = None
SERIES = [{"id": 7, "title": "Série Test", "path": "/data/library/series/Série Test"}]
EPISODES = [{"id": 71, "seasonNumber": 1, "episodeNumber": 1, "episodeFileId": 0, "hasFile": False},
            {"id": 72, "seasonNumber": 1, "episodeNumber": 2, "episodeFileId": 9, "hasFile": True}]
EPFICHIERS = [{"id": 9, "relativePath": "Season 01/Série Test - S01E02 [WEBDL-1080p].mkv", "size": 1_500_000_000,
               "quality": {"quality": {"name": "WEBDL-1080p", "resolution": 1080}}}]


class FauxArr(http.server.BaseHTTPRequestHandler):
    def _refus(self):
        METHODES.append(self.command)
        self.send_response(405); self.end_headers()

    do_POST = do_PUT = do_DELETE = do_PATCH = _refus

    def do_GET(self):
        METHODES.append("GET")
        u = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        app, chemin = u.path.split("/api/v3")[0].strip("/"), u.path.split("/api/v3")[1]
        CHEMINS.append((app, chemin, q))
        if self.headers.get("X-Api-Key") != {"radarr": CLE_R, "sonarr": CLE_S}[app] or PANNE.get(app):
            self.send_response(401 if not PANNE.get(app) else 500); self.end_headers(); return
        if chemin == "/config/mediamanagement":
            r = {"recycleBin": "/data/library/.corbeille/" + app, "recycleBinCleanupDays": 7}
        elif chemin == "/system/task":
            r = [{"taskName": "CleanUpRecycleBin", "interval": 1440, "nextExecution": utc_iso(int(os.environ.get("PROCHAIN_ESSAI", PROCHAIN)))}]
        elif chemin == "/movie":
            r = [FILMS[q["tmdbId"]]] if "tmdbId" in q and q["tmdbId"] in FILMS else ([] if "tmdbId" in q else list(FILMS.values()))
        elif chemin == "/series":
            r = SERIES
        elif chemin == "/episode":
            r = EPISODES
        elif chemin == "/episodefile":
            r = EPFICHIERS
        elif chemin == "/history/since":
            r = HISTO[app]
        else:
            self.send_response(404); self.end_headers(); return
        corps = json.dumps(r).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(corps)

    def log_message(self, *a):
        pass


# ---------------------------------------------------------------- faux ntfy
RECUS = []
NTFY_PANNE = [False]


class FauxNtfy(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        corps = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8", "replace")
        if NTFY_PANNE[0]:
            self.send_response(500); self.end_headers(); return
        titre = "".join(p.decode(c or "utf-8") if isinstance(p, bytes) else p for p, c in email.header.decode_header(self.headers.get("Title") or ""))
        RECUS.append({"chemin": self.path, "titre": titre, "texte": corps, "auth": self.headers.get("Authorization"),
                      "prio": self.headers.get("Priority"), "tags": self.headers.get("Tags")})
        self.send_response(200); self.end_headers(); self.wfile.write(b"{}")

    def do_GET(self):                   # lecture des messages récents (anti-doublon de lib_commun) : rien
        self.send_response(200); self.end_headers()

    def log_message(self, *a):
        pass


arr = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FauxArr)
ntfy = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FauxNtfy)
for s in (arr, ntfy):
    threading.Thread(target=s.serve_forever, daemon=True).start()
BASE = "http://127.0.0.1:%d" % arr.server_address[1]
ENV = {"ALERTES_VEILLE_RADARR_URL": BASE + "/radarr/api/v3", "ALERTES_VEILLE_SONARR_URL": BASE + "/sonarr/api/v3",
       "ALERTES_VEILLE_RADARR_CLE": CLE_R, "ALERTES_VEILLE_SONARR_CLE": CLE_S, "ALERTES_VEILLE_CORBEILLE": CORB,
       "ALERTES_VEILLE_RELEVE": RELEVE, "ALERTES_VEILLE_NTFY_URL": "http://127.0.0.1:%d/" % ntfy.server_address[1],
       "ALERTES_VEILLE_NTFY_JETON": JETON,
       "CORBEILLE_DELAI_ETAT": TMP + "/delai-purge-etat.json"}   # corbeille-delai-lu-20261229 : jamais l'état réel

# ---------------------------------------------------------------- fausse corbeille
def fichier(rel, mtime, taille):
    p = os.path.join(CORB, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.truncate(taille)               # fichier creux : la taille est celle de stat, rien n'est écrit
    os.utime(p, (mtime, mtime))
    return p


fichier("radarr/Furious 7 (2015) {tmdb-168259}/Furious 7 (2015) {tmdb-168259} [Bluray-2160p][HDR10][HEVC].mkv", DU, 52_000_000_000)
fichier("radarr/Furious 7 (2015) {tmdb-168259}/Furious 7 (2015) {tmdb-168259} [Bluray-2160p][HDR10][HEVC].nfo", DU, 2000)
fichier("radarr/Film Long (2001) {tmdb-100}/Film Long (2001) {tmdb-100} {edition-Extended} [Bluray-1080p].mkv", DU, 14_000_000_000)
fichier("radarr/Film Petit (2002) {tmdb-200}/Film Petit (2002) [Bluray-1080p].mkv", DU, 9_000_000_000)          # moins bien : rien
fichier("radarr/Film Quatre (2003) {tmdb-300}/Film Quatre (2003) [Remux-2160p].mkv", DU, 42_000_000_000)
fichier("radarr/Film Gros (2004) {tmdb-400}/Film Gros (2004) [Bluray-1080p].mkv", DU, 20_000_000_000)
fichier("radarr/Film Pareil (2005) {tmdb-500}/Film Pareil (2005) [Bluray-1080p].mkv", DU, 11_000_000_000)        # +10 % : rien
fichier("radarr/Film Imax (2006) {tmdb-600}/Film Imax (2006) {edition-IMAX} [Bluray-2160p].mkv", DU, 48_000_000_000)   # édition gardée : rien
fichier("radarr/Film Sans Fichier (2007) {tmdb-700}/Film Sans Fichier (2007) [Bluray-1080p].mkv", DU, 9_000_000_000)
fichier("radarr/Film Inconnu (2008) {tmdb-999}/Film Inconnu (2008) [Bluray-1080p].mkv", DU, 9_000_000_000)
fichier("radarr/Film Recent (2009) {tmdb-100}/Film Recent (2009) {edition-Director's Cut} [Bluray-1080p].mkv", PAS_DU, 30_000_000_000)   # pas encore
fichier("sonarr/Série Test/Season 01/Série Test - S01E01 [HDTV-720p].mkv", DU, 800_000_000)                    # plus de fichier : signalé
fichier("sonarr/Série Test/Season 01/Série Test - S01E02 [SDTV].avi", DU, 400_000_000)                         # gardé meilleur : rien
fichier("sonarr/Série Test/Season 01/Série Test - S01E03 [SDTV].avi", DU, 0)                                   # fichier vide : rien à perdre
CIBLE_PIEGE = TMP + "/piege"
os.makedirs(CIBLE_PIEGE)
open(CIBLE_PIEGE + "/Piège (2010) {edition-Extended} [Remux-2160p].mkv", "wb").truncate(90_000_000_000)
os.symlink(CIBLE_PIEGE, os.path.join(CORB, "radarr", "Lien Piège"))
os.symlink(CIBLE_PIEGE + "/Piège (2010) {edition-Extended} [Remux-2160p].mkv", os.path.join(CORB, "radarr", "Film Long (2001) {tmdb-100}", "lien {edition-IMAX} [Remux-2160p].mkv"))
for p, _, ns in os.walk(CORB):
    for n in ns:
        f = os.path.join(p, n)
        if not os.path.islink(f):
            os.utime(f, (os.lstat(f).st_mtime, os.lstat(f).st_mtime))

# ---------------------------------------------------------------- faux historique
def ev(app, ts, type_, ident, titre, raison=None, saison=1, ep=1):
    x = {"date": utc_iso(ts), "eventType": type_, "data": {"downloadUrl": "http://prowlarr:9696/2/download?apikey=" + CLE_INDEXEUR}}
    if raison:
        x["data"]["reason"] = raison
    if app == "radarr":
        x.update({"movieId": ident, "movie": {"title": titre, "year": 2026}})
    else:
        x.update({"episodeId": ident, "seriesId": 7, "series": {"title": titre}, "episode": {"seasonNumber": saison, "episodeNumber": ep, "title": "Pilote"}})
    return x


HISTO["radarr"] = ([ev("radarr", T - k * 1800, "downloadFolderImported", 929, "The Hunger Games: Sunrise on the Reaping") for k in range(1, 7)]
                   + [ev("radarr", T - k * 1800 + 5, "movieFileDeleted", 929, "The Hunger Games: Sunrise on the Reaping", "Upgrade") for k in range(1, 6)]
                   + [ev("radarr", T - k * 3600, "grabbed", 929, "The Hunger Games: Sunrise on the Reaping") for k in range(1, 7)]
                   + [ev("radarr", T - 3600, "downloadFolderImported", 5, "Deux Fois"), ev("radarr", T - 7200, "downloadFolderImported", 5, "Deux Fois")]
                   + [ev("radarr", T - 30 * 3600, "downloadFolderImported", 6, "Vieux") for _ in range(4)]            # hors des 24 h
                   + [ev("radarr", T - 100, "movieFileDeleted", 8, "Supprimé à la main", "Manual") for _ in range(4)])  # pas un remplacement
HISTO["sonarr"] = [ev("sonarr", T - k * 600, "downloadFolderImported", 71, "Série Test") for k in range(1, 4)]

# ---------------------------------------------------------------- faux relevé AllDebrid
os.makedirs(RELEVE)


def releve(lignes, t=T):
    j = time.strftime("%Y-%m-%d", time.localtime(t))
    with open(os.path.join(RELEVE, j + ".jsonl"), "a", encoding="utf-8") as f:
        for l in lignes:
            f.write(json.dumps(l) + "\n")


GROS = "session (python3) lancé par session (bash)"
CMD_GROS = "python3 /root/outil-copie.py --source /mnt/debrid/alldebrid/__all__ --apikey=ZZsecret999 --jeton 0123456789abcdefABCDEF0123456789abcd"
releve([{"t": T - 3000 + k * 60, "v": 1, "d": 1, "a": {GROS: 2_000_000_000, "media-samba (smbd)": 1_000_000_000},
         "l": [{"qui": GROS, "pid": 4242, "cmd": CMD_GROS, "f": []}, {"qui": "media-samba (smbd)", "pid": 12, "cmd": "smbd --foreground", "f": []}]}
        for k in range(30)])                                              # 60 Go pour GROS, 30 Go pour smbd
releve([{"t": T - 3 * 3600 + k * 60, "v": 1, "a": {"vieux (rclone)": 5_000_000_000}} for k in range(20)])   # 100 Go mais il y a 3 h
with open(os.path.join(RELEVE, time.strftime("%Y-%m-%d", time.localtime(T)) + ".jsonl"), "a") as f:
    f.write("ligne illisible\n")

# ---------------------------------------------------------------- module chargé (fonctions pures) avec garde d'ouverture
os.environ.update(ENV)
spec = importlib.util.spec_from_file_location("alertes_veille", SCRIPT)
av = importlib.util.module_from_spec(spec)
spec.loader.exec_module(av)
OUVERTS = []
_open, _osopen = builtins.open, os.open


def garde_open(f, *a, **k):
    if isinstance(f, (str, bytes, os.PathLike)) and (str(f).startswith(CORB) or str(f).startswith(CIBLE_PIEGE)):
        OUVERTS.append(str(f))
    return _open(f, *a, **k)


def garde_osopen(f, *a, **k):
    if str(f).startswith(CORB) or str(f).startswith(CIBLE_PIEGE):
        OUVERTS.append(str(f))
    return _osopen(f, *a, **k)


builtins.open, os.open = garde_open, garde_osopen
try:
    arrs = {a: av.Arr(a) for a in av.APPS}
    sig, infos = av.veille_purge(T, arrs, CORB)
finally:
    builtins.open, os.open = _open, _osopen
lignes = {s["cle"].split(":")[1].split("/")[0]: s["ligne"] for s in sig}
print("\n".join("   | " + s["ligne"] for s in sig))
verifier("purge : aucun fichier de la corbeille ni du piège ouvert", OUVERTS == [])
verifier("purge : applications lues -> le fichier d'état du délai n'est même pas créé ni requis", not os.path.exists(ENV["CORBEILLE_DELAI_ETAT"]))
verifier("purge : lien symbolique (dossier et fichier) jamais suivi", not any("Piège" in s["ligne"] or "lien" in s["cle"] for s in sig))
verifier("purge : seuls les fichiers vidéo (pas le .nfo)", not any(".nfo" in s["cle"] for s in sig))
verifier("purge : Furious 7 sans édition, gardée Theatrical -> signalé", "Furious 7 (2015) {tmdb-168259}" in lignes
         and "Theatrical" in lignes["Furious 7 (2015) {tmdb-168259}"])
verifier("purge : format « Demain la corbeille supprime X (…), la version gardée est Y. »",
         lignes.get("Furious 7 (2015) {tmdb-168259}", "").startswith("Demain la corbeille supprime Furious 7 (2015) [Bluray-2160p]")
         and "la version gardée est Remux-2160p « Theatrical » (65,0 Go)." in lignes.get("Furious 7 (2015) {tmdb-168259}", ""))
verifier("purge : nom sans {tmdb-…}", "{tmdb" not in lignes.get("Furious 7 (2015) {tmdb-168259}", "{tmdb"))
verifier("purge : édition Extended perdue -> signalée", "édition longue" in lignes.get("Film Long (2001) {tmdb-100}", ""))
verifier("purge : version moins bonne -> rien", "Film Petit (2002) {tmdb-200}" not in lignes)
verifier("purge : Remux contre non-Remux -> signalé", "Remux" in lignes.get("Film Quatre (2003) {tmdb-300}", ""))
verifier("purge : 20 Go contre 8 Go -> signalé", "20,0 Go contre 8,0 Go" in lignes.get("Film Gros (2004) {tmdb-400}", ""))
verifier("purge : +10 % seulement -> rien", "Film Pareil (2005) {tmdb-500}" not in lignes)
verifier("purge : même édition gardée (IMAX) -> rien", "Film Imax (2006) {tmdb-600}" not in lignes)
verifier("purge : film sans fichier -> « plus aucune version »", "plus aucune version dans Radarr" in lignes.get("Film Sans Fichier (2007) {tmdb-700}", "")
         and "il n'en reste aucune version" in lignes.get("Film Sans Fichier (2007) {tmdb-700}", ""))
verifier("purge : film absent de Radarr -> signalé", "titre absent de Radarr" in lignes.get("Film Inconnu (2008) {tmdb-999}", ""))
verifier("purge : entré il y a 5 j -> pas encore", "Film Recent (2009) {tmdb-100}" not in lignes)
verifier("purge : épisode sans fichier dans Sonarr -> signalé (taille en Mo)", any("S01E01" in s["ligne"] and "800 Mo" in s["ligne"] for s in sig))
verifier("purge : épisode gardé meilleur -> rien", not any("S01E02" in s["ligne"] for s in sig))
verifier("purge : fichier vide (0 octet) -> rien", not any("S01E03" in s["ligne"] for s in sig))
verifier("purge : informations (durée 7 j, prochain passage 29/12 17:37)", any("29/12 17:37" in i and "7 j" in i for i in infos))
# corbeille-delai-lu-20261229 : application muette -> dernière durée connue (fichier d'état de corbeille_delai), sinon 7 jours ; toujours dit « supposés »
class ArrMuet:
    def get(self, chemin):
        raise OSError("application arrêtée")


verifier("repli : aucun état -> 7 jours", av.jours_repli("radarr") == 7 == av.JOURS_DEFAUT and av.reglages_purge(ArrMuet(), T)[0] == 7)
with open(ENV["CORBEILLE_DELAI_ETAT"], "w") as f:
    json.dump({"apps": {"radarr": {"jours": 14, "lu": T - 3600}, "sonarr": {"jours": 0, "lu": T - 3600}}}, f)
verifier("repli : dernière durée connue (Radarr 14) ; 0 connu (purge coupée) -> 7 comme avant", av.jours_repli("radarr") == 14 and av.jours_repli("sonarr") == 7)
j_, p_, err_ = av.reglages_purge(ArrMuet(), T, av.jours_repli("radarr"))
verifier("repli : Radarr muet -> 14 jours retenus, prochain passage dans 24 h, erreur dite", (j_, p_) == (14, T + 24 * 3600) and err_)
PANNE["radarr"] = True
_, infos_muet = av.veille_purge(T, {a: av.Arr(a) for a in av.APPS}, CORB)
PANNE["radarr"] = False
verifier("repli : la ligne d'information dit « 14 j … supposés » pour Radarr et la durée lue (7 j) pour Sonarr",
         any("Radarr : réglages de corbeille illisibles" in i and "14 j et prochain passage dans 24 h supposés" in i for i in infos_muet)
         and any(i.startswith("Sonarr") and "durée 7 j" in i for i in infos_muet))
os.remove(ENV["CORBEILLE_DELAI_ETAT"])
# passage d'avant le ménage : prochain = aujourd'hui, l'instant de référence le décale d'un jour
os.environ["PROCHAIN_ESSAI"] = str(lt(2026, 12, 28, 17, 37))
arrs = {a: av.Arr(a) for a in av.APPS}
sig2, infos2 = av.veille_purge(T, arrs, CORB)
verifier("purge : nextExecution déjà passé -> intervalle ajouté (29/12 17:37)", any("29/12 17:37" in i for i in infos2) and len(sig2) == len(sig))
del os.environ["PROCHAIN_ESSAI"]

# boucles
bcl, infos_b = av.boucles(T, {a: av.Arr(a) for a in av.APPS})
verifier("boucles : Hunger Games 6 fois", any(b["cle"] == "radarr:film:929" and b["n"] == 6 for b in bcl))
verifier("boucles : 2 fois -> rien ; plus de 24 h -> rien ; suppression manuelle -> rien",
         not any(b["cle"] in ("radarr:film:5", "radarr:film:6", "radarr:film:8") for b in bcl))
verifier("boucles : épisode Sonarr 3 fois (titre S01E01)", any(b["cle"] == "sonarr:episode:71" and "S01E01" in b["titre"] for b in bcl))
verifier("API : GET seulement", METHODES and set(METHODES) == {"GET"})
verifier("API : historique demandé depuis 24 h", any(c[1] == "/history/since" and c[2].get("date") == utc_iso(T - 86400) for c in CHEMINS))

# lectures
lect, infos_l = av.grosses_lectures(T, RELEVE)
verifier("lectures : seul le lecteur à 60 Go en 60 min", [x["qui"] for x in lect] == [GROS] and lect[0]["octets"] == 60_000_000_000)
verifier("lectures : commande abrégée et masquée", lect and "ZZsecret999" not in lect[0]["cmd"] and "0123456789abcdef" not in lect[0]["cmd"]
         and lect[0]["cmd"].startswith("python3 /root/outil-copie.py") and len(lect[0]["cmd"]) <= 100)
verifier("lectures : relevé absent -> silence", av.grosses_lectures(T, TMP + "/absent") == ([], []))
verifier("lectures : dossier vide -> silence", (os.makedirs(TMP + "/vide") or av.grosses_lectures(T, TMP + "/vide")) == ([], []))

# messages (fonction pure)
m = av.messages(T, {}, sig, bcl, lect, True)
verifier("messages : trois notifications (purge, boucles, lectures)", [x[0] for x in m] == ["purge", "boucles", "lectures"])
verifier("messages : texte de lecture (nom, Go, commande)", "60,0 Go lus sur AllDebrid en 60 min" in m[2][2] and GROS in m[2][2])
verifier("messages : purge non due -> pas de message de purge", [x[0] for x in av.messages(T, {}, sig, bcl, lect, False)] == ["boucles", "lectures"])
verifier("purge_due : 17:59 non, 18:00 oui, déjà faite non", not av.purge_due(lt(2026, 12, 28, 17, 59), {}) and av.purge_due(lt(2026, 12, 28, 18, 0), {})
         and not av.purge_due(T, {"purge_jour": "2026-12-28"}))


# ---------------------------------------------------------------- passages réels du script (sous-processus)
def lancer(args, t, etat_dir, extra=None):
    e = dict(os.environ, **ENV, ALERTES_VEILLE_MAINTENANT=str(t), ALERTES_VEILLE_ETAT=etat_dir, **(extra or {}))
    e.pop("PROCHAIN_ESSAI", None)
    return subprocess.run([sys.executable, "-I", SCRIPT] + args, capture_output=True, text=True, timeout=120, env=e)


E1 = TMP + "/etat1"
RECUS.clear()
r = lancer(["--simuler"], T, E1)
verifier("--simuler : code 0, rien d'envoyé, rien d'écrit", r.returncode == 0 and RECUS == [] and not os.path.exists(E1))
verifier("--simuler : montre les trois notifications", "3 notification(s) qui seraient envoyées" in r.stdout and "Demain la corbeille supprime Furious 7" in r.stdout)
r = lancer(["--appliquer"], lt(2026, 12, 28, 17, 0), E1)
verifier("17:00 : pas de veille de purge (Hunger Games, déjà 4 imports, dit)", r.returncode == 0 and not any("Corbeille" in x["titre"] for x in RECUS)
         and any(x["titre"] == "Boucle de remplacement : The Hunger Games: Sunrise on the Reaping (2026)" for x in RECUS)
         and not json.load(open(E1 + "/etat.json")).get("purge_jour"))
RECUS.clear()
r = lancer(["--appliquer"], T, E1)
titres = [x["titre"] for x in RECUS]
verifier("18:05 : veille de purge, boucle nouvelle seulement (épisode), lectures", r.returncode == 0 and len(RECUS) == 3 and titres[0].startswith("Corbeille : ")
         and "Demain la corbeille supprime Furious 7" in RECUS[0]["texte"] and titres[1] == "Boucle de remplacement : Série Test S01E01 « Pilote »"
         and titres[2] == "Grosse lecture AllDebrid : " + GROS)
verifier("ntfy : jeton d'essai, priorité 3, catégorie « à voir »", RECUS and RECUS[0]["auth"] == "Bearer " + JETON and RECUS[0]["prio"] == "3"
         and "voir" in str(email.header.make_header(email.header.decode_header(RECUS[0]["tags"] or ""))))
RECUS.clear()
r = lancer(["--appliquer"], T + 900, E1)
verifier("18:20 : rien de nouveau (anti-répétition)", r.returncode == 0 and RECUS == [])
etat = json.load(open(E1 + "/etat.json"))
verifier("état : purge du jour notée, droits 600", etat.get("purge_jour") == "2026-12-28" and oct(os.stat(E1 + "/etat.json").st_mode & 0o777) == "0o600")
RECUS.clear()
r = lancer(["--appliquer"], T + 1800, E1)
verifier("18:35 : lecteur toujours au-delà, mais déjà dit dans l'heure -> rien", RECUS == [])
releve([{"t": T + 1000 + k * 86, "v": 1, "a": {GROS: 2_000_000_000}, "l": [{"qui": GROS, "cmd": CMD_GROS}]} for k in range(30)])
r = lancer(["--appliquer"], T + 3600, E1)
verifier("1 h plus tard, lecteur toujours au-delà de 50 Go -> une nouvelle alerte", len(RECUS) == 1 and RECUS[0]["titre"].startswith("Grosse lecture AllDebrid"))
RECUS.clear()
r = lancer(["--appliquer"], T + 86400 + 60, E1)
verifier("lendemain 18:06 : purge du jour refaite, mêmes fichiers pas redits", r.returncode == 0 and RECUS == []
         and json.load(open(E1 + "/etat.json")).get("purge_jour") == "2026-12-29")
# ntfy en panne : rien noté, renvoyé au passage suivant
E2 = TMP + "/etat2"
NTFY_PANNE[0] = True
RECUS.clear()
r = lancer(["--appliquer"], T, E2)
e2 = json.load(open(E2 + "/etat.json"))
verifier("ntfy en panne : rien noté, purge du jour non marquée", r.returncode == 0 and not e2.get("boucles") and not e2.get("purge") and not e2.get("purge_jour")
         and "nouvel essai" in r.stderr)
NTFY_PANNE[0] = False
r = lancer(["--appliquer"], T + 60, E2)
verifier("ntfy revenu : les trois partent au passage suivant", len(RECUS) == 3)
# Radarr en panne : l'alerte part pour Sonarr, la purge du jour reste à refaire
E3 = TMP + "/etat3"
PANNE["radarr"] = True
RECUS.clear()
r = lancer(["--appliquer"], T, E3)
e3 = json.load(open(E3 + "/etat.json"))
verifier("Radarr en panne : code 0, purge du jour non marquée, erreur sans clé", r.returncode == 0 and not e3.get("purge_jour") and "HTTP 500" in r.stderr
         and CLE_R not in r.stderr)
PANNE["radarr"] = False
# aucune fuite de clé
tout = r.stdout + r.stderr + json.dumps([dict(x, auth="") for x in RECUS]) + "".join(_open(os.path.join(d, "etat.json")).read() for d in (E1, E2, E3))
r = lancer(["--simuler"], T, E1)
tout += r.stdout + r.stderr
verifier("aucune clé (Radarr, Sonarr, indexeur, jeton) dans les sorties, l'état ou les notifications",
         not any(c in tout for c in (CLE_R, CLE_S, CLE_INDEXEUR, JETON, "ZZsecret999")))
# retour
r = lancer(["--retour"], T, E1)
verifier("--retour : état supprimé", r.returncode == 0 and not os.path.exists(E1))
r = lancer([], T, E1)
r2 = lancer(["--help"], T, E1)
verifier("sans argument ou argument inconnu : code 2, rien fait", r.returncode == 2 and r2.returncode == 2 and not os.path.exists(E1))
# fichiers de la corbeille intacts (dates et tailles)
verifier("corbeille intacte", all(os.lstat(os.path.join(p, n)).st_mtime in (DU, PAS_DU) for p, _, ns in os.walk(CORB) for n in ns
                                  if not os.path.islink(os.path.join(p, n))))

# fiabilite-suite-20261228 : dossier de la corbeille lu dans la configuration (compose.yaml, .env), plus aucun chemin de disque dans le script
PC = os.path.join(TMP, "pile-corbeille")
os.makedirs(PC)
open(os.path.join(PC, ".env"), "w").write("# essai\nLAN_IP=192.0.2.1\nLIBRARY_ROOT=/essai/pool\n")
open(os.path.join(PC, "compose.yaml"), "w").write("services:\n  d:\n    volumes:\n      - type: bind   # cache : commentaire\n"
                                                  "        source: /essai/disques/grand/.cache-debrid\n        target: /cache-vfs\n")
verifier("corbeille : à côté du cache VFS de compose.yaml (chemin direct du disque)", av.corbeille_defaut(PC) == "/essai/disques/grand/.corbeille")
open(os.path.join(PC, "compose.yaml"), "w").write("      - type: bind\n        source: ${LIBRARY_ROOT}/.cache-debrid\n")
verifier("corbeille : ${LIBRARY_ROOT} de compose.yaml remplacé par la valeur de .env (copie publique)", av.corbeille_defaut(PC) == "/essai/pool/.corbeille")
os.remove(os.path.join(PC, "compose.yaml"))
verifier("corbeille : compose.yaml absent -> LIBRARY_ROOT/.corbeille", av.corbeille_defaut(PC) == "/essai/pool/.corbeille")
os.remove(os.path.join(PC, ".env"))
verifier("corbeille : aucune configuration -> dossier du pool par défaut", av.corbeille_defaut(PC) == "/srv/media/library/.corbeille")
verifier("corbeille : ALERTES_VEILLE_CORBEILLE garde la priorité", av.CORBEILLE == CORB)
sv = open(SCRIPT, encoding="utf-8").read()
verifier("corbeille : plus aucun chemin de montage de disque dans le script", "/mnt/" not in sv)

subprocess.run(["rm", "-rf", TMP])
print("\n%d vérifications, %d échec(s)" % (N[0], len(ECHECS)))
sys.exit(1 if ECHECS else 0)
