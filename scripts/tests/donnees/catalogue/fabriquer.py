#!/usr/bin/env python3
"""fabriquer.py (essais-donnees-20261227) : refait l'EXTRAIT ANONYMISÉ du catalogue de la station utilisé par les essais de la recherche
par critères quand les vraies données sont absentes (arbre de travail). LECTURE SEULE de la racine donnée ; n'écrit que dans ce dossier.

Sortie : catalogue.json = {fiches_index: [...], fiches: {cle: {realisateurs, distribution}}, recherche: {entrees, personnes},
radarr: [[TmdbId, Ratings, OriginalLanguage, Studio, CollectionTitle, Keywords]], sonarr: [[TmdbId, Ratings, OriginalLanguage, Seasons, Network, Overview]]}.
Anonymisation : « vu » rangé sous le profil générique « parent » (comme le kit public), aucune date d'ajout, aucune affiche, aucun
chemin de fichier ; seulement des titres et des noms publics (TMDb). Choix : les titres des personnes, sagas, studios et titres que
citent les bancs, plus un échantillon fixe (genres, Dolby Vision, enfants, séries, noir et blanc) pour les contrôles de résultats.
usage : python3 -I fabriquer.py [RACINE]   (défaut /srv/media-stack)"""
import json, os, sqlite3, sys

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = sys.argv[1] if len(sys.argv) > 1 else "/srv/media-stack"
sys.path.insert(0, os.path.join(ICI, "..", "..", "..", "intelligence"))
import criteres as C

PERSONNES = ["tom cruise", "christopher nolan", "louis de funes", "denis villeneuve", "jodie foster", "scarlett johansson", "hayao miyazaki",
             "steven spielberg", "clint eastwood", "bryan cranston", "marion cotillard", "guillaume canet", "leonardo dicaprio",
             "quentin tarantino", "jean dujardin", "tom hanks", "martin scorsese", "brad pitt", "george clooney", "ryan gosling",
             "stanley kubrick", "keanu reeves"]
TITRES = ["oppenheimer", "dune", "mission impossible", "avatar", "gladiator", "monte cristo", "interstellar", "perfect days", "zootopie",
          "inception", "star wars", "seigneur des anneaux", "harry potter", "toy story"]
SAGAS = ["james bond", "star wars", "seigneur des anneaux", "mission impossible"]
STUDIOS = ["Pixar", "Marvel", "Disney", "Ghibli", "DreamWorks", "Warner"]
PROFIL = "parent"


def lignes(db, req):
    c = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=5)
    try:
        return c.execute(req).fetchall()
    finally:
        c.close()


