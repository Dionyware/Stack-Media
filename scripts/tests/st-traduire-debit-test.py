#!/usr/bin/env python3
"""st-debit-20261229 : passages de JOUR de la traduction locale et ménage des fichiers anglais extraits (« <vidéo>.en.ass »).

HORS LIGNE : faux Bazarr et faux Lingarr (deux petits serveurs HTTP sur 127.0.0.1, ports libres), disque, corbeille, journal et état dans
un dossier temporaire ; relais, box et ntfy remplacés. Aucune traduction réelle, rien n'est lu ni écrit dans la bibliothèque.
Vérifie :
  A. passage de jour (--hors-nuit --jour) : fenêtre 08:00 -> 17:30, plafond borné (4, 6 au plus), un film au plus, arrêt si la box lit ou
     si la station travaille, mémoire de la nuit (derniere_nuit) JAMAIS écrite, échecs gardés à part et dits par le bilan, essai rendu
     quand la station coupe la traduction ; le contrôle du matin voit aussi une traduction faite la veille à 10:05 ;
  B. fichier extrait par Bazarr : noté au moment de l'extraction, supprimé par le bilan une fois la traduction contrôlée bonne ; jamais
     un fichier présent avant la demande, jamais une source externe, jamais un fichier modifié depuis, rien en simulation ;
  C. --menage-residus : résidus reconnus par le journal (fichier écrit pendant la traduction notée), pas par leur nom ; simulation sans
     effet ; --appliquer déplace vers la corbeille du même disque (rien n'est supprimé) ; --retour remet en place.
Lancer : python3 -I scripts/tests/st-traduire-debit-test.py   (code 0 = tout vert)"""
import contextlib, datetime, http.server, importlib.util, io, json, os, shutil, sys, tempfile, threading, time, urllib.parse, urllib.request

# ST_TRADUIRE_JUSQUA : heure limite de nuit lue À L'IMPORT du script ; héritée du lanceur, elle changerait le passage de nuit de l'essai
for _v in ("NOTIFS_POLITIQUE", "NTFY_ESSAI", "NTFY_SIMULER", "ST_TRADUIRE_JUSQUA"):
    os.environ.pop(_v, None)
TMP = tempfile.mkdtemp(prefix="st-debit-")
os.environ["ST_TRADUIRE_ETAT"] = TMP + "/etat"
os.environ["ST_TRADUIRE_CALAGE"] = TMP + "/calage-absent.json"
ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ICI)
sp = importlib.util.spec_from_file_location("st", os.path.join(ICI, "st-traduire-nuit.py"))
st = importlib.util.module_from_spec(sp); sp.loader.exec_module(st)
ok = ko = 0


def verif(nom, c, detail=""):
    global ok, ko
    ok, ko = (ok + 1, ko) if c else (ok, ko + 1)
    print(("ok    " if c else "ÉCHEC ") + nom + ("" if c else "   %s" % (str(detail)[:500],)), flush=True)


def muet(f, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()) as s, contextlib.redirect_stderr(io.StringIO()):
        r = f(*a, **k)
    return r, s.getvalue()


# ------------------------------------------------------------------------------------------------ faux disque, faux Lingarr, faux Bazarr
DISQUE = TMP + "/trident"
SERIE_H, SERIE_C = DISQUE + "/Séries/Série Fictive/Season 01", "/data/trident/series/Série Fictive/Season 01"
os.makedirs(SERIE_H)
st.HOTE_VERS_CONTENEUR = ((DISQUE + "/Séries", "/data/trident/series"),)
st.CORBEILLES = [(DISQUE, DISQUE + "/.corbeille-doublons")]
st.SONDE_S = 0.01
st.BILAN_TIMER = TMP + "/bilan.timer"
open(st.BILAN_TIMER, "w").close()
NTFY = []
st.lc.ntfy = lambda titre, msg, **k: NTFY.append((titre, msg)) or True
st.signaler_langue = lambda f: (False, [])
st.cle_bazarr = lambda: "cle-d-essai"
ANGLAIS = ["Where are you going tonight?", "I don't know what you want from me.", "We have to get out of here right now.",
           "That's not what I was thinking about.", "Thank you for coming here with me.", "Let's go, they are waiting for us."]
FRANCAIS = {a: f for a, f in zip(ANGLAIS, ["Où vas-tu ce soir ?", "Je ne sais pas ce que tu veux de moi.", "Il faut sortir d'ici tout de suite.",
                                           "Ce n'est pas à ça que je pensais.", "Merci d'être venu ici avec moi.", "Allons-y, ils nous attendent."])}


