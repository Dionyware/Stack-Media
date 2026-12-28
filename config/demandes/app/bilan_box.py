# -*- coding: utf-8 -*-
"""bilan_box : ce que l'add-on « Mon bilan » de la télé affiche (bilan-box-20261228). Module de media-demandes PROPOSÉ, pas encore branché :
voir plan/lumiere-20261227/BILAN-BOX.md. Lecture seule, aucune requête vers la box, aucun nouveau fichier de données.

GET /api/bilan-box   profil : en-tête X-Profil, sinon profil actif de la TV. Même accès que /api/tv/profil.
  en_cours : la liste « Reprendre » de l'accueil de la page (même règle, mêmes titres retirés), sans les épisodes suivants, avec la position ;
  entiers  : vu EN ENTIER, d'après le seul journal de visionnage.
Vu en entier = une séance mesurée est arrivée à la fin ET les séances couvrent au moins 70 % de la durée. Un saut n'est pas couvert, un passage revu ne
compte qu'une fois. Un marquage, une note ou un « lu » de Kodi ne suffisent jamais. 70 % et pas 90 : génériques passés, et relevé une fois par minute.
Un « non vu » posé après retire le titre. Après une fin, le compte repart de zéro : c'est ainsi qu'un deuxième visionnage est compté."""
import sys, time

PART, MIN_S = 0.70, 180
MAX_TITRES = 200


