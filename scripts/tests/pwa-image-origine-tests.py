#!/usr/bin/env python3
"""Vague 3, lot 3 (26/12) : format d'image d'origine des animés sur la fiche d'une série (serie.py + serie.js).
Règle de jmorin du 25/12 : « la vraie image 4:3 », l'œuvre telle qu'elle a été produite. En mots, sans pastille ni bouton de recherche.
Essai HORS LIGNE sur un dossier temporaire ; aucune requête, aucune donnée réelle.
Usage : python3 -I pwa-image-origine-tests.py [DOSSIER_APP]"""
import json, os, re, shutil, subprocess, sys, tempfile, types

A = [a for a in sys.argv[1:] if not a.startswith("--")]
RACINE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
APP = os.path.abspath(A[0] if A else os.environ.get("PWA_COPIE") or os.path.join(RACINE, "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:400]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


D = tempfile.mkdtemp(prefix="pwa-image-origine-")
os.environ.update(DEMANDES_ETAT=D + "/etat.db", SERIES_RELEVE=D + "/releve.json", IMAGE_ORIGINE_ETAT=D + "/etat-io.json",
                  ANIMES_FORMAT_ORIGINE=D + "/formats.json", FONCTIONS_DOSSIER=D + "/fonctions")
os.makedirs(D + "/fonctions/fiches")
sys.path.insert(0, APP)
sys.dont_write_bytecode = True
T = [1_700_000_000]


def ecrire(ch, d, brut=False):
    with open(ch, "w", encoding="utf-8") as h:
        h.write(d if brut else json.dumps(d))
    T[0] += 10
    os.utime(ch, (T[0], T[0]))


SRC = "Wikipédia (en), saison 3 : première saison produite en 16:9"
EP = lambda e: {"e": e, "etat": "au_niveau", "image": "480p TV", "image_mesuree": True, "langues": ["jpn"], "taille_go": 0.1}
SA = lambda n, nb: {"saison": n, "nb": nb, "image": "480p TV", "langues": ["jpn"], "episodes": [EP(i + 1) for i in range(nb)]}
REL = {"genere": "2026-12-26T13:44:00", "series": {
    "91": {"id": 91, "titre": "Naruto Shippuden", "saisons": [SA(1, 32), SA(2, 21), SA(3, 18)]},
    "50": {"id": 50, "titre": "À cheval", "saisons": [SA(1, 10), SA(2, 10)]},
    "60": {"id": 60, "titre": "Moderne", "saisons": [SA(1, 12)]},
    "70": {"id": 70, "titre": "Recadrée", "saisons": [SA(1, 26), SA(2, 26)]}}}
FORMATS = {"series": [
    {"sonarr_id": 91, "plages": [{"de": 1, "a": 53, "format": "4:3", "certitude": "sourcé", "source": SRC},
                                 {"de": 54, "a": 500, "format": "16:9", "certitude": "sourcé", "source": "même source"}]},
    {"sonarr_id": 50, "plages": [{"de": 1, "a": 14, "format": "4:3", "source": "S50"}, {"de": 15, "a": 99, "format": "16:9", "source": "S50b"}]},
    {"sonarr_id": 70, "plages": [{"de": 1, "a": 52, "format": "4:3", "certitude": "sourcé", "source": "S70"}]},
    {"sonarr_id": "abîmé", "plages": 3}, "abîmé"]}
IO = lambda v, o, s="src": {"verdict": v, "origine": o, "phrase": "x", "source": s, "mesure": {"w": 640, "h": 480}}
ETAT = {"date": "2026-12-25 12:31:31", "fiches": [
    {"serie": "Naruto Shippuden", "sonarr_id": 91, "saison": 1, "episode": 1, "image_origine": IO("conforme", "4:3", SRC)},
    {"serie": "Naruto Shippuden", "sonarr_id": 91, "saison": 3, "episode": 1, "image_origine": IO("conforme", "16:9")},
    {"serie": "Moderne", "sonarr_id": 60, "saison": 1, "episode": 1, "image_origine": IO("conforme", "16:9")},
    {"serie": "Recadrée", "sonarr_id": 70, "saison": 1, "episode": 1, "image_origine": IO("recadree", "4:3", "S70")},
    {"serie": "Recadrée", "sonarr_id": 70, "saison": 2, "episode": 3, "image_origine": IO("non etabli", "non établi")},
    {"serie": "abîmée", "sonarr_id": "x", "saison": 1}, 4]}

try:
    ecrire(D + "/fonctions/fiches/index.json", {"titres": []})
    import filtre_enfants as FE, serie
    sys.modules["portail"] = types.SimpleNamespace(exclu=lambda g, t, *n: False, ok_enfants=lambda g, t: True)
    sys.modules["foyer"] = types.SimpleNamespace(qui=lambda: Q[0], enfant=lambda p: p == "enfants")
    Q = ["parent"]

    class H:
        def __init__(s, chemin, enfant=False):
            s.path, s.enfant, s.rep = chemin, enfant, None

        def profil_impose(s):
            return "enfants" if s.enfant else "parent"

        def exiger_web(s):
            return True

        def envoyer(s, code, corps, *a):
            s.rep = (code, FE.filtrer(s, corps))

    def get(ch, enfant=False):
        Q[0] = "enfants" if enfant else "parent"
        h = H(ch, enfant)
        c = ch.split("?")[0]
        if not FE.garde(h, c):
            assert serie.route(h, "GET", c) is True
        return h.rep

    def fmt(r, n):
        s = next(x for x in r["saisons"] if x["n"] == n)
        return next((l for l in s.get("ft") or [] if l[0] == "Format"), None)

    # ---------------------------------------------------------------- pur
    B = serie.bornes_absolues(REL["series"]["91"]["saisons"])
    verifier("numéros absolus en cumulant les saisons", B == {1: (1, 32), 2: (33, 53), 3: (54, 71)}, B)
    verifier("saison manquante dans la suite : on s'arrête", serie.bornes_absolues([SA(1, 5), SA(3, 5)]) == {1: (1, 5)})
    verifier("saisons abîmées : jamais d'erreur", serie.bornes_absolues([None, 3, {"saison": 1}, {"saison": 0, "nb": 4}]) == {} and serie.bornes_absolues(None) == {})
    P91 = FORMATS["series"][0]["plages"]
    l = serie.format_origine({"e": 1, "io": IO("conforme", "4:3", SRC)}, P91, (1, 32))
    verifier("conforme 4:3 : « Image au format d'origine (4:3) », source à part", l == ["Format", "Image au format d'origine (4:3)", "", SRC], l)
    l = serie.format_origine({"e": 1, "io": IO("recadree", "4:3")}, P91, (1, 32))
    verifier("recadrée : dit en mots", l and l[1] == "Image recadrée : l'original est en 4:3", l)
    l = serie.format_origine({"e": 1, "io": IO("etiree", "4:3")}, P91, (1, 32))
    verifier("étirée : dit en mots", l and l[1] == "Image étirée : l'original est en 4:3", l)
    verifier("non établi : rien sur la saison", serie.format_origine({"e": 1, "io": IO("non etabli", "non établi")}, [], None) is None)
    verifier("non établi : dit dans le détail seulement", serie.format_origine({"e": 1, "io": IO("non etabli", "4:3")}, [], None, detail=True)[1] == "Format d'origine non établi")
    l = serie.format_origine(None, FORMATS["series"][1]["plages"], (11, 20))
    verifier("plage à cheval sur la saison : les deux formats, dans l'ordre", l and l[1] == "À l'origine, 4:3 puis 16:9" and l[2] == "Épisodes 1 à 4 de la saison en 4:3, la suite en 16:9" and l[3] == "S50", l)
    l = serie.format_origine(None, P91, (1, 32))
    verifier("saison pas encore mesurée : l'origine seule", l == ["Format", "À l'origine en 4:3", "Pas encore mesuré sur tes fichiers", SRC], l)
    verifier("série toute en 16:9 : rien à dire", serie.format_origine({"e": 1, "io": IO("conforme", "16:9")}, [], (1, 12)) is None)
    verifier("série qui change de format : la saison 16:9 le dit aussi", serie.format_origine({"e": 1, "io": IO("conforme", "16:9")}, P91, (54, 71))[1] == "Image au format d'origine (16:9)")
    ft = [["Image", "SD", ""], ["Son", "Stéréo", ""]]
    verifier("ligne rangée juste après « Image »", [x[0] for x in serie._avec_format(ft, ["Format", "x", "", ""])] == ["Image", "Format", "Son"] and serie._avec_format(ft, None) == ft)

    # ---------------------------------------------------------------- routes, fichiers absents puis présents
    ecrire(D + "/releve.json", REL)
    serie.CTX["dispo"] = types.SimpleNamespace(titres_arr=lambda g: [{"id": 91, "tmdbId": 1}, {"id": 50, "tmdbId": 2}, {"id": 60, "tmdbId": 3}, {"id": 70, "tmdbId": 4}])
    c, r = get("/w/serie/saisons?tmdb=1")
    verifier("fichiers absents : la fiche reste la même", c == 200 and r["ok"] and fmt(r, 1) is None, r)
    ecrire(D + "/etat-io.json", ETAT)
    ecrire(D + "/formats.json", FORMATS)
    r = get("/w/serie/saisons?tmdb=1")[1]
    verifier("Naruto Shippuden S1 : 4:3 d'origine", fmt(r, 1) == ["Format", "Image au format d'origine (4:3)", "", SRC], fmt(r, 1))
    verifier("Naruto Shippuden S2 (non mesurée) : origine 4:3", fmt(r, 2) and fmt(r, 2)[1] == "À l'origine en 4:3", fmt(r, 2))
    verifier("Naruto Shippuden S3 : 16:9 d'origine", fmt(r, 3) and fmt(r, 3)[1] == "Image au format d'origine (16:9)", fmt(r, 3))
    verifier("série moderne en 16:9 : aucune ligne", fmt(get("/w/serie/saisons?tmdb=3")[1], 1) is None)
    r = get("/w/serie/saisons?tmdb=2")[1]
    verifier("à cheval (saison 2 : épisodes 11-20, 4:3 jusqu'au 14)", fmt(r, 2) and fmt(r, 2)[2].startswith("Épisodes 1 à 4"), fmt(r, 2))
    r = get("/w/serie/saisons?tmdb=4")[1]
    verifier("recadrée : en mots, sans bouton ni action", fmt(r, 1)[1] == "Image recadrée : l'original est en 4:3" and "chercher" not in json.dumps(fmt(r, 1)).lower(), fmt(r, 1))
    verifier("non établi : rien sur la saison 2", fmt(r, 2) is None, fmt(r, 2))
    r = get("/w/serie/saisons?tmdb=1", enfant=True)[1]
    verifier("Enfants : pas de ligne « Format » sur la saison", r.get("ok") and fmt(r, 1) is None, r.get("message"))
    ep = lambda tm, s, e, enf=False: get("/w/serie/episodes?tmdb=%d&saison=%d" % (tm, s), enf)[1]["episodes"][str(e)]["ft"]
    verifier("épisode mesuré : ligne « Format » après « Image »", [x[0] for x in ep(1, 1, 1)][:2] == ["Image", "Format"] and ep(1, 1, 1)[1][1] == "Image au format d'origine (4:3)")
    verifier("épisode non mesuré : pas de ligne", "Format" not in [x[0] for x in ep(1, 1, 2)])
    verifier("Enfants : la ligne passe dans le détail de l'épisode", "Format" in [x[0] for x in ep(1, 1, 1, True)])
    verifier("non établi : dit dans le détail de l'épisode mesuré", ["Format", "Format d'origine non établi"] == ep(4, 2, 3)[1][:2], ep(4, 2, 3))
    for b in ("", "{", "[]", "3", json.dumps({"fiches": "x"}), json.dumps({"fiches": [{"sonarr_id": 91, "saison": 1, "episode": 1, "image_origine": 5}]})):
        ecrire(D + "/etat-io.json", b, True)
        ecrire(D + "/formats.json", b, True)
        c, r = get("/w/serie/saisons?tmdb=1")
        verifier("fichier abîmé %r : fiche intacte, sans ligne" % b[:30], c == 200 and r["ok"] and fmt(r, 1) is None, r)
    ecrire(D + "/etat-io.json", ETAT)
    os.remove(D + "/formats.json")
    verifier("un seul des deux fichiers : la mesure suffit", fmt(get("/w/serie/saisons?tmdb=1")[1], 1)[1] == "Image au format d'origine (4:3)")

    # ---------------------------------------------------------------- page
    sj = open(os.path.join(APP, "serie.js"), encoding="utf-8").read()
    verifier("serie.js : source derrière un (i), feuille commune", "data-se-src" in sj and 'designFeuille("se-source"' in sj and "srcBt(x)" in sj)
    verifier("serie.js : (i) touchable (44 px)", re.search(r"\.se-i\{[^}]*min-width:44px;min-height:44px", sj) is not None)
    if shutil.which("node"):
        q = subprocess.run(["node", "--check", os.path.join(APP, "serie.js")], capture_output=True, text=True)
        verifier("syntaxe de serie.js", q.returncode == 0, q.stderr[-300:])
finally:
    shutil.rmtree(D, ignore_errors=True)
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
