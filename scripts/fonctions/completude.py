#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""completude.py (fiches-completes-20261228) : taux de remplissage des fiches des titres PRÉSENTS, champ par champ. Lecture seule de la médiathèque.

Calcul automatique : fonctions.py l'appelle à chaque passage de media-fonctions-calcul (06:35, 12:40, 17:25, 21:40) et écrit completude.json
(mesure du moment, titres incomplets, un point par jour sur 90 jours). Aucune unité de plus, aucun réseau.
Sources : fiches/<cle>.json et images.json (calcul local), dispo.db (résumé, note : fiches gardées par la page).
Un champ vide n'a pas de reprise à part : la page redemande la fiche en ligne à l'ouverture (12 h de cache), releve.py relit Radarr et Sonarr
quatre fois par jour (distributions vides comprises), episodes_fr.py redemande chaque semaine une série où un titre français manque.

usage : completude.py --simuler          mesure et affiche, n'écrit rien
        completude.py --page [--max N]   mesure ce que la page SERT (GET /w/fiche sur 127.0.0.1:8480, une à la fois, 0,4 s de pause ; environ
                                         13 minutes pour 1 200 titres) ; n'écrit rien. La page peut redemander la fiche en ligne si la sienne est périmée."""
import json, os, re, sys, time, urllib.request

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fonctions_commun as F  # noqa: E402