def _n(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else 0


def _id(x):
    try:
        return max(0, int(x))
    except (TypeError, ValueError):
        return 0


def mesuree(x):
    return not x.get("reconstitue") and x.get("origine") != "marquage" and _n(x.get("vu_s")) > 0


def couverture(seances):
    """[pur] Secondes du titre couvertes par ces séances (réunion des passages : [arrivée - temps vu, arrivée])."""
    L = []
    for x in seances:
        v = _n(x.get("vu_s"))
        a = max(0, _n(x.get("pos_fin")) - v)
        L.append((a, a + v))
    total, fin = 0, 0
    for a, b in sorted(L):
        total += max(0, b - max(a, fin))
        fin = max(fin, b)
    return total


def visionnages(seances):
    """[pur] Dates (epoch) des visionnages entiers d'un titre, dans l'ordre."""
    out, cours = [], []
    for x in sorted(filter(mesuree, seances), key=lambda x: _n(x.get("debut"))):
        cours.append(x)
        if not x.get("termine"):
            continue
        duree, c = max(_n(y.get("duree")) for y in cours), couverture(cours)
        if duree and c >= MIN_S and c >= PART * duree:
            out.append(int(_n(x.get("fin")) or x["debut"]))
        cours = []
    return out


def entiers(J, vu=lambda genre, tmdb, se: True, nom=lambda genre, tmdb: {}):
    """[pur] Séances d'un profil -> titres vus en entier, le plus récent d'abord. vu : le titre est-il encore « vu » ? nom : {titre, annee, affiche}."""
    par, dits = {}, {}
    for x in J:
        if x.get("type") == "movie" and _id(x.get("tmdb")):
            k = ("movie", _id(x["tmdb"]), None)
        elif x.get("type") == "episode" and _id(x.get("tmdb_serie")) and isinstance(x.get("s"), int) and isinstance(x.get("e"), int):
            k = ("tv", _id(x["tmdb_serie"]), (x["s"], x["e"]))
        else:
            continue
        par.setdefault(k, []).append(x)
        dits[k[:2]] = x.get("serie") or x.get("titre") if k[0] == "tv" else x.get("titre")
    out = {}
    for (g, t, se), L in par.items():
        v = visionnages(L)
        if not v or not vu(g, t, se):
            continue
        i = nom(g, t) or {}
        c = out.setdefault((g, t), {"genre": g, "tmdb": t, "titre": i.get("titre") or dits[(g, t)] or "", "annee": i.get("annee"), "affiche": i.get("affiche") or "", "quand": 0})
        c["quand"] = max(c["quand"], v[-1])
        if g == "movie":
            c["fois"] = len(v)
        else:
            c.setdefault("episodes", []).append({"s": se[0], "e": se[1], "quand": v[-1], "fois": len(v)})
    for c in out.values():
        if "episodes" in c:
            c["episodes"].sort(key=lambda e: (e["s"], e["e"]))
    return sorted(out.values(), key=lambda c: -c["quand"])


# ---------------------------------------------------------------- station (modules de media-demandes)
def _index():
    A, F = sys.modules["accueil"], {}
    for x in A.l_(A.lire("fiches/index.json").get("titres")):
        x = A.d_(x)
        F[(A.genre_de(x), A.tmdb_de(x))] = {"titre": A.t_(x.get("titre")), "annee": x.get("annee"), "affiche": A.t_(x.get("affiche"))}
    return F


def _affiche(u):      # l'index donne /data/fonctions/images/<nom> ; la page sert ces images par images_loc
    I = sys.modules.get("images_loc")
    return u if u.startswith("https://") or not I else I.url(u)


def _en_cours(pid, enfant, V):
    A, out = sys.modules["accueil"], []
    for x in A.reprises(pid, enfant):
        if x.get("suite"):
            continue
        k = ("movie", x["tmdb"]) if x["type"] == "movie" else ("tv", x["tmdb"], x["s"], x["e"])
        en = ((V or {}).get("entames") or {}).get(k) or {}
        out.append({"genre": x["type"], "tmdb": x["tmdb"], "titre": x["titre"], "annee": x.get("annee"), "affiche": x.get("poster") or "", "s": x.get("s"), "e": x.get("e"),
                    "pos": en.get("pos"), "duree": en.get("duree"), "t": en.get("t"), "pct": x.get("pct"), "reste_min": x.get("reste")})
    return out


def calculer(pid):
    F, R, vues = sys.modules["foyer"], sys.modules["retro"], sys.modules.get("vues")
    p, enfant = F.trouver(pid) or {}, bool(F.enfant(pid))
    V = vues.de(pid) if vues else None
    tous = R.journal()
    ids = {str(s.get("titre") or "").lower(): t for t, s in ((V or {}).get("series") or {}).items() if isinstance(t, int)}
    J = []
    for x in F.attribuer_journal(tous):
        if x.get("qui") != pid:
            continue
        if x.get("type") == "episode" and not _id(x.get("tmdb_serie")):      # anciennes lignes : la série est dans « tmdb », sinon seulement nommée
            x = dict(x, tmdb_serie=_id(x.get("tmdb")) or ids.get(str(x.get("serie") or "").lower()))
        J.append(x)
    index = _index()

    def vu(g, t, se):
        if not V:
            return True
        return t in V["films"] if g == "movie" else se in ((V["series"].get(t) or {}).get("vus_ep") or {})
    L = entiers(J, vu, lambda g, t: index.get((g, t)))
    C = _en_cours(pid, enfant, V)
    if enfant:                                     # la réponse ne passe pas par le filtre des /w/* : il est appliqué ici, titre par titre
        G = sys.modules["filtre_enfants"]
        L, C = ([dict(x, enfants=True) for x in l if not G.refuse(x["genre"], x["tmdb"], x["titre"])] for l in (L, C))
    films, series = [x for x in L if x["genre"] == "movie"], [x for x in L if x["genre"] == "tv"]
    for x in L + C:
        x["affiche"] = _affiche(x["affiche"])
    return {"ok": True, "v": 1, "profil": pid, "nom": p.get("nom") or pid, "enfant": enfant, "maj": int(time.time()),
            "depuis": min((x["debut"] for x in tous if mesuree(x)), default=None), "en_cours": C, "entiers": L[:MAX_TITRES],
            "totaux": {"films": len(films), "series": len(series), "episodes": sum(len(x["episodes"]) for x in series)}}


def route(h, meth, chemin):
    if chemin != "/api/bilan-box" or meth != "GET":
        return False
    if not h.exiger_web():
        return True
    F = sys.modules["foyer"]
    pid = F.qui() or F.tv_vue_cache()["profil"]
    if h.profil_impose() == "enfants" and not F.enfant(pid):
        pid = "enfants"
    h.envoyer(200, calculer(pid))
    return True