def srt(lignes, marque=False):
    blocs = ["0\n00:00:00,000 --> 00:00:00,001\n# %s #" % st.MARQUE] if marque else []
    for i, l in enumerate(lignes):
        blocs.append("%d\n00:00:%02d,000 --> 00:00:%02d,500\n%s" % (i + 1, 2 * i + 1, 2 * i + 2, l))
    return "\n\n".join(blocs) + "\n"


APPELS_LINGARR = []


class FauxLingarr(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        lignes = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["lignes"]
        APPELS_LINGARR.append(len(lignes))
        b = json.dumps({"lignes": [FRANCAIS[l] for l in lignes]}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)


VIDEOS, TRAVAUX, PANNES, SUPPRIMES = {}, [], set(), []   # (type, id) -> chemin conteneur ; travaux de Bazarr ; ids en panne ; DELETE reçus


class FauxBazarr(http.server.BaseHTTPRequestHandler):
    """Bazarr 1.6 vu par st-traduire-nuit.py : PATCH /api/subtitles crée un travail ; piste intégrée : il s'appelle « Extracted
    <vidéo>.en.ass » tant que la traduction dure (le fichier est écrit à côté de la vidéo et y RESTE), puis « Translated … using Lingarr »."""
    def log_message(self, *a):
        pass

    def repondre(self, code, corps=None):
        b = json.dumps(corps).encode() if corps is not None else b""
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def champs(self):
        return {k: v[0] for k, v in urllib.parse.parse_qs(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()).items()}

    def do_GET(self):
        if self.path.startswith("/api/system/jobs"):
            for j in TRAVAUX:
                avancer(j)
            return self.repondre(200, {"data": [{k: j[k] for k in ("job_id", "job_name", "status", "progress_message")} for j in TRAVAUX]})
        if self.path.startswith("/api/episodes"):
            return self.repondre(200, {"data": [{"sonarrSeriesId": 1}]})
        return self.repondre(404, {})

    def do_PATCH(self):
        c = self.champs()
        TRAVAUX.append({"job_id": len(TRAVAUX) + 1, "status": "running", "progress_message": "", "etape": 0, "champs": c,
                        "job_name": "Extracting and translating from en to fr" if "subtitles_id" in c else "Translating from en to fr using Lingarr"})
        return self.repondre(204)

    def do_DELETE(self):
        c = self.champs()
        SUPPRIMES.append(c["path"])
        os.unlink(st.vers_hote(c["path"]))
        return self.repondre(204)


def avancer(j):
    if j["status"] != "running":
        return
    c = j["champs"]
    video = VIDEOS[(c["type"], c["id"])]
    base = os.path.splitext(video)[0]
    j["etape"] += 1
    if j["etape"] == 1 and "subtitles_id" in c:       # extraction de la piste intégrée : fichier posé à côté de la vidéo
        with open(st.vers_hote(base + ".en.ass"), "w", encoding="utf-8") as f:
            f.write("[Script Info]\n; extrait par le faux Bazarr\n[Events]\n" + "".join("Dialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,%s\n" % l for l in ANGLAIS))
        j["job_name"] = "Extracted %s.en.ass" % base
        return
    if j["etape"] < 2:
        return
    if c["id"] in PANNES:
        j.update(status="failed", progress_message="Lingarr : station occupée", job_name="Translated from en to fr using Lingarr")
        return
    r = urllib.request.Request(LINGARR, data=json.dumps({"lignes": ANGLAIS}).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=10) as rep:
        fr = json.loads(rep.read())["lignes"]
    with open(st.vers_hote(base + ".fr.srt"), "w", encoding="utf-8") as f:
        f.write(srt(fr, marque=True))
    j.update(status="completed", job_name="Translated from en to fr using Lingarr")


def serveur(classe):
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), classe)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d" % s.server_address[1]


LINGARR = serveur(FauxLingarr) + "/traduire"
st.BAZARR = serveur(FauxBazarr)
st.lire_source = lambda f: srt(ANGLAIS)             # la source anglaise relue par le bilan (la vraie fonction passe par docker)


