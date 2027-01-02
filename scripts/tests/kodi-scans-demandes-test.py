#!/usr/bin/env python3
"""Essais HORS LIGNE de kodi-scans-demandes.py (kodi-scans-demandes-20261230) : lecteur des demandes de scan Kodi ciblé.

Tout se passe dans un dossier temporaire : copie des vrais scripts où /srv/media-stack et /srv/media sont remplacés par des dossiers d'essai,
faux secrets, fausse table des montages, fausse horloge, faux Kodi (en mémoire, puis HTTP sur la boucle locale). Titres INVENTÉS. La vraie
box, le vrai KODI-VERROU et /var/lib/media-disques ne sont jamais touchés.

1. validation ; 2. disques ; 3. box et verrou ; 4. scan, contrôle, état à reporter ; 5. reprise, coupures, rangement ; 6. simulation et état ;
7. unités et installeur (faux systemctl, dossier d'essai) ; 8. protections cassées une à une : chaque essai concerné doit le voir.
usage : python3 -I kodi-scans-demandes-test.py   (MEDIA_STACK_RACINE : arbre à essayer ; défaut : celui de ce fichier)"""
import http.server, json, os, re, shutil, signal, subprocess, sys, tempfile, threading, time, types

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.environ.get("MEDIA_STACK_RACINE") or os.path.abspath(ICI + "/../..")
sys.dont_write_bytecode = True
T = os.path.realpath(tempfile.mkdtemp(prefix="kodi-scans-essai-"))
P, M = T + "/pile", T + "/media"
SCANS, VERROU, MI = T + "/scans-kodi", T + "/KODI-VERROU", T + "/mountinfo"
os.environ.update(MEDIA_STACK_RACINE=P, KODI_SCANS_DOSSIER=SCANS, KODI_SCANS_VERROU=T + "/run/passage.verrou", KODI_VERROU_CHEMIN=VERROU,
                  MEDIA_MOUNTINFO=MI, KODI_SCANS_MOUNTINFO=T + "/mountinfo-hote", MEDIA_VITRINE=M + "/vitrine", MEDIA_DISQUES=P + "/config/disques.json", NTFY_ESSAI="1",
                  BOX_ABSENCE_INTERRUPTEUR=T + "/BOX-ABSENTE", KODI_RPC_HOTE="127.0.0.1:9")
for k in ("KIT_STATION_IP", "MEDIA_SAMBA_CONFIG", "KODI_RPC_PAUSE_S"):
    os.environ.pop(k, None)
OK = KO = 0


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok    " if cond else "  ÉCHEC ") + nom + (" : " + str(detail)[:700] if detail and not cond else ""), flush=True)


def ecrire(f, texte, mode=0o644):
    os.makedirs(os.path.dirname(f), exist_ok=True)
    with open(f, "w", encoding="utf-8") as h:
        h.write(texte)
    os.chmod(f, mode)


def adapter(texte):
    return texte.replace("/srv/media-stack", P).replace("/srv/media/", M + "/")


# ------------------------------------------------------------------------------------------------------------------ fausse pile
for n in ("kodi-scans-demandes.py", "kodi-biblio-file.py", "kodi_verrou.py", "verrous.py", "lib_commun.py"):
    ecrire(P + "/scripts/" + n, adapter(open(RACINE + "/scripts/" + n, encoding="utf-8").read()))
ecrire(P + "/secrets/apps.env", "KODI_WEB_USER=essai\nKODI_WEB_PASSWORD=essai\n")
ecrire(P + "/secrets/media.env", "COREELEC_HOST=127.0.0.1\n")
ecrire(P + "/compose.yaml", "services:\n" + "".join(
    "  %s:\n    image: essai\n    volumes:\n      - %s/library:%s\n      - %s/vitrine:%s\n" % (s, M, a, M, b)
    for s, a, b in (("radarr", "/data/library", "/data/disques"), ("sonarr", "/data/library", "/data/disques"), ("samba", "/srv-media", "/srv-disques"))))
ecrire(P + "/config/samba/config.yml", "share:\n  - name: media\n    path: /srv-media\n  - name: disques\n    path: /srv-disques\n")
SOURCE = open(P + "/scripts/kodi-scans-demandes.py", encoding="utf-8").read()
sys.path.insert(0, P + "/scripts")
import lib_commun as lc
import verrous
assert lc.__file__.startswith(T) and verrous.__file__.startswith(T)
ALERTES = []
lc.ntfy = lambda *a, **k: ALERTES.append(a) or True
JOUR = time.mktime((2031, 1, 15, 14, 0, 0, 0, 0, -1))        # 15/01/2031 14:00, heure locale
ST = "10.0.0.10"                                            # adresse déjà écrite dans kodi-biblio-file.py (tables), jamais appelée
TV, FILMS = "smb://%s/media/tv/" % ST, "smb://%s/media/movies/" % ST
DISQUE = M + "/disques/essai"                                # disque d'essai, exposé par la vitrine
SERIE, SERIE2, FILM = "La Baie Lente (2031)", "Les Iles Muettes (2032)", "Le Phare Oublie (2031)"


