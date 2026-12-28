#!/usr/bin/env python3
"""26/12/2026 (demande jmorin, suite de la progression) : progression de la DEMANDE et de son suivi.
- juste après « Demander » sur une fiche (progression.js : window.progressionDemande, appelée par options.js et design.js) ;
- Plus › Demandes (demandes.js) : barre, pourcentage, temps restant par titre, détail par saison repliable ;
- rappel de l'accueil : même barre, compacte ;
- un seul appel groupé : GET /w/progression?ids=movie:N,tv:N (progression.py) ;
- temps restant : file (timeleft), sinon heure de fin annoncée, sinon débit mesuré entre deux lectures ; masqué si inconnu ou incohérent.
Essai HORS LIGNE : file simulée, aucune requête, aucune donnée réelle, rien n'est écrit hors d'un dossier temporaire.
Usage : python3 -I pwa-progression-demandes-20261226-tests.py [DOSSIER_APP]"""
import json, os, re, subprocess, sys, tempfile, types

A = [a for a in sys.argv[1:] if not a.startswith("--")]
APP = os.path.abspath(A[0] if A else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:500]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


D = tempfile.mkdtemp(prefix="pwa-prog-dem-")
F = D + "/fonctions"
os.makedirs(F + "/fiches")
os.environ.update(DEMANDES_ETAT=D + "/etat.db", FONCTIONS_DOSSIER=F)
sys.path.insert(0, APP)
sys.dont_write_bytecode = True

TECH = {"title": "Le.Film.2025.2160p.UHD.BluRay.REMUX.DV-GRPX", "downloadClient": "Decypharr", "indexer": "Torznab", "protocol": "torrent",
        "outputPath": "/data/downloads/Le.Film.mkv", "errorMessage": "Radarr: no files found are eligible for import"}
FILM = dict(TECH, id=1, movieId=10, size=10_000, sizeleft=5_800, status="downloading", trackedDownloadState="downloading", timeleft="00:11:00", downloadId="DLF")
SERIE = [dict(TECH, id=11 + i, seriesId=20, episodeId=200 + i, seasonNumber=2, size=1_000, sizeleft=390, status="downloading", trackedDownloadState="downloading",
              timeleft="00:04:00", downloadId="S2-%d" % i) for i in range(3)] + \
        [dict(TECH, id=30 + i, seriesId=20, episodeId=300 + i, seasonNumber=3, size=2_000, sizeleft=1_800, status="downloading", trackedDownloadState="downloading",
              downloadId="S3PACK") for i in range(2)]
BLOQUE = dict(TECH, id=50, movieId=12, size=100, sizeleft=0, status="completed", trackedDownloadStatus="warning", trackedDownloadState="importBlocked", downloadId="BL")
T_FILM = {"id": 10, "tmdbId": 550, "hasFile": False, "title": "Le Film"}
T_FILM2 = {"id": 11, "tmdbId": 551, "hasFile": False, "title": "Autre film"}
T_BLOQUE = {"id": 12, "tmdbId": 552, "hasFile": False, "title": "Bloqué"}
T_SERIE = {"id": 20, "tmdbId": 1396, "title": "La Série", "seasons": [{"seasonNumber": 2, "statistics": {"episodeFileCount": 2, "episodeCount": 5}},
                                                                    {"seasonNumber": 3, "statistics": {"episodeFileCount": 0, "episodeCount": 2}}]}
MOTS_TECH = re.compile(r"Radarr|Sonarr|Decypharr|Torznab|torrent|REMUX|GRPX|\.mkv|/data/|downloadClient|indexer|AllDebrid", re.I)