def episode(n, integre=True):
    """Fausse vidéo n + candidat tel que le passage le donne à traduire()."""
    video = "%s/Série Fictive - S01E%02d.mkv" % (SERIE_C, n)
    open(st.vers_hote(video), "wb").close()
    VIDEOS[("episode", str(n))] = video
    c = {"type": "episode", "id": n, "cle": "e%d" % n, "titre": "Série Fictive 1x%d" % n, "chemin": video, "raison": "essai", "palier": 2}
    if integre:
        c.update(champs={"subtitles_id": str(100 + n)}, source="intégré piste 3 (ass)", source_hote=None)
    else:
        ext = os.path.splitext(st.vers_hote(video))[0] + ".en.srt"
        with open(ext, "w", encoding="utf-8") as f:
            f.write(srt(ANGLAIS))
        c.update(champs={"path": os.path.splitext(video)[0] + ".en.srt"}, source="externe", source_hote=ext)
    return c


def h(c, suffixe):
    return os.path.splitext(st.vers_hote(c["chemin"]))[0] + suffixe


def fait(etat, c):
    return next((f for f in etat["faits"] if f["cle"] == c["cle"]), {})


# ================================================================================================ A. passage de jour
def a(hh, mm):
    return datetime.datetime(2026, 12, 29, hh, mm).timestamp()


verif("fenêtre de jour : 07:59 non, 08:00 oui, 17:29 oui, 17:30 non, 01:30 non",
      [st.de_jour(a(7, 59)), st.de_jour(a(8, 0)), st.de_jour(a(17, 29)), st.de_jour(a(17, 30)), st.de_jour(a(1, 30))] == [False, True, True, False, False])
verif("plafond de jour borné : 4 par défaut, 6 au plus, un film", (st.N_JOUR, st.N_JOUR_MAX, st.FILMS_MAX_JOUR) == (4, 6, 1) and st.N_JOUR_MAX < st.N_RAPIDE)

vrais = {k: getattr(st, k) for k in ("Bazarr", "station_libre", "lecture_en_cours", "source_anglaise", "traduire", "candidats", "passage", "de_jour", "de_nuit")}
st.Bazarr = lambda: None
STATION, LECTURE, RESULTAT, PRIS = [(True, "")], [(False, "aucune lecture")], {}, []
st.station_libre = lambda: STATION[min(len(PRIS), len(STATION) - 1)]
st.lecture_en_cours = lambda: LECTURE[0]
st.source_anglaise = lambda subs, chemin: ({}, "s", None)


def faux_traduire(bz, c, etat):
    PRIS.append(c["titre"])
    t = etat["tentatives"].setdefault(c["cle"], {"essais": 0})
    t["essais"] += 1; t["dernier"] = int(time.time())
    st.sauver(etat)
    return RESULTAT.get(c["titre"], "ok")


st.traduire = faux_traduire
FILE = [{"titre": "Film Un (film)", "cle": "m1", "chemin": "/f1", "subs": 1, "type": "movie", "palier": 1, "raison": "essai"},
        {"titre": "Film Deux (film)", "cle": "m2", "chemin": "/f2", "subs": 1, "type": "movie", "palier": 1, "raison": "essai"}] + [
        {"titre": "Épisode %d" % i, "cle": "e%d" % i, "chemin": "/e%d" % i, "subs": 1, "type": "episode", "palier": 2, "raison": "essai"} for i in range(1, 10)]
st.candidats = lambda bz, etat, m: ([dict(c) for c in FILE], [])
NUIT = {"quand": int(time.time()) - 8 * 3600, "echecs": ["Série Fictive 3x07"], "arret": "station occupée", "signale": True}


def depart(**plus):
    PRIS.clear(); RESULTAT.clear(); STATION[:] = [(True, "")]; LECTURE[:] = [(False, "aucune lecture")]
    st.sauver(dict({"tentatives": {}, "faits": [], "derniere_nuit": dict(NUIT)}, **plus))