def main():
    data = os.path.join(RACINE, "config/demandes/data")
    idx = json.load(open(os.path.join(data, "fonctions/fiches/index.json"), encoding="utf-8"))
    rech = json.load(open(os.path.join(data, "intelligence/recherche/index.json"), encoding="utf-8"))
    cat = C.construire_catalogue(RACINE)
    lex, items = cat["lexique"], {it["cle"]: it for it in cat["items"]}
    choix = set()
    for p in PERSONNES:
        choix |= set(lex["personnes"].get(C.norm(p)) or [])
    for sg in SAGAS:
        choix |= set((lex.get("sagas") or {}).get(sg) or [])
    for it in cat["items"]:
        t = C.norm(it.get("titre") or "")
        if any(x in t for x in TITRES):
            choix.add(it["cle"])
    # échantillon fixe (ordre des clés : reproductible) pour les studios et les contrôles de résultats
    trie = sorted(cat["items"], key=lambda it: it["cle"])
    for s in STUDIOS:
        choix |= {it["cle"] for it in [x for x in trie if s in (x.get("studios") or [])][:6]}
    for cond, n in ((lambda it: any("horreur" in g.lower() for g in it["genres"]), 8), (lambda it: it["dv"], 12),
                    (lambda it: it["enfants"], 12), (lambda it: it["type"] == "tv", 20), (lambda it: it["nb"], 4),
                    (lambda it: any("western" in g.lower() for g in it["genres"]), 6), (lambda it: bool(it["vu"]), 15),
                    (lambda it: it["ou"] == "mediatheque" and not it["vu"], 20)):
        choix |= {it["cle"] for it in [x for x in trie if cond(x)][:n]}
    media = {x["cle"] for x in idx["titres"]}
    index = []
    for x in idx["titres"]:
        if x["cle"] not in choix:
            continue
        y = {k: v for k, v in x.items() if k not in ("ajoute", "affiche", "installation", "entame")}
        y["vu"] = {PROFIL: True} if any((x.get("vu") or {}).values()) else {}
        y["affiche"] = None
        index.append(y)
    fiches = {}
    for c in sorted(choix & media):
        f = json.load(open(os.path.join(data, "fonctions/fiches/%s.json" % c), encoding="utf-8"))
        fiches[c] = {"realisateurs": f.get("realisateurs") or [], "distribution": (f.get("distribution") or [])[:12]}
    entrees = {k: {kk: vv for kk, vv in e.items() if kk != "texte"} for k, e in (rech.get("entrees") or {}).items() if e["id"] in choix}
    personnes = {k: sorted(i for i in ids if i in choix) for k, ids in (rech.get("personnes") or {}).items()}
    personnes = {k: v for k, v in personnes.items() if v}
    films = {int(c[5:]) for c in choix if c.startswith("film-")}
    series = {int(c[6:]) for c in choix if c.startswith("serie-")}
    def note(js):                         # seule la note retenue par criteres._note (TMDb, sinon IMDb/Trakt) est gardée
        v = C._note(js)
        return json.dumps({"tmdb": {"votes": 1, "value": v}}) if v else "{}"

    def mots(js):                         # seuls les mots-clés qui comptent (sujets, marques, noir et blanc)
        try:
            m = json.loads(js or "[]")
        except ValueError:
            return "[]"
        utiles = {k for _, _, kws in [(n, r, k) for n, _, r, k in C.MARQUES] for k in kws} | {"black and white"}
        return json.dumps([k for k in m if k in utiles or any(rx.fullmatch(k) for _, rx, _ in C.SUJETS_CLES)], ensure_ascii=False)

    radarr = [[r[0], note(r[1]), r[2], r[3], r[4], mots(r[5])] for r in lignes(os.path.join(RACINE, "config/radarr/radarr.db"),
                                      "select TmdbId, Ratings, OriginalLanguage, Studio, CollectionTitle, Keywords from MovieMetadata") if r[0] in films]
    def saisons(js):                      # seulement les numéros de saison (criteres compte les saisons > 0)
        try:
            return json.dumps([{"seasonNumber": x.get("seasonNumber")} for x in json.loads(js or "[]")])
        except (ValueError, AttributeError):
            return "[]"

    sonarr = [[r[0], note(r[1]), r[2], saisons(r[3]), r[4], r[5]] for r in lignes(os.path.join(RACINE, "config/sonarr/sonarr.db"),
                                      "select TmdbId, Ratings, OriginalLanguage, Seasons, Network, Overview from Series") if r[0] in series]
    out = {"_lisez_moi": "Extrait anonymisé du catalogue de la station pour les essais de la recherche par critères (essais-donnees-20261227). "
                         "Refait par fabriquer.py ; lu par scripts/tests/donnees_essai.py seulement quand les vraies données sont absentes. "
                         "Profil générique « %s » ; ni dates, ni affiches, ni chemins." % PROFIL,
           "fiches_index": sorted(index, key=lambda x: x["cle"]), "fiches": fiches,
           "recherche": {"entrees": dict(sorted(entrees.items())), "personnes": dict(sorted(personnes.items()))},
           "radarr": sorted(radarr), "sonarr": sorted(sonarr)}
    with open(os.path.join(ICI, "catalogue.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=0, sort_keys=False)
    print("extrait : %d titres de la médiathèque, %d entrées de recherche, %d films Radarr, %d séries Sonarr"
          % (len(index), len(entrees), len(radarr), len(sonarr)))


main()