try:
    with open(F + "/fiches/index.json", "w", encoding="utf-8") as h:
        json.dump({"titres": [{"cle": "film-550", "titre": "Le Film", "enfants": False}, {"cle": "film-551", "titre": "Autre film", "enfants": True},
                              {"cle": "serie-1396", "titre": "La Série", "enfants": True}]}, h)
    import filtre_enfants as FE, progression as P
    sys.modules["portail"] = types.SimpleNamespace(exclu=lambda g, t, *n: False, ok_enfants=lambda g, t: t in (551, 1396))

    # ---------------------------------------------------------------- temps restant
    r = P.resume("movie", T_FILM, [FILM])
    verifier("film à 42 % : étape, pourcentage, temps restant de la file", r == {"etape": "route", "pct": 42, "texte": "En route vers chez toi", "reste": "encore environ 11 min"}, r)
    import time as _t
    fin = _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(_t.time() + 20 * 60 + 20))
    r = P.resume("movie", T_FILM, [dict(FILM, timeleft=None, estimatedCompletionTime=fin)])
    verifier("sans temps de la file : heure de fin annoncée", r["reste"] == "encore environ 20 min", r)
    passe = _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(_t.time() - 600))
    for nom, q in (("heure de fin dépassée", dict(FILM, timeleft=None, estimatedCompletionTime=passe)), ("temps nul", dict(FILM, timeleft="00:00:00")),
                   ("plus de 7 jours", dict(FILM, timeleft="30.00:00:00")), ("texte abîmé", dict(FILM, timeleft="bientôt", estimatedCompletionTime="demain")),
                   ("rien d'annoncé", dict(FILM, timeleft=None))):
        r = P.resume("movie", T_FILM, [q])
        verifier("temps restant masqué : " + nom, r["reste"] == "" and r["pct"] == 42, r)
    # débit mesuré entre deux lectures (deux lectures distinctes de la file, 60 s d'écart, 1 000 octets en 60 s)
    P._DEBIT.clear(); P._MES.clear()
    f1 = [dict(FILM, timeleft=None, sizeleft=7_000)]
    f2 = [dict(FILM, timeleft=None, sizeleft=6_000)]
    m1 = P.mesurer("movie", f1, 1000.0)
    m2 = P.mesurer("movie", f2, 1060.0)
    verifier("débit mesuré : rien à la première lecture, puis temps d'après le débit", m1 == {} and m2 == {"DLF": 360}, (m1, m2))
    verifier("débit mesuré : même lecture gardée relue -> même résultat, rien de recalculé", P.mesurer("movie", f2, 1100.0) is m2)
    r = P.resume("movie", T_FILM, f2, m2)
    verifier("débit mesuré : « encore environ 6 min »", r["reste"] == "encore environ 6 min", r)
    f3 = [dict(FILM, timeleft=None, sizeleft=6_000)]
    verifier("débit nul (rien n'avance) : temps masqué", P.resume("movie", T_FILM, f3, {"DLF": 0})["reste"] == "" and P.mesurer("movie", f3, 1200.0) in ({}, {"DLF": 720}))
    f4 = [dict(FILM, timeleft=None, sizeleft=9_000)]
    verifier("reprise depuis le début : la mesure repart de zéro", P.mesurer("movie", f4, 1300.0) == {})
    verifier("fiche : le débit mesuré sert aussi au bloc de la fiche", P.calcul("movie", T_FILM, f2, {"DLF": 360})["film"]["sous"] == "Encore environ 6 min")

    # ---------------------------------------------------------------- série : deux saisons en route ; élément bloqué
    r = P.resume("tv", T_SERIE, SERIE)
    s = {x["n"]: x for x in r["saisons"]}
    verifier("série : deux saisons en route, dans l'ordre", [x["n"] for x in r["saisons"]] == [2, 3], r)
    verifier("saison 2 : « Saison 2 : 3 épisodes en route » à 61 %", s[2]["texte"] == "Saison 2 : 3 épisodes en route" and s[2]["pct"] == 61 and s[2]["reste"] == "encore environ 4 min", s[2])
    verifier("saison 3 complète en un envoi : comptée une fois (10 %), sans temps connu", s[3]["texte"] == "Saison 3 : 2 épisodes en route" and s[3]["pct"] == 10 and s[3]["reste"] == "", s[3])
    verifier("série : pourcentage d'ensemble", r["etape"] == "route" and r["pct"] == int(100 * (3 * 610 + 200) / 5000), r)
    r = P.resume("movie", T_BLOQUE, [BLOQUE])
    # chaine-page-20261228 : un rangement arrêté est dit avec sa raison (message de la file traduit, jamais recopié)
    verifier("élément bloqué : « Rangement bloqué » et sa raison, sans temps restant", r == {"etape": "bloque", "pct": 100, "texte": "Rangement bloqué : aucun fichier vidéo lisible n'a été trouvé", "reste": ""}, r)

    # ---------------------------------------------------------------- appel groupé
    APPELS = {"file": [], "titres": []}

    class FauxDispo:
        LISTES = {"movie": [T_FILM, T_FILM2, T_BLOQUE, {"id": 99}], "tv": [T_SERIE]}
        FILES = {"movie": [FILM, BLOQUE], "tv": SERIE}
        panne = False
        CTX = {"file_attente": lambda g: APPELS["file"].append(g) or FauxDispo.FILES[g]}

        def titres_arr(self, g):
            APPELS["titres"].append(g)
            return self.LISTES[g]

        def memo(self, cle, ttl, f):
            return None if self.panne else f()

    fd = FauxDispo()
    P.CTX["dispo"] = fd
    ids = P.lire_ids("movie:550,movie:551,tv:1396,movie:552,movie:9999,movie:550")
    verifier("ids : lus, sans doublon", ids == [("movie", 550), ("movie", 551), ("tv", 1396), ("movie", 552), ("movie", 9999)], ids)
    for mauvais in ("", "movie", "film:1", "movie:0", "movie:abc", "movie:1;DROP", "tv:1,", "x" * 700, None):
        verifier("ids illisibles refusés : %r" % (mauvais if not isinstance(mauvais, str) or len(mauvais) < 20 else mauvais[:10] + "…"), P.lire_ids(mauvais) is None)
    verifier("ids : 30 au plus", len(P.lire_ids(",".join("movie:%d" % i for i in range(1, 60)))) == 30)
    r = P.groupee(ids)
    verifier("appel groupé : une seule lecture (gardée) de la file par genre", sorted(APPELS["file"]) == ["movie", "tv"], APPELS)
    verifier("appel groupé : seuls les titres en cours (film en route, série, bloqué)", sorted(r["titres"]) == ["movie:550", "movie:552", "tv:1396"] and r["ok"], r)
    verifier("appel groupé : relire dans 6 s", r["dans_s"] == 6)
    verifier("appel groupé : saisons comprises pour la série", len(r["titres"]["tv:1396"]["saisons"]) == 2)
    b = json.dumps(r, ensure_ascii=False)
    verifier("appel groupé : aucun nom technique (fichier, groupe, logiciel, source)", not MOTS_TECH.search(b), b)
    verifier("appel groupé : réponse légère (< 1,3 Ko pour 3 titres)", len(b.encode()) < 1300, len(b.encode()))
    FauxDispo.FILES = {"movie": [], "tv": []}
    r = P.groupee(ids)
    verifier("file vide : aucun titre, la page s'arrête", r == {"ok": True, "titres": {}, "dans_s": 0}, r)
    for i, f_ in enumerate([3, "x", {"records": []}, [None, 3, "x", []], [{"movieId": 10, "size": "x", "sizeleft": None, "status": 4, "timeleft": []}],
                            [{"seriesId": 20, "seasonNumber": "2", "size": float("nan")}, {"seriesId": 20, "seasonNumber": -1, "estimatedCompletionTime": 5}]]):
        FauxDispo.FILES = {"movie": f_, "tv": f_}
        try:
            r = P.groupee(ids)
            ok_ = r["ok"] is True and json.dumps(r, allow_nan=False) and all(0 <= x["pct"] <= 100 for x in r["titres"].values())
        except Exception as e:
            ok_, r = False, repr(e)
        verifier("file abîmée n° %d : jamais d'erreur, pourcentages bornés" % (i + 1), ok_, r)
    fd.panne = True
    r = P.groupee(ids)
    verifier("file illisible : « Suivi indisponible », jamais « rien en cours » par erreur", r["ok"] is False and "indisponible" in r["message"], r)
    fd.panne = False
    FauxDispo.FILES = {"movie": [FILM, BLOQUE], "tv": SERIE}

    # ---------------------------------------------------------------- route et profil Enfants
    class H:
        def __init__(self, path, enfants=False):
            self.path, self.enfants, self.r = path, enfants, None

        def exiger_web(self):
            return True

        def profil_impose(self):
            return "enfants" if self.enfants else "parent"

        def envoyer(self, code, corps):
            self.r = (code, corps)

    h = H("/w/progression?ids=movie:550,tv:1396")
    verifier("route : appel groupé servi", P.route(h, "GET", "/w/progression") and h.r[0] == 200 and sorted(h.r[1]["titres"]) == ["movie:550", "tv:1396"], h.r)
    h = H("/w/progression?ids=movie:abc")
    verifier("route : ids illisibles -> 400", P.route(h, "GET", "/w/progression") and h.r[0] == 400, h.r)
    h = H("/w/progression?type=movie&tmdb=550")
    verifier("route : l'appel d'une fiche reste servi", P.route(h, "GET", "/w/progression") and h.r[1]["film"]["pct"] == 42, h.r)
    verifier("route : rien d'autre que GET", P.route(H("/w/progression?ids=movie:550"), "POST", "/w/progression") is False)
    h = H("/w/progression?ids=movie:550,movie:552,tv:1396", enfants=True)
    P.route(h, "GET", "/w/progression")
    corps = FE.filtrer(h, h.r[1])
    verifier("profil Enfants : filtre commun, titre refusé retiré, titres permis gardés", sorted(corps["titres"]) == ["tv:1396"], corps)
    verifier("profil Enfants : la garde laisse passer l'appel groupé (aucun titre unique)", FE.garde(h, "/w/progression") is False)
    verifier("profil Parent : rien de retiré", sorted(FE.filtrer(H(h.path), h.r[1])["titres"]) == ["movie:550", "movie:552", "tv:1396"])
    h = H("/w/progression?ids=movie:550", enfants=True)
    fd.LISTES = None   # panne inattendue
    P.route(h, "GET", "/w/progression")
    verifier("erreur inattendue : réponse propre, sans détail", h.r == (200, {"ok": False, "message": "Suivi indisponible pour l'instant."}), h.r)
    fd.LISTES = FauxDispo.LISTES
    fd.LISTES = FauxDispo.LISTES = {"movie": [{"id": 100 + i, "tmdbId": 1000 + i} for i in range(6)], "tv": [dict(T_SERIE, id=200 + i, tmdbId=2000 + i) for i in range(4)]}
    FauxDispo.FILES = {"movie": [dict(FILM, movieId=100 + i, downloadId="M%d" % i) for i in range(6)],
                       "tv": [dict(q, seriesId=200 + i, downloadId=q["downloadId"] + str(i)) for i in range(4) for q in SERIE]}
    r = P.groupee([("movie", 1000 + i) for i in range(6)] + [("tv", 2000 + i) for i in range(4)])
    n10 = len(json.dumps(r, ensure_ascii=False).encode())
    print("  (mesure) 10 titres en route, dont 4 séries à 2 saisons : %d octets bruts" % n10)
    verifier("taille d'une réponse de 10 titres en route, dont 4 séries à 2 saisons (< 2,5 Ko bruts)", len(r["titres"]) == 10 and n10 < 2500, n10)

    # ---------------------------------------------------------------- demandes.js (exécuté par node, page factice)
    JS = lire("demandes.js")
    NODE = r"""
const fs=require("fs"),vm=require("vm");
const rien=()=>({textContent:"",appendChild(){},style:{setProperty(){}}});
const doc={querySelector:()=>null,querySelectorAll:()=>[],addEventListener(){},createElement:rien,head:rien(),documentElement:rien()};
const ctx={document:doc,Date,innerWidth:390,addEventListener(){},console,CSS:{escape:x=>x},VUE:{demandes:[]},dur:s=>Math.round(s/60)+" min",
  urlOk:u=>"",garder:o=>o.type+":"+o.tmdb,remplir(){}};
ctx.window=ctx;vm.createContext(ctx);vm.runInContext(fs.readFileSync(process.argv[2],"utf8"),ctx);
const X=ctx.dmEssai,q=JSON.parse(fs.readFileSync(0,"utf8")),r={};
r.sansVif=X.html(q.liste);
X.vif(q.v1);r.v1=X.html(q.liste);const c1=X.construire(q.liste);
X.vif(q.v2);r.v2=X.html(q.liste);const c2=X.construire(q.liste);
X.vif(q.v3);const c3=X.construire(q.liste);
r.memeStructure=c1.sq===c2.sq;r.zonesChangees=[...c2.V].filter(([k,v])=>c1.V.get(k)!==v).map(([k])=>k).sort();r.saisonsStructure=c1.sq!==c3.sq;
ctx.VUE.demandes=q.liste;X.vif(q.v1);r.rappel=X.htmlRappel();X.vif({});r.rappelVide=X.htmlRappel();
r.abime=q.abimes.map(v=>{try{X.vif(v);X.html(q.liste);X.htmlRappel();return "ok"}catch(e){return "ERREUR "+e.message}});
console.log(JSON.stringify(r));
"""
    d = lambda **k: dict({"type": "movie", "id": 1, "tmdb": 550, "titre": "Le Film", "annee": 2026, "code": "telechargement", "etat": "Téléchargement 30 %", "progres": 30,
                          "etape": 2, "section": "encours", "reste_s": 900, "demande_le": "26 déc."}, **k)
    LISTE = [d(), d(type="tv", id=2, tmdb=1396, titre="La Série"), d(id=3, tmdb=552, titre="Bloqué"), d(id=4, tmdb=777, titre="Arrivé", code="disponible", section="recents", etape=3)]
    V1 = {"movie:550": {"etape": "route", "pct": 42, "texte": "En route vers chez toi", "reste": "encore environ 11 min"},
          "tv:1396": {"etape": "route", "pct": 40, "texte": "En route vers chez toi", "reste": "encore environ 4 min",
                      "saisons": [{"n": 2, "etape": "route", "pct": 61, "texte": "Saison 2 : 3 épisodes en route", "reste": "encore environ 4 min"},
                                  {"n": 3, "etape": "route", "pct": 10, "texte": "Saison 3 : 2 épisodes en route", "reste": ""}]},
          "movie:552": {"etape": "bloque", "pct": 100, "texte": "Bloqué", "reste": ""}, "movie:777": {"etape": "route", "pct": 5, "reste": "jamais montré"}}
    V2 = json.loads(json.dumps(V1))
    V2["movie:550"].update(pct=57, reste="encore environ 8 min")
    V2["tv:1396"]["saisons"][0].update(pct=70)
    V3 = json.loads(json.dumps(V1))
    V3["tv:1396"]["saisons"] = []
    AB = [None, [], "x", {"movie:550": None}, {"movie:550": {"etape": "route", "pct": "abc", "reste": 5}}, {"tv:1396": {"etape": "route", "saisons": [None, {"n": "x"}, 3]}},
          {"movie:550": {"etape": "<img src=x>", "pct": 1e9}}]
    with tempfile.NamedTemporaryFile("w", suffix=".cjs", encoding="utf-8") as f:
        f.write(NODE)
        f.flush()
        p = subprocess.run(["node", f.name, os.path.join(APP, "demandes.js")], input=json.dumps({"liste": LISTE, "v1": V1, "v2": V2, "v3": V3, "abimes": AB}),
                           capture_output=True, text=True, timeout=60)
    verifier("demandes.js s'exécute", p.returncode == 0, p.stderr[-500:])
    R = json.loads(p.stdout or "{}")
    H1 = R.get("v1", "")
    verifier("Demandes : « En route vers chez toi · 42 % » et « encore environ 11 min »", "En route vers chez toi · 42 %" in H1 and "encore environ 11 min" in H1, H1[:600])
    verifier("Demandes : barre laiton à 42 % (barre du titre)", 'data-v="movie:550:b" aria-hidden="true"><i style="width:42%"></i>' in H1)
    verifier("Demandes : frise d'étapes suivie (« En route » remplie à 42 %)", re.search(r'data-v="movie:550:f">.*?<span class="ici"><i><b style="width:42%"></b></i>En route', H1))
    verifier("Demandes : série, détail par saison repliable (fermé par défaut)", '<details class="dm-sa" data-dk="tv:1396">' in H1 and "Détail des 2 saisons" in H1)
    verifier("Demandes : « Saison 2 : 3 épisodes en route · 61 % »", "Saison 2 : 3 épisodes en route · 61 %" in H1 and "Saison 3 : 2 épisodes en route · 10 %" in H1)
    verifier("Demandes : élément bloqué dit en mots, sans barre", "Arrêté pendant le rangement" in H1 and 'data-v="movie:552:b" aria-hidden="true"></span>' in H1)
    verifier("Demandes : titre arrivé : aucune donnée vivante", "jamais montré" not in H1)
    verifier("Demandes : sans données vivantes, l'affichage d'avant (30 % récupéré)", "30 % récupéré" in R.get("sansVif", "") and "dm-sa" not in R.get("sansVif", ""))
    verifier("Demandes : le pourcentage qui bouge ne change pas la structure (aucune réécriture de la liste)", R.get("memeStructure") is True)
    verifier("Demandes : seules les zones qui bougent sont réécrites", R.get("zonesChangees") == ["movie:550:b", "movie:550:e", "movie:550:f", "tv:1396:su"], R.get("zonesChangees"))
    verifier("Demandes : saisons qui disparaissent = structure changée (réécriture une fois)", R.get("saisonsStructure") is True)
    verifier("Demandes : chiffres hors du nom accessible (lus dans la description)", 'aria-describedby="dmv-movie-550"' in H1 and not re.search(r'aria-label="[^"]*42 %', H1))
    verifier("Demandes : aucun geste ajouté (toucher = fiche, trois points = suivi existant)", set(re.findall(r'data-a="(\w+)"', H1)) == {"fiche"})
    verifier("Demandes : rappel de l'accueil, barre compacte (deux titres au plus)", R.get("rappel", "").count('class="dm-rl"') == 2 and "42 %" in R["rappel"] and 'style="width:42%"' in R["rappel"]
             and "encore environ 11 min" in R["rappel"] and R.get("rappelVide") == "", R.get("rappel"))
    verifier("Demandes : données vivantes abîmées : jamais d'erreur", R.get("abime") == ["ok"] * len(AB), R.get("abime"))
    verifier("Demandes : texte des données échappé", "<img src=x>" not in json.dumps(R))

    # ---------------------------------------------------------------- lecture du code de la page
    pj, oj, dj, dmj, pg, sw = lire("progression.js"), lire("options.js"), lire("design.js"), JS, lire("page.html"), lire("sw.js")
    ecran = lambda s: re.sub(r"/\*.*?\*/|\s//[^\n]*", "", s, flags=re.S)
    verifier("progression.js : une seule lecture réseau, en GET", pj.count("fetch(") == 1 and not re.search(r"method\s*:", pj))
    verifier("progression.js : appel groupé (ids), jamais un appel par titre", "/w/progression?ids=${ids.join(\",\")}" in pj and ".slice(0,30)" in pj)
    verifier("progression.js : arrêt quand rien n'est en route, page cachée ou hors ligne", "G.vide=ids.join(\",\")" in pj and "document.hidden||navigator.onLine===false){G.susp=true" in pj)
    verifier("progression.js : rien n'est repeint si rien n'a bougé", "if(s!==G.s){G.s=s;G.data=r.titres" in pj)
    verifier("progression.js : juste après « Demander » : état suivi tout de suite, lectures rapprochées puis arrêt (15 min)", "window.progressionDemande=function(o,saisons)" in pj
             and "Demandé › Recherche d'une version…" in pj and "DEM_MAX=15*60000" in pj and "a<60000?6000:a<DEM_TROUVE?15000:30000" in pj)
    verifier("options.js : progressionDemande après un envoi réussi (film, saison, épisode)", oj.count("if(window.progressionDemande)window.progressionDemande(o") == 2)
    verifier("options.js : bouton principal à « Demandé » tout de suite (données de la fiche, redessinées par design.js lui-même)",
             'OPT.d.telecharger={possible:false,en_cours:true,message:"En recherche",relancer:true}' in oj and "if(window.ficheEssentiel)try{window.ficheEssentiel()}catch(e){}" in oj
             and "window.ficheEssentiel=ficheEssentiel;" in dj)
    verifier("design.js : progressionDemande après « Demander la série »", "if(ok&&window.progressionDemande)window.progressionDemande(o,faites)" in dj)
    verifier("aucune action nouvelle (ni annulation, ni relance, ni recherche, ni version)", not re.search(r"/w/action|/w/versions|annuler|relancer|versionGardee|data-vx", ecran(pj)))
    verifier("demandes.js : toujours aucune requête", not re.search(r"fetch\(|XMLHttp", ecran(dmj)))
    verifier("demandes.js : écriture seulement de ce qui change", "if(DV.get(id)===c)continue" in dmj and "if(z.dataset.h!==h){z.dataset.h=h;z.innerHTML=h}" in dmj)
    verifier("une seule couleur (laiton) pour les barres", "background:var(--laiton)}" in dmj and not re.search(r"dm-(pg|sb|rb)[^{]*\{[^}]*background:var\(--(ok|bad|accent)", dmj))
    verifier("cibles d'au moins 44 px (détail par saison)", ".dm-sa>summary{display:flex;align-items:center;gap:6px;min-height:44px" in dmj)
    verifier("aucun nom de logiciel ni de fichier à l'écran", not re.search(r"Radarr|Sonarr|AllDebrid|Decypharr|torrent|indexeur", ecran(pj) + ecran(dmj)))
    verifier("versions*.py/js et versions_ici.js : non chargés par ces scripts", not re.search(r"versions(_ici)?\.js", pj + dmj))
    verifier("page : versions des scripts montées, cache 86 ou plus", all(int((re.search(r"/%s\.js\?v=(\d+)" % n, pg) or [0, 0])[1]) >= v
                                                                             for n, v in (("options", 20), ("design", 34), ("demandes", 2), ("progression", 2)))
             and int(re.search(r'CACHE = "demandes-v(\d+)', sw).group(1)) >= 86)
    for n in ("progression.js", "demandes.js", "options.js", "design.js", "sw.js"):
        c = subprocess.run(["node", "--check", os.path.join(APP, n)], capture_output=True, text=True)
        verifier("syntaxe de " + n, c.returncode == 0, c.stderr[-300:])
finally:
    import shutil
    shutil.rmtree(D, ignore_errors=True)
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