# hors fenêtre : rien
depart(); st.de_jour = lambda *x: False; st.de_nuit = lambda *x: False
muet(st.passage, 4, True, True)
verif("passage de jour hors de 08:00 -> 17:30 : rien n'est pris, état intact", PRIS == [] and st.charger() == {"tentatives": {}, "faits": [], "derniere_nuit": NUIT})
# dans la fenêtre : 4 au plus, un film au plus, mémoire de la nuit intacte
depart(); st.de_jour = lambda *x: True
muet(st.passage, 4, True, True)
e = st.charger()
verif("passage de jour : 4 traductions au plus", len(PRIS) == 4, PRIS)
verif("passage de jour : un film au plus, les épisodes continuent", PRIS == ["Film Un (film)", "Épisode 1", "Épisode 2", "Épisode 3"], PRIS)
verif("passage de jour : mémoire de la nuit (derniere_nuit) inchangée", e.get("derniere_nuit") == NUIT, e.get("derniere_nuit"))
verif("passage de jour : sa propre mémoire, à part", len(e.get("jour") or []) == 1 and e["jour"][0]["faits"] == 4 and e["jour"][0]["echecs"] == [], e.get("jour"))
verif("passage de jour : le rythme de la nuit ne bouge pas (échec de la nuit toujours lu)", st.rythme(e, time.time())[0] == st.N_DEFAUT)
# box qui lit, station au travail : rien
depart(); LECTURE[:] = [(True, "lecture en cours")]
muet(st.passage, 4, True, True)
verif("passage de jour : lecture sur la box = rien n'est pris", PRIS == [] and "jour" not in st.charger())
depart(); LECTURE[:] = [(False, "box en pause d'absence")]
muet(st.passage, 4, True, True)
verif("passage de jour : box en pause d'absence = il travaille", len(PRIS) == 4)
depart(); STATION[:] = [(False, "un autre modèle est chargé")]
muet(st.passage, 4, True, True)
verif("passage de jour : station au travail (relais : autre modèle, GPU occupé) = rien n'est pris", PRIS == [])
depart(); STATION[:] = [(True, ""), (True, ""), (False, "GPU occupé")]
muet(st.passage, 4, True, True)
verif("passage de jour : la station se met au travail en cours de route = arrêt après l'élément en cours", len(PRIS) == 2, PRIS)
# échec de jour : gardé à part, jamais dans derniere_nuit
depart(); RESULTAT["Épisode 1"] = "echec"
muet(st.passage, 4, True, True)
e = st.charger()
verif("échec de jour : mémoire de la nuit inchangée", e.get("derniere_nuit") == NUIT)
verif("échec de jour : noté dans la mémoire de jour, les suivants continuent", e["jour"][-1]["echecs"] == ["Épisode 1"] and len(PRIS) == 5, (e.get("jour"), PRIS))
verif("échec de jour : l'essai compte", e["tentatives"]["e1"]["essais"] == 1 and not e["tentatives"]["e1"].get("relancer"))
# traduction coupée par le travail de la station : essai rendu
depart(); RESULTAT["Film Un (film)"] = "echec"; STATION[:] = [(True, ""), (False, "un autre modèle est chargé")]
muet(st.passage, 4, True, True)
e = st.charger()
t = e["tentatives"]["m1"]
verif("coupure par la station : essai rendu, reprise permise au passage suivant", t["essais"] == 0 and t.get("relancer") is True and "coupé" in t.get("resultat", ""), t)
verif("coupure par la station : pas un échec, passage arrêté", e["jour"][-1]["echecs"] == [] and e["jour"][-1]["coupes"] == ["Film Un (film)"] and len(PRIS) == 1, e["jour"])
verif("coupure par la station : mémoire de la nuit inchangée", e.get("derniere_nuit") == NUIT)
depart(); RESULTAT["Film Un (film)"] = "echec"; STATION[:] = [(True, ""), (False, st.EN_COURS)]
muet(st.passage, 4, True, True)
e = st.charger()
verif("échec alors que notre traduction tient encore le relais : c'est un échec, essai compté", e["jour"][-1]["echecs"] == ["Film Un (film)"] and e["tentatives"]["m1"]["essais"] == 1, e)
# la mémoire de jour reste bornée
depart(jour=[{"quand": i, "echecs": []} for i in range(30)])
muet(st.passage, 1, True, True)
verif("mémoire de jour bornée (%d passages)" % st.JOUR_MEMOIRE, len(st.charger()["jour"]) == st.JOUR_MEMOIRE)
# le passage de nuit et l'essai à la main ne changent pas
# Heure FIXÉE pour le passage de nuit : passage() relit l'horloge avant chaque élément (avant_fin, limite_passee, et film_refuse à travers
# elles). Sans cela l'essai n'était vert que lancé entre 00:00 et 02:15 (heure limite 02:30, aucun film dans le quart d'heure d'avant) :
# rouge tout le reste de la journée, avec une liste vide. Même procédé que st-traduire-budget-test.py.
_avant_fin, _limite_passee = st.avant_fin, st.limite_passee
HORLOGE = [a(1, 30)]
st.avant_fin = lambda m=None, marge=None: _avant_fin(m or HORLOGE[0], marge)
st.limite_passee = lambda m=None, marge=0: _limite_passee(m or HORLOGE[0], marge)
verif("heure limite de nuit : celle du script (02:30), pas celle du lanceur", st.limite_texte() == st.HEURE_LIMITE == "02:30" and st.FILMS_MAX_NUIT == 2, st.limite_texte())
depart(); st.de_nuit = lambda *x: True
muet(st.passage, 2, False)
e = st.charger()
verif("passage de nuit : écrit toujours derniere_nuit, pas la mémoire de jour", e["derniere_nuit"]["echecs"] == [] and e["derniere_nuit"]["quand"] != NUIT["quand"] and "jour" not in e, e)
verif("passage de nuit : 2 films permis comme avant", PRIS == ["Film Un (film)", "Film Deux (film)"], PRIS)
depart()
muet(st.passage, 4, False)
verif("passage de nuit (01:30) : 2 films au plus, les épisodes continuent", PRIS == ["Film Un (film)", "Film Deux (film)", "Épisode 1", "Épisode 2"], PRIS)
depart(); HORLOGE[0] = a(2, 20)
muet(st.passage, 2, False)
verif("passage de nuit (02:20) : plus de film dans le quart d'heure avant l'heure limite, épisodes pris", PRIS == ["Épisode 1", "Épisode 2"], PRIS)
depart(); HORLOGE[0] = a(2, 40)
muet(st.passage, 2, False)
verif("passage de nuit (02:40) : heure limite passée, rien n'est pris", PRIS == [] and "heure limite" in st.charger()["derniere_nuit"].get("arret", ""), st.charger().get("derniere_nuit"))
st.avant_fin, st.limite_passee = _avant_fin, _limite_passee
depart(); st.de_nuit = lambda *x: False
muet(st.passage, 2, True)
verif("essai à la main (--hors-nuit seul) : ni derniere_nuit ni mémoire de jour", st.charger() == {"tentatives": st.charger()["tentatives"], "faits": [], "derniere_nuit": NUIT})
# ligne de commande
RECU = []
st.passage = lambda *x: RECU.append(x) or 0
st.main(["--appliquer", "--hors-nuit", "--jour", "--n", "4"]); st.main(["--appliquer", "--hors-nuit", "--jour"])
st.main(["--appliquer", "--hors-nuit", "--jour", "--n", "20"]); st.main(["--appliquer"]); st.main(["--appliquer", "--hors-nuit", "--n", "1"])
verif("ligne de commande : --jour = 4 par défaut, 6 au plus ; nuit et essai à la main inchangés",
      RECU == [(4, True, True), (4, True, True), (6, True, True), (None, False), (1, True)], RECU)