class FauxKodi:
    """Bibliothèque en mémoire. Une analyse crée une fiche par vidéo du dossier demandé, comme Kodi, et n'en retire jamais aucune."""
    def __init__(self):
        self.fiches, self.appels, self.scans, self.n = [], [], [], 100
        self.lecteurs, self.repos, self.muet, self.sourd, self.reste, self.duree = [], True, False, set(), 0, 1
        self.pendant = lambda d: None                        # appelé au lancement d'une analyse

    def ajouter(self, genre, fichier, **k):
        self.n += 1
        nom = fichier.rsplit("/", 1)[-1]
        m = re.search(r"S(\d+)E(\d+)", nom)
        f = {"file": fichier, "title": nom[:40], "playcount": 0, "resume": {"position": 0, "total": 0}, "userrating": 0, "lastplayed": "",
             "dateadded": "2031-01-01 10:00:00"}
        f.update({"movieid": self.n, "uniqueid": {"tmdb": "900001"}} if genre == "movie" else
                 {"episodeid": self.n, "season": int(m.group(1)), "episode": int(m.group(2)), "tvshowid": 9})
        f.update(k)
        self.fiches.append((genre, f))
        return self.n

    def local(self, k):
        return k.replace("smb://%s/media/" % ST, M + "/library/").replace("smb://%s/disques/" % ST, M + "/vitrine/")

    def __call__(self, methode, params=None, timeout=0, **_):
        p = params or {}
        self.appels.append((methode, p))
        if self.muet:
            raise lc.KodiInjoignable("muet (essai)")
        if methode == "JSONRPC.Ping":
            return "pong"
        if methode == "Player.GetActivePlayers":
            return self.lecteurs
        if methode == "XBMC.GetInfoBooleans":
            r = {b: (self.repos if "Idle" in b else self.reste > 0) for b in p["booleans"]}
            self.reste = max(0, self.reste - 1) if "Library.IsScanningVideo" in p["booleans"] and len(p["booleans"]) == 1 else self.reste
            return r
        if methode in ("VideoLibrary.GetMovies", "VideoLibrary.GetEpisodes"):
            g = "movie" if methode.endswith("Movies") else "tv"
            return {("movies" if g == "movie" else "episodes"): [dict(f) for x, f in self.fiches if x == g and f["file"].startswith(p["filter"]["value"])]}
        if methode == "Files.GetDirectory":
            return {"files": [{"file": p["directory"] + n + "/"} for n in os.listdir(self.local(p["directory"]))]}
        if methode == "VideoLibrary.Scan":
            d = p["directory"]
            self.scans.append(d)
            self.pendant(d)
            connus = {f["file"] for _, f in self.fiches}
            for r, _, fs in os.walk(self.local(d)):
                for n in sorted(fs):
                    k = d + os.path.relpath(os.path.join(r, n), self.local(d))
                    if n.endswith(".mkv") and k not in connus and not any(s in n for s in self.sourd):
                        self.ajouter("movie" if "/movies/" in d or "/films/" in d else "tv", k)
            self.reste = self.duree
            return "OK"
        raise AssertionError("appel inattendu : " + methode)


def montes(*points, ro=(), fs_ro=()):
    """Deux tables : celle de l'hôte, et celle du bac à sable (ProtectSystem=strict), où TOUT paraît en lecture seule."""
    l = lambda opt, fs: "22 1 259:2 / / %s - ext4 /dev/racine rw\n" % opt("/") + "".join(
        "%d 22 8:%d / %s %s,relatime shared:%d - ext4 /dev/essai %s\n" % (100 + i, i, p, opt(p), i, fs(p)) for i, p in enumerate(points))
    ecrire(MI, l(lambda p: "ro", lambda p: "rw"))
    ecrire(T + "/mountinfo-hote", l(lambda p: "ro" if p in ro else "rw", lambda p: "ro" if p in fs_ro else "rw"))


TOUS = (M + "/library", M + "/trident", DISQUE, M + "/vitrine/films/essai", M + "/vitrine/series/essai")
video = lambda *p: ecrire("/".join((M,) + p), "video d'essai")


class Banc:
    """Un monde neuf : médiathèque, montages, file vide, faux Kodi, horloge d'essai ; script chargé depuis `source`."""
    def __init__(self, source=SOURCE):
        for d in (M, SCANS, P + "/config/disques.json", VERROU, T + "/BOX-ABSENTE", T + "/ailleurs"):
            shutil.rmtree(d, ignore_errors=True) if os.path.isdir(d) and not os.path.islink(d) else os.path.lexists(d) and os.unlink(d)
        os.makedirs(SCANS)
        for e in (1, 2):
            video("library/tv", SERIE, "Saison 01", "%s - S01E0%d.mkv" % (SERIE, e))
        video("library/tv", SERIE2, "Saison 01", SERIE2 + " - S01E01.mkv")
        video("library/movies", FILM, FILM + ".mkv")
        video("library/movies", FILM, "movie-trailer.mp4")
        video("trident/Films/x"); video("disques/essai/temoin")
        video("vitrine/films/essai", FILM, FILM + ".mkv")
        video("vitrine/series/essai", SERIE, "Saison 01", SERIE + " - S01E01.mkv")
        montes(*TOUS)
        self.t, self.h, self.sortie = JOUR, 0.0, []
        self.k = lc.kodi_rpc = FauxKodi()
        self.m = m = types.ModuleType("ksd")
        m.__file__ = P + "/scripts/kodi-scans-demandes.py"
        exec(compile(source, m.__file__, "exec"), m.__dict__)
        m.maintenant, m.horloge, m.dormir, m.log = lambda: self.t, lambda: self.h, self.dormir, self.sortie.append

    def dormir(self, s):
        self.t += s
        self.h += s

    def dossier(self, genre="tv", nom=SERIE):
        return {"genre": genre, "kodi": (TV if genre == "tv" else FILMS) + nom + "/",
                "local": "%s/library/%s/%s/" % (M, "tv" if genre == "tv" else "movies", nom)}

    def demande(self, ident="20310115-135900-a1b2c3", dossiers=None, brut=None, **k):
        d = {"v": 1, "id": ident, "motif": "ajout", "disque": "uuid:essai", "montage": M + "/library", "cree": int(self.t) - 60,
             "dossiers": dossiers or [self.dossier()]}
        d.update(k)
        d = {x: y for x, y in d.items() if y is not None}
        ecrire("%s/%s.json" % (SCANS, ident), json.dumps(d, ensure_ascii=False) if brut is None else brut)
        return ident

    def passe(self, mode="--appliquer"):
        # stderr du script écarté ici : les refus voulus ne doivent pas ressembler à des échecs d'essai
        err, sys.stderr = sys.stderr, open(os.devnull, "w")
        try:
            return self.m.main([mode])
        finally:
            sys.stderr.close()
            sys.stderr = err

    def rep(self, ident="20310115-135900-a1b2c3"):
        try:
            return json.load(open("%s/%s.resultat.json" % (SCANS, ident), encoding="utf-8"))
        except FileNotFoundError:
            return {}

    def est(self, resultat, mot="", ident="20310115-135900-a1b2c3"):
        r = self.rep(ident)
        return r.get("resultat") == resultat and mot in r.get("raison", "")


# ------------------------------------------------------------------------------------------------------------- 1. validation
def refuse(source=SOURCE, mot="", dossier=None, prep=None, **k):
    b = Banc(source)
    if prep:
        prep()
    if dossier:
        k["dossiers"] = [dict(b.dossier(), **dossier) if None not in dossier.values() else
                         {x: y for x, y in b.dossier().items() if x not in dossier}]
    b.demande(**k)
    code = b.passe()
    return code == 1 and b.est("refus", mot) and not b.k.scans and not os.path.exists(VERROU)


