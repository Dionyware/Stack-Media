#!/usr/bin/env python3
"""rattachement-corriger-test.py (rattachement-corriger-20261230) : essais HORS LIGNE de scripts/rattachement-corriger.py.
Faux Sonarr HTTP sur 127.0.0.1 (port libre), faux disque dans un dossier temporaire, fausse lecture de la box, faux KODI-VERROU,
dossier de demandes de scan temporaire. Titres INVENTÉS. Ni le vrai Sonarr, ni Kodi, ni la box ne sont joints.
Couvre : cible vide ; cycle de 3 (mise de côté sans copie : même inode) ; double épisode ; fichier inconnu (cible vide exigée) ;
fichier changé entre la simulation et l'application (refus) ; lecture en cours (report, puis reprise) ; la nuit (refus) ; case non
cochée ; verrou tenu ; retour ; commandes interdites ; aucune écriture en --simuler (journal des appels du faux Sonarr) ;
VOISINS (sous-titres, .nfo, -thumb.jpg) d'un import en place, d'un double épisode et d'un cycle, avec un faux Sonarr qui renomme les
voisins et un qui ne le fait pas ; aller puis retour avec les sommes ; collision d'un sous-titre ; « Episode 1 » / « Episode 10 » ;
reste dans _attente-rattachement ; retour puis relance et second retour (journaux archivés) ; fiches « inconnu » listées.
usage : python3 -I scripts/tests/rattachement-corriger-test.py    (code 0 = vert)"""
import contextlib, datetime, hashlib, http.server, importlib.util, io, json, os, shutil, sys, tempfile, threading, urllib.parse

