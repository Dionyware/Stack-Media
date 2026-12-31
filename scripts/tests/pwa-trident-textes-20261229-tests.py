#!/usr/bin/env python3
"""trident-textes-20261229 : textes du cas « film ou série rangé sur le Trident, arrivé mais bloqué au rangement » (config/demandes/app/trident.py).
Essai HORS RÉSEAU : faux propositions.json dans un dossier temporaire, aucune requête, aucune écriture ailleurs. La page ne fait que LIRE ce fichier.
Cas : les 4 lignes du tableau des films ; une série (k sur N, vérification k/N, tout possible, refus) ; fichier absent ; fichier corrompu ;
fichier trop vieux ; titre hors Trident (inchangé) ; progression.calcul (barre de la fiche) ; profil Enfants (clé « trident » retirée) ; JS (échappé,
aucun émoji, aucune écriture au repos) ; aucune route POST ni lancement de trident-fusion.py ; ?v= montés, CACHE de sw.js intact.
Usage : python3 -I pwa-trident-textes-20261229-tests.py [DOSSIER_APP]"""
import json, os, re, shutil, sys, tempfile, time

A = [a for a in sys.argv[1:] if not a.startswith("--")]
RACINE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
APP = os.path.abspath(A[0] if A else os.path.join(RACINE, "config", "demandes", "app"))
sys.path.insert(0, APP)
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:500]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


def lire_app(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


import trident
PRE = "titre rangé sur le Trident : jamais d'import ; "
NOW = time.time()
GEN = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 600))
FAUX = {"genere": GEN, "propositions": [],
        "fusions": [
            {"app": "radarr", "nom": "Film Possible", "download_id": "AAA111", "radarr_id": 11, "verdict": "fusion possible", "decalage_ms": 1240.4, "commande": "x"},
            {"app": "sonarr", "nom": "Serie Tout", "download_id": "SER1", "sonarr_id": 21, "verdict": "fusion possible", "possibles": 3, "refuses": 0, "en_attente": 0, "total": 3,
             "episodes": [{"episode_id": i, "nom": "Serie Tout S01E0%d" % i, "verdict": "fusion possible"} for i in (1, 2, 3)]},
            {"app": "sonarr", "nom": "Serie Mixte", "download_id": "SER2", "sonarr_id": 22, "verdict": "fusion possible", "possibles": 2, "refuses": 1, "en_attente": 0, "total": 3,
             "episodes": [{"nom": "Serie Mixte S01E01", "verdict": "fusion possible"}, {"nom": "Serie Mixte S01E02", "verdict": "fusion possible"},
                          {"nom": "Serie Mixte S01E03", "verdict": "fusion refusée", "raison": "durées différentes <b>x</b>"}]},
            {"app": "sonarr", "nom": "Serie Attente", "download_id": "SER3", "sonarr_id": 23, "verdict": "fusion possible", "possibles": 1, "refuses": 0, "en_attente": 3, "total": 4,
             "episodes": [{"nom": "a", "verdict": "fusion possible"}]}],
        "refus": [
            {"app": "radarr", "nom": "Refusé", "download_id": "BBB222", "raison": PRE + "fusion refusée : durées différentes (7 200 s contre 7 320 s)"},
            {"app": "radarr", "nom": "Reporté", "download_id": "CCC333", "raison": PRE + "simulation de fusion reportée : lecture en cours sur la box"},
            {"app": "radarr", "nom": "Suivant", "download_id": "DDD444", "radarr_id": 14, "raison": PRE + "simulation de fusion au passage suivant"},
            {"app": "radarr", "nom": "Hors Trident", "download_id": "EEE555", "radarr_id": 15, "raison": "le nom du fichier n'est pas reconnu"},
            {"app": "sonarr", "nom": "Serie Refus (3 épisodes)", "download_id": "SER4", "sonarr_id": 24, "raison": PRE + "fusion refusée pour les 3 épisodes : S01E01 : image plus petite"}]}