for k in ("passage", "traduire", "candidats", "source_anglaise", "de_jour", "de_nuit"):
    setattr(st, k, vrais[k])
# bilan du matin : échecs de jour dits une fois, traduction de la veille 10:05 contrôlée
maintenant = time.time()
st.Bazarr = vrais["Bazarr"]
c_veille = episode(40)
with open(h(c_veille, ".fr.srt"), "w", encoding="utf-8") as f:
    f.write(srt(list(FRANCAIS.values()), marque=True))
st.sauver({"tentatives": {}, "derniere_nuit": dict(NUIT),
           "faits": [{"cle": "e40", "titre": "Série Fictive 1x40", "fichier": h(c_veille, ".fr.srt"), "quand": int(maintenant - 21 * 3600), "type": "episode",
                      "id": 40, "video": c_veille["chemin"], "source": "intégré piste 3 (ass)", "source_hote": None}],
           "jour": [{"quand": int(maintenant - 19 * 3600), "faits": 1, "echecs": ["Épisode 7"], "arret": "deux échecs"}]})
NTFY.clear()
muet(st.bilan, True)
e = st.charger()
verif("bilan : une traduction de jour de la veille (21 h) est contrôlée", e["faits"][0].get("controle") == "ok", e["faits"][0])
verif("bilan : échec de jour dit dans la notification du matin", len(NTFY) == 1 and "Pas traduits de jour" in NTFY[0][1] and "Épisode 7" in NTFY[0][1], NTFY)
verif("bilan : échec de la nuit déjà signalé, pas redit ; mémoire de la nuit intacte", "Série Fictive 3x07" not in NTFY[0][1] and e["derniere_nuit"] == NUIT)
NTFY.clear()
muet(st.bilan, True)
verif("bilan suivant : l'échec de jour n'est pas redit", NTFY == [] and st.charger()["jour"][0].get("signale") is True, NTFY)