lien = lambda cible: lambda: (shutil.rmtree(M + "/library/tv/" + SERIE), os.symlink(cible, M + "/library/tv/" + SERIE))
ailleurs = lambda: (ecrire(T + "/ailleurs/a.mkv", "x"), lien(T + "/ailleurs")())
REFUS = {
    "version 2": dict(mot="version", v=2), "version « true »": dict(mot="version", v=True),
    "champ inconnu": dict(mot="champ inconnu", surplus=1), "champ manquant": dict(mot="champ manquant : disque", disque=None),
    "motif inconnu": dict(mot="motif", motif="menage"), "id différent du nom": dict(mot="id différent", id="autre"),
    "JSON illisible": dict(mot="JSON", brut="{"), "pas un objet": dict(mot="objet", brut="[]"),
    "aucun dossier": dict(mot="aucun dossier", brut=None, dossiers=[]),
    "date dans le futur": dict(mot="date", cree=int(JOUR) + 90000), "date en texte": dict(mot="date", cree="hier"),
    "plus de 7 jours": dict(mot="7 jours", cree=int(JOUR) - 7 * 86400 - 1),
    "fichier trop gros": dict(mot="trop gros", brut=" " * (256 * 1024 + 1)),
    "montage avec ..": dict(mot="« .. »", montage=M + "/library/../x"),
    "dossier, champ inconnu": dict(mot="champ inconnu", dossier={"force": 1}), "dossier, champ manquant": dict(mot="champ manquant", dossier={"genre": None}),
    "genre inconnu": dict(mot="genre", dossier={"genre": "musique"}),
    "genre contraire à la racine": dict(mot="genre", dossier={"genre": "movie"}),
    "« .. » dans local": dict(mot="« .. »", dossier={"local": M + "/library/tv/../movies/x/"}),
    "« .. » dans kodi": dict(mot="« .. »", dossier={"kodi": TV + "../tv/" + SERIE + "/"}),
    "chemin kodi d'un autre titre": dict(mot="ne correspond pas", dossier={"kodi": TV + SERIE2 + "/"}),
    "chemin kodi d'une autre machine": dict(mot="ne correspond pas", dossier={"kodi": "smb://station-inventee/media/tv/" + SERIE + "/"}),
    "chemin kodi pas en smb": dict(mot="chemin invalide", dossier={"kodi": "/var/media/x/"}),
    "local hors des racines": dict(mot="hors des racines", dossier={"local": T + "/ailleurs/"}),
    "racine entière": dict(mot="un seul dossier", dossier={"local": M + "/library/tv/", "kodi": TV}),
    "sous-dossier de saison": dict(mot="un seul dossier", dossier={"local": M + "/library/tv/" + SERIE + "/Saison 01/", "kodi": TV + SERIE + "/Saison 01/"}),
    "sans / final": dict(mot="final", dossier={"local": M + "/library/tv/" + SERIE}),
    "caractère de contrôle": dict(mot="interdit", dossier={"local": M + "/library/tv/a\nb/"}),
    "lien qui sort des racines": dict(mot="lien qui sort", prep=ailleurs),
}
print("1. validation")
for nom, k in REFUS.items():
    b_ = k.pop("dossiers", None)
    if b_ == []:
        verif("refus : " + nom, refuse(brut=json.dumps({"v": 1, "id": "20310115-135900-a1b2c3", "motif": "ajout", "disque": "d", "montage": M + "/library",
                                                       "cree": int(JOUR), "dossiers": []}), mot=k["mot"]))
    else:
        verif("refus : " + nom, refuse(**k), Banc.rep(None))


def trop_de_dossiers(source=SOURCE):
    b = Banc(source); b.demande(dossiers=[b.dossier()] * 51)
    return b.passe() == 1 and b.est("refus", "plus de 50") and not b.k.scans


verif("refus : 51 dossiers", trop_de_dossiers())
b = Banc(); os.symlink(P + "/compose.yaml", SCANS + "/lien.json"); b.passe()
verif("refus : la demande est un lien (jamais suivi)", b.est("refus", ident="lien") and not b.k.scans, b.rep("lien"))
b = Banc(); b.demande(dossiers=[b.dossier(), dict(b.dossier(), genre="x")]); b.passe()
verif("un seul mauvais dossier : toute la demande est refusée, détail par dossier", [e["etat"] for e in b.rep()["dossiers"]] == ["non traité", "refus"] and not b.k.scans)
b = Banc(); b.demande("20310115-100000-aaaaaa", brut="{"); b.demande(); code = b.passe()
verif("une demande refusée n'arrête pas la suivante ; code 1", code == 1 and b.est("fait"))
b = Banc(); b.passe(); b.demande(brut="{"); b.passe(); n = os.stat(SCANS + "/20310115-135900-a1b2c3.resultat.json").st_ino
verif("un refus n'est dit qu'une fois (code 0 ensuite, fichier inchangé)", b.passe() == 0 and os.stat(SCANS + "/20310115-135900-a1b2c3.resultat.json").st_ino == n)
b = Banc(); os.rename(M + "/library/tv/" + SERIE, M + "/library/tv/Et Puis..."); b.demande(dossiers=[b.dossier(nom="Et Puis...")]); b.passe()
verif("un titre qui finit par des points est accepté", b.est("fait"), b.rep())
b = Banc(); os.makedirs(M + "/trident/Séries"); os.symlink("/data/library/tv/" + SERIE, M + "/trident/Séries/" + SERIE)
b.demande(montage=M + "/trident", dossiers=[{"genre": "tv", "kodi": "smb://%s/trident/series/%s/" % (ST, SERIE), "local": M + "/trident/Séries/%s/" % SERIE}])
b.k.local = lambda k, f=b.k.local: f(k).replace("smb://%s/trident/series/%s" % (ST, SERIE), M + "/library/tv/" + SERIE).replace("smb://%s/trident/series/" % ST, M + "/trident/Séries/")
b.passe()
verif("série du Trident en lien vers le pool (chemin de conteneur) : acceptée, analysée", b.est("fait") and b.rep()["complet"], b.rep())

