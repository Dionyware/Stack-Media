#!/usr/bin/env python3
"""maj-images.py (maj-images-20261229) : mises à jour des images Docker de la pile, prudentes, une appli à la fois. Fiche : plan/MAJ-IMAGES.md.

  maj-images.py --simuler                  lecture seule : ce qui serait fait maintenant, et pourquoi le reste ne l'est pas
  maj-images.py --appliquer                passage de la minuterie : AU PLUS une mise à jour, si toutes les gardes sont levées
  maj-images.py --accorder APPLI VERSION   note l'accord pour cette version (empreinte figée) ; appliquée par le prochain passage --appliquer
  maj-images.py --attente APPLI MOTIF      met une appli en attente (bascule manuelle en préparation ou en cours) : l'outil n'y touche plus
  maj-images.py --reprendre APPLI          lève l'attente, et le blocage laissé par un retour arrière raté
  maj-images.py --retour APPLI [--restaurer-base]   défait la dernière mise à jour faite par l'outil
  maj-images.py --etat                     versions à décider, accords, attentes, échecs, dernière mise à jour

Automatique : applis de AUTO, 3e nombre seul changé, image publiée depuis DELAI_J jours, ET notes de version qui n'annoncent ni nouveauté, ni
migration, ni rupture (Sonarr et Bazarr changent de comportement sur le 3e nombre : le numéro seul ne suffit pas). Tout le reste attend
--accorder. Jamais : JAMAIS, images python:, images construites ici.

Où est la version : dans compose.yaml, sur main, par un commit d'UNE ligne posé avec scripts/poser-sur-main.py (jamais poussé). Un
« docker compose up -d » ordinaire ou media-stack.service relit donc toujours la version retenue.
Jamais de test ni de recherche d'indexeur ici : Prowlarr, Radarr et Sonarr ne sont lus qu'en GET (« Tester tous » abîme des cookies de connexion).

Codes : 0 fait, rien à faire ou reporté ; 1 échec (l'unité prévient) ; 2 usage ; 75 outil déjà en cours (commandes humaines)."""
import contextlib, datetime, fcntl, hashlib, json, os, re, shutil, signal, sqlite3, subprocess, sys, tempfile, time, urllib.error, urllib.request
sys.dont_write_bytecode = True                       # --simuler n'écrit rien, pas même un .pyc
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc

E = os.environ.get                                   # variables MAJ_IMAGES_* : essais seulement
RACINE = lc.RACINE
ETAT = E("MAJ_IMAGES_ETAT", "/var/lib/media-maj-images")
SAUV = E("MAJ_IMAGES_SAUV", "/var/lib/autre-service/sauvegardes/maj-images")
VERROU = E("MAJ_IMAGES_VERROU", "/run/lock/media-maj-images.lock")
ABSENCE = E("BOX_ABSENCE_ETAT", "/var/lib/media-box-absence") + "/absence-constatee"
DOCKER = E("MAJ_IMAGES_DOCKER", "docker")
DELAI_J = 3                                          # jours depuis la date de fabrication de l'image
JOUR = ("09:30", "18:00")                            # « en journée seulement »
INTERDIT = ("02:30", "04:45")                        # chaîne de nuit : rien, pas même une reprise ou un retour demandé à la main
SANTE_S = int(E("MAJ_IMAGES_SANTE_S", "540"))        # délai pour que l'appli soit saine (start_period 180 s dans compose.yaml)
PAUSE_S = float(E("MAJ_IMAGES_PAUSE_S", "30"))       # deux contrôles bons à cet intervalle
CACHE_S = 12 * 3600                                  # registre relu deux fois par jour au plus
MARGE_GO = 20
UNITES_GENANTES = ("media-sauvegarde.service", "media-chaine-nuit.service", "media-config-restauration.service", "media-sauvegarde-github.service",
                   "media-bazarr-*.service")   # passages qui écrivent dans Bazarr (profils toutes les 30 min, arrivées…)

AUTO = ("radarr", "sonarr", "prowlarr", "bazarr", "homepage")
JAMAIS = {"decypharr": "chemin de lecture et compte du débrideur : à la main", "samba": "chemin de lecture : à la main",
          "recyclarr": "à la main (réécrit les profils)"}
PORTS = {"radarr": 7878, "sonarr": 8989, "prowlarr": 9696, "bazarr": 6767, "homepage": 3010}
PORTS.update((a, int(p)) for a, p in (x.split("=") for x in E("MAJ_IMAGES_PORTS", "").split()))
# Fichiers d'une appli connue : (chemin, obligatoire). Restaurés seulement si la base a migré ou si l'ancienne version ne repart pas.
# Homepage : ses fichiers sont réécrits par homepage-etat.py et suivis par git : sauvegardés, jamais restaurés.
FICHIERS = {a: ((a + ".db", True), ("config.xml", True), ("logs.db", False)) for a in ("radarr", "sonarr", "prowlarr")}
FICHIERS["bazarr"] = (("db/bazarr.db", True), ("config/config.yaml", True))
SANS_RESTAURATION = ("homepage",)
REGENERABLE = {"MediaCover", "Sentry", "logs", "log", "cache", "Backups", "backups", "backup", "asp", "web", "icons", "resources"}
DEPOTS = {"radarr": "Radarr/Radarr", "sonarr": "Sonarr/Sonarr", "prowlarr": "Prowlarr/Prowlarr", "bazarr": "morpheus65535/bazarr",
          "homepage": "gethomepage/homepage", "ombi": "Ombi-app/Ombi", "ntfy": "binwiederhier/ntfy", "diun": "crazy-max/diun",
          "byparr": "ThePhaseless/Byparr", "cleanuparr": "Cleanuparr/Cleanuparr", "trailarr": "nandyalu/trailarr", "lingarr": "lingarr-translate/lingarr"}
# Écarts attendus d'UNE version, vus lors d'un essai annulé puis lus dans ses notes : rien d'autre n'est toléré, et pas pour une autre version.
# « renommes » : {chemin du relevé: {ancien nom: nouveau nom}} ; « alertes » : début exact du message.
# bazarr 1.6.3 (30/12/2026) : fournisseur Gestdown renommé Subvault par l'auteur (réglage migré au démarrage) ; nouvelle protection
# general.allowed_hosts, vide par défaut : même accès qu'en 1.6.2, une alerte le signale désormais.
ATTENDUS = {("bazarr", "1.6.3"): {"renommes": {"/réglages/enabled_providers": {"gestdown": "subvault"}, "/fournisseurs": {"gestdown": "subvault"}},
                                  "alertes": ("Host name checking disabled : general.allowed_hosts is empty",)}}
# notes de version : un seul de ces motifs = pas un simple correctif
FONCTIONNEL = re.compile(r"(?im)\bnew:|\bfeat(ure)?s?\b|\benhancements?\b|\bbreaking\b|\bmigrat|\bdeprecat|^\W*(added|removed|changed)\b")
SECRET = re.compile(r"(?i)key|pass|token|secret|cookie|user|auth|hostname|url")


class Report(Exception):
    """Pas maintenant : rien n'est commencé, ce n'est pas un échec."""


class Echec(Exception):
    """Une étape a échoué."""


def dire(*a):
    print(*a, flush=True)


def maintenant():
    return float(E("MAJ_IMAGES_MAINTENANT") or time.time())


def dans(plage, t=None):
    h = time.strftime("%H:%M", time.localtime(maintenant() if t is None else t))
    return plage[0] <= h < plage[1]


# ------------------------------------------------------------------------------------------------ état (écriture atomique)
def ecrire(chemin, texte, mode=0o600):
    os.makedirs(os.path.dirname(chemin), mode=0o700, exist_ok=True)
    tmp = "%s.tmp%d" % (chemin, os.getpid())
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode), "w", encoding="utf-8") as f:
        f.write(texte)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, chemin)


def lire_json(chemin, defaut):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return defaut