PILE = os.environ.get("MEDIA_STACK_RACINE", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
SCRIPT = PILE + "/scripts/rattachement-corriger.py"
T = tempfile.mkdtemp(prefix="rattachement-essai-")
DISQUE = T + "/disque"
SERIE = "/data/tv/Série Inventée"
N, ECHECS = [0], []


def verifier(nom, ok):
    N[0] += 1
    print(("ok    " if ok else "ÉCHEC ") + nom)
    if not ok:
        ECHECS.append(nom)


def hote(p):
    assert p.startswith("/data/tv/")
    return DISQUE + "/tv/" + p[len("/data/tv/"):]


# ------------------------------------------------------------------------------------------------------------ faux Sonarr
class Faux:
    def reset(self, voisins=False):
        self.appels, self.suppressions = [], []
        self.voisins = voisins                    # True : Sonarr déplace et renomme les voisins avec la vidéo ; False : il les laisse
        self.series = {5: {"id": 5, "title": "Série Inventée", "path": SERIE}, 6: {"id": 6, "title": "Autre Série", "path": "/data/tv/Autre Série"}}
        titres = ["Le Phare", "La Forge", "Le Pont", "La Tour", "Le Puits", "La Lande", "Le Moulin", "La Digue"]
        self.episodes = [{"id": 100 + i, "seriesId": 5, "seasonNumber": 1, "episodeNumber": i + 1, "title": t, "episodeFileId": 0,
                          "monitored": False} for i, t in enumerate(titres)]
        self.episodes.append({"id": 900, "seriesId": 6, "seasonNumber": 1, "episodeNumber": 1, "title": "Ailleurs", "episodeFileId": 0, "monitored": False})
        self.fichiers, self.suivant = {}, 500
        shutil.rmtree(DISQUE, ignore_errors=True)
        os.makedirs(hote(SERIE + "/Season 01"))

    def ajouter(self, nom, eps, contenu, sid=5):
        p = "%s/Season 01/%s" % (self.series[sid]["path"], nom)
        os.makedirs(os.path.dirname(hote(p)), exist_ok=True)
        open(hote(p), "w").write(contenu)
        fid = self.suivant
        self.suivant += 1
        self.fichiers[fid] = {"id": fid, "seriesId": sid, "path": p, "size": len(contenu), "quality": {"quality": {"id": 1, "name": "SDTV"}},
                              "languages": [{"id": 2, "name": "French"}], "releaseGroup": "INVENTE"}
        for e in self.episodes:
            if e["seriesId"] == sid and e["episodeNumber"] in eps:
                e["episodeFileId"] = fid
        return fid

    def bouger_voisins(self, h_avant, h_apres):
        if not self.voisins:
            return
        d, n = os.path.split(h_avant)
        base, nb = os.path.splitext(n)[0], os.path.splitext(os.path.basename(h_apres))[0]
        for v in sorted(os.listdir(d)):
            if v != n and (v.startswith(base + ".") or v.startswith(base + "-")) and not v.endswith(".mkv"):
                dst = os.path.join(os.path.dirname(h_apres), nb + v[len(base):])
                if not os.path.exists(dst):              # jamais par-dessus
                    os.rename(os.path.join(d, v), dst)

    def ep(self, n, sid=5):
        return [e for e in self.episodes if e["seriesId"] == sid and e["episodeNumber"] == n][0]

    def contenu_de(self, n):
        fid = self.ep(n)["episodeFileId"]
        return open(hote(self.fichiers[fid]["path"])).read() if fid else None

    def nom_attendu(self, f):
        eps = sorted(e["episodeNumber"] for e in self.episodes if e["episodeFileId"] == f["id"])
        s = "S01E%02d" % eps[0] + "".join("-E%02d" % x for x in eps[1:])
        return "%s/Season 01/Série Inventée - %s%s" % (self.series[f["seriesId"]]["path"], s, os.path.splitext(f["path"])[1])

    def oublier(self, fid):
        self.fichiers.pop(fid, None)
        for e in self.episodes:
            if e["episodeFileId"] == fid:
                e["episodeFileId"] = 0

    def commande(self, c):
        if c["name"] == "ManualImport":
            for x in c["files"]:
                h = hote(x["path"])
                if not os.path.exists(h):
                    return "failed"
                sid = x["seriesId"]
                if any(self.ep_id(i)["seriesId"] != sid for i in x["episodeIds"]):
                    return "failed"
                dedans = x["path"].startswith(self.series[sid]["path"] + "/")
                for i in x["episodeIds"]:                 # comme Sonarr : l'ancien fichier d'un épisode pourvu part à la corbeille
                    occ = self.ep_id(i)["episodeFileId"]
                    if occ and self.fichiers[occ]["path"] != x["path"]:
                        self.suppressions.append(self.fichiers[occ]["path"])
                        os.makedirs(T + "/corbeille", exist_ok=True)
                        shutil.move(hote(self.fichiers[occ]["path"]), T + "/corbeille/")
                        self.oublier(occ)
                for fid in [k for k, f in self.fichiers.items() if f["path"] == x["path"]]:
                    self.oublier(fid)
                p = x["path"]
                if not dedans:
                    p = "%s/Season 01/%s" % (self.series[sid]["path"], os.path.basename(p))
                    os.rename(h, hote(p))
                    self.bouger_voisins(h, hote(p))
                fid = self.suivant
                self.suivant += 1
                self.fichiers[fid] = {"id": fid, "seriesId": sid, "path": p, "size": os.path.getsize(hote(p)), "quality": x["quality"],
                                      "languages": x["languages"], "releaseGroup": x["releaseGroup"]}
                for i in x["episodeIds"]:
                    self.ep_id(i)["episodeFileId"] = fid
        elif c["name"] == "RescanSeries":
            for fid in [k for k, f in self.fichiers.items() if f["seriesId"] == c["seriesId"] and not os.path.exists(hote(f["path"]))]:
                self.oublier(fid)
        elif c["name"] == "RenameFiles":
            for fid in c["files"]:
                f = self.fichiers[fid]
                n = self.nom_attendu(f)
                if os.path.exists(hote(n)):
                    return "failed"
                os.rename(hote(f["path"]), hote(n))
                self.bouger_voisins(hote(f["path"]), hote(n))
                f["path"] = n
        else:
            return "failed"
        return "completed"

    def ep_id(self, i):
        return [e for e in self.episodes if e["id"] == i][0]

    def get(self, chemin):
        u = urllib.parse.urlparse(chemin)
        q = dict(urllib.parse.parse_qsl(u.query))
        p = u.path[len("/api/v3"):]
        if p == "/config/mediamanagement":
            return {"recycleBin": "/data/tv/.corbeille", "recycleBinCleanupDays": 14}
        if p.startswith("/series/"):
            return self.series.get(int(p.split("/")[2]))
        if p == "/episode":
            return [e for e in self.episodes if e["seriesId"] == int(q["seriesId"])]
        if p == "/episodefile":
            return [f for f in self.fichiers.values() if f["seriesId"] == int(q["seriesId"])]
        if p.startswith("/episodefile/"):
            return self.fichiers.get(int(p.split("/")[2]))
        if p == "/rename":
            out = []
            for f in self.fichiers.values():
                if f["seriesId"] == int(q["seriesId"]) and f["path"] != self.nom_attendu(f):
                    s = self.series[f["seriesId"]]["path"] + "/"
                    out.append({"episodeFileId": f["id"], "existingPath": f["path"][len(s):], "newPath": self.nom_attendu(f)[len(s):]})
            return out
        if p == "/manualimport":
            d = q["folder"]
            connus = {f["path"] for f in self.fichiers.values()}
            return [{"path": d + "/" + n, "quality": {"quality": {"id": 0, "name": "Unknown"}}, "languages": [], "releaseGroup": ""}
                    for n in sorted(os.listdir(hote(d))) if d + "/" + n not in connus and n.endswith(".mkv")]
        if p.startswith("/command/"):
            return {"id": int(p.split("/")[2]), "status": self.etats.get(int(p.split("/")[2]), "completed"), "result": "successful"}
        return None


F = Faux()
F.etats = {}


class Gestion(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def repondre(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        F.appels.append(("GET", self.path, None))
        r = F.get(self.path)
        self.repondre(200 if r is not None else 404, r if r is not None else {})

    def do_POST(self):
        corps = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        F.appels.append(("POST", self.path, corps))
        if self.path != "/api/v3/command":
            return self.repondre(405, {})
        i = len(F.appels)
        F.etats[i] = F.commande(corps)
        self.repondre(201, {"id": i, "status": "queued"})


SERV = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Gestion)
threading.Thread(target=SERV.serve_forever, daemon=True).start()

os.makedirs(T + "/secrets")
open(T + "/secrets/apps.env", "w").write("SONARR_API_KEY=cle-inventee\n")
os.environ.update({"RATTACHEMENT_SONARR_URL": "http://127.0.0.1:%d" % SERV.server_address[1], "RATTACHEMENT_SECRETS": T + "/secrets",
                   "RATTACHEMENT_ETAT": T + "/etat", "RATTACHEMENT_SCANS": T + "/scans", "RATTACHEMENT_PLANS": T + "/plans",
                   "RATTACHEMENT_CHEMINS": json.dumps([["/data/tv/", "smb://10.9.9.9/tv/", DISQUE + "/tv/"]]),
                   "RATTACHEMENT_DISQUE": json.dumps({"disque": "uuid:essai", "montage": DISQUE}),
                   "KODI_VERROU_CHEMIN": T + "/KODI-VERROU"})
sp = importlib.util.spec_from_file_location("rattachement_corriger", SCRIPT)
M = importlib.util.module_from_spec(sp)
sp.loader.exec_module(M)
LECTURE = [False]
HEURE = [datetime.datetime(2026, 12, 30, 15, 0)]
M.lecture_en_cours = lambda: (LECTURE[0], "fausse box")
M.maintenant = lambda: HEURE[0]


def preparer(lignes, lot="essai", coche=True, ecran=(), extra=None):
    """lignes : [(fid, ["S01E05"], raison)] ou dict déjà prêt. Écrit le plan (constat pris dans le faux Sonarr) et CHOIX.md."""
    shutil.rmtree(T + "/plans", ignore_errors=True)
    shutil.rmtree(T + "/etat", ignore_errors=True)
    shutil.rmtree(T + "/scans", ignore_errors=True)
    os.makedirs(T + "/plans")
    fs = []
    for l in lignes:
        if isinstance(l, dict):
            fs.append(l)
            continue
        fid, vises, r = l
        f = F.fichiers[fid]
        eps = sorted("S01E%02d" % e["episodeNumber"] for e in F.episodes if e["episodeFileId"] == fid)
        fs.append({"id": fid, "vises": vises, "raison": r, "constat": {"chemin": f["path"], "taille": f["size"], "episodes": eps}})
    p = {"v": 1, "lot": lot, "serie": {"id": 5, "titre": "Série Inventée"}, "fichiers": fs}
    p.update(extra or {})
    json.dump(p, open(T + "/plans/PLAN-%s.json" % lot, "w"), ensure_ascii=False)
    open(T + "/plans/CHOIX.md", "w").write("- [%s] lot `%s` : essai\n" % ("x" if coche else " ", lot) +
                                           "".join("- [x] vu à l'écran `%s`\n" % c for c in ecran))
    return p


def lancer(*args):
    o = io.StringIO()
    with contextlib.redirect_stdout(o):
        code = M.main(list(args) + ["--plans", T + "/plans"])
    return code, o.getvalue()


def posts():
    return [a for a in F.appels if a[0] != "GET"]


# ------------------------------------------------------------------------------------------------------------- essais
try:
    # 1. cible vide
    F.reset()
    a = F.ajouter("Série Inventée - S01E01 - Le Phare.mkv", [1], "contenu-du-puits")
    preparer([(a, ["S01E05"], "titre « Le Puits »")])
    F.appels.clear()
    code, out = lancer("--simuler")
    verifier("cible vide : simulation sans écart (code %d)" % code, code == 0 and "Contrôle du plan contre Sonarr : ok" in out)
    verifier("cible vide : l'appel exact ManualImport est affiché avec ses episodeIds",
             '"name": "ManualImport"' in out and '"episodeIds": [104]' in out and '"importMode": "move"' in out)
    verifier("cible vide : effet sur Kodi dit (chemin qui change, état « vu » perdu)", "le chemin change" in out and "« vu »" in out)
    verifier("simuler : aucune écriture vers le faux Sonarr (GET seulement)", F.appels and not posts())
    verifier("simuler : aucune demande de scan écrite", not os.path.exists(T + "/scans"))
    code, out = lancer("--appliquer", "--lot", "essai")
    verifier("cible vide : appliqué (code %d)" % code, code == 0, )
    verifier("cible vide : S01E05 tient le bon contenu, S01E01 vide", F.contenu_de(5) == "contenu-du-puits" and F.contenu_de(1) is None)
    verifier("cible vide : renommage ciblé du seul fichier importé",
             [c for _m, _p, c in posts() if c["name"] == "RenameFiles"] == [{"name": "RenameFiles", "seriesId": 5, "files": [max(F.fichiers)]}])
    verifier("cible vide : aucune suppression par Sonarr", not F.suppressions)
    verifier("« vu » perdu dit avant le lot", "PERDU dans Kodi" in out.split("Étape 1")[0])
    sc = [json.load(open(T + "/scans/" + n)) for n in os.listdir(T + "/scans")] if os.path.isdir(T + "/scans") else []
    verifier("demande de scan v1 écrite (v, id, motif ajout, disque, montage, cree, dossiers tv smb://)",
             len(sc) == 1 and sc[0]["v"] == 1 and sc[0]["motif"] == "ajout" and sc[0]["disque"] == "uuid:essai" and isinstance(sc[0]["cree"], int)
             and sc[0]["dossiers"] == [{"genre": "tv", "kodi": "smb://10.9.9.9/tv/Série Inventée/", "local": DISQUE + "/tv/Série Inventée/"}])
    verifier("anciennes fiches Kodi : listées pour la session de la box, pas retirées",
             "session de la box" in out and "smb://10.9.9.9/tv/Série Inventée/Season 01/Série Inventée - S01E01 - Le Phare.mkv" in out)
    code, out = lancer("--appliquer", "--lot", "essai")
    verifier("lot déjà fait : rien à refaire", code == 0 and "déjà fait" in out)

    # 2. cycle de 3 (toutes les cibles occupées)
    F.reset()
    x = F.ajouter("Série Inventée - S01E01 - Le Phare.mkv", [1], "contenu-forge")
    y = F.ajouter("Série Inventée - S01E02 - La Forge.mkv", [2], "contenu-pont")
    z = F.ajouter("Série Inventée - S01E03 - Le Pont.mkv", [3], "contenu-phare")
    ino_z = os.stat(hote(F.fichiers[z]["path"])).st_ino
    preparer([(x, ["S01E02"], "a"), (y, ["S01E03"], "b"), (z, ["S01E01"], "c")], lot="cycle", extra={"de_cote": [z]})
    F.appels.clear()
    code, out = lancer("--simuler")
    p = M.charger_plan(T + "/plans/PLAN-cycle.json")
    et = M.calculer_ordre(p, M.Etat(5))
    verifier("cycle : ordre = mise de côté, deux imports, import du fichier mis de côté",
             [(e["type"], e["fichier"], e.get("depuis")) for e in et] ==
             [("mettre-de-cote", z, None), ("importer", y, "place"), ("importer", x, "place"), ("importer", z, "attente")])
    verifier("cycle : dossier d'attente hors du dossier de la série", et[0]["vers"] == "/data/tv/_attente-rattachement/cycle/" + os.path.basename(F.fichiers[z]["path"]))
    verifier("cycle : simulation sans écriture", not posts() and code == 0)
    code, out = lancer("--appliquer", "--lot", "cycle")
    verifier("cycle : appliqué (code %d)" % code, code == 0)
    verifier("cycle : chaque épisode tient son contenu", (F.contenu_de(1), F.contenu_de(2), F.contenu_de(3)) == ("contenu-phare", "contenu-forge", "contenu-pont"))
    verifier("cycle : aucune suppression par Sonarr (corbeille vide)", not F.suppressions and not os.path.exists(T + "/corbeille"))
    verifier("cycle : mise de côté à l'identique (même inode, aucune copie)", os.stat(hote(F.fichiers[F.ep(1)["episodeFileId"]]["path"])).st_ino == ino_z)
    verifier("cycle : dossier d'attente retiré à la fin", not os.path.exists(DISQUE + "/tv/_attente-rattachement"))
    verifier("cycle : seules ManualImport, RescanSeries, RenameFiles sont parties",
             {c["name"] for _m, _p, c in posts()} <= {"ManualImport", "RescanSeries", "RenameFiles"})

    # 3. retour du cycle
    code, out = lancer("--retour", "cycle")
    verifier("retour : fait (code %d)" % code, code == 0)
    verifier("retour : état d'origine rétabli", (F.contenu_de(1), F.contenu_de(2), F.contenu_de(3)) == ("contenu-forge", "contenu-pont", "contenu-phare"))
    verifier("retour : aucune suppression, dossier d'attente retiré", not F.suppressions and not os.path.exists(DISQUE + "/tv/_attente-rattachement"))

    # 4. double épisode (E04 -> E04 + E05, E05 -> E06)
    F.reset()
    d = F.ajouter("Série Inventée - S01E04 - La Tour.mkv", [4], "contenu-tour-et-puits" * 2)
    f5 = F.ajouter("Série Inventée - S01E05 - Le Puits.mkv", [5], "contenu-lande")
    preparer([(d, ["S01E04", "S01E05"], "double"), (f5, ["S01E06"], "décalé")], lot="double")
    p = M.charger_plan(T + "/plans/PLAN-double.json")
    et = M.calculer_ordre(p, M.Etat(5))
    verifier("double : d'abord le fichier décalé, puis le double sur deux épisodes", [(e["fichier"], e["vises"]) for e in et] ==
             [(f5, ["S01E06"]), (d, ["S01E04", "S01E05"])])
    code, out = lancer("--simuler")
    verifier("double : un seul appel avec deux episodeIds", '"episodeIds": [103, 104]' in out and '"releaseType": "multiEpisode"' in out)
    code, out = lancer("--appliquer", "--lot", "double")
    fid = F.ep(4)["episodeFileId"]
    verifier("double : un fichier sur E04 et E05, E06 tient le suivant",
             code == 0 and fid and F.ep(5)["episodeFileId"] == fid and F.contenu_de(6) == "contenu-lande" and not F.suppressions)
    verifier("double : nommé S01E04-E05 par le renommage ciblé", F.fichiers[fid]["path"].endswith("S01E04-E05.mkv"))

    # 5. fichier changé entre la simulation et l'application
    F.reset()
    a = F.ajouter("Série Inventée - S01E01 - Le Phare.mkv", [1], "contenu-puits")
    preparer([(a, ["S01E05"], "x")], lot="change")
    code, _ = lancer("--simuler")
    open(hote(F.fichiers[a]["path"]), "a").write("-modifié")
    F.fichiers[a]["size"] += 8
    F.appels.clear()
    code, out = lancer("--appliquer", "--lot", "change")
    verifier("fichier changé : refus (code %d), rien écrit" % code, code == 1 and "taille changée" in out and not posts())
    verifier("fichier changé : S01E01 inchangé", F.ep(1)["episodeFileId"] == a)

    # 6. lecture en cours : report ; lecture qui commence au milieu : arrêt entre deux étapes, puis reprise
    F.reset()
    a = F.ajouter("Série Inventée - S01E01 - Le Phare.mkv", [1], "contenu-puits")
    b = F.ajouter("Série Inventée - S01E02 - La Forge.mkv", [2], "contenu-lande")
    preparer([(a, ["S01E05"], "x"), (b, ["S01E06"], "y")], lot="lecture")
    LECTURE[0] = True
    F.appels.clear()
    code, out = lancer("--appliquer", "--lot", "lecture")
    verifier("lecture en cours : reporté (code %d), rien écrit" % code, code == 75 and not posts())
    LECTURE[0] = False
    vrai = M.faire_importer

    def puis_lecture(*a_, **k):
        vrai(*a_, **k)
        LECTURE[0] = True
    M.faire_importer = puis_lecture
    code, out = lancer("--appliquer", "--lot", "lecture")
    M.faire_importer = vrai
    j = json.load(open(T + "/etat/lecture.journal.json"))
    verifier("lecture qui commence : arrêt avant l'étape 2 (code %d), étape 1 au journal" % code,
             code == 75 and [e.get("etat") for e in j["etapes"]] == ["fait", None])
    verifier("lecture qui commence : verrou rendu", not os.path.exists(T + "/KODI-VERROU"))
    LECTURE[0] = False
    code, out = lancer("--appliquer", "--lot", "lecture")
    verifier("reprise : finit le lot (code %d)" % code, code == 0 and "Reprise" in out and F.contenu_de(5) == "contenu-puits" and F.contenu_de(6) == "contenu-lande")

    # 7. la nuit, case non cochée, verrou tenu
    F.reset()
    a = F.ajouter("Série Inventée - S01E01 - Le Phare.mkv", [1], "contenu-puits")
    preparer([(a, ["S01E05"], "x")], lot="nuit")
    HEURE[0] = datetime.datetime(2026, 12, 31, 3, 10)
    F.appels.clear()
    code, out = lancer("--appliquer", "--lot", "nuit")
    verifier("nuit (03:10) : refus (code %d), rien écrit" % code, code == 3 and not posts())
    HEURE[0] = datetime.datetime(2026, 12, 31, 4, 45)
    verifier("04:45 : de nouveau permis", not M.de_nuit(HEURE[0]) and M.de_nuit(datetime.datetime(2026, 12, 31, 2, 30)))
    HEURE[0] = datetime.datetime(2026, 12, 30, 15, 0)
    preparer([(a, ["S01E05"], "x")], lot="nuit", coche=False)
    code, out = lancer("--appliquer", "--lot", "nuit")
    verifier("case non cochée : refus (code %d)" % code, code == 3 and not posts())
    preparer([(a, ["S01E05"], "x")], lot="nuit")
    open(T + "/KODI-VERROU", "w").write("autre-ecrivain 2026-12-30T15:00:00 pid 1\n")
    code, out = lancer("--appliquer", "--lot", "nuit")
    verifier("KODI-VERROU tenu : reporté (code %d), verrou de l'autre laissé" % code,
             code == 75 and not posts() and open(T + "/KODI-VERROU").read().startswith("autre-ecrivain"))
    os.unlink(T + "/KODI-VERROU")

    # 8. plan « à vérifier à l'écran » ; ligne à vérifier non cochée : laissée de côté
    preparer([(a, ["S01E05"], "x")], lot="ecran", extra={"a_verifier_ecran": True})
    code, out = lancer("--appliquer", "--lot", "ecran")
    verifier("lot à vérifier à l'écran sans la case : refus (code %d)" % code, code == 3 and not posts())
    b = F.ajouter("Série Inventée - S01E02 - La Forge.mkv", [2], "contenu-lande")
    p = preparer([(a, ["S01E05"], "x"), (b, ["S01E06"], "y")], lot="ligne")
    p["fichiers"][1]["a_verifier_ecran"] = True
    json.dump(p, open(T + "/plans/PLAN-ligne.json", "w"))
    code, out = lancer("--appliquer", "--lot", "ligne")
    verifier("ligne à vérifier non cochée : laissée de côté, le reste fait",
             code == 0 and "Laissé de côté" in out and F.contenu_de(5) == "contenu-puits" and F.ep(2)["episodeFileId"] == b)

    # 9. fichier inconnu de Sonarr : cible vide exigée
    F.reset()
    a = F.ajouter("Série Inventée - S01E01 - Le Phare.mkv", [1], "contenu-phare")
    os.makedirs(hote(SERIE + "/Vrac"))
    open(hote(SERIE + "/Vrac/inconnu 07.mkv"), "w").write("contenu-moulin")
    open(hote(SERIE + "/Vrac/inconnu 01.mkv"), "w").write("contenu-autre")
    lig = lambda c, v, ch, t: {"inconnu": True, "cle": c, "vises": [v], "raison": "r", "constat": {"chemin": SERIE + "/Vrac/" + ch, "taille": t}}
    preparer([lig("07", "S01E07", "inconnu 07.mkv", 14)], lot="inconnu")
    code, out = lancer("--simuler")
    verifier("inconnu : simulation sans écart, GET /manualimport seulement", code == 0 and not posts() and any("/manualimport" in a_[1] for a_ in F.appels))
    code, out = lancer("--appliquer", "--lot", "inconnu")
    verifier("inconnu : importé sur la cible vide", code == 0 and F.contenu_de(7) == "contenu-moulin" and not F.suppressions)
    code, out = lancer("--retour", "inconnu")
    verifier("inconnu : retour (remis à sa place, oublié de Sonarr)",
             code == 0 and F.ep(7)["episodeFileId"] == 0 and open(hote(SERIE + "/Vrac/inconnu 07.mkv")).read() == "contenu-moulin")
    preparer([lig("01", "S01E01", "inconnu 01.mkv", 13)], lot="inconnu2")
    F.appels.clear()
    code, out = lancer("--appliquer", "--lot", "inconnu2")
    verifier("inconnu sur un épisode pourvu : refus (code %d), rien écrit" % code, code == 1 and "doit être vide" in out and not posts())

    # 10. garde-fous de l'API et des séries
    F.reset()
    a = F.ajouter("Série Inventée - S01E01 - Le Phare.mkv", [1], "contenu-phare")
    o = F.ajouter("Autre - S01E01.mkv", [1], "autre", sid=6)
    p = preparer([(a, ["S01E05"], "x")], lot="garde")
    p["fichiers"].append({"id": o, "vises": ["S01E06"], "raison": "x", "constat": {"chemin": F.fichiers[o]["path"], "taille": 5, "episodes": ["S01E01"]}})
    json.dump(p, open(T + "/plans/PLAN-garde.json", "w"))
    F.appels.clear()
    code, out = lancer("--appliquer", "--lot", "garde")
    verifier("fichier d'une autre série : refus (code %d), rien écrit" % code, code == 1 and "autre série" in out and not posts())
    M.ECRITURE[0] = True
    refus = []
    for c in ({"name": "SeriesSearch", "seriesId": 5}, {"name": "EpisodeSearch", "episodeIds": [100]}, {"name": "RenameSeries", "seriesIds": [5]},
              {"name": "RenameFiles", "seriesId": 5, "files": [1, 2]}, {"name": "RenameFiles", "seriesId": 5, "files": []}):
        try:
            M.commande(c)
        except M.Arret:
            refus.append(c["name"])
    M.ECRITURE[0] = False
    verifier("recherche et « Tout renommer » toujours refusés", len(refus) == 5 and not posts())
    try:
        M.commande({"name": "ManualImport", "files": []})
        verifier("hors --appliquer : écriture refusée", False)
    except M.Arret:
        verifier("hors --appliquer : écriture refusée", not posts())
    vieux = F.commande
    F.commande = lambda c: "failed"
    preparer([(a, ["S01E05"], "x")], lot="echec")
    code, out = lancer("--appliquer", "--lot", "echec")
    F.commande = vieux
    verifier("Sonarr répond « failed » : arrêt (code %d)" % code, code == 1 and "ARRÊT" in out)
    # 11. VOISINS : import en place, double épisode, cycle ; faux Sonarr qui renomme les voisins (True) ou non (False)
    def sha(c):
        return hashlib.sha256(c.encode()).hexdigest()

    def poser(fid, suffixes, marque):
        """Voisins du fichier fid : {suffixe: contenu}. -> {suffixe: contenu}"""
        h = hote(F.fichiers[fid]["path"])
        out = {}
        for suf in suffixes:
            c = "%s %s" % (marque, suf) if suf != ".nfo" else \
                "<episodedetails><title>%s</title><season>1</season><episode>%d</episode></episodedetails>" % (
                    marque, [e["episodeNumber"] for e in F.episodes if e["episodeFileId"] == fid][0])
            open(os.path.splitext(h)[0] + suf, "w").write(c)
            out[suf] = c
        return out

    def video_de(n):
        return hote(F.fichiers[F.ep(n)["episodeFileId"]]["path"])

    def a_cote(video, voisins_):
        """Chaque voisin {suffixe: contenu} est à côté de video, nom de la vidéo + même suffixe, même somme."""
        b = os.path.splitext(video)[0]
        return all(os.path.isfile(b + suf) and sha(open(b + suf).read()) == sha(c) for suf, c in voisins_.items())

    def dans_serie(contenu):
        return [os.path.join(d, n) for d, _ds, fs in os.walk(hote(SERIE)) for n in fs if open(os.path.join(d, n)).read() == contenu]

    def anciens():
        r = DISQUE + "/tv/_rattachement-anciens-voisins"
        return {open(os.path.join(d, n)).read() for d, _ds, fs in os.walk(r) for n in fs if n != ".nomedia"} if os.path.isdir(r) else set()

    SOUS = (".fr.srt", ".forced.fr.srt")
    META = (".nfo", "-thumb.jpg")
    for mode in (True, False):
        m = "Sonarr renomme les voisins" if mode else "Sonarr NE renomme PAS les voisins"
        # 11a. import en place : sous-titres et .nfo
        F.reset(voisins=mode)
        a = F.ajouter("Série Inventée - S01E01 - Le Phare.mkv", [1], "contenu-puits")
        va = poser(a, SOUS + META, "phare")
        preparer([(a, ["S01E05"], "x")], lot="voisins")
        F.appels.clear()
        code, out = lancer("--simuler")
        verifier("[%s] simulation : voisins listés (sous-titres et .nfo / -thumb.jpg), rien écrit" % m,
                 code == 0 and not posts() and all("Série Inventée - S01E01 - Le Phare" + suf in out for suf in SOUS + META)
                 and "Voisins trouvés pour le lot voisins : 4" in out)
        code, out = lancer("--appliquer", "--lot", "voisins")
        j = json.load(open(T + "/etat/voisins.journal.json"))
        jv = {v["suffixe"]: v["sha256"] for v in j["etapes"][0]["voisins"]}
        verifier("[%s] en place : voisins notés au journal avec leur somme sha256" % m,
                 code == 0 and jv == {suf: sha(c) for suf, c in va.items()})
        verifier("[%s] en place : sous-titres au nouveau nom de leur vidéo, même suffixe, même somme" % m,
                 a_cote(video_de(5), {s_: va[s_] for s_ in SOUS}) and video_de(5).endswith("S01E05.mkv"))
        verifier("[%s] en place : .nfo et -thumb.jpg hors de la série, dans le dossier des anciens voisins (jamais supprimés)" % m,
                 all(not dans_serie(va[s_]) for s_ in META) and {va[s_] for s_ in META} <= anciens())
        verifier("[%s] en place : dossier des anciens voisins noté au journal et dit" % m,
                 "_rattachement-anciens-voisins/voisins/etape-1" in j["etapes"][0]["dossier_anciens"] and "Anciens voisins mis de côté" in out)
        code, out = lancer("--retour", "voisins")
        verifier("[%s] retour : sous-titres et .nfo / -thumb.jpg remis à côté de la vidéo, sommes du journal" % m,
                 code == 0 and F.contenu_de(1) == "contenu-puits" and a_cote(video_de(1), va) and not anciens()
                 and not os.path.exists(DISQUE + "/tv/_rattachement-anciens-voisins"))
        # 11b. double épisode (E04 -> E04 + E05, E05 -> E06)
        F.reset(voisins=mode)
        d = F.ajouter("Série Inventée - S01E04 - La Tour.mkv", [4], "contenu-tour-et-puits")
        f5 = F.ajouter("Série Inventée - S01E05 - Le Puits.mkv", [5], "contenu-lande")
        vd, v5 = poser(d, (".fr.srt", ".nfo"), "tour"), poser(f5, (".fr.srt", "-thumb.jpg"), "lande")
        preparer([(d, ["S01E04", "S01E05"], "double"), (f5, ["S01E06"], "décalé")], lot="double-v")
        code, out = lancer("--appliquer", "--lot", "double-v")
        verifier("[%s] double : le sous-titre suit S01E04-E05, l'autre S01E06 ; .nfo / -thumb.jpg mis de côté" % m,
                 code == 0 and video_de(4).endswith("S01E04-E05.mkv") and a_cote(video_de(4), {".fr.srt": vd[".fr.srt"]})
                 and a_cote(video_de(6), {".fr.srt": v5[".fr.srt"]}) and {vd[".nfo"], v5["-thumb.jpg"]} <= anciens()
                 and not dans_serie(vd[".nfo"]))
        code, out = lancer("--retour", "double-v")
        verifier("[%s] double : retour, voisins remis (sommes)" % m,
                 code == 0 and a_cote(video_de(4), vd) and a_cote(video_de(5), v5) and F.ep(5)["episodeFileId"] != F.ep(4)["episodeFileId"])
        # 11c. cycle de 3, un fichier mis de côté avec ses voisins
        F.reset(voisins=mode)
        x = F.ajouter("Série Inventée - S01E01 - Le Phare.mkv", [1], "contenu-forge")
        y = F.ajouter("Série Inventée - S01E02 - La Forge.mkv", [2], "contenu-pont")
        z = F.ajouter("Série Inventée - S01E03 - Le Pont.mkv", [3], "contenu-phare")
        vx, vy, vz = poser(x, (".fr.srt",), "x"), poser(y, (".fr.srt", ".nfo"), "y"), poser(z, SOUS + META, "z")
        preparer([(x, ["S01E02"], "a"), (y, ["S01E03"], "b"), (z, ["S01E01"], "c")], lot="cycle-v", extra={"de_cote": [z]})
        code, out = lancer("--appliquer", "--lot", "cycle-v")
        verifier("[%s] cycle : chaque sous-titre suit SA vidéo (même suffixe, même somme), attente vidée" % m,
                 code == 0 and (F.contenu_de(1), F.contenu_de(2), F.contenu_de(3)) == ("contenu-phare", "contenu-forge", "contenu-pont")
                 and a_cote(video_de(1), {s_: vz[s_] for s_ in SOUS}) and a_cote(video_de(2), vx)
                 and a_cote(video_de(3), {".fr.srt": vy[".fr.srt"]}) and not os.path.exists(DISQUE + "/tv/_attente-rattachement"))
        verifier("[%s] cycle : .nfo / -thumb.jpg du fichier mis de côté et des autres dans les anciens voisins" % m,
                 {vz[".nfo"], vz["-thumb.jpg"], vy[".nfo"]} <= anciens() and not dans_serie(vz[".nfo"]))
        code, out = lancer("--retour", "cycle-v")
        verifier("[%s] cycle : retour, chaque vidéo et ses voisins à l'origine (sommes), rien en attente" % m,
                 code == 0 and (F.contenu_de(1), F.contenu_de(2), F.contenu_de(3)) == ("contenu-forge", "contenu-pont", "contenu-phare")
                 and a_cote(video_de(1), vx) and a_cote(video_de(2), vy) and a_cote(video_de(3), vz)
                 and not os.path.exists(DISQUE + "/tv/_attente-rattachement") and not anciens())
        # 11d. collision d'un sous-titre : arrêt, rien écrasé
        F.reset(voisins=mode)
        a = F.ajouter("Série Inventée - S01E01 - Le Phare.mkv", [1], "contenu-puits")
        va = poser(a, (".fr.srt",), "phare")
        gene = hote(SERIE + "/Season 01/Série Inventée - S01E05.fr.srt")
        open(gene, "w").write("sous-titre déjà là")
        preparer([(a, ["S01E05"], "x")], lot="collision")
        code, out = lancer("--appliquer", "--lot", "collision")
        verifier("[%s] collision d'un sous-titre : arrêt (code %d), rien écrasé, l'ancien sous-titre gardé" % (m, code),
                 code == 1 and "collision" in out and open(gene).read() == "sous-titre déjà là" and dans_serie(va[".fr.srt"]))

    # 12. « Episode 1 » n'emporte pas « Episode 10 »
    F.reset()
    a = F.ajouter("Episode 1.mkv", [1], "contenu-puits")
    F.ajouter("Episode 10.mkv", [8], "contenu-dix")
    F.ajouter("Episode 1.5.mkv", [7], "contenu-un-cinq")
    sd = hote(SERIE + "/Season 01")
    for n, c in (("Episode 1.fr.srt", "st-1"), ("Episode 10.fr.srt", "st-10"), ("Episode 1-thumb.jpg", "img-1"), ("Episode 10-thumb.jpg", "img-10"),
                 ("Episode 1 bonus.txt", "bonus"), ("Episode 1.5.fr.srt", "st-1.5")):
        open(os.path.join(sd, n), "w").write(c)
    verifier("compagnons : « Episode 1 » prend Episode 1.fr.srt et Episode 1-thumb.jpg, ni « Episode 10 » ni « Episode 1.5 »",
             M.compagnons(os.path.join(sd, "Episode 1.mkv")) == (["Episode 1.fr.srt"], ["Episode 1-thumb.jpg"]))
    preparer([(a, ["S01E05"], "x")], lot="dix")
    code, out = lancer("--appliquer", "--lot", "dix")
    verifier("« Episode 1 » appliqué : les voisins d'Episode 10 et d'Episode 1.5 restent en place, intacts",
             code == 0 and all(open(os.path.join(sd, n)).read() == c for n, c in
                               (("Episode 10.fr.srt", "st-10"), ("Episode 10-thumb.jpg", "img-10"), ("Episode 1.5.fr.srt", "st-1.5"),
                                ("Episode 1 bonus.txt", "bonus")))
             and a_cote(video_de(5), {".fr.srt": "st-1"}))

    # 13. reste dans _attente-rattachement après le cycle : arrêt en erreur
    F.reset()
    x = F.ajouter("Série Inventée - S01E01 - Le Phare.mkv", [1], "contenu-forge")
    y = F.ajouter("Série Inventée - S01E02 - La Forge.mkv", [2], "contenu-pont")
    z = F.ajouter("Série Inventée - S01E03 - Le Pont.mkv", [3], "contenu-phare")
    poser(z, (".fr.srt",), "z")
    preparer([(x, ["S01E02"], "a"), (y, ["S01E03"], "b"), (z, ["S01E01"], "c")], lot="reste", extra={"de_cote": [z]})
    vrai_mdc = M.faire_mettre_de_cote

    def puis_parasite(sid, x_, j_):
        vrai_mdc(sid, x_, j_)
        open(os.path.join(os.path.dirname(M.vers_hote(x_["vers"])), "Parasite.en.srt"), "w").write("égaré")
    M.faire_mettre_de_cote = puis_parasite
    code, out = lancer("--appliquer", "--lot", "reste")
    M.faire_mettre_de_cote = vrai_mdc
    verifier("reste dans _attente-rattachement : dit et arrêt en erreur (code %d)" % code,
             code == 1 and "il reste 1 fichier(s) dans _attente-rattachement" in out and "Parasite.en.srt" in out
             and os.path.exists(DISQUE + "/tv/_attente-rattachement/reste/Parasite.en.srt"))

    # 14. retour, puis relance et second retour (journaux archivés)
    F.reset()
    a = F.ajouter("Série Inventée - S01E01 - Le Phare.mkv", [1], "contenu-puits")
    preparer([(a, ["S01E05"], "x")], lot="relance")
    code1, _ = lancer("--appliquer", "--lot", "relance")
    code2, out2 = lancer("--retour", "relance")
    arch = sorted(os.listdir(T + "/etat/archives")) if os.path.isdir(T + "/etat/archives") else []
    verifier("retour fini : les deux journaux archivés avec la date",
             code1 == 0 and code2 == 0 and len(arch) == 2 and any(n.startswith("relance.journal.") for n in arch)
             and any(n.startswith("relance.retour.journal.") for n in arch) and not os.path.exists(T + "/etat/relance.journal.json"))
    F.appels.clear()
    code, out = lancer("--retour", "relance")
    verifier("second retour : refusé, rien à défaire (code %d), rien écrit" % code, code == 3 and "rien à défaire" in out and not posts())
    preparer([(F.ep(1)["episodeFileId"], ["S01E05"], "x")], lot="relance")
    os.makedirs(T + "/etat/archives", exist_ok=True)
    code, out = lancer("--appliquer", "--lot", "relance")
    verifier("relance après retour : le lot est refait, pas « déjà fait » (code %d)" % code,
             code == 0 and "déjà fait" not in out and F.contenu_de(5) == "contenu-puits")
    code, out = lancer("--retour", "relance")
    verifier("nouveau retour après la relance : fait (code %d)" % code, code == 0 and F.contenu_de(1) == "contenu-puits")

    # 15. fiches « inconnu » listées à la fin
    F.reset()
    os.makedirs(hote(SERIE + "/Vrac"))
    open(hote(SERIE + "/Vrac/inconnu 07.mkv"), "w").write("contenu-moulin")
    preparer([{"inconnu": True, "cle": "07", "vises": ["S01E07"], "raison": "r",
               "constat": {"chemin": SERIE + "/Vrac/inconnu 07.mkv", "taille": 14}}], lot="fiches")
    code, out = lancer("--appliquer", "--lot", "fiches")
    fin = out.split("Anciennes fiches Kodi à retirer")[-1]
    verifier("fiches Kodi à retirer : le fichier « inconnu » est listé à la fin",
             code == 0 and "smb://10.9.9.9/tv/Série Inventée/Vrac/inconnu 07.mkv" in fin)

    # 15b. anciens voisins impossibles à déplacer sans copie (autre disque, mergerfs) : arrêt AVANT tout appel à Sonarr
    F.reset()
    a = F.ajouter("Série Inventée - S01E01 - Le Phare.mkv", [1], "contenu-puits")
    open(os.path.splitext(hote(F.fichiers[a]["path"]))[0] + ".nfo", "w").write("<episodedetails/>")
    preparer([(a, ["S01E05"], "x")], lot="exdev")
    vrai_rename = os.rename

    def rename_exdev(s_, d_, *k):
        if "_rattachement-anciens-voisins" in str(d_) and "_rattachement-anciens-voisins" not in str(s_):
            raise OSError(18, "Invalid cross-device link")
        return vrai_rename(s_, d_, *k)
    os.rename = rename_exdev
    F.appels.clear()
    code, out = lancer("--appliquer", "--lot", "exdev")
    os.rename = vrai_rename
    verifier("anciens voisins sur un autre disque : arrêt avant tout appel à Sonarr (code %d), aucun témoin laissé" % code,
             code == 1 and "rien n'a été demandé" in out and not posts() and F.ep(1)["episodeFileId"] == a
             and not [n for n in os.listdir(hote(SERIE + "/Season 01")) if n.startswith(".rattachement-essai")]
             and not os.path.exists(DISQUE + "/tv/_rattachement-anciens-voisins"))

    # 16. écriture d'un journal : fsync du fichier et du dossier
    vus = []
    vrai_fsync = os.fsync
    os.fsync = lambda fd: (vus.append(fd), vrai_fsync(fd))[1]
    M.sauver(T + "/etat/essai-fsync.json", {"a": 1})
    os.fsync = vrai_fsync
    verifier("sauver : fsync du fichier puis du dossier, aucun .tmp laissé",
             len(vus) == 2 and json.load(open(T + "/etat/essai-fsync.json")) == {"a": 1} and not os.path.exists(T + "/etat/essai-fsync.json.tmp"))
finally:
    SERV.shutdown()
    shutil.rmtree(T, ignore_errors=True)

print("\n%d vérifications, %d échec(s)" % (N[0], len(ECHECS)))
sys.exit(1 if ECHECS else 0)