D = tempfile.mkdtemp(prefix="pwa-trident-")
try:
    P = D + "/propositions.json"
    json.dump(FAUX, open(P, "w", encoding="utf-8"), ensure_ascii=False)

    def t(genre, tid, dl, trident_=False, depuis=None, chemin=P, now=NOW):
        trident._M.update(t=0.0, c=None, v=None)
        return trident.texte(genre, tid, dl, trident_, depuis, chemin=chemin, maintenant=now)

    print("Films : les 4 lignes du tableau")
    r = t("movie", 11, ["aaa111"])
    verifier("fusions[] : court", r and r["court"] == "Arrivé. Fusion possible avec ta copie du Trident", r)
    verifier("fusions[] : détail (décalage en secondes, virgule française)", r and r["detail"] == "Image, VO et sous-titres du nouveau fichier ; ta VF est gardée (recalée de 1,2 s). Rien n'est fait sans toi.", r)
    r = t("movie", 12, ["BBB222"])
    verifier("refus « fusion refusée » : court", r and r["court"] == "Arrivé, mais pas fusionnable avec ta copie", r)
    verifier("refus : détail = la raison sans le préfixe", r and r["detail"] == "fusion refusée : durées différentes (7 200 s contre 7 320 s)", r)
    r = t("movie", 13, ["CCC333"])
    verifier("raison « reportée » : vérification, sans détail", r == {"court": "Arrivé. Vérification en cours avec ta copie du Trident", "detail": ""}, r)
    r = t("movie", 14, ["zzz"])
    verifier("« au passage suivant » (rapproché par radarr_id) : vérification", r and r["court"].startswith("Arrivé. Vérification en cours") and r["detail"] == "", r)
    r = t("movie", 99, ["nouveau"], trident_=True, depuis=20 * 60)
    verifier("titre du Trident absent du fichier (20 min) : vérification", r and r["court"].startswith("Arrivé. Vérification en cours"), r)
    r = t("movie", 99, ["nouveau"], trident_=True, depuis=None)
    verifier("titre du Trident absent, durée inconnue : vérification", r and r["court"].startswith("Arrivé. Vérification"), r)
    verifier("titre du Trident absent depuis 20 h : rien d'affirmé", t("movie", 99, ["nouveau"], trident_=True, depuis=20 * 3600) is None)
    verifier("hors Trident, absent du fichier : inchangé", t("movie", 99, ["nouveau"], trident_=False, depuis=60) is None)
    verifier("hors Trident, refus sans le préfixe : inchangé", t("movie", 15, ["EEE555"], trident_=False) is None)
    verifier("film : une ligne de série (autre app) n'est pas prise", t("movie", 21, ["SER1"]) is None)
    verifier("rapprochement par download_id sans tenir compte de la casse", t("movie", 0, ["AaA111"]) is not None)
    verifier("ligne d'un autre téléchargement du même film : pas de confusion par id si le download_id est connu", t("movie", 11, ["autre"]) is not None, "repli sur radarr_id")

    print("Séries")
    r = t("tv", 21, ["SER1"])
    verifier("tout possible : « (3 épisodes) »", r and r["court"] == "Arrivé. Fusion possible avec ta copie du Trident (3 épisodes)", r)
    verifier("tout possible : détail", r and r["detail"] == "Image, VO et sous-titres des nouveaux fichiers ; ta VF est gardée. Rien n'est fait sans toi.", r)
    r = t("tv", 22, ["ser2"])
    verifier("refusés : « Fusion possible pour 2 épisodes sur 3 »", r and r["court"] == "Arrivé. Fusion possible pour 2 épisodes sur 3", r)
    verifier("refusés : nom et raison de l'épisode refusé", r and "Serie Mixte S01E03 : durées différentes" in r["detail"], r)
    verifier("refusés : phrase finale", r and r["detail"].endswith("Les épisodes refusés gardent ta copie ; le fichier arrivé reste en attente."), r)
    r = t("tv", 23, ["SER3"])
    verifier("en attente : « Vérification en cours (k/N) »", r and r["court"] == "Arrivé. Vérification en cours avec ta copie du Trident (1/4)", r)
    verifier("en attente : aucun détail", r and r["detail"] == "", r)
    r = t("tv", 24, ["SER4"])
    verifier("refus de série : pas fusionnable", r and r["court"] == "Arrivé, mais pas fusionnable avec ta copie", r)
    verifier("refus de série : raison sans préfixe", r and r["detail"].startswith("fusion refusée pour les 3 épisodes") and PRE not in r["detail"], r)
    verifier("série : une saison = plusieurs lignes de la file avec le même download_id", t("tv", 22, ["SER2", "ser2"]) is not None)
    verifier("série : épisodes à 1 : singulier", trident._serie({"total": 1, "refuses": 0, "en_attente": 0, "episodes": []})[0].endswith("(1 épisode)"))

    print("Fichier absent, corrompu, trop vieux, de forme inattendue")
    verifier("absent : None", t("movie", 11, ["AAA111"], chemin=D + "/rien.json") is None)
    open(D + "/casse.json", "w").write('{"fusions": [ {"app": "radarr", ')
    verifier("corrompu : None, aucune exception", t("movie", 11, ["AAA111"], chemin=D + "/casse.json") is None)
    open(D + "/liste.json", "w").write("[1, 2]")
    verifier("racine qui n'est pas un objet : None", t("movie", 11, ["AAA111"], chemin=D + "/liste.json") is None)
    open(D + "/binaire.json", "wb").write(b"\xff\xfe\x00\x01")
    verifier("octets illisibles : None", t("movie", 11, ["AAA111"], chemin=D + "/binaire.json") is None)
    json.dump({"genere": GEN, "fusions": "non", "refus": [1, "x", None, {"app": "radarr", "download_id": ["x"], "raison": 5}]}, open(D + "/forme.json", "w"))
    verifier("rubriques de mauvais type : aucune exception (vérification en cours, titre du Trident)", (t("movie", 11, ["AAA111"], True, 60, chemin=D + "/forme.json") or {}).get("court", "").startswith("Arrivé. Vérification"))
    json.dump(dict(FAUX, genere="2026-12-20T00:00:00Z"), open(D + "/vieux.json", "w"))
    verifier("fichier de plus de 6 h : ignoré", t("movie", 11, ["AAA111"], chemin=D + "/vieux.json") is None)
    verifier("dossier à la place du fichier : None", t("movie", 11, ["AAA111"], chemin=D) is None)
    trident._M.update(t=0.0, c=None, v=None)
    trident.lire(P, NOW)
    os.remove(P)
    verifier("mémoire : lecture suivante (2 s) servie sans relire", trident.lire(P, NOW + 2) is not None)
    verifier("mémoire : après 5 s, fichier absent pris en compte", trident.lire(P, NOW + 6) is None)
    verifier("chemin par défaut et variable d'environnement", trident.CHEMIN == os.environ.get("DEMANDES_PROPOSITIONS", "/var/lib/media-import-noms/propositions.json"))
    verifier("chemin par défaut = /var/lib/media-import-noms/propositions.json", "DEMANDES_PROPOSITIONS" in lire_app("trident.py") and "/var/lib/media-import-noms/propositions.json" in lire_app("trident.py"))

    print("Barre de la fiche (progression.calcul) et profil Enfants")
    json.dump(FAUX, open(P, "w", encoding="utf-8"), ensure_ascii=False)
    trident.CHEMIN = P
    trident._M.update(t=0.0, c=None, v=None)
    import progression
    file_ = [{"id": 1, "movieId": 11, "downloadId": "AAA111", "status": "completed", "trackedDownloadState": "importPending", "trackedDownloadStatus": "warning",
              "statusMessages": [{"messages": ["Unable to parse file"]}], "added": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 20 * 3600)), "size": 10, "sizeleft": 0}]
    c = progression.calcul("movie", {"id": 11, "hasFile": True, "path": "/data/library/movies/Film Possible"}, file_)
    verifier("fiche : texte = texte court", c["film"]["texte"] == "Arrivé. Fusion possible avec ta copie du Trident", c["film"])
    verifier("fiche : sous = détail", c["film"]["sous"].endswith("Rien n'est fait sans toi."), c["film"])
    verifier("fiche : étape reste « bloque »", c["film"]["etape"] == "bloque")
    c = progression.calcul("movie", {"id": 77, "hasFile": True}, [dict(file_[0], movieId=77, downloadId="ZZZ")])
    verifier("fiche, autre titre : « Rangement bloqué … » comme avant", c["film"]["texte"].startswith("Rangement bloqué depuis 20 h"), c["film"])
    trident.CHEMIN = D + "/rien.json"
    trident._M.update(t=0.0, c=None, v=None)
    c = progression.calcul("movie", {"id": 11, "hasFile": True}, file_)
    verifier("fiche, fichier absent : « Rangement bloqué … » comme avant", c["film"]["texte"].startswith("Rangement bloqué depuis 20 h"), c["film"])
    r = progression.resume("movie", {"id": 11, "hasFile": True}, file_)
    verifier("appel groupé, fichier absent : pas de clé trident", r and "trident" not in r, r)
    try:
        import filtre_enfants
        n = filtre_enfants.nettoyer({"demandes": [{"code": "bloque", "tmdb": 0, "trident": {"court": "x"}}], "trident": {"court": "y"}})
        verifier("profil Enfants : clé « trident » retirée", "trident" not in json.dumps(n), n)
    except Exception as e:
        verifier("profil Enfants : filtre_enfants importable", False, repr(e))

    js1 = lire_app("demandes.js")
    print("Tutoiement (table limitée) et recalage en secondes")
    TU = [("Rien n'est fait sans vous.", "Rien n'est fait sans toi."), ("Votre copie est plus courte", "Ta copie est plus courte"),
          ("garde votre VF et votre version", "garde ta VF et ta version"), ("Vous pouvez réessayer.", "Tu peux réessayer."),
          ("réessayez plus tard ; Vérifiez la box", "réessaie plus tard ; Vérifie la box"), ("vos épisodes et vos fichiers", "tes épisodes et tes fichiers"),
          ("votre ancienne copie reste", "ton ancienne copie reste"), ("votre fichier", "ton fichier"), ("pour vous, chez vous", "pour toi, chez toi"),
          ("vous devez patientez", "tu dois patiente"), ("rien à voir : vousoyer, votrex", "rien à voir : vousoyer, votrex")]
    for a, b in TU:
        verifier("tutoyer(%r)" % a, trident.tutoyer(a) == b, trident.tutoyer(a))
    verifier("tutoyer : None et non-texte -> « »", trident.tutoyer(None) == "" and trident.tutoyer(5) == "")
    verifier("table : limitée (au plus 40 formules)", 0 < len(trident.TUTOIEMENT) <= 40)
    RC = [(None, ""), (0, ""), (0.4, ""), (49, ""), (50, "recalée de 0,1 s"), (940, "recalée de 0,9 s"), (1240.4, "recalée de 1,2 s"), (-1240, "recalée de 1,2 s"),
          (2000, "recalée de 2 s"), (9960, "recalée de 10 s"), (12345, "recalée de 12 s"), (True, ""), (float("nan"), ""), ("1200", ""), (1e12, "")]
    for ms, att in RC:
        verifier("recalage(%r) -> %r" % (ms, att), trident.recalage(ms) == att, trident.recalage(ms))
    PROP2 = {"genere": GEN, "fusions": [
        {"app": "radarr", "nom": "La Baie des Lanternes", "download_id": "ZERO0001", "radarr_id": 31, "verdict": "fusion possible", "decalage_ms": 0.4},
        {"app": "radarr", "nom": "Le Col du Vent Gris", "download_id": "NUL00002", "radarr_id": 32, "verdict": "fusion possible", "decalage_ms": 0},
        {"app": "radarr", "nom": "Minuit à Cervolle", "download_id": "LONG0003", "radarr_id": 33, "verdict": "fusion possible", "decalage_ms": 12345},
        {"app": "sonarr", "nom": "Les Gardiens d'Ysmer", "download_id": "SERV0004", "sonarr_id": 34, "verdict": "fusion possible", "possibles": 1, "refuses": 1, "en_attente": 0, "total": 2,
         "episodes": [{"nom": "Les Gardiens d'Ysmer S01E01", "verdict": "fusion possible"},
                      {"nom": "Les Gardiens d'Ysmer S01E02", "verdict": "fusion refusée", "raison": "votre copie est plus longue ; vous pouvez la garder"}]}],
        "refus": [{"app": "radarr", "nom": "Le Pont de Mirelle", "download_id": "VOUS0005", "radarr_id": 35, "raison": PRE + "fusion refusée : votre VF est plus courte, vérifiez votre copie"}]}
    tp = lambda g, i, dl: trident.texte(g, i, [dl], prop=PROP2)
    r = tp("movie", 31, "zero0001")
    verifier("décalage de 0,4 ms (nul une fois arrondi) : pas de « recalée »", r and "recalée" not in r["detail"] and "0 ms" not in r["detail"] and r["detail"].startswith("Image, VO"), r)
    r = tp("movie", 32, "nul00002")
    verifier("décalage nul : pas de « recalée de 0 ms »", r and "recalée" not in r["detail"], r)
    r = tp("movie", 33, "long0003")
    verifier("décalage de 12 345 ms : « recalée de 12 s »", r and "(recalée de 12 s)" in r["detail"], r)
    r = tp("tv", 34, "serv0004")
    verifier("raison d'épisode venue du fichier : tutoyée", r and "ta copie est plus longue ; tu peux la garder" in r["detail"] and not re.search(r"\b(vous|votre|vos)\b", r["detail"], re.I), r)
    r = tp("movie", 35, "vous0005")
    verifier("raison de refus venue du fichier : tutoyée", r and r["detail"] == "fusion refusée : ta VF est plus courte, vérifie ta copie", r)
    tous = [trident.texte(g, i, [dl], ts, dp, prop=FAUX) for g, i, dl, ts, dp in
            [("movie", 11, "AAA111", 0, None), ("movie", 12, "BBB222", 0, None), ("movie", 13, "CCC333", 0, None), ("movie", 99, "n", 1, 60),
             ("tv", 21, "SER1", 0, None), ("tv", 22, "SER2", 0, None), ("tv", 23, "SER3", 0, None), ("tv", 24, "SER4", 0, None)]]
    verifier("aucun vouvoiement dans les textes rendus (8 cas)", all(tous) and not re.search(r"\b(vous|votre|vos)\b", json.dumps(tous, ensure_ascii=False), re.I), tous)
    verifier("trident.py : plus aucun vouvoiement dans les textes écrits ici", not re.search(r'"[^"\n]*\b(vous|votre|vos)\b[^"\n]*"', "\n".join(l for l in lire_app("trident.py").split("\n") if not l.lstrip().startswith("(r\"")), re.I))

    print("Feuille « … » : répétition et couleur (suiviColis exécuté par node)")
    SRC = lire_app("design.js") + "\n" + lire_app("design_suite.js")

    def fonction(nom):
        m = re.search(r"^function %s\(" % nom, SRC, re.M)
        if not m:
            return ""
        i, n = SRC.index("{", m.start()), 0
        for j in range(i, len(SRC)):
            n += {"{": 1, "}": -1}.get(SRC[j], 0)
            if n == 0:
                return SRC[m.start():j + 1]
        return ""
    det = fonction("detailDemande")
    m = re.search(r'else if\(d\.code==="bloque"&&d\.trident[^\n]*', det)
    lg = m.group(0) if m else ""
    verifier("« Et ensuite ? » : le texte du Trident ne reprend plus la phrase courte (seulement le détail)", lg and "d.trident.court)+" not in lg and "esc(d.trident.court)" not in lg and "esc(d.trident.detail)" in lg, lg)
    verifier("en tête : la phrase courte reste (libelleEtat -> esc(E.t))", "esc(E.t)" in det and 'return {t:d.trident.court,s:""}' in fonction("libelleEtat"))
    import subprocess, tempfile
    COURT = "Arrivé. Fusion possible avec ta copie du Trident"
    DET = "Image, VO et sous-titres du nouveau fichier ; ta VF est gardée (recalée de 1,2 s). Rien n'est fait sans toi."
    js = "\n".join([
        'const esc=s=>String(s??"").replace(/[&<>"\']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",\'"\':"&quot;","\'":"&#39;"}[c]));',
        'const AVENIR=/^(Pas encore sorti|Au cinéma)/;function dur(s){return s+" s"}', fonction("libelleEtat"), fonction("suiviColis"),
        "const q=JSON.parse(require('fs').readFileSync(0,'utf8')),R={};",
        "const pq=d=>typeof d.trident.detail==='string'&&d.trident.detail?esc(d.trident.detail)+(/[.!?]$/.test(d.trident.detail)?'':'.'):'';",
        "for(const [k,d] of Object.entries(q)){R[k]={e:libelleEtat(d).t,h:suiviColis(d,d.trident?pq(d):'')}}",
        "console.log(JSON.stringify(R));"])
    cas = {"att": {"code": "bloque", "titre": "La Baie des Lanternes", "trident": {"court": COURT, "detail": DET}},
           "demande": {"code": "bloque", "titre": "La Baie des Lanternes", "trident": {"court": COURT, "detail": DET, "fusion": {"dl": "ZERO0001", "etat": "en_attente"}}},
           "err": {"code": "bloque", "titre": "La Baie des Lanternes", "trident": {"court": COURT, "detail": DET, "fusion": {"dl": "ZERO0001", "etat": "erreur"}}},
           "bloque": {"code": "bloque", "titre": "Le Col du Vent Gris", "blocage": "nom illisible"}, "echec": {"code": "echec", "titre": "Le Col du Vent Gris"}}
    with tempfile.NamedTemporaryFile("w", suffix=".cjs", encoding="utf-8") as f:
        f.write(js)
        f.flush()
        p = subprocess.run(["node", f.name], input=json.dumps(cas), capture_output=True, text=True, timeout=60)
    verifier("node : libelleEtat + suiviColis s'exécutent", p.returncode == 0, p.stderr[-500:])
    R = json.loads(p.stdout) if p.returncode == 0 else {}
    a = R.get("att", {})
    h = a.get("h", "")
    verifier("répétition : phrase courte en tête (1) + dans la frise (1), jamais dans « Et ensuite ? »", a.get("e") == COURT and h.count(COURT) == 1, h)
    ens = (re.search(r'<div class="d-ensuite"><b>Et ensuite \?</b><p>(.*?)</p>', h) or [None, ""])[1]
    verifier("« Et ensuite ? » commence directement par « Image, VO et sous-titres… »", ens.startswith("Image, VO et sous-titres"), ens)
    cl = lambda h: re.findall(r'<li class="([^"]+)"', h)
    verifier("couleur : fusion possible -> étape « Récupération » en attention (doré), pas « mauvais »", cl(h)[3:4] == ["en attention"] and "mauvais" not in h, cl(h))
    verifier("couleur : fusion demandée (en attente) -> attention aussi", cl(R.get("demande", {}).get("h", ""))[3:4] == ["en attention"])
    verifier("couleur : fusion en ÉCHEC -> rouge (mauvais)", cl(R.get("err", {}).get("h", ""))[3:4] == ["en mauvais"])
    verifier("couleur : blocage ordinaire et échec de récupération -> rouge comme avant", cl(R.get("bloque", {}).get("h", ""))[3:4] == ["en mauvais"] and cl(R.get("echec", {}).get("h", ""))[3:4] == ["en mauvais"])
    verifier("CSS : .d-colis li.attention .d-c-s en --laiton (texte doré, brun en clair), rouge gardé pour .mauvais",
             ".d-colis li.attention .d-c-s{color:var(--laiton)}" in SRC and ".d-colis li.mauvais .d-c-s{color:var(--bad)}" in SRC)

    print("Carte de la vue Demandes (demandes.js exécuté par node)")
    NODE = r"""
const fs=require("fs"),vm=require("vm");
const rien=()=>({textContent:"",appendChild(){},style:{setProperty(){}}});
const doc={querySelector:()=>null,querySelectorAll:()=>[],addEventListener(){},createElement:rien,head:rien(),documentElement:rien()};
const ctx={document:doc,innerWidth:390,addEventListener(){},console,CSS:{escape:x=>x},VUE:{demandes:[]},urlOk:()=>"",garder:o=>o.type+":"+o.tmdb};
ctx.window=ctx;vm.createContext(ctx);vm.runInContext(fs.readFileSync(process.argv[2],"utf8"),ctx);
const X=ctx.dmEssai,q=JSON.parse(fs.readFileSync(0,"utf8"));console.log(JSON.stringify(q.map(d=>X.html([d]))));
"""
    base = {"type": "movie", "tmdb": 41, "titre": "Minuit à Cervolle", "code": "bloque", "section": "encours", "demande_le": "28 déc."}
    L = [dict(base, trident={"court": COURT, "detail": DET}), dict(base, trident={"court": COURT, "detail": DET, "fusion": {"dl": "LONG0003", "etat": "erreur", "libelle": "Échec de la fusion"}}),
         dict(base, blocage="nom illisible")]
    with tempfile.NamedTemporaryFile("w", suffix=".cjs", encoding="utf-8") as f:
        f.write(NODE)
        f.flush()
        p = subprocess.run(["node", f.name, os.path.join(APP, "demandes.js")], input=json.dumps(L), capture_output=True, text=True, timeout=60)
    verifier("node : demandes.js s'exécute", p.returncode == 0, p.stderr[-500:])
    H = json.loads(p.stdout) if p.returncode == 0 else ["", "", ""]
    verifier("carte : fusion possible -> classe dm-att (doré)", 'class="dm-c g-souci suivi dm-att"' in H[0], H[0][:300])
    verifier("carte : fusion en échec -> pas de dm-att (rouge)", "dm-att" not in H[1] and "g-souci" in H[1])
    verifier("carte : blocage ordinaire -> pas de dm-att (rouge comme avant)", "dm-att" not in H[2] and "g-souci" in H[2])
    verifier("carte : CSS doré pour .dm-att, rouge gardé pour .g-souci", "#vue-demandes .dm-att .dm-e,#vue-demandes .dm-att .dm-fr .souci{color:var(--laiton)}" in js1 and "#vue-demandes .g-souci .dm-e{color:var(--bad)}" in js1)

    print("Code de la page")
    srv, js1, js2, js3, pg, sw = (lire_app(n) for n in ("serveur.py", "demandes.js", "design.js", "design_suite.js", "page.html", "sw.js"))
    tr = lire_app("trident.py")
    verifier("trident.py : lecture seule (aucun open en écriture, aucun subprocess, aucun réseau)", not re.search(r"open\([^)]*[\"'][wa+]|subprocess|urllib|socket|os\.system|\.write\(", tr))
    # trident-bouton-20261229 : le bouton « Fusionner » (trident_fusion.py, POST /w/trident/fusion) DÉPOSE une demande ; la page ne lance jamais l'outil
    verifier("aucun lancement de trident-fusion.py dans l'application (le bouton dépose une demande : trident_fusion.py)", not re.search(r"trident-fusion\.py|subprocess[^\n]*fusion", srv + tr + js1 + js2 + js3 + lire_app("trident_fusion.py")) and "do_POST" in srv)
    verifier("serveur : champ « trident » ajouté à la demande, seulement si bloqué", '"trident": trident_texte(genre, t, mine, maintenant) if code == "bloque" else None' in srv)
    verifier("JS : les textes sont échappés (esc, en tête par esc(E.t)) ou passés par T()", "esc(E.t)" in js2 and "esc(d.trident.detail)" in js2 and "T(d.trident.court)" in js1 and "esc(x.s)" in js3)
    verifier("JS : pas de nouvelle écriture dans le DOM au repos (aucun setInterval / observer ajouté)", not re.search(r"trident[^\n]*(setInterval|MutationObserver|innerHTML\s*=)", js1 + js2 + js3))
    verifier("JS : aucun émoji dans les lignes ajoutées", not re.search("[\U0001F300-\U0001FAFF\u2600-\u27BF]", "\n".join(l for l in (js1 + js2 + js3).split("\n") if "trident-textes-20261229" in l)))
    vv = lambda n: int((re.search(r'src="/%s\.js\?v=(\d+)"' % n, pg) or [0, 0])[1])
    verifier("page.html : design.js v41 et plus, demandes.js v4 et plus, design_suite.js v3 et plus (textes du Trident)", vv("design") >= 41 and vv("demandes") >= 4 and vv("design_suite") >= 3)
    verifier("sw.js : CACHE au moins demandes-v97", int((re.search(r'const CACHE = "demandes-v(\d+)"', sw) or [0, 0])[1]) >= 97)
    for n, m in (("demandes.js", "Arrêté pendant le rangement"), ("design.js", "Cette demande est bloquée"), ("design_suite.js", "Rangement bloqué")):
        verifier("%s : sans trident, le texte d'avant est conservé" % n, m in lire_app(n))
finally:
    shutil.rmtree(D, ignore_errors=True)
print("\n%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