# ================================================================================================ B. fichier extrait par Bazarr
st.station_libre = lambda: (True, "")
bz = st.Bazarr()
etat = {"tentatives": {}, "faits": []}
# 1. piste intégrée, rien à côté de la vidéo avant
c1 = episode(1)
r, _ = muet(st.traduire, bz, c1, etat)
f1 = fait(st.charger(), c1)
verif("intégré : traduit par le faux Bazarr et le faux Lingarr", r == "ok" and os.path.exists(h(c1, ".fr.srt")) and APPELS_LINGARR == [len(ANGLAIS)], (r, APPELS_LINGARR))
verif("intégré : fichier extrait noté au moment de l'extraction (chemin et empreinte)",
      (f1.get("extrait") or {}).get("chemin") == h(c1, ".en.ass") and f1["extrait"].get("empreinte") == st.empreinte(h(c1, ".en.ass")), f1.get("extrait"))
verif("intégré : rien n'est supprimé avant le contrôle", os.path.exists(h(c1, ".en.ass")))
# 2. piste intégrée, un .en.ass était DÉJÀ là (Bazarr le réécrit) : jamais le nôtre
c2 = episode(2)
with open(h(c2, ".en.ass"), "w", encoding="utf-8") as f:
    f.write("[Script Info]\n; sous-titre anglais posé par quelqu'un d'autre\n")
os.utime(h(c2, ".en.ass"), (time.time() - 86400, time.time() - 86400))
r, _ = muet(st.traduire, bz, c2, etat)
verif("intégré avec un .en.ass préexistant : traduit, mais aucun fichier noté", r == "ok" and "extrait" not in fait(st.charger(), c2), fait(st.charger(), c2))
# 3. source externe : rien à noter
c3 = episode(3, integre=False)
r, _ = muet(st.traduire, bz, c3, etat)
verif("source externe .en.srt : traduit, aucun fichier noté", r == "ok" and "extrait" not in fait(st.charger(), c3))
# 4. échec puis nouvel essai : notre extrait de l'essai raté est reconnu
c4 = episode(4); PANNES.add("4")
r, _ = muet(st.traduire, bz, c4, etat)
t4 = st.charger()["tentatives"]["e4"]
verif("échec de traduction : extrait noté dans la tentative, fichier gardé", r == "echec" and (t4.get("extrait") or {}).get("chemin") == h(c4, ".en.ass") and os.path.exists(h(c4, ".en.ass")), t4)
PANNES.clear()
r, _ = muet(st.traduire, bz, c4, etat)
f4 = fait(st.charger(), c4)
verif("nouvel essai réussi : l'extrait de l'essai raté est reconnu comme le nôtre", r == "ok" and (f4.get("extrait") or {}).get("chemin") == h(c4, ".en.ass")
      and "extrait" not in st.charger()["tentatives"]["e4"], f4)
# 5. extrait modifié après coup : gardé
c5 = episode(5)
muet(st.traduire, bz, c5, etat)
with open(h(c5, ".en.ass"), "a", encoding="utf-8") as f:
    f.write("; retouché à la main\n")
# 6. traduction ratée au contrôle : rien n'est supprimé, l'extrait suit la tentative
c6 = episode(6)
muet(st.traduire, bz, c6, etat)
with open(h(c6, ".fr.srt"), "w", encoding="utf-8") as f:
    f.write(srt(ANGLAIS, marque=True))               # restée en anglais
# 7. Bazarr n'annonce pas le même fichier que celui trouvé : rien n'est noté
verif("fichier annoncé par Bazarr différent du fichier trouvé : rien n'est noté",
      st.extrait_du_passage(c1, {}, 0, {"extrait": os.path.splitext(c1["chemin"])[0] + ".en.ssa"}, {}) is None
      and st.extrait_du_passage(c1, {}, 0, {"extrait": os.path.splitext(c1["chemin"])[0] + ".en.ass"}, {})["chemin"] == h(c1, ".en.ass")
      and st.extrait_du_passage(c1, {}, time.time() + 60, {}, {}) is None)
# bilan en simulation : rien ne bouge
_, sortie = muet(st.bilan, False)
verif("bilan en simulation : aucun extrait supprimé, il est annoncé", all(os.path.exists(h(c, ".en.ass")) for c in (c1, c2, c4, c5, c6)) and "à supprimer (simulation" in sortie, sortie)
verif("bilan en simulation : état inchangé", all(f.get("controle") is None for f in st.charger()["faits"]))
# bilan réel
NTFY.clear()
_, sortie = muet(st.bilan, True)
e = st.charger()
verif("bilan : traductions 1 à 5 contrôlées bonnes, la 6 retirée par Bazarr", [fait(e, c).get("controle") for c in (c1, c2, c3, c4, c5, c6)] == ["ok"] * 5 + ["rate"]
      and SUPPRIMES == [os.path.splitext(c6["chemin"])[0] + ".fr.srt"], ([fait(e, c).get("controle") for c in (c1, c2, c3, c4, c5, c6)], SUPPRIMES))