PAGE = os.environ.get("COMPLETUDE_PAGE", "http://127.0.0.1:8480")
JOURS_HISTORIQUE, MAX_LISTE = 90, 60
NON_LATIN = re.compile(r"[\u0370-\u1cff\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
LATIN = re.compile(r"[A-Za-zÀ-ÿ0-9]")
MOTS_EN = {"the", "and", "of", "is", "his", "with", "her", "their", "when", "who", "from", "as"}
MOTS_FR = {"le", "la", "les", "des", "une", "est", "et", "dans", "qui", "un", "du", "pour", "son", "sa"}
GENERIQUE = re.compile(r"^\s*épisode\s*\d+\s*$", re.I)
CAUSES = {"titre": "titre français absent de la base en ligne", "resume": "résumé absent de la base en ligne, ou fiche jamais ouverte",
          "resume_fr": "résumé français absent de la base en ligne", "annee": "année absente", "duree": "durée non mesurée et absente de la base",
          "genres": "genres absents de la base en ligne", "age": "classification française absente chez Radarr ou Sonarr",
          "distribution": "distribution absente de la base en ligne", "noms_latins": "nom écrit en japonais, coréen… sans équivalent connu ici",
          "realisation": "réalisation absente de la base en ligne", "note": "aucun vote dans la base en ligne", "affiche": "aucune affiche dans la base en ligne",
          "fond": "aucune image de fond dans la base en ligne", "logo": "aucun logo dans la base de Radarr ou Sonarr",
          "bande_annonce": "aucune vidéo dans la base en ligne ; la page en cherche une au clic",
          "episodes_fr": "titre français absent, générique, ou numérotation différente", "episodes_duree": "durée absente", "episodes_image": "image pas encore relevée ou absente"}


def anglais(t):
    m = re.findall(r"[a-zàâéèêç]+", str(t or "").lower())
    return sum(x in MOTS_EN for x in m) > sum(x in MOTS_FR for x in m)


def metas(chemin=None):
    """{cle de fiche: méta} gardées par la page (dispo.db), lues sans écrire ; {} si la base est absente."""
    out = {}
    try:
        c = F.sqlite_ro(chemin or os.path.join(F.DATA, "dispo.db"))
        for r in c.execute("select cle, json from meta where cle like 'movie:%' or cle like 'tv:%'"):
            g, t = r["cle"].split(":", 1)
            try:
                out[("film-" if g == "movie" else "serie-") + t] = json.loads(r["json"])
            except ValueError:
                pass
        c.close()
    except Exception:
        pass
    return out


def champs_locaux(x, m, im):
    """{champ: rempli} d'une fiche calculée par la station (x), de la méta gardée par la page (m) et des images locales (im)."""
    film, eps = x.get("genre") == "movie", [e for s in x.get("saisons") or [] for e in s.get("episodes") or [] if e.get("etat") in F.PRESENT]
    noms = list(x.get("distribution") or [])
    out = {"titre": bool(LATIN.search(x.get("titre") or "")), "resume": bool(m.get("resume")), "resume_fr": bool(m.get("resume")) and not anglais(m["resume"]),
           "annee": bool(x.get("annee")), "duree": bool(x.get("duree_min")), "genres": bool(x.get("genres")), "age": bool(x.get("classification")),
           "distribution": bool(noms or x.get("roles")), "noms_latins": not any(NON_LATIN.search(n) for n in noms), "note": bool(m.get("note")),
           "affiche": bool(im.get("affiche")), "fond": bool(im.get("paysage")), "logo": bool(im.get("logo"))}
    if film:
        out["realisation"] = bool(x.get("realisateurs"))
    return out, eps


def champs_page(f):
    """{champ: rempli} d'une réponse de GET /w/fiche."""
    c = f.get("casting") or []
    out = {"titre": bool(LATIN.search(f.get("titre") or "")), "resume": bool(f.get("resume")), "resume_fr": bool(f.get("resume")) and not anglais(f["resume"]),
           "resume_entier": bool(f.get("resume")) and not (len(f["resume"]) >= 418 and not re.search(r"[.!?…»\")\]]$", f["resume"])),
           "annee": bool(f.get("annee")), "duree": bool(f.get("duree")), "genres": bool(f.get("genres")), "age": bool(f.get("certif")), "distribution": bool(c),
           "noms_latins": not any(NON_LATIN.search(x.get("nom") or "") for x in c), "note": bool(f.get("note")), "affiche": bool(f.get("poster")),
           "fond": bool(f.get("fanart")), "bande_annonce": bool(f.get("youtube"))}
    if f.get("type") == "movie":
        out["realisation"] = bool(f.get("realisation"))
    return out


def _ajouter(R, champs, titre):
    for k, ok in champs.items():
        x = R.setdefault(k, {"remplis": 0, "total": 0, "manquants": []})
        x["total"] += 1
        x["remplis"] += bool(ok)
        if not ok:
            x["manquants"].append(titre)


def _finir(R):
    for k, x in R.items():
        x["manque"] = len(x["manquants"])
        x["manquants"] = sorted(x["manquants"])[:MAX_LISTE]
        if x["manque"] and k in CAUSES:
            x["cause"] = CAUSES[k]
    return R


def calculer(fiches, images, m, precedent=None):
    """-> contenu de completude.json. fiches : {cle: fiche} ; precedent : completude.json d'avant (historique)."""
    films, series, ep = {}, {}, {"episodes_fr": [0, 0], "episodes_duree": [0, 0], "episodes_image": [0, 0]}
    for cle, x in fiches.items():
        ch, eps = champs_locaux(x, m.get(cle) or {}, images.get(cle) or {})
        _ajouter(films if x.get("genre") == "movie" else series, ch, cle)
        for e in eps:
            for k, ok in (("episodes_fr", bool(e.get("titre_fr")) or bool(GENERIQUE.match(e.get("titre") or ""))), ("episodes_duree", bool(e.get("duree_min"))),
                          ("episodes_image", bool(e.get("image")))):
                ep[k][0] += ok
                ep[k][1] += 1
    films, series = _finir(films), _finir(series)
    for k, (a, b) in ep.items():
        series[k] = {"remplis": a, "total": b, "manque": b - a, "cause": CAUSES[k]} if b > a else {"remplis": a, "total": b, "manque": 0}
    h = dict((precedent or {}).get("historique") or {})
    h[F.aujourdhui().isoformat()] = {"films": {k: [v["remplis"], v["total"]] for k, v in films.items()}, "series": {k: [v["remplis"], v["total"]] for k, v in series.items()}}
    return {"genere": F.date_courte(F.aujourdhui()), "maj": int(F.maintenant()),
            "forme": "films|series{champ: {remplis, total, manque, manquants[cle] (60 au plus), cause}} ; historique{AAAA-MM-JJ: {films|series{champ: [remplis, total]}}} (90 jours)",
            "films": films, "series": series, "historique": {k: h[k] for k in sorted(h)[-JOURS_HISTORIQUE:]}}


def lire_page(cles, pause=0.4):
    out = {}
    for c in cles:
        g, t = ("movie" if c.startswith("film-") else "tv"), c.rsplit("-", 1)[1]
        r = urllib.request.Request("%s/w/fiche?type=%s&tmdb=%s&profil=parent" % (PAGE, g, t), headers={"X-Essai-Navigateur": "1"})
        try:
            with urllib.request.urlopen(r, timeout=60) as f:
                out[c] = json.load(f)
        except (OSError, ValueError) as e:
            print("illisible : %s (%s)" % (c, type(e).__name__), file=sys.stderr)
        time.sleep(pause)
    return out


def afficher(d):
    for g in ("films", "series"):
        print(g)
        for k, x in d[g].items():
            print("  %-16s %5d / %-5d %5.1f %%  %s" % (k, x["remplis"], x["total"], 100.0 * x["remplis"] / (x["total"] or 1), ", ".join(x.get("manquants") or [])[:90]))


def main(a):
    if not a or a[0] not in ("--simuler", "--page"):
        print("usage : completude.py --simuler | --page [--max N]", file=sys.stderr)
        return 2
    d = os.path.join(F.SORTIE, "fiches")
    cles = [n[:-5] for n in sorted(os.listdir(d)) if n.endswith(".json") and n != "index.json"] if os.path.isdir(d) else []
    if a[0] == "--page":
        n = int(a[a.index("--max") + 1]) if "--max" in a else None
        R = {"films": {}, "series": {}}
        for c, f in lire_page([c for c in cles if "tvdb" not in c][:n]).items():
            _ajouter(R["films" if c.startswith("film-") else "series"], champs_page(f), c)
        afficher({k: _finir(v) for k, v in R.items()})
        return 0
    fi = {c: F.lire_json(os.path.join(d, c + ".json"), {}) or {} for c in cles}
    afficher(calculer(fi, (F.lire_json(os.path.join(F.SORTIE, "images.json"), {}) or {}).get("titres") or {}, metas()))
    print("simulation : rien n'est écrit")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