class Etat(dict):
    """etat.json : en_cours, bloque, compose_a_remettre, accords, echecs, dernieres, signalees, messages. Illisible = erreur (on ne devine pas)."""
    def __init__(self):
        super().__init__(en_cours=None, bloque=None, compose_a_remettre={}, accords={}, echecs={}, dernieres={}, signalees={}, messages=[])
        self.update(lire_json(ETAT + "/etat.json", {}))

    def garder(self, **k):
        self.update(k)
        ecrire(ETAT + "/etat.json", json.dumps(self, ensure_ascii=False, indent=1) + "\n")


def journal(quoi, **k):
    dire(quoi, " ".join("%s=%s" % x for x in k.items()))
    os.makedirs(ETAT, mode=0o700, exist_ok=True)
    with open(ETAT + "/journal.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(dict({"quand": datetime.datetime.now().isoformat(timespec="seconds"), "quoi": quoi}, **k), ensure_ascii=False) + "\n")


def prevenir(et, titre, texte, grave=False, urgent=False, **k):
    """Notification mise en file AVANT l'envoi, avec le nouvel état (k) : si ntfy est en panne, elle repart au passage suivant.
    grave=False : bilan du matin seulement."""
    et["messages"].append({"titre": titre, "texte": texte, "grave": grave, "urgent": urgent})
    et.garder(**k)
    vider_messages(et)


def vider_messages(et):
    reste = []
    for m in et["messages"]:
        ok = lc.ntfy(m["titre"], m["texte"], categorie="probleme" if m["grave"] else "nuit", urgent=m["urgent"] or None, regrouper=False,
                     topic=None if m["grave"] else lc.SUJET_BILAN, url=E("MAJ_IMAGES_NTFY"))
        if not ok:
            reste.append(m)
    if reste:
        dire("notification non partie (%d) : nouvel essai au prochain passage" % len(reste))
    et.garder(messages=reste)


# ------------------------------------------------------------------------------------------------ compose.yaml et git
def services(texte):
    """{service: {image, conteneur, config}} lu dans le texte de compose.yaml (mise en forme de la maison : services à 2 espaces)."""
    out, nom, dedans = {}, None, False
    for l in texte.splitlines():
        if re.match(r"\S", l) and not l.startswith("#"):
            dedans = l.startswith("services:")
            nom = None
        m = re.match(r"  ([\w.-]+):\s*(#.*)?$", l)
        if dedans and m:
            nom = m.group(1)
            out[nom] = {"image": None, "conteneur": "media-" + nom, "config": None}
        elif nom:
            m = re.match(r"    (image|container_name):\s*(\S+)", l)
            if m:
                out[nom]["image" if m.group(1) == "image" else "conteneur"] = m.group(2)
            m = re.search(r"\./config/([\w./-]+):/[^\s\"',\]:]*(?!:ro)(?=[\s\"',\]]|$)", l)
            if m and not out[nom]["config"] and not l.lstrip().startswith("#"):
                out[nom]["config"] = m.group(1)
    return {n: s for n, s in out.items() if s["image"]}


def changer_image(texte, appli, de, vers):
    """compose.yaml avec la SEULE ligne d'image de l'appli changée ; Echec si l'image actuelle n'est pas `de`."""
    lignes, nom = texte.split("\n"), None
    for i, l in enumerate(lignes):
        m = re.match(r"(?:  ([\w.-]+):\s*(?:#.*)?$)|(\S)", l)
        if m:
            nom = m.group(1)
        if nom == appli and re.match(r"    image:\s*%s(\s|$)" % re.escape(de), l):
            lignes[i] = l.replace(de, vers, 1)
            return "\n".join(lignes)
    raise Echec("compose.yaml : image attendue de %s introuvable" % appli)


def decouper(image):
    """« hote/depot:tag@sha256:… » -> (depot complet, tag, empreinte ou "")."""
    ref, _, emp = image.partition("@")
    depot, _, tag = ref.rpartition(":") if ":" in ref.rsplit("/", 1)[-1] else (ref, "", "")
    return depot, tag, emp


def git(*a, entree=None, env=None):
    r = subprocess.run(["git", "-C", RACINE] + list(a), input=entree, capture_output=True, text=True, timeout=60, env=dict(os.environ, **(env or {})))
    if r.returncode:
        raise Echec("git %s : %s" % (a[0], r.stderr.strip()[:200]))
    return r.stdout


def compose_main():
    return git("show", "main:compose.yaml")


def compose_disque():
    with open(RACINE + "/compose.yaml", encoding="utf-8") as f:
        return f.read()


def verrou_pile():
    """Porteur de DEMANDES-VERROU (une autre session pose ou travaille), ou ""."""
    try:
        with open(RACINE + "/DEMANDES-VERROU", encoding="utf-8", errors="replace") as f:
            return f.read(100).replace("\n", " ").strip() or "?"
    except FileNotFoundError:
        return ""


def poser_image(appli, de, vers, motif, essais=1):
    """Commit d'une ligne au-dessus de main, posé par poser-sur-main.py (avance rapide, DEMANDES-VERROU, jamais par-dessus le travail d'autrui).
    -> "" si main ET le fichier portent `vers`, sinon la raison du refus (rien n'est changé)."""
    ident = {"GIT_AUTHOR_NAME": "maj-images", "GIT_AUTHOR_EMAIL": "maj-images@media-stack.invalid",
             "GIT_COMMITTER_NAME": "maj-images", "GIT_COMMITTER_EMAIL": "maj-images@media-stack.invalid"}
    raison = ""
    for n in range(essais):
        if n:
            time.sleep(min(10, PAUSE_S))
        parent, texte = git("rev-parse", "main").strip(), compose_main()
        ici = services(texte).get(appli, {}).get("image")
        if ici == vers and compose_disque() == texte:
            return ""
        if ici not in (de, vers):
            return "compose.yaml porte une autre image de %s (changée entre-temps)" % appli
        if ici == vers and compose_disque() == changer_image(texte, appli, vers, de):
            git("checkout", "main", "--", "compose.yaml")   # pose coupée entre l'avance de main et l'écriture du fichier : seule NOTRE ligne manque
            return ""
        if compose_disque() != texte:
            raison = "compose.yaml est modifié sans commit (travail d'une autre session)"
            continue
        nouveau = changer_image(texte, appli, de, vers)
        blob = git("hash-object", "-w", "--stdin", entree=nouveau).strip()
        mode = git("ls-tree", parent, "compose.yaml").split()[0]
        with tempfile.TemporaryDirectory() as d:
            idx = {"GIT_INDEX_FILE": d + "/index"}
            git("read-tree", parent, env=idx)
            git("update-index", "--cacheinfo", "%s,%s,compose.yaml" % (mode, blob), env=idx)
            arbre = git("write-tree", env=idx).strip()
        commit = git("commit-tree", arbre, "-p", parent, entree="maj-images : %s %s -> %s\n\n%s\n" % (appli, decouper(de)[1], decouper(vers)[1], motif), env=ident).strip()
        r = subprocess.run([sys.executable, "-I", RACINE + "/scripts/poser-sur-main.py", commit, "--appliquer", "--sans-manifeste"],
                           capture_output=True, text=True, timeout=180, env=dict(os.environ, POSER_DEPOT=RACINE, **ident))
        if r.returncode == 0 and services(compose_disque()).get(appli, {}).get("image") == vers:
            return ""
        raison = "pose refusée : " + ((r.stdout + r.stderr).strip().splitlines() or ["?"])[0][:200]
    return raison


# ------------------------------------------------------------------------------------------------ docker
def docker(*a, delai=300, ok=True):
    r = subprocess.run([DOCKER] + list(a), capture_output=True, text=True, timeout=delai, cwd=RACINE)
    if ok and r.returncode:
        raise Echec("docker %s : %s" % (" ".join(x for x in a[:6] if len(x) < 40), (r.stderr.strip().splitlines() or ["code %d" % r.returncode])[-1][:200]))
    return r


@contextlib.contextmanager
def compose_provisoire(texte):
    """compose.yaml de travail hors du dépôt (chemins relatifs résolus depuis la pile)."""
    with tempfile.TemporaryDirectory() as d:
        with open(d + "/compose.yaml", "w", encoding="utf-8") as f:
            f.write(texte)
        yield ["compose", "-p", "media", "--project-directory", RACINE, "-f", d + "/compose.yaml"]


COMPOSE = ["compose", "-p", "media", "-f", RACINE + "/compose.yaml"]


def conteneur(nom):
    r = docker("inspect", "--type", "container", nom, ok=False)
    if r.returncode:
        return None
    d = json.loads(r.stdout)[0]
    return {"image": d["Config"]["Image"], "marche": d["State"].get("Running"), "sante": (d["State"].get("Health") or {}).get("Status"),
            "label": (d["Config"].get("Labels") or {}).get("org.opencontainers.image.version") or ""}


# ------------------------------------------------------------------------------------------------ registre et notes de version (lecture anonyme)
class _SansJeton(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):   # le jeton du registre ne suit pas une redirection vers un autre hôte
        r = super().redirect_request(req, fp, code, msg, headers, newurl)
        if r is not None:
            r.headers.pop("Authorization", None)
        return r


_http = urllib.request.build_opener(_SansJeton)
MANIFESTES = ("application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, "
              "application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json")


def telecharger(url, entetes=None, delai=30, maxi=20_000_000):
    r = _http.open(urllib.request.Request(url, headers=dict({"User-Agent": "maj-images"}, **(entetes or {}))), timeout=delai)
    corps = r.read(maxi + 1)
    if len(corps) > maxi:
        raise ValueError("réponse trop grosse")
    return corps, r.headers


class Registre:
    def __init__(self, depot):
        hote, _, chemin = depot.partition("/")
        if "." not in hote:
            hote, chemin = "docker.io", depot
        if hote in ("lscr.io", "ghcr.io"):           # lscr.io n'est qu'une redirection vers ghcr.io
            base, jeton = "https://ghcr.io", "https://ghcr.io/token?scope=repository:%s:pull"
        elif hote == "docker.io":
            base, jeton = "https://registry-1.docker.io", "https://auth.docker.io/token?service=registry.docker.io&scope=repository:%s:pull"
        else:
            raise Echec("registre %s non pris en charge" % hote)
        faux = E("MAJ_IMAGES_REGISTRE")
        if faux:
            base, jeton = faux, faux + "/token?scope=%s"
        self.url = "%s/v2/%s" % (base, chemin)
        self.base = base
        self.h = {"Authorization": "Bearer " + json.loads(telecharger(jeton % chemin)[0])["token"]}

    def versions(self):
        """[(a, b, c), étiquette] : étiquettes exactement X.Y.Z ou vX.Y.Z (ni -ls, ni develop, ni bêta)."""
        out, url = [], self.url + "/tags/list?n=1000"
        for _ in range(60):
            corps, h = telecharger(url, self.h)
            out += json.loads(corps).get("tags") or []
            m = re.search(r"<([^>]+)>", h.get("Link") or "")
            if not m:
                return sorted((tuple(int(x) for x in t.lstrip("v").split(".")), t) for t in set(out) if re.fullmatch(r"v?\d{1,3}\.\d{1,3}\.\d{1,3}", t))
            url = m.group(1) if m.group(1).startswith("http") else self.base + m.group(1)
        raise Echec("liste d'étiquettes sans fin")

    def image(self, tag):
        """(empreinte du manifeste, date de fabrication en secondes). Empreintes recalculées, pas crues sur parole."""
        corps, _ = telecharger(self.url + "/manifests/" + tag, dict(self.h, Accept=MANIFESTES))
        empreinte, m = "sha256:" + hashlib.sha256(corps).hexdigest(), json.loads(corps)
        if "manifests" in m:
            d = next(x["digest"] for x in m["manifests"] if (x.get("platform") or {}).get("architecture") == "amd64" and x["platform"].get("os") == "linux")
            corps, _ = telecharger(self.url + "/manifests/" + d, dict(self.h, Accept=MANIFESTES))
            if "sha256:" + hashlib.sha256(corps).hexdigest() != d:
                raise Echec("manifeste %s altéré" % tag)
            m = json.loads(corps)
        cree = json.loads(telecharger(self.url + "/blobs/" + m["config"]["digest"], self.h)[0]).get("created") or ""
        g = re.match(r"(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)(?:\.\d+)?(Z|[+-]\d\d:\d\d)$", cree)
        t = datetime.datetime.fromisoformat(re.sub(r"\.\d+", "", cree).replace("Z", "+00:00")).timestamp() if g else 0
        if not g or int(g.group(1)) < 2020 or t > maintenant() + 3600:
            raise Echec("date de l'image %s inutilisable (%s)" % (tag, cree[:30] or "absente"))
        return empreinte, t


def notes(appli, courante, cible):
    """(correctif seul ?, lien, explication). Toutes les versions publiées après `courante` jusqu'à `cible` sont lues ; un doute = non."""
    depot = DEPOTS.get(appli)
    if not depot:
        return False, "", "notes de version inconnues"
    lien = "https://github.com/%s/releases" % depot
    try:
        liste = json.loads(telecharger("%s/repos/%s/releases?per_page=100" % (E("MAJ_IMAGES_GITHUB", "https://api.github.com"), depot))[0])
        lues = []
        for r in liste:
            g = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(\.\d+)?", r["tag_name"])
            v = tuple(int(x) for x in g.groups()[:3]) if g else None
            if v and courante < v <= cible:
                lues.append((v, r["body"] or "", r["tag_name"], r.get("prerelease")))
        finales = [x for x in lues if x[0] == cible and not x[3]]
    except (OSError, ValueError, KeyError, TypeError) as e:
        return False, lien, "notes de version illisibles (%s)" % type(e).__name__
    if not finales:
        return False, lien, "notes de la version introuvables, ou version annoncée comme préliminaire"
    lien += "/tag/" + finales[0][2]
    if len(finales[0][1].strip()) < 20:
        return False, lien, "notes de version vides"
    trouve = next((m.group(0).strip(" *-#\n") for x in lues for m in [FONCTIONNEL.search(x[1])] if m), None)
    if trouve:
        return False, lien, "les notes annoncent plus qu'un correctif (« %s »)" % trouve[:20]
    return True, lien, "correctif seul d'après les notes"


def triplet(tag):
    g = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", tag)
    return tuple(int(x) for x in g.groups()) if g else None


def refus_definitif(appli, image):
    depot, tag, _ = decouper(image)
    if appli in JAMAIS:
        return "jamais par cet outil : " + JAMAIS[appli]
    if depot.startswith("media-"):
        return "jamais par cet outil : image construite sur la station"
    if depot.rsplit("/", 1)[-1] == "python":
        return "jamais par cet outil : base des services maison (python)"
    if not triplet(tag):
        return "étiquette « %s » : pas de la forme X.Y.Z" % tag
    return ""


def regarder(appli, image):
    """Interroge le registre : {image, quand, correctifs: [3 plus récents, même X.Y], majeure: la plus récente d'un autre X.Y ou None}."""
    depot, tag, _ = decouper(image)
    r, ici = Registre(depot), triplet(tag)
    v = [(t, e) for t, e in r.versions() if t > ici and e.startswith("v") == tag.startswith("v")]

    def fiche(t, e):
        empreinte, cree = r.image(e)
        seul, lien, dit = notes(appli, ici, t)
        return {"version": e, "empreinte": empreinte, "cree": cree, "correctif": seul, "notes": lien, "dit": dit}
    return {"image": image, "quand": maintenant(), "correctifs": [fiche(t, e) for t, e in reversed([x for x in v if x[0][:2] == ici[:2]][-3:])],
            "majeure": next((fiche(t, e) for t, e in reversed(v) if t[:2] != ici[:2]), None)}


def veille(svc, cache, frais=False):
    """{appli: regarder() | {"erreur": …}} pour les applis hors liste noire ; le cache ne sert que si l'image n'a pas changé."""
    out = {}
    for a, s in svc.items():
        if refus_definitif(a, s["image"]):
            continue
        c = cache.get(a)
        if not frais and c and c.get("image") == s["image"] and "erreur" not in c and 0 <= maintenant() - c["quand"] < CACHE_S:
            out[a] = c
            continue
        try:
            out[a] = regarder(a, s["image"])
        except (Echec, OSError, ValueError, KeyError, TypeError, StopIteration, AttributeError) as e:
            out[a] = {"image": s["image"], "erreur": "registre illisible (%s)" % (e if isinstance(e, Echec) else type(e).__name__)}
    return out


def attentes():
    try:
        return {a: open(os.path.join(ETAT, "attente", a), encoding="utf-8").read().strip() for a in sorted(os.listdir(ETAT + "/attente"))}
    except FileNotFoundError:
        return {}


def age_j(f):
    return (maintenant() - f["cree"]) / 86400


def choisir(appli, w, et):
    """(fiche à appliquer ou None, [explications]) pour une appli, sans regarder les gardes du moment."""
    if "erreur" in w:
        return None, [w["erreur"]]
    dit, echecs = [], et["echecs"].get(appli, {})
    acc = et["accords"].get(appli)
    if acc:
        if triplet(acc["version"]) <= triplet(decouper(w["image"])[1]):
            dit.append("accord pour %s sans objet (déjà en %s)" % (acc["version"], decouper(w["image"])[1]))
        elif age_j(acc) < DELAI_J:
            return None, ["%s accordée, mais image trop récente (%.1f j sur %d)" % (acc["version"], age_j(acc), DELAI_J)]
        else:
            return acc, ["%s accordée" % acc["version"]]
    for f in w["correctifs"]:
        if f["version"] in echecs:
            dit.append("%s déjà essayée et annulée : plus retentée" % f["version"])
        elif age_j(f) < DELAI_J:
            dit.append("%s trop récente (%.1f j sur %d)" % (f["version"], age_j(f), DELAI_J))
        elif appli not in AUTO:
            dit.append("%s attend un accord (appli hors liste automatique)" % f["version"])
        elif not f["correctif"]:
            dit.append("%s attend un accord : %s" % (f["version"], f["dit"]))
        else:
            return f, dit + ["%s : %s" % (f["version"], f["dit"])]
    if w["majeure"]:
        dit.append("%s attend un accord (1er ou 2e nombre changé)" % w["majeure"]["version"])
    return None, dit or ["à jour"]


def a_decider(vue):
    """[(appli, version, fiche)] : versions préparées qui attendent une décision."""
    return [(a, f["version"], f) for a, w in vue.items() if "erreur" not in w
            for f in ([x for x in w["correctifs"][:1] if a not in AUTO or not x["correctif"]] + ([w["majeure"]] if w["majeure"] else []))]


# ------------------------------------------------------------------------------------------------ API locales (GET seulement)
def cle_api(appli):
    if appli == "bazarr":
        return lc.lire_env("homepage.env").get("HOMEPAGE_VAR_BAZARR_KEY", "")
    return lc.lire_env(appli + ".env").get(appli.upper() + "__AUTH__APIKEY", "")


def api(appli, chemin):
    v = {"radarr": "/api/v3/", "sonarr": "/api/v3/", "prowlarr": "/api/v1/"}.get(appli, "/api/")
    h = {} if appli == "homepage" else {"X-Api-Key": cle_api(appli)}
    return json.loads(telecharger("http://127.0.0.1:%d%s%s" % (PORTS[appli], v, chemin), h, delai=30, maxi=200_000_000)[0])


def choix(liste, *cles):
    if not isinstance(liste, list):
        raise ValueError("liste attendue")
    return sorted(({k: x.get(k) for k in cles} for x in liste), key=lambda x: json.dumps(x, sort_keys=True))


def releve(appli):
    """Ce qui doit être retrouvé après : version, réglages principaux (aucun secret), indexeurs, clients, alertes graves. {} si appli sans contrôle propre."""
    if appli in ("radarr", "sonarr"):
        r = {"config/" + c: {k: v for k, v in api(appli, "config/" + c).items() if not SECRET.search(k)} for c in ("mediamanagement", "naming", "downloadclient", "indexer")}
        r.update({"indexeurs": choix(api(appli, "indexer"), "id", "name", "enableRss", "enableAutomaticSearch", "enableInteractiveSearch", "priority"),
                  "clients": choix(api(appli, "downloadclient"), "id", "name", "enable", "priority"),
                  "dossiers": choix(api(appli, "rootfolder"), "path", "accessible"),
                  "profils": choix(api(appli, "qualityprofile"), "id", "name", "cutoff", "upgradeAllowed", "minFormatScore", "cutoffFormatScore"),
                  "formats": choix(api(appli, "customformat"), "id", "name"), "connexions": choix(api(appli, "notification"), "id", "name")})
        titres = len(api(appli, "movie" if appli == "radarr" else "series"))
    elif appli == "prowlarr":
        r = {"indexeurs": choix(api(appli, "indexer"), "id", "name", "enable", "priority"), "applications": choix(api(appli, "applications"), "id", "name", "syncLevel")}
        # /indexerstatus n'est pas relevé : un site en pause va et vient tout seul, ce n'est pas un réglage (sinon : retour arrière à tort)
        titres = 0
    elif appli == "bazarr":
        g = api(appli, "system/settings")["general"]
        r = {"réglages": {k: v for k, v in g.items() if not SECRET.search(k)}, "profils": choix(api(appli, "system/languages/profiles"), "profileId", "name"),
             "fournisseurs": choix(api(appli, "providers")["data"], "name")}
        return {"version": api(appli, "system/status")["data"]["bazarr_version"], "reglages": r, "titres": 0,
                "alertes": sorted("%s : %s" % (x.get("object"), str(x.get("issue"))[:120]) for x in api(appli, "system/health")["data"])}
    elif appli == "homepage":
        if telecharger("http://127.0.0.1:%d/api/healthcheck" % PORTS[appli])[0].strip().lower() != b"up":
            raise ValueError("sonde inattendue")
        return {"version": conteneur("media-homepage")["label"], "titres": 0, "alertes": [],
                "reglages": {"tuiles": sorted("%s / %s" % (g["name"], s["name"]) for g in api(appli, "services") for s in g["services"])}}
    else:
        return {}
    return {"version": api(appli, "system/status")["version"], "reglages": r, "titres": titres,
            "alertes": sorted({x.get("source") or "?" for x in api(appli, "health") if x.get("type") == "error"})}


def manque(avant, apres, chemin=""):
    """Chemins des réglages d'avant absents ou changés après (jamais les valeurs). Un champ AJOUTÉ par la nouvelle version n'est pas un écart."""
    if isinstance(avant, dict) and isinstance(apres, dict):
        return [m for k, v in avant.items() for m in (manque(v, apres[k], chemin + "/" + k) if k in apres else [chemin + "/" + k])]
    return [] if avant == apres else [chemin or "/"]


def appliquer_attendus(appli, version, avant):
    """Relevé d'avant tel qu'il doit être retrouvé dans cette version : noms renommés par l'auteur (listes de noms, ou de {"name": nom})."""
    reglages = json.loads(json.dumps(avant["reglages"]))
    for chemin, noms in ATTENDUS.get((appli, version), {}).get("renommes", {}).items():
        *haut, cle = chemin.strip("/").split("/")
        d = reglages
        for x in haut:
            d = d.get(x, {})
        if isinstance(d.get(cle), list):
            neuf = [dict(x, name=noms.get(x.get("name"), x.get("name"))) if isinstance(x, dict) else noms.get(x, x) for x in d[cle]]
            d[cle] = sorted(neuf, key=lambda x: json.dumps(x, sort_keys=True)) if any(isinstance(x, dict) for x in neuf) else neuf   # même tri que choix()
    return reglages


def controler(appli, nom, image, version, avant):
    """[problème] ; vide = conteneur sain, bonne image, API à la version attendue, réglages retrouvés, pas de nouvelle alerte grave."""
    c = conteneur(nom)
    if not c or not c["marche"]:
        return ["conteneur arrêté"]
    pb = []
    if c["image"] != image:
        pb.append("le conteneur ne tourne pas sur l'image attendue")
    if c["sante"] not in ("healthy", None):
        pb.append("conteneur « %s »" % c["sante"])
    if not avant:
        return pb
    try:
        ap = releve(appli)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        return pb + ["API muette ou illisible (%s)" % type(e).__name__]
    attendu = version.lstrip("v")
    if not re.match(re.escape(attendu) + r"(\.|-|$)", ap["version"].lstrip("v")):
        pb.append("version %s au lieu de %s" % (ap["version"], attendu))
    ecarts = manque(appliquer_attendus(appli, attendu, avant), ap["reglages"])
    if ecarts:
        pb.append("réglages changés : " + ", ".join(ecarts[:6]))
    if ap["titres"] < avant["titres"] * 0.98:
        pb.append("titres perdus : %d au lieu de %d" % (ap["titres"], avant["titres"]))
    nouvelles = [a for a in ap["alertes"] if a not in avant["alertes"] and not a.startswith(ATTENDUS.get((appli, attendu), {}).get("alertes") or ("\0",))]
    if nouvelles:
        pb.append("nouvelle alerte grave : " + ", ".join(nouvelles)[:200])
    return pb


def attendre_sain(appli, nom, image, version, avant):
    """Deux contrôles bons de suite avant SANTE_S secondes -> [] ; sinon les derniers problèmes vus."""
    fin, bons, pb = time.time() + SANTE_S, 0, ["aucun contrôle"]
    while True:
        pb = controler(appli, nom, image, version, avant)
        bons = 0 if pb else bons + 1
        if bons == 2:
            return []
        if time.time() + PAUSE_S > fin:
            return pb or ["un seul contrôle bon dans le délai"]
        time.sleep(PAUSE_S)


# ------------------------------------------------------------------------------------------------ gardes du moment
def gardes(tout=False):
    """[raison de reporter]. Tout doute (réponse illisible, box muette) est une raison. tout=False : s'arrête à la première (moins de requêtes)."""
    r = []

    def ajoute(x):
        r.append(x)
        return not tout
    if not dans(JOUR) and ajoute("hors de la journée (%s-%s)" % JOUR):
        return r
    v = verrou_pile()
    if v and ajoute("DEMANDES-VERROU est pris (%s)" % v):
        return r
    if git("symbolic-ref", "-q", "HEAD").strip() != "refs/heads/main" and ajoute("la pile n'est pas sur main"):
        return r
    if compose_disque() != compose_main() and ajoute("compose.yaml est modifié sans commit (travail d'une autre session)"):
        return r
    for u in UNITES_GENANTES:
        if lc.unite_en_cours(u) and ajoute("%s tourne" % u):
            return r
    if lc.box_absente():
        if not os.path.exists(ABSENCE) and ajoute("pause d'absence de la box posée, départ pas encore constaté"):
            return r
    else:
        try:
            lecteurs = lc.kodi_rpc("Player.GetActivePlayers", timeout=10)
            etat = "" if lecteurs == [] else "lecture en cours sur la box" if isinstance(lecteurs, list) else "réponse de la box illisible"
        except Exception as e:
            etat = "box muette (%s)" % type(e).__name__
        if etat and ajoute(etat):
            return r
    for a in ("radarr", "sonarr", "prowlarr"):
        try:
            if a != "prowlarr":
                q = api(a, "queue?page=1&pageSize=200")
                actifs = [x for x in q["records"] if x.get("trackedDownloadState") not in ("importBlocked", "failedPending", "failed", "ignored", "imported")]
                if (actifs or q["totalRecords"] > len(q["records"])) and ajoute("%s : %d téléchargement(s) ou import(s) en cours" % (a, len(actifs))):
                    return r
            cmd = [c["name"] for c in api(a, "command") if c["status"] in ("queued", "started")]
            if cmd and ajoute("%s travaille (%s)" % (a, ", ".join(sorted(set(cmd))[:3]))):
                return r
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            if ajoute("%s ne répond pas comme prévu (%s)" % (a, type(e).__name__)):
                return r
    try:
        if any(j["status"] == "running" for j in api("bazarr", "system/jobs")["data"]):
            ajoute("bazarr travaille")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        ajoute("bazarr ne répond pas comme prévu (%s)" % type(e).__name__)
    return r


# ------------------------------------------------------------------------------------------------ sauvegarde et restauration
def est_sqlite(p):
    with open(p, "rb") as f:
        return f.read(16) == b"SQLite format 3\0"


def somme(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def copier_base(src, dst):
    """Copie cohérente à chaud (API de sauvegarde SQLite), contrôlée. Les -wal/-shm créés par root sont rendus au propriétaire de la base."""
    st = os.stat(src)
    s, d = sqlite3.connect("file:%s?mode=ro" % urllib.request.pathname2url(src), uri=True, timeout=20), sqlite3.connect(dst)
    try:
        s.backup(d)
        if d.execute("pragma integrity_check").fetchone()[0] != "ok":
            raise Echec("sauvegarde de %s : contrôle d'intégrité mauvais" % os.path.basename(src))
    except sqlite3.Error as e:
        raise Echec("sauvegarde de %s : %s" % (os.path.basename(src), e))
    finally:
        s.close()
        d.close()
        for x in (src + "-wal", src + "-shm"):
            if os.path.exists(x) and os.stat(x).st_uid != st.st_uid:
                os.chown(x, st.st_uid, st.st_gid)


def signature_base(p):
    """Forme de la base (tables, numéro de migration) : change si l'appli l'a migrée. `p` : une COPIE, jamais la base en service."""
    c = sqlite3.connect(p)
    try:
        s = sorted(str(x) for x in c.execute("select type, name, sql from sqlite_master where name not like 'sqlite_%'"))
        noms = {x[0] for x in c.execute("select name from sqlite_master where type='table'")}
        for t, q in (("VersionInfo", "select max(Version) from VersionInfo"), ("alembic_version", "select group_concat(version_num) from alembic_version"),
                     ("__EFMigrationsHistory", "select max(MigrationId) from __EFMigrationsHistory")):
            if t in noms:
                s.append("%s=%s" % (t, c.execute(q).fetchone()[0]))
        return hashlib.sha256("\n".join(s).encode()).hexdigest()
    finally:
        c.close()


def sauvegarder(appli, dossier_config, dossier):
    """Copie la configuration de l'appli dans dossier/config et la relit. -> manifeste {chemin: {somme, mode, uid, gid, base}}."""
    src, dst, man = os.path.join(RACINE, "config", dossier_config or ""), dossier + "/config", {}
    os.makedirs(dst, mode=0o700)
    if not dossier_config:
        ecrire(dossier + "/manifeste.json", "{}")
        return man
    if appli in FICHIERS:
        liste = [c for c, oblige in FICHIERS[appli] if oblige or os.path.exists(os.path.join(src, c))]
    else:
        liste = []
        for r, ds, fs in os.walk(src):
            ds[:] = [d for d in ds if d not in REGENERABLE and not os.path.islink(os.path.join(r, d))]
            liste += [os.path.relpath(os.path.join(r, f), src) for f in fs if not f.endswith(("-wal", "-shm", ".pid", ".lock", ".log"))
                      and os.path.isfile(os.path.join(r, f)) and not os.path.islink(os.path.join(r, f))]
    if not liste:
        raise Echec("rien à sauvegarder dans config/%s" % dossier_config)
    for c in sorted(liste):
        p, q = os.path.join(src, c), os.path.join(dst, c)
        os.makedirs(os.path.dirname(q), mode=0o700, exist_ok=True)
        try:
            st, base = os.stat(p), est_sqlite(p)
            if base:
                copier_base(p, q)
            else:
                shutil.copyfile(p, q)
        except OSError as e:
            raise Echec("sauvegarde de %s impossible (%s)" % (c, type(e).__name__))
        os.chmod(q, 0o600)
        man[c] = {"somme": somme(q), "mode": st.st_mode & 0o7777, "uid": st.st_uid, "gid": st.st_gid, "base": base}
    if appli in FICHIERS and any(c.endswith(".db") and not man[c]["base"] for c in man):
        raise Echec("une base de %s n'est pas une base SQLite" % appli)
    if appli in FICHIERS and any(os.path.getsize(os.path.join(dst, c)) == 0 for c in man):
        raise Echec("un fichier sauvegardé de %s est vide" % appli)
    ecrire(dossier + "/manifeste.json", json.dumps(man, indent=1))
    return man


def base_migree(dossier_config, dossier):
    """Vrai si une base a changé de forme depuis la sauvegarde (jugé sur une copie de la base d'aujourd'hui)."""
    for c, m in lire_json(dossier + "/manifeste.json", {}).items():
        if m["base"]:
            with tempfile.TemporaryDirectory(dir=dossier) as d:
                p = os.path.join(RACINE, "config", dossier_config, c)
                if not os.path.exists(p):
                    return True
                try:
                    copier_base(p, d + "/x.db")
                    if signature_base(d + "/x.db") != signature_base(os.path.join(dossier, "config", c)):
                        return True
                except (Echec, sqlite3.Error):
                    return True                      # base illisible : autant la remettre
    return False


def restaurer(dossier_config, dossier):
    """Remet les fichiers sauvegardés (appli ARRÊTÉE). Rejouable : chaque fichier est remplacé d'un coup, l'état d'avant gardé dans apres-maj/."""
    man = lire_json(dossier + "/manifeste.json", {})
    for c, m in man.items():
        if somme(os.path.join(dossier, "config", c)) != m["somme"]:
            raise Echec("sauvegarde abîmée (%s) : rien n'est restauré" % c)
    for c, m in man.items():
        p, garde = os.path.join(RACINE, "config", dossier_config, c), os.path.join(dossier, "apres-maj", c)
        os.makedirs(os.path.dirname(garde), mode=0o700, exist_ok=True)
        for x in ("", "-wal", "-shm") if m["base"] else ("",):
            if os.path.exists(p + x) and not os.path.exists(garde + x):
                shutil.copyfile(p + x, garde + x)
        tmp = p + ".maj-images"
        shutil.copyfile(os.path.join(dossier, "config", c), tmp)
        os.chown(tmp, m["uid"], m["gid"])
        os.chmod(tmp, m["mode"])
        if m["base"]:
            for x in ("-wal", "-shm"):
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(p + x)
        os.replace(tmp, p)


# ------------------------------------------------------------------------------------------------ mise à jour, retour, reprise
def demarrer(appli, de, vers):
    """docker compose up -d de l'appli seule, sur l'image `vers`. Si compose.yaml n'a pas pu être remis (`de`), par un compose provisoire."""
    if services(compose_disque()).get(appli, {}).get("image") == vers:
        docker(*COMPOSE, "up", "-d", "--no-deps", appli, delai=600)
    else:
        with compose_provisoire(changer_image(compose_disque(), appli, de, vers)) as c:
            docker(*c, "up", "-d", "--no-deps", appli, delai=600)


def liste_diun():
    """Diun suit l'étiquette de compose.yaml : liste régénérée. Sans gravité si cela échoue (dit au journal)."""
    r = subprocess.run([sys.executable, "-I", RACINE + "/scripts/diun-preparer.py", "--appliquer"], capture_output=True, text=True, timeout=120)
    if r.returncode:
        journal("liste de Diun non régénérée", code=r.returncode)


def mettre_a_jour(et, appli, s, f):
    depot, tag, emp = decouper(s["image"])
    nouvelle = "%s:%s@%s" % (depot, f["version"], f["empreinte"])
    if not emp:
        raise Report("%s : image actuelle sans empreinte, pas de retour sûr" % appli)
    c = conteneur(s["conteneur"])
    if not c or c["image"] != s["image"]:
        raise Report("%s : le conteneur ne tourne pas sur l'image de compose.yaml (bascule en cours ?)" % appli)
    if not c["marche"] or c["sante"] not in ("healthy", None):
        raise Report("%s : pas sain avant la mise à jour" % appli)
    for d in (SAUV, "/var/lib/docker"):
        while not os.path.isdir(d):
            d = os.path.dirname(d)
        if shutil.disk_usage(d).free < MARGE_GO * 1e9:
            raise Echec("moins de %d Go libres sur %s" % (MARGE_GO, d))
    with compose_provisoire(changer_image(compose_disque(), appli, s["image"], nouvelle)) as k:
        docker(*k, "config", "--quiet")
    dire("%s %s -> %s : image prise d'avance (rien ne s'arrête)" % (appli, tag, f["version"]))
    docker("pull", "--quiet", nouvelle, delai=1500)
    g = gardes()                                     # le téléchargement a pu durer
    if g:
        raise Report(g[0])
    try:
        avant = releve(appli)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise Report("%s : relevé d'avant impossible (%s)" % (appli, type(e).__name__))
    dossier = "%s/%s-%s-%s" % (SAUV, appli, f["version"], time.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(dossier, mode=0o700)
    ecrire(dossier + "/avant.json", json.dumps(avant, ensure_ascii=False, indent=1))
    shutil.copyfile(RACINE + "/compose.yaml", dossier + "/compose.yaml.avant")
    sauvegarder(appli, s["config"], dossier)
    et.garder(en_cours={"appli": appli, "conteneur": s["conteneur"], "config": s["config"], "ancienne": s["image"], "nouvelle": nouvelle,
                        "version": f["version"], "dossier": dossier, "phase": "pose", "reprises": 0, "quand": maintenant()})
    refus = poser_image(appli, s["image"], nouvelle, "Notes : %s\nSauvegarde : %s\nRetour : maj-images.py --retour %s" % (f["notes"], dossier, appli))
    if refus:
        et.garder(en_cours=None)
        shutil.rmtree(dossier)                       # sauvegarde d'une mise à jour qui n'a pas commencé
        raise Report(refus)
    return poursuivre(et)


def poursuivre(et):
    """De « compose.yaml posé » à la fin : démarrage, contrôles, puis succès ou retour arrière. Sert aussi à la reprise après une coupure."""
    c = et["en_cours"]
    avant = lire_json(c["dossier"] + "/avant.json", {})
    try:
        c["phase"] = "demarrage"
        et.garder()
        journal("démarrage", appli=c["appli"], version=c["version"])
        demarrer(c["appli"], c["ancienne"], c["nouvelle"])
        pb = attendre_sain(c["appli"], c["conteneur"], c["nouvelle"], c["version"], avant)
    except (Echec, OSError, subprocess.TimeoutExpired) as e:
        pb = [str(e)[:200]]
    if pb:
        return revenir(et, " ; ".join(pb))
    a = c["appli"]
    et["dernieres"][a] = dict(c, phase="faite")
    et["accords"].pop(a, None)
    journal("mise à jour faite", appli=a, version=c["version"], sauvegarde=c["dossier"])
    liste_diun()
    prevenir(et, "Mise à jour faite : %s %s" % (a, c["version"]), "%s est passé de %s à %s ; contrôles bons." % (a, decouper(c["ancienne"])[1], c["version"]),
             en_cours=None)
    return 0


def revenir(et, motif, restauration=True):
    """Retour arrière. Rejouable : l'état dit où on en est ; après trois reprises ratées, l'outil se bloque et appelle un humain."""
    c = et["en_cours"]
    a, version = c["appli"], decouper(c["ancienne"])[1]
    c.setdefault("motif", motif)
    c["phase"] = "retour"
    et["echecs"].setdefault(a, {})[c["version"]] = {"quand": maintenant(), "motif": c["motif"][:300]}
    et["accords"].pop(a, None)
    et.garder()
    journal("retour arrière", appli=a, version=c["version"], motif=c["motif"])
    restauration = restauration and a not in SANS_RESTAURATION
    try:
        avant = lire_json(c["dossier"] + "/avant.json", {})
        refus = poser_image(a, c["nouvelle"], c["ancienne"], "Retour arrière : " + c["motif"][:300], essais=6)
        if refus:
            if services(compose_main()).get(a, {}).get("image") not in (c["ancienne"], c["nouvelle"]):
                raise Echec(refus)                   # quelqu'un d'autre a basculé l'appli : ne pas lutter
            et["compose_a_remettre"][a] = {"de": c["nouvelle"], "vers": c["ancienne"]}
            et.garder()
        docker("stop", c["conteneur"], ok=False)
        if restauration and not c.get("restaurer") and base_migree(c["config"], c["dossier"]):
            c["restaurer"] = True
            et.garder()
        pb = []
        for tour in range(2):
            if c.get("restaurer"):
                docker("stop", c["conteneur"], ok=False)
                if (conteneur(c["conteneur"]) or {}).get("marche"):
                    raise Echec("%s ne s'arrête pas : base non restaurée" % a)
                restaurer(c["config"], c["dossier"])
                journal("configuration restaurée", appli=a, sauvegarde=c["dossier"])
            demarrer(a, c["nouvelle"], c["ancienne"])
            pb = attendre_sain(a, c["conteneur"], c["ancienne"], version, avant)
            if not pb or c.get("restaurer") or not restauration or not lire_json(c["dossier"] + "/manifeste.json", {}):
                break
            c["restaurer"] = True                    # base de même forme, mais l'ancienne version ne va pas bien : on remet aussi la configuration
            et.garder()
        if pb:
            raise Echec("%s %s ne va pas bien après le retour : %s" % (a, version, " ; ".join(pb)))
    except (Echec, OSError, sqlite3.Error, subprocess.TimeoutExpired) as e:
        journal("RETOUR RATÉ", appli=a, erreur=str(e)[:400])
        prevenir(et, "%s ne marche plus" % a.capitalize(), "La mise à jour %s a échoué (%s) et le retour à %s aussi (%s). Il faut intervenir : "
                 "sauvegarde dans %s. Plus aucune mise à jour d'ici là." % (c["version"], c["motif"][:200], version, str(e)[:200], c["dossier"]), grave=True, urgent=True,
                 en_cours=None, bloque=dict(c, erreur=str(e)[:400]))
        return 1
    et["dernieres"].pop(a, None)
    journal("retour fait", appli=a, version=version, base_restauree=bool(c.get("restaurer")))
    liste_diun()
    prevenir(et, "Mise à jour annulée : %s" % a, "%s %s n'est pas passé (%s). %s est revenu en %s et marche%s. Cette version ne sera plus essayée.%s" % (
        a, c["version"], c["motif"][:200], a, version, " (réglages d'avant remis)" if c.get("restaurer") else "",
        " compose.yaml reste à remettre : l'outil réessaie à chaque passage." if a in et["compose_a_remettre"] else ""),
             grave=True, en_cours=None, bloque=None)
    return 0


def reprendre(et):
    """Une mise à jour a été coupée (station éteinte, SIGTERM) : finir ce qui était commencé, dans un sens ou dans l'autre."""
    c = et["en_cours"]
    ici = services(compose_main()).get(c["appli"], {}).get("image")
    if c["phase"] == "pose" and ici == c["ancienne"]:
        et.garder(en_cours=None)                     # coupée avant la pose : rien n'a changé
        journal("reprise : rien n'avait commencé", appli=c["appli"])
        return 0
    if c["phase"] != "retour" and ici == c["nouvelle"]:
        refus = poser_image(c["appli"], c["ancienne"], c["nouvelle"], "")   # main est déjà bon ; le fichier peut manquer
        if refus:
            raise Report("%s ; reprise de %s au prochain passage" % (refus, c["appli"]))
    c["reprises"] += 1
    et.garder()
    journal("reprise", appli=c["appli"], phase=c["phase"], fois=c["reprises"])
    if c["reprises"] > 3:
        prevenir(et, "Mise à jour bloquée : %s" % c["appli"], "Coupée trois fois de suite. Il faut regarder : maj-images.py --etat.", grave=True, urgent=True,
                 en_cours=None, bloque=dict(c, erreur="trois reprises coupées"))
        return 1
    if c["phase"] == "retour":
        return revenir(et, c.get("motif", "coupure"))
    if ici != c["nouvelle"]:
        return revenir(et, "compose.yaml a changé pendant la coupure")
    return poursuivre(et)


def signaler(et, vue):
    """Versions nouvelles à décider : UNE ligne au bilan du matin par version, jamais répétée."""
    neuves = [(a, v, f) for a, v, f in a_decider(vue) if v not in et["signalees"].get(a, [])]
    if neuves:
        for a, v, _ in neuves:
            et["signalees"][a] = (et["signalees"].get(a, []) + [v])[-10:]
        prevenir(et, "Versions à décider : " + ", ".join(a for a, _, _ in neuves[:2]) + (" et %d de plus" % (len(neuves) - 2) if len(neuves) > 2 else ""), "\n".join("%s %s (%s)" % (a, v, f["notes"]) for a, v, f in neuves))


def ordre(vue, et):
    return sorted(vue, key=lambda a: (a not in et["accords"], AUTO.index(a) if a in AUTO else 99, a))


def appliquer():
    et = Etat()
    vider_messages(et)
    if dans(INTERDIT):
        dire("reporté : plage interdite %s-%s" % INTERDIT)
        return 0
    if et["en_cours"]:
        return reprendre(et)
    if et["bloque"]:
        dire("bloqué par %s (%s) : --retour ou --reprendre" % (et["bloque"]["appli"], et["bloque"]["erreur"]))
        return 0
    for a, x in list(et["compose_a_remettre"].items()):
        refus = poser_image(a, x["de"], x["vers"], "Retour arrière : compose.yaml remis après coup")
        if refus and "autre image" not in refus:
            dire("reporté : compose.yaml de %s à remettre (%s)" % (a, refus))
            return 0
        del et["compose_a_remettre"][a]
        et.garder()
        journal("compose.yaml remis" if not refus else "compose.yaml changé par ailleurs", appli=a)
    if not dans(JOUR):
        dire("reporté : hors de la journée (%s-%s)" % JOUR)
        return 0
    svc = services(compose_disque())
    vue = veille(svc, lire_json(ETAT + "/candidats.json", {}))
    ecrire(ETAT + "/candidats.json", json.dumps(vue, ensure_ascii=False, indent=1) + "\n")
    signaler(et, vue)
    att = attentes()
    for a in ordre(vue, et):
        f, dit = choisir(a, vue[a], et)
        if not f:
            continue
        if a in att:
            dire("%s %s : en attente (%s)" % (a, f["version"], att[a]))
            continue
        g = gardes()
        if g:
            dire("reporté : %s (prête : %s %s)" % (g[0], a, f["version"]))
            return 0
        try:
            return mettre_a_jour(et, a, svc[a], f)   # au plus une par passage
        except Report as e:
            dire("reporté : %s" % e)
            return 0
    dire("rien à mettre à jour")
    return 0


def simuler():
    et, svc, att = Etat(), services(compose_disque()), attentes()
    dire("SIMULATION : lecture seule, rien n'est écrit ni démarré.")
    for k, t in (("en_cours", "une mise à jour coupée serait d'abord reprise"), ("bloque", "BLOQUÉ : aucune mise à jour")):
        if et[k]:
            dire("%s : %s (%s)" % (t, et[k]["appli"], et[k]["version"]))
    g = (["plage interdite %s-%s" % INTERDIT] if dans(INTERDIT) else []) + gardes(tout=True)
    vue, prete = veille(svc, {}, frais=True), None
    for a in ordre(vue, et):
        f, dit = choisir(a, vue[a], et)
        c = conteneur(svc[a]["conteneur"])
        if f and a in att:
            dit, f = ["en attente : " + att[a]], None
        if f and (not c or c["image"] != svc[a]["image"]):
            dit, f = ["le conteneur ne tourne pas sur l'image de compose.yaml (bascule en cours ?)"], None
        dire("- %-11s %-9s %s%s" % (a, decouper(svc[a]["image"])[1], "PRÊTE : " if f else "", " ; ".join(dit)))
        prete = prete or (f and (a, f))
    for a, s in svc.items():
        if a not in vue:
            dire("- %-11s %-9s %s" % (a, decouper(s["image"])[1][:9], refus_definitif(a, s["image"])))
    dire("À décider :" if a_decider(vue) else "Rien à décider.")
    for a, v, f in a_decider(vue):
        dire("  %s %s, image du %s, %s\n    %s\n    %s" % (a, v, time.strftime("%d/%m/%Y", time.localtime(f["cree"])), f["dit"], f["empreinte"], f["notes"]))
    dire("Gardes du moment : " + ("rien ne s'y oppose" if not g else "REPORT : " + " ; ".join(g)))
    dire("Ce passage %s" % ("ne ferait rien." if not prete or g or et["bloque"] or et["en_cours"] else "mettrait à jour %s en %s, et rien d'autre." % (prete[0], prete[1]["version"])))
    return 0


def accorder(appli, version):
    et, svc = Etat(), services(compose_disque())
    if appli not in svc:
        return usage("appli inconnue : %s" % appli)
    refus = refus_definitif(appli, svc[appli]["image"])
    depot, tag, _ = decouper(svc[appli]["image"])
    if refus or not triplet(version) or version.startswith("v") != tag.startswith("v") or triplet(version) <= triplet(tag):
        dire("REFUS : " + (refus or "%s n'est pas une version plus récente de la même forme que %s" % (version, tag)))
        return 1
    try:
        emp, cree = Registre(depot).image(version)
    except (Echec, OSError, ValueError, KeyError, TypeError, StopIteration) as e:
        dire("REFUS : version illisible dans le registre (%s)" % (e if isinstance(e, Echec) else type(e).__name__))
        return 1
    lien = notes(appli, triplet(tag), triplet(version))[1]
    et["accords"][appli] = {"version": version, "empreinte": emp, "cree": cree, "notes": lien, "quand": maintenant()}
    (et["echecs"].get(appli) or {}).pop(version, None)
    et.garder()
    journal("accord", appli=appli, version=version, empreinte=emp)
    dire("Accord noté. Notes : %s\nAppliquée au prochain passage permis (journée, rien de lu ni téléchargé, image de plus de %d jours : %.1f j)." % (lien, DELAI_J, age_j({"cree": cree})))
    if appli in attentes():
        dire("ATTENTION : %s est en attente (--reprendre %s pour lever)." % (appli, appli))
    return 0


def attente(appli, motif):
    if appli not in services(compose_disque()):
        return usage("appli inconnue : %s" % appli)
    ecrire("%s/attente/%s" % (ETAT, appli), motif.strip() + "\n")
    journal("mise en attente", appli=appli, motif=motif)
    return 0


def lever(appli):
    et = Etat()
    with contextlib.suppress(FileNotFoundError):
        os.unlink("%s/attente/%s" % (ETAT, os.path.basename(appli)))
    if et["bloque"] and et["bloque"]["appli"] == appli:
        et.garder(bloque=None)
    journal("attente et blocage levés", appli=appli)
    return 0


def retour(appli, avec_base):
    et = Etat()
    c = et["bloque"] if et["bloque"] and et["bloque"]["appli"] == appli else et["dernieres"].get(appli)
    if et["en_cours"] or not c:
        dire("REFUS : " + ("une mise à jour est en cours" if et["en_cours"] else "aucune mise à jour de %s faite par cet outil" % appli))
        return 1
    if dans(INTERDIT):
        dire("REFUS : plage interdite %s-%s" % INTERDIT)
        return 1
    if services(compose_disque())[appli]["image"] not in (c["nouvelle"], c["ancienne"]):
        dire("REFUS : %s a changé d'image depuis" % appli)
        return 1
    if not avec_base and appli not in SANS_RESTAURATION and base_migree(c["config"], c["dossier"]):
        dire("REFUS : la base a changé de forme ; l'ancienne version a besoin de celle du %s. Tout ce que %s a fait depuis serait perdu : ajouter --restaurer-base pour l'accepter." % (
            time.strftime("%d/%m %H:%M", time.localtime(c["quand"])), appli))
        return 1
    c = dict(c, phase="retour", motif="retour demandé à la main", reprises=0)
    c.pop("restaurer", None)
    if avec_base:
        c["restaurer"] = True
    et.garder(en_cours=c)
    return revenir(et, c["motif"], restauration=avec_base)


def montrer_etat():
    et = Etat()
    vue = lire_json(ETAT + "/candidats.json", {})
    for t, x in (("En cours", et["en_cours"]), ("BLOQUÉ", et["bloque"])):
        if x:
            dire("%s : %s %s, phase %s ; sauvegarde %s ; %s" % (t, x["appli"], x["version"], x["phase"], x["dossier"], x.get("erreur") or x.get("motif", "")))
    for a, m in attentes().items():
        dire("En attente : %s (%s)" % (a, m))
    for a, x in et["accords"].items():
        dire("Accordée : %s %s" % (a, x["version"]))
    for a, x in et["echecs"].items():
        for v, y in x.items():
            dire("Annulée : %s %s (%s)" % (a, v, y["motif"]))
    for a, x in et["dernieres"].items():
        dire("Faite : %s %s le %s ; sauvegarde %s" % (a, x["version"], time.strftime("%d/%m/%Y %H:%M", time.localtime(x["quand"])), x["dossier"]))
    for a in et["compose_a_remettre"]:
        dire("compose.yaml à remettre : %s" % a)
    for a, v, f in a_decider(vue):
        dire("À décider : %s %s, %s\n  %s\n  %s" % (a, v, f["dit"], f["empreinte"], f["notes"]))
    dire("%d notification(s) en attente d'envoi ; dernier relevé du registre : %s" % (len(et["messages"]), time.strftime(
        "%d/%m/%Y %H:%M", time.localtime(max(x["quand"] for x in vue.values() if "quand" in x))) if any("quand" in x for x in vue.values()) else "jamais"))
    return 0


def usage(m=""):
    print((m + "\n" if m else "") + "\n".join(__doc__.split("\n")[2:9]), file=sys.stderr)
    return 2


@contextlib.contextmanager
def verrou():
    with open(VERROU, "w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Report("maj-images est déjà en cours")
        yield


def main(a):
    if a == ["--simuler"]:
        return simuler()
    if a == ["--etat"]:
        return montrer_etat()
    base = "--restaurer-base" in a and a[:1] == ["--retour"]
    b = [x for x in a if not (base and x == "--restaurer-base")]
    f = (appliquer if b == ["--appliquer"] else (lambda: accorder(*b[1:])) if b[:1] == ["--accorder"] and len(b) == 3
         else (lambda: attente(b[1], " ".join(b[2:]))) if b[:1] == ["--attente"] and len(b) > 2 else (lambda: lever(b[1])) if b[:1] == ["--reprendre"] and len(b) == 2
         else (lambda: retour(b[1], base)) if b[:1] == ["--retour"] and len(b) == 2 else None)
    if not f:
        return usage()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))   # arrêt : l'état dit la phase, le passage suivant reprend
    try:
        with verrou():
            return f()
    except Report as e:
        dire("reporté : %s" % e)
        return 0 if a == ["--appliquer"] else 75
    except (Echec, OSError, subprocess.TimeoutExpired) as e:
        print("ÉCHEC : %s" % str(e)[:300], file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
