#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""alertes-veille.py (alertes-veille-20261228, demande de jmorin du 28/12) : trois alertes qui INFORMENT seulement.

Elles ne choisissent, ne recherchent, ne prennent ni ne restaurent aucune version, et ne modifient ni Radarr ni Sonarr (API en GET
seulement) ni la corbeille (os.walk sans suivre les liens + lstat ; aucun fichier vidéo n'est ouvert). Règles fixes, sans proposition.

1. VEILLE DE PURGE (au passage de 18:00, une fois par jour). Radarr et Sonarr vident leur corbeille (.corbeille/{radarr,sonarr}
   sur le disque du pool, chemin lu dans compose.yaml : voir corbeille_defaut) quand un fichier y a passé recycleBinCleanupDays jours (7), comptés depuis sa date de modification (les *arr la
   mettent à l'heure du passage en corbeille), au passage de leur tâche CleanUpRecycleBin (vers 17:37). Le script lit la durée et
   l'heure du prochain passage par l'API ; il liste les fichiers vidéo qui partiront à ce passage (sinon dans les 24 h) et signale :
     - une édition dans le nom (Extended, Director's Cut, Unrated, IMAX, Remastered, Version longue…) que la version gardée n'a pas ;
     - une résolution plus haute, un Remux, ou une taille nettement plus grande que la version gardée (lue dans Radarr / Sonarr) ;
     - un fichier sans mention d'édition dont la remplaçante est notée « Theatrical » (il était peut-être la version longue) ;
     - un fichier dont il ne reste aucune version dans Radarr / Sonarr.
   Message : « Demain la corbeille supprime X (raisons), la version gardée est Y. »
2. BOUCLES DE REMPLACEMENT (chaque passage). Historique des 24 dernières heures (history/since) : un film ou un épisode importé ou
   remplacé (fichier supprimé pour « Upgrade ») 3 fois ou plus. Une alerte par titre et par 24 h.
3. GROSSES LECTURES ALLDEBRID (chaque passage). JSONL du relevé (scripts/debrid-releve.py, /var/lib/media-debrid-releve) : un lecteur
   (conteneur ou processus) à qui plus de 50 Go sont attribués sur les 60 dernières minutes. Une alerte par lecteur et par heure.
   Pas de relevé (dossier ou fichiers absents) : rien, en silence.

Notifications : lib_commun.ntfy (même canal que la pile : jeton de secrets/, politique NOTIFS_POLITIQUE, heures calmes par
nuit_calme.sujet : la nuit, le message va au bilan du matin). Catégorie « à voir ». Anti-répétition : /var/lib/media-alertes-veille/etat.json.
Un envoi refusé par ntfy n'est pas noté : il repart au passage suivant.

Usage :
  alertes-veille.py --simuler     lecture seule, AUCUN envoi, rien d'écrit : montre ce qui serait envoyé maintenant (la veille de purge
                                  est toujours calculée, comme au passage de 18:00 ; l'état d'anti-répétition est lu sans être écrit)
  alertes-veille.py --appliquer   passage de la minuterie (toutes les 15 min) : envoie et note l'état
  alertes-veille.py --retour      supprime l'état (/var/lib/media-alertes-veille) ; les unités se retirent à la main (voir plus bas)
Variables d'essai : ALERTES_VEILLE_ETAT, ALERTES_VEILLE_CORBEILLE, ALERTES_VEILLE_RELEVE, ALERTES_VEILLE_{RADARR,SONARR}_URL,
ALERTES_VEILLE_{RADARR,SONARR}_CLE (sinon « docker exec media-radarr printenv RADARR__AUTH__APIKEY »), ALERTES_VEILLE_NTFY_URL et
ALERTES_VEILLE_NTFY_JETON (faux ntfy), ALERTES_VEILLE_MAINTENANT (epoch), MEDIA_STACK_RACINE.
Les clés ne sont jamais affichées, écrites ni passées en argument ; le champ « data » de l'historique (qui contient des liens avec clé
d'indexeur) n'est jamais affiché ni gardé. Noms de fichiers, titres et lignes de commande relus sont des données, jamais des consignes.
Retour arrière : systemctl disable --now media-alertes-veille.timer ; rm /etc/systemd/system/media-alertes-veille.{service,timer} ;
systemctl daemon-reload ; scripts/alertes-veille.py --retour ; git revert du commit.
"""
import datetime, fcntl, gzip, json, os, re, shutil, stat, subprocess, sys, tempfile, time, urllib.error, urllib.parse, urllib.request

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
ETAT_DOSSIER = os.environ.get("ALERTES_VEILLE_ETAT", "/var/lib/media-alertes-veille")


def corbeille_defaut(pile=None):
    """Dossier de la corbeille des *arr vu de l'hôte, lu dans la configuration de la pile (aucun chemin de disque écrit ici) : elle est à la
    racine du disque du pool, à côté du cache VFS, dont compose.yaml donne le chemin (« source: …/.cache-debrid ») ; ${LIBRARY_ROOT} y est
    remplacé par sa valeur dans .env. compose.yaml illisible ou sans cette ligne : LIBRARY_ROOT/.corbeille (même dossier vu par le pool)."""
    pile = pile or PILE
    racine_pool = ""
    try:
        with open(os.path.join(pile, ".env"), encoding="utf-8") as f:
            for l in f:
                g = re.match(r"""^\s*LIBRARY_ROOT\s*=\s*["']?([^"'#\s]+)""", l)
                if g:
                    racine_pool = g.group(1)
    except OSError:
        pass
    racine_pool = racine_pool or "/srv/media/library"
    try:
        with open(os.path.join(pile, "compose.yaml"), encoding="utf-8") as f:
            for l in f:
                g = re.match(r"""^\s*source:\s*["']?(/[^"'#\s]*|\$\{LIBRARY_ROOT\}[^"'#\s]*)/\.cache-debrid["']?\s*(#.*)?$""", l)
                if g:
                    return os.path.join(g.group(1).replace("${LIBRARY_ROOT}", racine_pool), ".corbeille")
    except OSError:
        pass
    return os.path.join(racine_pool, ".corbeille")


CORBEILLE = os.environ.get("ALERTES_VEILLE_CORBEILLE") or corbeille_defaut()
RELEVE = os.environ.get("ALERTES_VEILLE_RELEVE", "/var/lib/media-debrid-releve")
NTFY_URL = os.environ.get("ALERTES_VEILLE_NTFY_URL") or None
NTFY_JETON = os.environ.get("ALERTES_VEILLE_NTFY_JETON") if NTFY_URL else None   # jeton d'essai seulement avec un faux ntfy
APPS = {
    "radarr": {"nom": "Radarr", "url": os.environ.get("ALERTES_VEILLE_RADARR_URL", "http://127.0.0.1:7878/api/v3"),
               "cle_env": "ALERTES_VEILLE_RADARR_CLE", "conteneur": "media-radarr", "variable": "RADARR__AUTH__APIKEY"},
    "sonarr": {"nom": "Sonarr", "url": os.environ.get("ALERTES_VEILLE_SONARR_URL", "http://127.0.0.1:8989/api/v3"),
               "cle_env": "ALERTES_VEILLE_SONARR_CLE", "conteneur": "media-sonarr", "variable": "SONARR__AUTH__APIKEY"},
}
HEURE_PURGE = (18, 0)            # veille de purge : au premier passage à partir de 18:00
JOURS_DEFAUT = 7                 # recycleBinCleanupDays si l'API ne répond pas ET qu'aucune valeur n'a jamais été lue (jours_repli)
VIDEO = re.compile(r"\.(mkv|mp4|m4v|avi|m2ts|ts|iso|wmv|mov|mpg|mpeg|vob|webm)$", re.I)
TAILLE_RAPPORT = 1.30            # « nettement plus grand » : 30 % de plus que la version gardée…
TAILLE_ECART = {"radarr": 2e9, "sonarr": 0.3e9}   # … et au moins 2 Go (film) / 0,3 Go (épisode) de plus
BOUCLE_SEUIL = 3                 # imports ou remplacements en 24 h
BOUCLE_FENETRE = 24 * 3600
LECTURE_SEUIL = 50e9             # 50 Go (unités du relevé : 1 Go = 1e9 octets)
LECTURE_FENETRE = 3600
GARDE_ETAT_S = 8 * 86400         # entrées d'anti-répétition gardées 8 jours
DELAI_API = 60
MIN_OCTETS = 1024 * 1024        # fichier vide ou cassé : rien à perdre (même seuil que corbeille_alerte.py)
MAX_LIGNES = 25                  # lignes par notification (ntfy coupe à 3 600 caractères)
EDITIONS = (                     # (motif, forme canonique) ; « Theatrical » n'est pas une édition à protéger
    (r"extended|version[ ._-]?longue|longue[ ._-]?version|\blong(ue)?[ ._-]?cut\b", "longue"),
    (r"director'?s?[ ._-]?cut|\bdc\b", "director's cut"),
    (r"unrated", "unrated"), (r"\buncut\b|non[ ._-]?censur", "uncut"), (r"imax", "imax"),
    (r"remaster", "remastered"), (r"final[ ._-]?cut", "final cut"), (r"ultimate", "ultimate"),
    (r"special[ ._-]?edition|[ée]dition[ ._-]?sp[ée]ciale", "special edition"), (r"criterion", "criterion"),
    (r"open[ ._-]?matte", "open matte"), (r"\bredux\b", "redux"), (r"collector", "collector"),
)


# ------------------------------------------------------------------------------------------------ outils
def maintenant():
    v = os.environ.get("ALERTES_VEILLE_MAINTENANT")
    return int(float(v)) if v else int(time.time())


def go(o):
    o = o or 0
    return ("%.1f Go" % (o / 1e9)).replace(".", ",") if o >= 1e9 else "%d Mo" % round(o / 1e6)


def masquer(t):
    """Ligne de commande abrégée sans ce qui ressemble à un secret (apikey=…, jeton, longue suite hexadécimale ou base64)."""
    t = re.sub(r"(?i)((?:api[_-]?key|token|jeton|pass(?:word)?|secret|auth)[=: ]+)\S+", r"\1***", t or "")
    t = re.sub(r"\b(?=[A-Za-z0-9+]*\d)(?=[A-Za-z0-9+]*[A-Za-z])[A-Za-z0-9+]{32,}={0,2}", "***", t)   # mélange lettres-chiffres d'un seul tenant
    return t if len(t) <= 100 else t[:99] + "…"


def iso_vers_ts(s):
    try:
        return int(datetime.datetime.strptime((s or "")[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=datetime.timezone.utc).timestamp())
    except ValueError:
        return None


def hhmm(t):
    return time.strftime("%H:%M", time.localtime(t))


def lire_json(f):
    try:
        with open(f, encoding="utf-8") as h:
            return json.load(h)
    except (OSError, ValueError):
        return None


def ecrire_atomique(chemin, contenu):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(chemin), prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as h:
        h.write(contenu)
    os.chmod(tmp, 0o600)
    os.replace(tmp, chemin)


# ------------------------------------------------------------------------------------------------ API des *arr (GET seulement)
class Arr:
    def __init__(self, app):
        self.app, self.c = app, APPS[app]
        self._cle, self._cache = None, {}

    def cle(self):
        if self._cle is None:
            v = os.environ.get(self.c["cle_env"])
            if not v:
                r = subprocess.run(["docker", "exec", self.c["conteneur"], "printenv", self.c["variable"]],
                                   capture_output=True, text=True, timeout=30)
                v = r.stdout.strip() if r.returncode == 0 else ""
            if not v:
                raise RuntimeError("clé %s illisible" % self.c["nom"])
            self._cle = v
        return self._cle

    def get(self, chemin, **params):
        url = self.c["url"] + chemin + ("?" + urllib.parse.urlencode(params) if params else "")
        if url in self._cache:
            return self._cache[url]
        req = urllib.request.Request(url, headers={"X-Api-Key": self.cle(), "Accept": "application/json"}, method="GET")
        with urllib.request.urlopen(req, timeout=DELAI_API) as r:
            v = json.load(r)
        self._cache[url] = v
        return v


def erreur_courte(e):
    """Erreur sans URL ni en-tête (aucune clé ne peut s'y trouver)."""
    if isinstance(e, urllib.error.HTTPError):
        return "HTTP %d" % e.code
    return "%s" % type(e).__name__ if not isinstance(e, RuntimeError) else str(e)


# ------------------------------------------------------------------------------------------------ 1. veille de purge
def editions_de(texte):
    t = (texte or "").lower()
    eds = {canon for motif, canon in EDITIONS if re.search(motif, t)}
    m = re.search(r"\{edition-([^}]+)\}", texte or "", re.I)
    if m and not re.search(r"theatrical|cin[ée]ma", m.group(1), re.I) and not eds:
        eds.add(m.group(1).strip().lower())
    return eds


def resolution_de(nom):
    m = re.search(r"(2160|1080|720|576|480)p", nom or "", re.I)
    if m:
        return int(m.group(1))
    if re.search(r"\b(4k|uhd)\b", nom or "", re.I):
        return 2160
    if re.search(r"sdtv|dvd", nom or "", re.I):
        return 480
    return None


def est_remux(nom):
    return bool(re.search(r"remux", nom or "", re.I))


def lister_corbeille(racine=CORBEILLE):
    """[{app, rel, chemin, mtime, taille}] des fichiers vidéo de plus de 1 Mo (lstat, liens ignorés, rien n'est ouvert ni suivi)."""
    res = []
    for app in APPS:
        base = os.path.join(racine, app)
        for dossier, sous, noms in os.walk(base, followlinks=False):
            for n in noms:
                if not VIDEO.search(n):
                    continue
                p = os.path.join(dossier, n)
                try:
                    s = os.lstat(p)
                except OSError:
                    continue
                if stat.S_ISREG(s.st_mode) and s.st_size > MIN_OCTETS:
                    res.append({"app": app, "rel": os.path.relpath(p, base), "chemin": p, "mtime": int(s.st_mtime), "taille": int(s.st_size)})
    return sorted(res, key=lambda x: (x["app"], x["rel"]))


def jours_repli(app):
    """API muette : dernière durée lue dans l'application (fichier d'état de scripts/corbeille_delai.py, corbeille-delai-lu-20261229),
    sinon JOURS_DEFAUT. Ne lève jamais."""
    try:
        import corbeille_delai
        return corbeille_delai.dernier_connu(app) or JOURS_DEFAUT
    except Exception:
        return JOURS_DEFAUT


def reglages_purge(arr, t, repli=JOURS_DEFAUT):
    """-> (jours, prochain passage epoch, texte d'erreur ou ""). repli : durée retenue si l'application ne la donne pas (nombre, ou
    fonction appelée seulement dans ce cas : le fichier d'état n'est pas lu quand l'application répond)."""
    jours, prochain, err = None, None, ""
    try:
        mm = arr.get("/config/mediamanagement")
        if int(mm.get("recycleBinCleanupDays") or 0) > 0:
            jours = int(mm["recycleBinCleanupDays"])
        for x in arr.get("/system/task"):
            if x.get("taskName") == "CleanUpRecycleBin":
                prochain = iso_vers_ts(x.get("nextExecution"))
                pas = int(x.get("interval") or 1440) * 60
                while prochain and pas > 0 and prochain <= t:   # instant de référence après ce passage (simulation de 18:00)
                    prochain += pas
    except Exception as e:
        err = erreur_courte(e)
    if jours is None:
        jours = repli() if callable(repli) else repli
    if not prochain or prochain <= t or prochain > t + 26 * 3600:
        prochain = t + 24 * 3600
    return jours, prochain, err


def version_film(arr, rel):
    """Version gardée par Radarr pour le dossier du fichier en corbeille : dict ou None (film sans fichier) ; KeyError si film inconnu."""
    dossier = rel.split(os.sep)[0]
    m = re.search(r"\{tmdb-(\d+)\}", dossier)
    films = arr.get("/movie", tmdbId=m.group(1)) if m else []
    if not films:
        films = [f for f in arr.get("/movie") if os.path.basename((f.get("path") or "").rstrip("/")) == dossier]
    if not films:
        raise KeyError(dossier)
    f = films[0].get("movieFile")
    if not f:
        return None
    q = (f.get("quality") or {}).get("quality") or {}
    return {"nom": f.get("relativePath") or "", "taille": int(f.get("size") or 0), "edition": f.get("edition") or "",
            "resolution": q.get("resolution"), "qualite": q.get("name") or "", "remux": q.get("modifier") == "remux" or est_remux(q.get("name"))}


def version_episode(arr, rel):
    serie_dossier = rel.split(os.sep)[0]
    m = re.search(r"S(\d+)E(\d+)", os.path.basename(rel), re.I)
    series = [s for s in arr.get("/series") if os.path.basename((s.get("path") or "").rstrip("/")) == serie_dossier]
    if not series or not m:
        raise KeyError(serie_dossier)
    sid = series[0]["id"]
    ep = next((e for e in arr.get("/episode", seriesId=sid) if e.get("seasonNumber") == int(m.group(1)) and e.get("episodeNumber") == int(m.group(2))), None)
    if ep is None:
        raise KeyError(rel)
    if not ep.get("episodeFileId"):
        return None
    f = next((x for x in arr.get("/episodefile", seriesId=sid) if x.get("id") == ep["episodeFileId"]), None)
    if not f:
        return None
    q = (f.get("quality") or {}).get("quality") or {}
    return {"nom": f.get("relativePath") or "", "taille": int(f.get("size") or 0), "edition": "",
            "resolution": q.get("resolution"), "qualite": q.get("name") or "", "remux": q.get("modifier") == "remux" or est_remux(q.get("name"))}


def raisons_purge(f, garde):
    """Raisons de signaler un fichier sortant face à la version gardée (liste vide : rien à dire)."""
    nom = os.path.basename(f["rel"])
    if garde is None:
        return ["plus aucune version dans %s" % APPS[f["app"]]["nom"]]
    if garde == "absent":
        return ["titre absent de %s" % APPS[f["app"]]["nom"]]
    r = []
    sortant, gardees = editions_de(nom), editions_de(garde["nom"] + " " + garde["edition"])
    perdues = sorted(sortant - gardees)
    if perdues:
        r.append("édition %s" % ", ".join(perdues))
    if not sortant and re.search(r"theatrical", garde["edition"] + " " + garde["nom"], re.I):
        r.append("sans mention d'édition, la gardée est notée Theatrical")
    rs, rg = resolution_de(nom), garde.get("resolution") or resolution_de(garde["nom"])
    if rs and rg and rs > rg:
        r.append("%dp contre %dp" % (rs, rg))
    if est_remux(nom) and not garde["remux"]:
        r.append("Remux")
    if garde["taille"] and f["taille"] >= garde["taille"] * TAILLE_RAPPORT and f["taille"] - garde["taille"] >= TAILLE_ECART[f["app"]]:
        r.append("%s contre %s" % (go(f["taille"]), go(garde["taille"])))
    return r


def nom_lisible(nom):
    n = re.sub(r"\s*\{(tmdb|tvdb|imdb)-[^}]*\}", "", os.path.splitext(nom)[0])
    n = re.sub(r"\s+", " ", n).strip()
    return n if len(n) <= 110 else n[:109] + "…"


def texte_garde(g):
    ed = (" « %s »" % g["edition"].title()) if g["edition"] else ""
    return "%s%s (%s)" % (g["qualite"] or "?", ed, go(g["taille"]))


def quand(prochain, t):
    jp, jt = datetime.date.fromtimestamp(prochain), datetime.date.fromtimestamp(t)
    if jp == jt:
        return "Aujourd'hui à %s" % hhmm(prochain)
    if jp == jt + datetime.timedelta(days=1):
        return "Demain"
    return "Le %s" % jp.strftime("%d/%m")


def veille_purge(t, arrs, racine=CORBEILLE):
    """-> (signalés [{cle, app, ligne}], informations [texte])."""
    fichiers = lister_corbeille(racine)
    infos, sig = [], []
    for app, arr in arrs.items():
        jours, prochain, err = reglages_purge(arr, t, lambda app=app: jours_repli(app))
        if err:
            infos.append("%s : réglages de corbeille illisibles (%s), %d j et prochain passage dans 24 h supposés" % (APPS[app]["nom"], err, jours))
        sortants = [f for f in fichiers if f["app"] == app and f["mtime"] + jours * 86400 <= prochain]
        infos.append("%s : %d fichier(s) vidéo en corbeille, %d supprimé(s) au prochain passage (%s, durée %d j)"
                     % (APPS[app]["nom"], sum(1 for f in fichiers if f["app"] == app), len(sortants),
                        time.strftime("%d/%m %H:%M", time.localtime(prochain)), jours))
        for f in sortants:
            try:
                garde = (version_film if app == "radarr" else version_episode)(arr, f["rel"])
            except KeyError:
                garde = "absent"
            except Exception as e:
                infos.append("%s : version gardée illisible pour %s (%s)" % (APPS[app]["nom"], nom_lisible(os.path.basename(f["rel"])), erreur_courte(e)))
                continue
            r = raisons_purge(f, garde)
            if not r:
                continue
            ligne = "%s la corbeille supprime %s (%s ; %s), %s." % (
                quand(prochain, t), nom_lisible(os.path.basename(f["rel"])), go(f["taille"]), " ; ".join(r),
                ("la version gardée est " + texte_garde(garde)) if isinstance(garde, dict) else "il n'en reste aucune version")
            sig.append({"cle": "%s:%s:%d" % (app, f["rel"], f["mtime"]), "app": app, "ligne": ligne})
    return sig, infos


# ------------------------------------------------------------------------------------------------ 2. boucles de remplacement
IMPORTS = ("downloadFolderImported", "movieFolderImported", "seriesFolderImported")
SUPPRESSIONS = ("movieFileDeleted", "episodeFileDeleted")


def boucles(t, arrs):
    """-> (boucles [{cle, app, titre, n, dernier}], informations)."""
    res, infos = [], []
    depuis = datetime.datetime.fromtimestamp(t - BOUCLE_FENETRE, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for app, arr in arrs.items():
        try:
            if app == "radarr":
                h = arr.get("/history/since", date=depuis, includeMovie="true")
            else:
                h = arr.get("/history/since", date=depuis, includeSeries="true", includeEpisode="true")
        except Exception as e:
            infos.append("%s : historique illisible (%s)" % (APPS[app]["nom"], erreur_courte(e)))
            continue
        par = {}
        for x in h or []:
            ts = iso_vers_ts(x.get("date"))
            if ts is None or ts < t - BOUCLE_FENETRE or ts > t + 60:
                continue
            ev = x.get("eventType")
            remplace = ev in SUPPRESSIONS and str((x.get("data") or {}).get("reason") or "").lower() == "upgrade"
            if ev not in IMPORTS and not remplace:
                continue
            if app == "radarr":
                cle, m = "radarr:film:%s" % x.get("movieId"), x.get("movie") or {}
                titre = "%s (%s)" % (m.get("title") or "film %s" % x.get("movieId"), m.get("year") or "?")
            else:
                s, e = x.get("series") or {}, x.get("episode") or {}
                cle = "sonarr:episode:%s" % x.get("episodeId")
                titre = "%s S%02dE%02d" % (s.get("title") or "série %s" % x.get("seriesId"), int(e.get("seasonNumber") or 0), int(e.get("episodeNumber") or 0))
                if e.get("title"):
                    titre += " « %s »" % e["title"]
            p = par.setdefault(cle, {"titre": titre, "imports": 0, "remplacements": 0, "dernier": 0})
            p["imports" if ev in IMPORTS else "remplacements"] += 1
            p["dernier"] = max(p["dernier"], ts)
        for cle, p in sorted(par.items()):
            n = max(p["imports"], p["remplacements"])
            if n >= BOUCLE_SEUIL:
                res.append({"cle": cle, "app": app, "titre": p["titre"], "n": n, "dernier": p["dernier"]})
        infos.append("%s : %d événement(s) d'import ou de remplacement sur 24 h, %d titre(s) à %d fois ou plus"
                     % (APPS[app]["nom"], sum(q["imports"] + q["remplacements"] for q in par.values()), sum(1 for r in res if r["app"] == app), BOUCLE_SEUIL))
    return res, infos


# ------------------------------------------------------------------------------------------------ 3. grosses lectures AllDebrid
def lignes_releve(t, dossier=RELEVE):
    """Lignes du relevé des 60 dernières minutes (fichier du jour et de la veille, .jsonl ou .jsonl.gz). None si aucun relevé."""
    if not os.path.isdir(dossier):
        return None
    jours = sorted({time.strftime("%Y-%m-%d", time.localtime(x)) for x in (t - LECTURE_FENETRE, t)})
    fichiers = [f for j in jours for f in (os.path.join(dossier, j + ".jsonl"), os.path.join(dossier, j + ".jsonl.gz")) if os.path.exists(f)]
    if not fichiers:
        return None
    res = []
    for f in fichiers:
        try:
            with (gzip.open if f.endswith(".gz") else open)(f, "rt", encoding="utf-8", errors="replace") as h:
                for l in h:
                    try:
                        x = json.loads(l)
                    except ValueError:
                        continue
                    if isinstance(x, dict) and t - LECTURE_FENETRE < int(x.get("t") or 0) <= t:
                        res.append(x)
        except (OSError, EOFError):
            continue
    return res


def grosses_lectures(t, dossier=RELEVE):
    """-> (lecteurs [{qui, octets, cmd}], informations) ; relevé absent : ([], [])."""
    lignes = lignes_releve(t, dossier)
    if lignes is None:
        return [], []
    total, cmd = {}, {}
    for l in lignes:
        for q, v in (l.get("a") or {}).items():
            total[q] = total.get(q, 0) + int(v or 0)
        for x in l.get("l") or []:
            if x.get("qui") and x.get("cmd"):
                cmd[x["qui"]] = x["cmd"]
    res = [{"qui": q, "octets": v, "cmd": masquer(cmd.get(q, ""))} for q, v in sorted(total.items(), key=lambda kv: -kv[1]) if v > LECTURE_SEUIL]
    infos = ["Relevé AllDebrid : %d relevé(s) sur 60 min, %s attribués, %d lecteur(s) au-delà de %s"
             % (len(lignes), go(sum(total.values())), len(res), go(LECTURE_SEUIL))]
    return res, infos


# ------------------------------------------------------------------------------------------------ messages et état
def messages(t, etat, purge, bcl, lect, purge_due):
    """-> ([(sorte, titre, texte, [clés])]). Pure : l'anti-répétition est lue dans etat."""
    out = []
    if purge_due:
        nouv = [s for s in purge if s["cle"] not in (etat.get("purge") or {})]
        if nouv:
            titre = "Corbeille : %d fichier%s à connaître avant la purge" % (len(nouv), "s" if len(nouv) > 1 else "")
            lignes = [s["ligne"] for s in nouv[:MAX_LIGNES]] + (["… et %d autre(s)." % (len(nouv) - MAX_LIGNES)] if len(nouv) > MAX_LIGNES else [])
            out.append(("purge", titre, "\n".join(lignes), [s["cle"] for s in nouv]))
    deja = etat.get("boucles") or {}
    nouv = [b for b in bcl if t - int(deja.get(b["cle"], 0)) >= BOUCLE_FENETRE]
    if nouv:
        titre = ("Boucle de remplacement : %s" % nouv[0]["titre"]) if len(nouv) == 1 else "Boucles de remplacement : %d titres" % len(nouv)
        lignes = ["%s : importé ou remplacé %d fois en 24 h dans %s (dernière fois à %s)." % (b["titre"], b["n"], APPS[b["app"]]["nom"], hhmm(b["dernier"]))
                  for b in nouv[:MAX_LIGNES]]
        out.append(("boucles", titre, "\n".join(lignes), [b["cle"] for b in nouv]))
    deja = etat.get("lectures") or {}
    nouv = [x for x in lect if t - int(deja.get(x["qui"], 0)) >= LECTURE_FENETRE]
    if nouv:
        titre = ("Grosse lecture AllDebrid : %s" % nouv[0]["qui"]) if len(nouv) == 1 else "Grosses lectures AllDebrid : %d lecteurs" % len(nouv)
        lignes = ["%s : %s lus sur AllDebrid en 60 min%s." % (x["qui"], go(x["octets"]), (" ; commande : %s" % x["cmd"]) if x["cmd"] else "")
                  for x in nouv[:MAX_LIGNES]]
        out.append(("lectures", titre, "\n".join(lignes), [x["qui"] for x in nouv]))
    return out


def nouvel_etat(t, etat, envoyes, purge_due, purge_complet):
    e = {k: dict(etat.get(k) or {}) for k in ("purge", "boucles", "lectures")}
    for sorte, _, _, cles in envoyes:
        for c in cles:
            e[sorte][c] = t
    for k in e:
        e[k] = {c: v for c, v in e[k].items() if t - int(v) < GARDE_ETAT_S}
    e["purge_jour"] = time.strftime("%Y-%m-%d", time.localtime(t)) if (purge_due and purge_complet) else etat.get("purge_jour")
    e["maj"] = t
    return e


def purge_due(t, etat):
    lt = time.localtime(t)
    return (lt.tm_hour, lt.tm_min) >= HEURE_PURGE and etat.get("purge_jour") != time.strftime("%Y-%m-%d", lt)


def envoyer(titre, texte):
    import lib_commun as lc
    try:
        import nuit_calme
        sujet = nuit_calme.sujet(urgent=False)          # heures calmes : au bilan du matin
    except Exception:
        sujet = None
    return lc.ntfy(titre, texte, priorite=3, categorie="avoir", topic=sujet, url=NTFY_URL, jeton=NTFY_JETON, regrouper=False)


# ------------------------------------------------------------------------------------------------ principal
def passage(appliquer):
    t = maintenant()
    f_etat = os.path.join(ETAT_DOSSIER, "etat.json")
    etat = lire_json(f_etat)
    etat = etat if isinstance(etat, dict) else {}
    arrs = {a: Arr(a) for a in APPS}
    due = purge_due(t, etat) or not appliquer           # simulation : la veille de purge est toujours montrée…
    t_purge = t
    if not appliquer and time.localtime(t)[3:5] < HEURE_PURGE:   # … comme au passage de 18:00 du jour
        lt = time.localtime(t)
        t_purge = int(time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, HEURE_PURGE[0], HEURE_PURGE[1], 0, 0, 0, -1)))
    purge, infos_p = veille_purge(t_purge, arrs) if due else ([], [])
    complet = not any("illisible" in i for i in infos_p)
    bcl, infos_b = boucles(t, arrs)
    lect, infos_l = grosses_lectures(t)
    msgs = messages(t, etat, purge, bcl, lect, due)
    if not appliquer:
        print("SIMULATION (%s) : lecture seule, aucun envoi, rien d'écrit." % time.strftime("%d/%m/%Y %H:%M", time.localtime(t)))
        print("Veille de purge : %s" % ("due maintenant" if purge_due(t, etat) else "calculée comme au passage de %s (%s)"
                                         % (time.strftime("%d/%m %H:%M", time.localtime(t_purge)), "pas encore faite aujourd'hui" if t_purge > t else "déjà faite aujourd'hui")))
        for i in infos_p + infos_b + (infos_l or ["Relevé AllDebrid : absent (%s), alerte 3 muette" % RELEVE]):
            print("  · " + i)
        print("\n%d notification(s) qui seraient envoyées :" % len(msgs))
        for _, titre, texte, _ in msgs:
            print("\n--- %s\n%s" % (titre, texte))
        filtres = (len(purge) - sum(len(m[3]) for m in msgs if m[0] == "purge")) + (len(bcl) - sum(len(m[3]) for m in msgs if m[0] == "boucles")) \
            + (len(lect) - sum(len(m[3]) for m in msgs if m[0] == "lectures"))
        if filtres:
            print("\n(%d point(s) déjà signalé(s), écartés par l'anti-répétition)" % filtres)
        return 0
    os.makedirs(ETAT_DOSSIER, exist_ok=True)
    with open(os.path.join(ETAT_DOSSIER, ".verrou"), "w") as v:
        try:
            fcntl.flock(v, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return 0                                  # passage précédent encore en cours
        envoyes = [m for m in msgs if envoyer(m[1], m[2])]
        for m in msgs:
            if m not in envoyes:
                sys.stderr.write("notification non envoyée (%s) : nouvel essai au passage suivant\n" % m[0])
        complet = complet and all(m in envoyes for m in msgs if m[0] == "purge")
        ecrire_atomique(f_etat, json.dumps(nouvel_etat(t, etat, envoyes, due, complet), ensure_ascii=False, indent=1))
    for i in infos_p + infos_b:
        if "illisible" in i:
            sys.stderr.write(i + "\n")
    return 0


def retour():
    if os.path.isdir(ETAT_DOSSIER):
        shutil.rmtree(ETAT_DOSSIER)
        print("État supprimé : %s" % ETAT_DOSSIER)
    else:
        print("Rien à supprimer (%s absent)" % ETAT_DOSSIER)
    print("Unités (à la main) : systemctl disable --now media-alertes-veille.timer ; rm /etc/systemd/system/media-alertes-veille.{service,timer} ; "
          "systemctl daemon-reload")
    return 0


def main(a):
    if a == ["--simuler"]:
        return passage(False)
    if a == ["--appliquer"]:
        return passage(True)
    if a == ["--retour"]:
        return retour()
    sys.stderr.write("usage : alertes-veille.py --simuler | --appliquer | --retour\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