# ---------------------------------------------------------------------------------------------------------------- 2. disques
print("2. disques")
VIT = lambda b: b.demande(motif="retour", montage=DISQUE, dossiers=[
    {"genre": "movie", "kodi": "smb://%s/disques/films/essai/%s/" % (ST, FILM), "local": M + "/vitrine/films/essai/%s/" % FILM},
    {"genre": "tv", "kodi": "smb://%s/disques/series/essai/%s/" % (ST, SERIE), "local": M + "/vitrine/series/essai/%s/" % SERIE}])


def vitrine_ok(source=SOURCE):
    b = Banc(source); VIT(b); code = b.passe()
    return code == 0 and b.est("fait") and b.rep()["complet"] and len(b.k.scans) == 2


verif("vitrine : « local » sous la vitrine, « montage » du disque : analysés (même quand le bac à sable montre tout en lecture seule)", vitrine_ok())


def reporte_disque(source=SOURCE, sans=None, vide=None, mot="disque absent"):
    b = Banc(source); VIT(b)
    if sans:
        montes(*[p for p in TOUS if p not in sans])
    if vide:
        shutil.rmtree(vide); os.makedirs(vide)
    code = b.passe()
    return code == 0 and b.est("reporte", mot) and not b.k.appels


def pool_absent(source=SOURCE):
    b = Banc(source); b.demande(montage=DISQUE); montes(DISQUE); b.passe()
    return b.est("reporte", "disque absent") and not b.k.appels


verif("montage du disque là, mais celui du dossier demandé absent : reporté", pool_absent())
verif("disque non monté : reporté, la box n'est pas appelée", reporte_disque(sans=[DISQUE]))
verif("disque monté mais vide : reporté", reporte_disque(vide=DISQUE, mot="est vide"))
verif("vitrine non liée (disque présent) : reporté", reporte_disque(sans=TOUS[3:]))
verif("vitrine liée mais vide : reporté", reporte_disque(vide=M + "/vitrine/films/essai", sans=[TOUS[4]]))


def absent_puis_vieux(source=SOURCE):
    b = Banc(source); VIT(b); montes(M + "/library"); b.passe(); b.t += 6 * 86400; b.passe()
    avant = b.est("reporte", "disque absent"); b.t += 86400; b.passe()
    return avant and b.est("refus", "7 jours") and not b.k.scans


verif("disque absent : reporté pendant 7 jours, refusé après", absent_puis_vieux())
b = Banc(); VIT(b); montes(M + "/library"); b.passe(); montes(*TOUS); b.passe()
verif("disque revenu : la demande reportée est faite", b.est("fait"))
b = Banc(); VIT(b); shutil.rmtree(M + "/vitrine/films/essai"); b.passe()
verif("point de vitrine disparu : le film attend, jamais refusé ; la série est faite", b.est("reporte", "pas encore connu")
      and [e["etat"] for e in b.rep()["dossiers"]] == ["attente", "fait"], b.rep())
b = Banc(); b.demande(dossiers=[b.dossier(nom="Titre Absent"), b.dossier()]); b.passe(); b.passe()
verif("un dossier manquant attend, l'autre est fait, une seule fois", b.est("reporte", "dossier absent") and b.k.scans == [TV + SERIE + "/"], b.k.scans)


def quarantaine(source=SOURCE, **k):
    b = Banc(source); VIT(b); montes(*TOUS, **(k or {"ro": TOUS[3:]})); code = b.passe()
    un = code == 0 and b.est("reporte", "lecture seule") and not b.k.appels
    montes(*TOUS); b.passe()
    return un and b.est("fait")


verif("vitrine en lecture seule (quarantaine) : reporté, box pas appelée ; fait quand elle est levée", quarantaine())
verif("système de fichiers lui-même en lecture seule : reporté aussi", quarantaine(fs_ro=TOUS[3:]))
b = Banc(); VIT(b); montes(*TOUS, ro=[TOUS[3]]); b.passe()
verif("seule la liaison des films en lecture seule : le film attend, la série est faite", b.est("reporte", "lecture seule")
      and [e["etat"] for e in b.rep()["dossiers"]] == ["attente", "fait"], b.rep())
b = Banc(); b.demande(); montes(*TOUS, ro=TOUS[3:]); b.passe()
verif("quarantaine d'un disque de la vitrine : une demande du pool est faite quand même", b.est("fait"))
b = Banc(); shutil.rmtree(M + "/library/tv/" + SERIE); os.symlink("/data/disques/series/essai/" + SERIE, M + "/library/tv/" + SERIE)
b.demande(); montes(*TOUS, ro=TOUS[3:]); b.passe()
verif("dossier du pool en lien vers une vitrine en quarantaine : reporté", b.est("reporte", "lecture seule"), b.rep())
b = Banc(); VIT(b); b.k.pendant = lambda d: montes(*TOUS, ro=TOUS[3:]); b.passe()
verif("quarantaine posée pendant l'analyse : rien n'est dit fait, le dossier suivant ne part pas", b.est("reporte", "lecture seule") and len(b.k.scans) == 1, b.rep())
b = Banc(); VIT(b); os.unlink(T + "/mountinfo-hote"); b.passe()
verif("options de montage de l'hôte illisibles : reporté (doute)", b.est("reporte", "illisibles"), b.rep())


def disque_part(source=SOURCE, efface=False):
    b = Banc(source); VIT(b)
    def part(d):
        if efface:
            shutil.rmtree(M + "/vitrine/films/essai/" + FILM)
        montes(*(p for p in TOUS if p != DISQUE))
    b.k.pendant = part
    b.passe()
    return b.est("reporte", "disque absent") and all(e["etat"] not in ("fait", "incomplet", "echec") for e in b.rep()["dossiers"]) and len(b.k.scans) == 1


verif("disque parti pendant l'analyse : rien n'est dit fait", disque_part())
verif("disque parti pendant l'analyse, dossier disparu : idem, aucun essai compté", disque_part(efface=True))

# ------------------------------------------------------------------------------------------------------------ 3. box et verrou
print("3. box et verrou")


def occupee(source=SOURCE, mot="", regler=lambda b: None):
    b = Banc(source); b.demande(); regler(b); code = b.passe()
    return code == 0 and b.est("reporte", mot) and not b.k.scans