verif("bilan : extrait de la traduction contrôlée bonne supprimé", not os.path.exists(h(c1, ".en.ass")) and fait(e, c1)["extrait"].get("retire"))
verif("bilan : la traduction française et la vidéo restent", os.path.exists(h(c1, ".fr.srt")) and os.path.exists(st.vers_hote(c1["chemin"])))
verif("bilan : .en.ass préexistant jamais supprimé", os.path.exists(h(c2, ".en.ass")))
verif("bilan : source externe .en.srt jamais supprimée", os.path.exists(h(c3, ".en.srt")))
verif("bilan : extrait reconnu au second essai supprimé", not os.path.exists(h(c4, ".en.ass")))
verif("bilan : extrait modifié depuis l'extraction gardé", os.path.exists(h(c5, ".en.ass")) and not fait(e, c5)["extrait"].get("retire") and "modifié depuis" in sortie)
verif("bilan : traduction ratée, extrait gardé et passé à la tentative suivante", os.path.exists(h(c6, ".en.ass"))
      and (e["tentatives"]["e6"].get("extrait") or {}).get("chemin") == h(c6, ".en.ass") and e["tentatives"]["e6"].get("relancer") is True, e["tentatives"]["e6"])
r, _ = muet(st.traduire, bz, c6, e)
verif("traduction ratée puis refaite : son extrait est de nouveau noté", r == "ok" and (st.charger()["faits"][-1].get("extrait") or {}).get("chemin") == h(c6, ".en.ass"))
verif("aucun autre fichier touché dans le dossier (vidéos toutes là)", sum(n.endswith(".mkv") for n in os.listdir(SERIE_H)) == 7, sorted(os.listdir(SERIE_H)))

# ================================================================================================ C. --menage-residus
def horo(t):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))


def residu(n, ecart_s, controle="ok", francais=True):
    """Vidéo n avec un .en.ass écrit `ecart_s` secondes après le début de sa traduction notée au journal (T0 + 600 n)."""
    c = episode(n)
    debut = T0 + 600 * n
    with open(h(c, ".en.ass"), "w", encoding="utf-8") as f:
        f.write("[Script Info]\n")
    os.utime(h(c, ".en.ass"), (debut + ecart_s, debut + ecart_s))
    if francais:
        with open(h(c, ".fr.srt"), "w", encoding="utf-8") as f:
            f.write(srt(list(FRANCAIS.values()), marque=True))
    return c, {"cle": c["cle"], "titre": c["titre"], "fichier": h(c, ".fr.srt"), "quand": int(debut + 200), "type": "episode", "id": n,
               "video": c["chemin"], "source": "intégré piste 3 (ass)", "source_hote": None, "controle": controle}, [
        "%s %s (reste, animé japonais, source intégré piste 3 (ass))" % (horo(debut), c["titre"]),
        "%s   %s : TRADUIT en 3.3 min, 6 répliques -> x.fr.srt" % (horo(debut + 200), c["titre"])]


T0 = int(time.time()) - 86400
shutil.rmtree(os.environ["ST_TRADUIRE_ETAT"])
ca, fa, ja = residu(11, 1)                               # écrit 1 s après le début : résidu, traduction contrôlée bonne
cb, fb, jb = residu(12, -3600)                           # .en.ass plus ancien que la traduction : pas le nôtre
cc, fc, jc = residu(13, 1, controle=None)                # résidu, mais traduction pas encore contrôlée : gardé
cd, fd, jd = residu(14, 1)                               # résidu d'une traduction que le journal ne connaît pas : pas listé
ce, fe, je = residu(15, 1, francais=False)               # résidu, mais la traduction française n'est plus là : gardé
cf, ff, jf = residu(16, 100)                             # ancien format du journal (sans palier), ligne ÉCHEC, traduction rattrapée ensuite
jf = ["%s %s (animé japonais, source intégré piste 3 (ass))" % (horo(T0 + 9600), cf["titre"]),
      "%s   %s : ÉCHEC (introuvable : aucun travail Lingarr dans la file de Bazarr) après 2.0 min" % (horo(T0 + 9600 + 120), cf["titre"])]
