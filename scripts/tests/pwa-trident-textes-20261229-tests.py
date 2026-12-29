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
    verifier("fusions[] : court", r and r["court"] == "Arrivé. Fusion possible avec votre copie du Trident", r)
    verifier("fusions[] : détail (décalage arrondi)", r and r["detail"] == "Image, VO et sous-titres du nouveau fichier ; votre VF est gardée (recalée de 1240 ms). Rien n'est fait sans vous.", r)
    r = t("movie", 12, ["BBB222"])
    verifier("refus « fusion refusée » : court", r and r["court"] == "Arrivé, mais pas fusionnable avec votre copie", r)
    verifier("refus : détail = la raison sans le préfixe", r and r["detail"] == "fusion refusée : durées différentes (7 200 s contre 7 320 s)", r)
    r = t("movie", 13, ["CCC333"])
    verifier("raison « reportée » : vérification, sans détail", r == {"court": "Arrivé. Vérification en cours avec votre copie du Trident", "detail": ""}, r)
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
    verifier("tout possible : « (3 épisodes) »", r and r["court"] == "Arrivé. Fusion possible avec votre copie du Trident (3 épisodes)", r)
    verifier("tout possible : détail", r and r["detail"] == "Image, VO et sous-titres des nouveaux fichiers ; votre VF est gardée. Rien n'est fait sans vous.", r)
    r = t("tv", 22, ["ser2"])
    verifier("refusés : « Fusion possible pour 2 épisodes sur 3 »", r and r["court"] == "Arrivé. Fusion possible pour 2 épisodes sur 3", r)
    verifier("refusés : nom et raison de l'épisode refusé", r and "Serie Mixte S01E03 : durées différentes" in r["detail"], r)
    verifier("refusés : phrase finale", r and r["detail"].endswith("Les épisodes refusés gardent votre copie ; le fichier arrivé reste en attente."), r)
    r = t("tv", 23, ["SER3"])
    verifier("en attente : « Vérification en cours (k/N) »", r and r["court"] == "Arrivé. Vérification en cours avec votre copie du Trident (1/4)", r)
    verifier("en attente : aucun détail", r and r["detail"] == "", r)
    r = t("tv", 24, ["SER4"])
    verifier("refus de série : pas fusionnable", r and r["court"] == "Arrivé, mais pas fusionnable avec votre copie", r)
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
    verifier("fiche : texte = texte court", c["film"]["texte"] == "Arrivé. Fusion possible avec votre copie du Trident", c["film"])
    verifier("fiche : sous = détail", c["film"]["sous"].endswith("Rien n'est fait sans vous."), c["film"])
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

    print("Code de la page")
    srv, js1, js2, js3, pg, sw = (lire_app(n) for n in ("serveur.py", "demandes.js", "design.js", "design_suite.js", "page.html", "sw.js"))
    tr = lire_app("trident.py")
    verifier("trident.py : lecture seule (aucun open en écriture, aucun subprocess, aucun réseau)", not re.search(r"open\([^)]*[\"'][wa+]|subprocess|urllib|socket|os\.system|\.write\(", tr))
    verifier("aucune route POST ni lancement de trident-fusion.py dans l'application", not re.search(r"trident-fusion|trident_fusion", srv + tr + js1 + js2 + js3) and "do_POST" in srv and "/fusion" not in srv.lower().replace("fusion possible", ""))
    verifier("serveur : champ « trident » ajouté à la demande, seulement si bloqué", '"trident": trident_texte(genre, t, mine, maintenant) if code == "bloque" else None' in srv)
    verifier("JS : les textes sont échappés (esc) ou passés par T()", "esc(d.trident.court)" in js2 and "esc(d.trident.detail)" in js2 and "T(d.trident.court)" in js1)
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