OCCUPEE = {
    "lecture en cours": ("lecture en cours", lambda b: setattr(b.k, "lecteurs", [{"playerid": 1}])),
    "box utilisée il y a moins de 2 min": ("moins de 2 min", lambda b: setattr(b.k, "repos", False)),
    "box muette": ("ne répond pas", lambda b: setattr(b.k, "muet", True)),
    "réponse illisible (aucune liste)": ("illisible", lambda b: setattr(b.k, "lecteurs", None)),
    "repos inconnu": ("illisible", lambda b: setattr(b.k, "repos", None)),
    "analyse déjà en cours (une seconde l'arrêterait)": ("déjà en cours", lambda b: setattr(b.k, "reste", 5)),
    "pause d'absence": ("pause d'absence", lambda b: ecrire(T + "/BOX-ABSENTE", "")),
    "KODI-VERROU d'un autre": ("KODI-VERROU", lambda b: ecrire(VERROU, "autre-tache 2031 pid %d\n" % os.getpid())),
}
for nom, (mot, regler) in OCCUPEE.items():
    verif("reporté : " + nom, occupee(mot=mot, regler=regler), Banc.rep(None))
b = Banc(); b.demande(); ecrire(VERROU, "autre-tache 2031 pid %d\n" % os.getpid()); b.passe()
verif("KODI-VERROU d'un autre : laissé en place, box pas appelée", "autre-tache" in open(VERROU).read() and not b.k.appels)
ecrire(VERROU, "mort 2031 pid 999999999\n"); b.passe()
verif("KODI-VERROU d'un processus mort : retiré avec alerte, demande faite", b.est("fait") and ALERTES and not os.path.exists(VERROU))
[os.unlink(T + "/" + n) for n in os.listdir(T) if ".perime-" in n]


def nuit(h, mi, source=SOURCE):
    b = Banc(source); b.t = time.mktime((2031, 1, 15, h, mi, 0, 0, 0, -1)); b.demande(); b.passe()
    return b


def nuit_rien(source=SOURCE):
    return all(not nuit(h, mi, source).k.appels and os.listdir(SCANS) == ["20310115-135900-a1b2c3.json"] for h, mi in ((2, 30), (3, 0), (4, 44)))


verif("02:30, 03:00, 04:44 : ni appel, ni écriture", nuit_rien())
verif("04:45 : traité", nuit(4, 45).est("fait"))
verif("02:20 : traité", nuit(2, 20).est("fait"))
b = nuit(2, 28)
verif("02:28 : aucun dossier commencé, il finirait peut-être après 02:30", b.est("reporte", "nuit") and not b.k.scans)


def lecture_entre(source=SOURCE):
    b = Banc(source); b.demande(dossiers=[b.dossier(), b.dossier(nom=SERIE2), b.dossier("movie", FILM)])
    b.k.pendant = lambda d: setattr(b.k, "lecteurs", [{"playerid": 1}])
    b.passe()
    r = len(b.k.scans) == 1 and b.est("reporte", "lecture") and [e["etat"] for e in b.rep()["dossiers"]] == ["fait", "attente", "attente"] and not os.path.exists(VERROU)
    b.k.pendant = lambda d: None; b.k.lecteurs = []; b.passe()
    return r and b.est("fait") and b.k.scans == [x["kodi"] for x in (b.dossier(), b.dossier(nom=SERIE2), b.dossier("movie", FILM))]


verif("lecture démarrée entre deux dossiers : arrêt, puis reprise au dossier suivant", lecture_entre())
vu = []
b = Banc(); b.demande(); b.k.pendant = lambda d: vu.append(open(VERROU).read()); b.passe()
verif("KODI-VERROU tenu pendant l'analyse (nom, pid), rendu après", vu and "kodi-scans-demandes" in vu[0] and "pid %d" % os.getpid() in vu[0] and not os.path.exists(VERROU))


def verrou_perdu(source=SOURCE):
    b = Banc(source); b.demande(dossiers=[b.dossier(), b.dossier(nom=SERIE2)])
    b.k.pendant = lambda d: ecrire(VERROU, "autre-tache 2031 pid 1\n")
    b.passe()
    return len(b.k.scans) == 1 and b.est("reporte", "KODI-VERROU") and "autre-tache" in open(VERROU).read()


verif("KODI-VERROU passé à un autre en cours de route : arrêt, verrou de l'autre laissé", verrou_perdu())
b = Banc(); b.demande(dossiers=[b.dossier(), b.dossier(nom=SERIE2)]); b.k.pendant = lambda d: b.dormir(16 * 60); b.passe()
verif("durée d'un passage bornée : la suite au passage suivant", len(b.k.scans) == 1 and b.est("reporte", "durée maximale"))
b = Banc(); b.demande(); os.makedirs(T + "/run", exist_ok=True)
import fcntl
with open(T + "/run/passage.verrou", "w") as f:
    fcntl.flock(f, fcntl.LOCK_EX)
    verif("un seul passage à la fois", b.passe() == 0 and not b.k.appels and not b.rep())

# --------------------------------------------------------------------------------------------------------- 4. scan et contrôle
print("4. scan et contrôle")
b = Banc(); b.demande(dossiers=[b.dossier(), b.dossier("movie", FILM)]); code = b.passe(); r = b.rep()
verif("fait : un scan par dossier, limité au dossier, sans dialogue", code == 0 and b.est("fait") and
      [p for m, p in b.k.appels if m == "VideoLibrary.Scan"] == [{"directory": TV + SERIE + "/", "showdialogs": False}, {"directory": FILMS + FILM + "/", "showdialogs": False}])
verif("réponse : forme, détail par dossier, bande-annonce non comptée", set(r) == {"v", "id", "resultat", "raison", "dossiers", "complet", "le"} and r["complet"] is True
      and [(e["etat"], e["videos"], e["sans_fiche"]) for e in r["dossiers"]] == [("fait", 2, []), ("fait", 1, [])], r)
verif("réponse lisible par l'émetteur (0644), aucun fichier temporaire laissé", os.stat(SCANS + "/20310115-135900-a1b2c3.resultat.json").st_mode & 0o777 == 0o644
      and len(os.listdir(SCANS)) == 2)
PERMIS = {"JSONRPC.Ping", "Player.GetActivePlayers", "XBMC.GetInfoBooleans", "VideoLibrary.GetMovies", "VideoLibrary.GetEpisodes", "Files.GetDirectory", "VideoLibrary.Scan"}
b = Banc(); b.demande(); b.k.sourd = {"S01E02"}; b.passe(); e = b.rep()["dossiers"][0]
verif("vidéo restée sans fiche : dite, demande non complète, pas de nouvelle analyse", b.est("fait", "sans fiche") and b.rep()["complet"] is False
      and e["etat"] == "incomplet" and len(e["sans_fiche"]) == 1 and "S01E02" in e["sans_fiche"][0] and b.passe() == 0 and len(b.k.scans) == 1, b.rep())