os.makedirs(os.environ["ST_TRADUIRE_ETAT"])
with open(st.JOURNAL, "w", encoding="utf-8") as f:
    f.write("\n".join(["%s début : au plus 6 traduction(s), arrêt à 07:00" % horo(T0)] + ja + jb + jc + je + jf
                      + ["%s Autre Série 1x1 (reste, VO anglaise, source externe a.en.srt)" % horo(T0 + 20000), "%s fin : 5 traduit(s), 0 échec(s)" % horo(T0 + 20001)]) + "\n")
st.sauver({"tentatives": {}, "faits": [fa, fb, fc, fd, fe, ff]})
ext = st.extractions_du_journal(open(st.JOURNAL, encoding="utf-8"))
verif("journal : 5 traductions de piste intégrée relevées, avec début et fin", len(ext) == 5 and ext[0][0] == ca["titre"] and ext[0][3] - ext[0][2] == 200
      and ext[-1][3] - ext[-1][2] == 120, ext)
avant = sorted(os.listdir(SERIE_H))
journal_avant = open(st.JOURNAL, encoding="utf-8").read()
code, sortie = muet(st.main, ["--menage-residus"])
verif("--menage-residus sans autre argument : simulation, code 0", code == 0 and sortie.startswith("SIMULATION"), sortie[:200])
verif("simulation : rien ne bouge, ni fichier, ni journal, ni corbeille", sorted(os.listdir(SERIE_H)) == avant and open(st.JOURNAL, encoding="utf-8").read() == journal_avant
      and not os.path.exists(DISQUE + "/.corbeille-doublons") and not os.path.exists(st.MENAGE))
liste = {os.path.basename(r["chemin"]): r for r in st.residus(st.charger(), open(st.JOURNAL, encoding="utf-8").readlines())}
verif("résidus reconnus par le journal : 11, 13, 15 et 16 ; pas le 12 (fichier plus ancien) ni le 14 (absent du journal)",
      sorted(liste) == sorted(os.path.basename(h(c, ".en.ass")) for c in (ca, cc, ce, cf)), sorted(liste))
verif("à retirer : seulement ceux dont la traduction est en place et contrôlée bonne (11, 16)",
      sorted(n for n, r in liste.items() if r["retirer"]) == sorted(os.path.basename(h(c, ".en.ass")) for c in (ca, cf)), liste)
code, sortie = muet(st.main, ["--menage-residus", "--appliquer"])
lots = os.listdir(DISQUE + "/.corbeille-doublons") if os.path.isdir(DISQUE + "/.corbeille-doublons") else []
dans = lambda c: os.path.join(DISQUE, ".corbeille-doublons", lots[0], "Séries/Série Fictive/Season 01", os.path.basename(h(c, ".en.ass")))
verif("--appliquer : un lot horodaté dans la corbeille du même disque", code == 0 and len(lots) == 1 and len(lots[0]) == 15 and lots[0][8] == "-", lots)
verif("--appliquer : 11 et 16 DÉPLACÉS (chemin relatif gardé), pas supprimés", all(os.path.isfile(dans(c)) and not os.path.exists(h(c, ".en.ass")) for c in (ca, cf)))
verif("--appliquer : 12, 13, 14, 15 laissés en place", all(os.path.exists(h(c, ".en.ass")) for c in (cb, cc, cd, ce)))
verif("--appliquer : vidéos et traductions françaises intactes", all(os.path.exists(st.vers_hote(c["chemin"])) for c in (ca, cb, cc, cd, ce, cf)) and os.path.exists(h(ca, ".fr.srt")))
verif("--appliquer : déplacements écrits au journal et gardés pour le retour", "ménage des résidus" in open(st.JOURNAL, encoding="utf-8").read() and len(json.load(open(st.MENAGE))) == 2)
code, sortie = muet(st.main, ["--menage-residus", "--appliquer"])
verif("--appliquer une seconde fois : plus rien à déplacer", "0 fichier(s) déplacé(s)" in sortie, sortie[-200:])
code, sortie = muet(st.main, ["--menage-residus", "--retour"])
verif("--retour : les deux fichiers reviennent à leur place", code == 0 and all(os.path.exists(h(c, ".en.ass")) and not os.path.exists(dans(c)) for c in (ca, cf)), sortie)
verif("hors du disque à corbeille : rien n'est proposé", st.corbeille_de("/ailleurs/x.en.ass", "20261229-000000") is None
      and st.corbeille_de(DISQUE + "/.corbeille-doublons/x.en.ass", "20261229-000000") is None)

shutil.rmtree(TMP, ignore_errors=True)
print("st-traduire-debit : %d ok, %d échec(s)" % (ok, ko))
sys.exit(1 if ko else 0)