def remplace(source=SOURCE):
    b = Banc(source)
    ancien = b.k.ajouter("tv", TV + SERIE + "/Saison 01/Ancien - S01E01.mkv", playcount=2, resume={"position": 61.0, "total": 1300.0}, userrating=8, lastplayed="2031-01-02 21:00:00")
    muet = b.k.ajouter("tv", TV + SERIE + "/Saison 01/Ancien - S01E02.mkv")
    b.demande(); b.passe()
    e = (b.rep().get("dossiers") or [{}])[0]
    a = e.get("a_reporter") or [{}]
    return ([x["id"] for x in e.get("fiches_sans_fichier", [])] == [ancien, muet] and len(a) == 1 and a[0].get("id") == ancien and a[0]["vu"] is True and a[0]["lectures"] == 2
            and a[0]["reprise"]["position"] == 61.0 and a[0]["note"] == 8 and "La Baie Lente" in (a[0]["nouveau_fichier"] or "")
            and ancien in [f.get("episodeid") for _, f in b.k.fiches] and {m for m, _ in b.k.appels} <= PERMIS)


verif("épisode remplacé : ancienne fiche listée, vu / reprise / note signalés, rien retiré ni modifié", remplace())
b = Banc(); b.k.ajouter("movie", FILMS + FILM + "/Ancien.mkv", playcount=1); b.demande(dossiers=[b.dossier("movie", FILM)]); b.passe()
a = b.rep()["dossiers"][0]["a_reporter"]
verif("film remplacé dans le même dossier : état « vu » signalé avec la nouvelle fiche", len(a) == 1 and a[0]["type"] == "film" and a[0]["vu"] and a[0]["nouvelle_fiche"], a)


def trop_long(source=SOURCE):
    b = Banc(source); b.demande(dossiers=[b.dossier(), b.dossier(nom=SERIE2)]); b.k.duree = 10 ** 6; b.k.sourd = {SERIE}; b.passe()
    un = len(b.k.scans) == 1 and b.est("reporte", "trop longue") and b.h < 200; b.passe()
    un = un and len(b.k.scans) == 1 and b.est("reporte", "déjà en cours")
    for _ in range(3):
        b.k.reste = 0; b.passe()
    return un, b


un, b = trop_long()
verif("analyse sans fin : attente bornée, la suite ne démarre pas par-dessus", un)
verif("après 3 essais : dossier en échec, le suivant est traité, l'échec est dit", b.rep()["dossiers"][0]["etat"] == "echec" and b.k.scans.count(TV + SERIE + "/") == 3
      and TV + SERIE2 + "/" in b.k.scans, (b.rep(), b.k.scans))

# ------------------------------------------------------------------------------------------------------ 5. reprise et coupures
print("5. reprise, coupures, rangement")


def rejeu(source=SOURCE):
    b = Banc(source); b.demande(); b.passe(); n = len(b.k.appels); b.passe()
    return len(b.k.scans) == 1 and len(b.k.appels) == n and b.est("fait")


verif("demande faite : jamais rejouée, box pas rappelée", rejeu())


def coupure(source=SOURCE, avant_fin=True):
    """Arrêt brutal pendant le 2e dossier : après l'analyse (fiches créées) ou avant qu'elle n'ait rien fait."""
    b = Banc(source); b.demande(dossiers=[b.dossier(), b.dossier(nom=SERIE2), b.dossier("movie", FILM)])
    def coupe(d):
        if SERIE2 in d and len(b.k.scans) == 2:
            if avant_fin:
                b.k.ajouter("tv", TV + SERIE2 + "/Saison 01/" + SERIE2 + " - S01E01.mkv")
            raise SystemExit(143)
    b.k.pendant = coupe
    try:
        b.passe()
    except SystemExit:
        pass
    etats = [e["etat"] for e in b.rep()["dossiers"]]
    libre = not os.path.exists(VERROU)
    b.passe()
    s = [d.split("/tv/")[-1].split("/movies/")[-1].rstrip("/") for d in b.k.scans]
    return libre and etats == ["fait", "en_cours", "attente"] and b.est("fait") and s == ([SERIE, SERIE2, FILM] if avant_fin else [SERIE, SERIE2, SERIE2, FILM])


verif("coupure, analyse finie : verrou rendu, reprise au dossier suivant sans rien refaire", coupure())
verif("coupure, analyse perdue : seul le dossier coupé est refait", coupure(avant_fin=False))
b = Banc(); b.demande(dossiers=[b.dossier(), b.dossier(nom=SERIE2)]); b.k.pendant = lambda d: setattr(b.k, "muet", True); b.passe()
etats = [(e["etat"], e.get("essais")) for e in b.rep()["dossiers"]]; b.k.muet, b.k.reste = False, 0; b.k.pendant = lambda d: None; b.passe()
verif("box éteinte pendant l'analyse : reporté, rien de compté, puis fait", etats == [("en_cours", None), ("attente", None)] and b.est("fait"), etats)

b = Banc(); b.demande(); pid = os.fork()
if pid == 0:                                                # vrai SIGTERM (systemctl stop), dans un processus à part
    b.k.pendant = lambda d: (ecrire(T + "/parti", ""), time.sleep(30))
    code = 99
    try:
        code = b.passe()
    except SystemExit as ex:
        code = ex.code
    os._exit(code)
fin = time.time() + 20
while not os.path.exists(T + "/parti") and time.time() < fin:
    time.sleep(0.05)
tenu = os.path.exists(VERROU)
os.kill(pid, signal.SIGTERM)
code = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
verif("SIGTERM pendant une analyse : sortie 143, KODI-VERROU rendu, demande gardée", tenu and code == 143 and not os.path.exists(VERROU) and b.est("reporte"), code)


def convergence(source=SOURCE):
    b = Banc(source); b.demande(); b.k.lecteurs = [{"playerid": 1}]; b.passe(); f = SCANS + "/20310115-135900-a1b2c3.resultat.json"
    n, d = os.stat(f).st_ino, os.stat(SCANS).st_mtime_ns; b.t += 300; b.passe()
    return os.stat(f).st_ino == n and os.stat(SCANS).st_mtime_ns == d


verif("même report : rien n'est réécrit (l'unité .path ne se réveille pas elle-même)", convergence())
b = Banc(); b.demande(); ecrire(SCANS + "/20310115-135900-a1b2c3.resultat.json", '{"coup'); code = b.passe()
verif("réponse illisible : la demande n'est pas rejouée, rien d'écrasé", code == 0 and not b.k.scans and open(SCANS + "/20310115-135900-a1b2c3.resultat.json").read() == '{"coup')


def rangement(source=SOURCE):
    b = Banc(source); i = b.demande(); b.passe(); b.t += 29 * 86400; b.passe()
    garde = os.path.exists(SCANS + "/" + i + ".json"); b.t += 2 * 86400; b.passe()
    ok = garde and os.listdir(SCANS) == ["anciens"] and sorted(os.listdir(SCANS + "/anciens")) == [i + ".json", i + ".resultat.json"]
    b.demande(); b.passe()
    return ok and b.est("refus", "déjà faite") and len(b.k.scans) == 1


verif("réponse de plus de 30 jours : rangée avec sa demande, rien supprimé ; même demande redéposée : refusée", rangement())
b = Banc(); b.demande(cree=int(JOUR) - 86400); b.k.lecteurs = [1]; b.passe(); b.t += 5 * 86400; b.passe()
verif("une demande reportée n'est jamais rangée", sorted(os.listdir(SCANS)) == ["20310115-135900-a1b2c3.json", "20310115-135900-a1b2c3.resultat.json"])
b = Banc(); ecrire(SCANS + "/.x.json.ab", "{"); ecrire(SCANS + "/x.json.tmp", "{"); b.passe()
verif("fichiers temporaires d'un émetteur : ignorés", sorted(os.listdir(SCANS)) == [".x.json.ab", "x.json.tmp"])
b = Banc(); shutil.rmtree(SCANS)
verif("dossier des demandes absent : rien à faire, rien créé", b.passe() == 0 and not os.path.exists(SCANS))

# ------------------------------------------------------------------------------------------------- 6. simulation, état, usage
print("6. simulation et état")


def photo():
    return sorted((os.path.join(r, n), os.lstat(os.path.join(r, n)).st_mtime_ns) for r, ds, fs in os.walk(T) for n in ds + fs)


def simule(source=SOURCE):
    b = Banc(source); b.demande(); b.demande("20310115-100000-aaaaaa", brut="{"); avant = photo(); code = b.passe("--simuler")
    return code == 0 and photo() == avant and not b.k.scans and any("analyse prévue, 2 vidéo" in x for x in b.sortie) and any("refus" in x for x in b.sortie)


verif("--simuler : dit tout, n'écrit rien, aucun scan, aucun verrou", simule())
b = Banc(); b.demande(); b.m.main([]); verif("sans option : simulation", not b.k.scans and "SIMULATION" in b.sortie[0])
b.passe(); n = len(b.k.appels); b.passe("--etat")
verif("--etat : fichiers seulement, box pas appelée", len(b.k.appels) == n and any("fait" in x and "finis 1 sur 1" in x for x in b.sortie), b.sortie[-3:])
verif("option inconnue : code 2", b.passe("--forcer") == 2)

# vrai transport (lib_commun.kodi_rpc) et vrai lancement en ligne de commande, contre un faux Kodi HTTP local
b = Banc(); b.demande(cree=int(time.time())); faux = b.k


class Http(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        q = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        r = json.dumps({"jsonrpc": "2.0", "id": 1, "result": faux(q["method"], q["params"])}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(r))); self.end_headers(); self.wfile.write(r)

    def log_message(self, *a):
        pass


srv = http.server.HTTPServer(("127.0.0.1", 0), Http)
threading.Thread(target=srv.serve_forever, daemon=True).start()
env = dict(os.environ, KODI_RPC_HOTE="127.0.0.1:%d" % srv.server_port)
cmd = lambda mode: subprocess.run([sys.executable, "-I", P + "/scripts/kodi-scans-demandes.py", mode], env=env, capture_output=True, text=True, timeout=60)
x = cmd("--simuler")
la_nuit = (2, 25) <= time.localtime()[3:5] < (4, 45)       # la suite tourne aussi la nuit : le vrai script ne fait alors rien, exprès
if la_nuit:
    verif("ligne de commande, de nuit : rien n'est fait", x.returncode == 0 and not faux.scans, x.stderr)
else:
    verif("ligne de commande, --simuler : faux Kodi lu, aucun scan", x.returncode == 0 and "analyse prévue" in x.stdout and not faux.scans and not b.rep(), x.stdout + x.stderr)
    x = cmd("--appliquer")
    verif("ligne de commande, --appliquer : vrai transport, fait", x.returncode == 0 and b.est("fait") and faux.scans == [TV + SERIE + "/"], x.stdout + x.stderr)
srv.shutdown()

# ---------------------------------------------------------------------------------------------------- 7. unités et installeur
print("7. unités et installeur")
S = RACINE + "/scripts/"
u = open(S + "media-kodi-scans.service", encoding="utf-8").read()
ref = "".join(open(S + "media-kodi-biblio.service.d/" + n, encoding="utf-8").read() for n in ("50-durcissement-20261224.conf", "70-box-absence-20261224.conf"))
lignes = lambda t: {l for l in t.splitlines() if re.match(r"[A-Z]\w+=", l)}
manque = {l for l in lignes(ref) - lignes(u) if not l.startswith(("ReadWritePaths", "RuntimeDirectory="))}
verif("service : toutes les protections de media-kodi-biblio", not manque, manque)
verif("service : écrit seulement dans la pile et le dossier des demandes", re.findall(r"^ReadWritePaths=(.*)$", u, re.M) == ["/srv/media-stack /var/lib/media-disques/scans-kodi"])
verif("verrou de passage hors du dossier surveillé par l'unité .path", 'PASSAGE = os.environ.get("KODI_SCANS_VERROU", "/run/media-kodi-scans/' in SOURCE
      and "PathChanged=/var/lib/media-disques/scans-kodi\n" in open(S + "media-kodi-scans.path").read())
INST = S + "kodi-scans-demandes-installer.sh"
ETC, JRN = T + "/etc", T + "/systemctl.log"
os.makedirs(ETC); ecrire(T + "/bin/systemctl", '#!/bin/sh\necho "$@" >> %s\n' % JRN, 0o755); ecrire(T + "/bin/systemd-analyze", "#!/bin/sh\nexit 0\n", 0o755)
ienv = dict(PATH=T + "/bin:/usr/sbin:/usr/bin:/sbin:/bin", MEDIA_STACK_RACINE=RACINE, KODI_SCANS_ETC=ETC, KODI_SCANS_DOSSIER=T + "/pose/scans-kodi", KODI_SCANS_SAUVEGARDES=T + "/sauv")
inst = lambda *a: subprocess.run(["/bin/bash", INST, *a], env=ienv, capture_output=True, text=True, timeout=60)
x = inst()
verif("installeur sans option : simulation, rien posé", x.returncode == 0 and not os.listdir(ETC) and not os.path.exists(JRN) and not os.path.exists(T + "/pose"), x.stderr)
verif("installeur, option inconnue ou double : refus", inst("--forcer").returncode == 2 and inst("--appliquer", "--retour").returncode == 2 and not os.listdir(ETC))
if os.geteuid() == 0:
    x = inst("--appliquer")
    verif("installeur --appliquer (dossier d'essai) : trois unités, dossier créé, déclencheur et minuterie", x.returncode == 0 and len(os.listdir(ETC)) == 3
          and os.path.isdir(T + "/pose/scans-kodi") and "enable --now media-kodi-scans.path media-kodi-scans.timer" in open(JRN).read(), x.stderr)
    ecrire(T + "/pose/scans-kodi/a.json", "{}"); x = inst("--retour")
    verif("installeur --retour : unités retirées et copiées, demandes gardées", x.returncode == 0 and not os.listdir(ETC) and os.path.exists(T + "/pose/scans-kodi/a.json")
          and sum(len(f) for _, _, f in os.walk(T + "/sauv")) == 3 and inst("--retour").returncode == 0, x.stderr)

# ------------------------------------------------------------------------------------------------------ 8. protections cassées
print("8. protections cassées volontairement : l'essai doit devenir rouge")
MUTATIONS = [
    ("correspondance kodi / local", 'if x["kodi"] != kodi + reste:', "if False:", lambda s: refuse(s, **REFUS["chemin kodi d'un autre titre"])),
    ("lien qui sort des racines", "if not dans_racines(lc.chemin_reel(local), R):", "if False:", lambda s: refuse(s, **REFUS["lien qui sort des racines"])),
    ("racine entière refusée", 'if reste.count("/") != 1:', "if False:", lambda s: refuse(s, **REFUS["racine entière"])),
    ("« .. » refusé", 'if ".." in els:', "if False:", lambda s: refuse(s, **REFUS["« .. » dans local"])),
    ("champ inconnu", "if set(d) - CHAMPS:", "if False:", lambda s: refuse(s, **REFUS["champ inconnu"])),
    ("7 jours", 'if t - d["cree"] > AGE_MAX_S:', "if False:", absent_puis_vieux),
    ("50 dossiers", 'if len(d["dossiers"]) > DOSSIERS_MAX:', "if False:", trop_de_dossiers),
    ("montage du disque", "    if m is None or p not in m:", "    if False:", lambda s: reporte_disque(s, sans=[DISQUE], mot="n'est pas monté")),
    ("montage du dossier demandé", "    if lc.montage_absent(local, frais=True):", "    if False:", pool_absent),
    ("disque relu après l'analyse", "    if absent:                                            # disque parti", "    if False:                                            # disque parti", disque_part),
    ("vitrine en lecture seule", "if any(ro[p] for p in points) else", "if False else", quarantaine),
    ("options lues chez l'hôte", 'os.environ.get("KODI_SCANS_MOUNTINFO", "/proc/1/mountinfo")', "lc.MOUNTINFO", lambda s: vitrine_ok(s)),
    ("lecture en cours", "if lecteurs != []:", "if False:", lambda s: occupee(s, *OCCUPEE["lecture en cours"])),
    ("repos de 2 min", "    if not b[repos]:", "    if False:", lambda s: occupee(s, *OCCUPEE["box utilisée il y a moins de 2 min"])),
    ("analyse déjà en cours", 'if b["Library.IsScanningVideo"] else ""', 'if False else ""', lambda s: occupee(s, *OCCUPEE["analyse déjà en cours (une seconde l'arrêterait)"])),
    ("lecture revérifiée avant chaque dossier", "        garde(debut, verrou)\n", "", lecture_entre),
    ("KODI-VERROU encore à nous", "if kv.porteur() != verrou[:120]:", "if False:", verrou_perdu),
    ("plage de nuit, 02:30 compris", "return NUIT[0] <= ", "return (2, 31) <= ", nuit_rien),
    ("plage de nuit, 04:45 exclu", "< NUIT[1]", "<= NUIT[1]", lambda s: nuit(4, 45, s).est("fait")),
    ("jamais rejouée", "        if definitif(rep):\n            continue\n", "", rejeu),
    ("repère écrit avant le scan", '    deposer(d, "reporte", "analyse en cours", d["dossiers"])', "    pass", coupure),
    ("report identique non réécrit", 'if k != "le"} == r:', 'if k != "le"} == 0:', convergence),
    ("demande rangée avec sa réponse", 'for f in (ident + ".json", n):', "for f in (n,):", rangement),
    ("simulation sans écriture", "return passe(False)", "return passe(True)", simule),
    ("fiches sans fichier listées", "gone = {f[\"_id\"] for f in parties}", "parties = []; gone = set()", remplace),
    ("aucune fiche retirée", '    out = {"videos": len(attendues)', '    [rpc("VideoLibrary.RemoveEpisode", {"episodeid": i}) for i in gone]\n    out = {"videos": len(attendues)', remplace),
]
for nom, avant, apres, essai in MUTATIONS:
    if SOURCE.count(avant) != 1:
        verif("protection « %s » trouvée une fois dans le code" % nom, False, SOURCE.count(avant)); continue
    try:
        casse = bool(essai(SOURCE.replace(avant, apres)))
    except Exception:
        casse = False                                        # l'essai s'effondre : il voit bien la casse
    verif("cassée : %s -> vue par l'essai" % nom, bool(essai(SOURCE)) and not casse)

shutil.rmtree(T, ignore_errors=True)
print("=> %d vérifications, %d échec(s)" % (OK + KO, KO))
sys.exit(1 if KO else 0)
