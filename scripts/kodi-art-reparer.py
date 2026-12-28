#!/usr/bin/env python3
"""Répare dans la bibliothèque Kodi les illustrations dont l'adresse http(s) contient un espace non encodé.

Kodi refuse ces adresses (« URL using bad/illegal format »), retente à chaque affichage et remplit kodi.log, alors que l'image
existe une fois l'adresse encodée (cas des « seasonthumb » de fanart.tv : « Greys Anatomy (10).jpg »). Le script encode
l'adresse, vérifie que l'image répond (HEAD 200, type image), puis la réécrit par VideoLibrary.Set*Details. Rien n'est supprimé.

  kodi-art-reparer.py --simuler | --appliquer

chaine-kodi-20261228 (constat : les 34 adresses réparées le 18/12 à 18:31 étaient de nouveau fautives le 28/12, mêmes saisons, plus 8
autres : l'actualisation des séries du 19/12, kodi-series-fr.py, a relu fanart.tv et reposé les adresses d'origine) :
  - le script est fait pour repasser chaque nuit (unité media-kodi-coherence, préparée, pas installée) : une actualisation ou un nouveau
    scan ne laisse plus les adresses fautives que jusqu'au passage suivant ; rien à réparer = aucune écriture, aucun verrou pris ;
  - la bibliothèque n'est plus lue pendant une lecture, même en simulation (avant : seule l'écriture était gardée) ;
  - KODI-VERROU respecté dans les deux modes, et PRIS par création exclusive (kodi_verrou) pendant l'écriture : avant, open(VERROU, "w")
    puis suppression sans contrôle, qui pouvait écraser puis retirer le verrou d'un autre ;
  - une lecture qui démarre pendant les écritures arrête la passe (la suite au passage suivant) ;
  - les saisons sont lues en UN appel (VideoLibrary.GetSeasons sans tvshowid) au lieu d'un appel par série (100 appels pour 100 séries).
Garde-fous : Kodi injoignable = report sans erreur, image introuvable une fois encodée = adresse laissée telle quelle et signalée.
Les valeurs d'origine sont journalisées dans /srv/media-stack/sauvegardes/kodi-art-reparer/ avant écriture (retour : réécrire « avant »
par la même méthode). KODI_ART_SANS_CONTROLE=1 : pas de contrôle HEAD de l'image (essais hors ligne seulement)."""
import json, os, sys, time, urllib.parse, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc
import kodi_verrou as kv, verrous

PILE = "/srv/media-stack"; JOURNAL = PILE + "/sauvegardes/kodi-art-reparer"


def rpc(methode, params=None, delai=120):
    return lc.kodi_rpc(methode, params, timeout=delai)      # lib_commun.kodi_rpc (22/12/2026) : repli CPL, liste noire, erreurs claires


def brute(v):
    return urllib.parse.unquote(v[len("image://"):].rstrip("/")) if v.startswith("image://") else v


def encodee(u):
    p = urllib.parse.urlsplit(u)
    return urllib.parse.urlunsplit((p.scheme, p.netloc, urllib.parse.quote(p.path, safe="/()"), urllib.parse.quote(p.query, safe="=&"), ""))


def fautive(v):
    """Adresse http(s) avec un espace non encodé -> adresse d'origine décodée, sinon None."""
    u = brute(v or "")
    return u if u.startswith(("http://", "https://")) and " " in u else None


def repond(u, cache={}):
    if os.environ.get("KODI_ART_SANS_CONTROLE") == "1":
        return True
    if u not in cache:
        try:
            r = urllib.request.urlopen(urllib.request.Request(u, method="HEAD", headers={"User-Agent": "Mozilla/5.0"}), timeout=20)
            cache[u] = r.status == 200 and (r.headers.get("Content-Type") or "").startswith("image/")
        except Exception:
            cache[u] = False
    return cache[u]


def cibles_de(films, series, saisons):
    """-> [(méthode, clé d'identifiant, identifiant, libellé, type d'art, valeur d'origine)] ; les illustrations héritées (« set. », « tvshow. »)
    appartiennent à une autre fiche et ne sont pas réécrites ici."""
    cibles = []
    for m in films:
        cibles += [("VideoLibrary.SetMovieDetails", "movieid", m["movieid"], m.get("title") or m.get("label") or "?", k, v)
                   for k, v in (m.get("art") or {}).items() if not k.startswith("set.")]
    noms = {}
    for t in series:
        noms[t["tvshowid"]] = t.get("title") or t.get("label") or "?"
        cibles += [("VideoLibrary.SetTVShowDetails", "tvshowid", t["tvshowid"], noms[t["tvshowid"]], k, v) for k, v in (t.get("art") or {}).items()]
    for s in saisons:
        cibles += [("VideoLibrary.SetSeasonDetails", "seasonid", s["seasonid"], "%s S%02d" % (noms.get(s.get("tvshowid"), "?"), s.get("season", 0)), k, v)
                   for k, v in (s.get("art") or {}).items() if not k.startswith("tvshow.")]
    return cibles


def lire_cibles():
    films = rpc("VideoLibrary.GetMovies", {"properties": ["title", "art"]}, 180).get("movies", [])
    series = rpc("VideoLibrary.GetTVShows", {"properties": ["title", "art"]}).get("tvshows", [])
    saisons = rpc("VideoLibrary.GetSeasons", {"properties": ["season", "art", "tvshowid"]}, 180).get("seasons", [])
    return cibles_de(films, series, saisons)


def trier(cibles):
    a_faire, introuvables = [], []
    for meth, cle, ident, lib, k, v in cibles:
        u = fautive(v)
        if u is None:
            continue
        e = encodee(u)
        (a_faire if repond(e) else introuvables).append((meth, cle, ident, lib, k, v, e))
    return a_faire, introuvables


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("--simuler", "--appliquer"):
        print("usage : kodi-art-reparer.py --simuler | --appliquer", file=sys.stderr); return 2
    appliquer = sys.argv[1] == "--appliquer"
    if os.path.exists(kv.chemin()):
        print("KODI-VERROU présent (%s) : reporté" % kv.porteur()); return 0
    try:
        rpc("JSONRPC.Ping", delai=8)
        lecture = rpc("Player.GetActivePlayers", delai=10)
    except Exception as e:
        print(f"Kodi injoignable ({type(e).__name__}) : reporté"); return 0
    if lecture:
        print("lecture en cours : la bibliothèque n'est pas lue, reporté"); return 0
    cibles = lire_cibles()
    a_faire, introuvables = trier(cibles)
    print(f"{len(cibles)} illustrations examinées ; {len(a_faire)} à réparer ; {len(introuvables)} dont l'image reste introuvable")
    for x in introuvables:
        print(f"  introuvable, laissée : {x[3]} [{x[4]}] {brute(x[5])}")
    for x in a_faire:
        print(f"  à réparer : {x[3]} [{x[4]}] … {x[6].rsplit('/', 1)[1]}")
    if not appliquer or not a_faire:
        return 0
    verrous.sigterm()                                   # SIGTERM -> SystemExit : le bloc finally rend le verrou
    tient = kv.prendre("kodi-art-reparer", "adresses d'illustrations")
    if not tient:
        print("KODI-VERROU pris entre-temps (%s) : reporté" % kv.porteur()); return 0
    faits = 0
    try:
        os.makedirs(JOURNAL, exist_ok=True)
        nom, n = f"{JOURNAL}/{time.strftime('%Y%m%d-%H%M%S')}", 0
        while os.path.exists(nom + (f"-{n}" if n else "") + ".json"):      # jamais d'écrasement d'un journal d'avant
            n += 1
        with open(nom + (f"-{n}" if n else "") + ".json", "x", encoding="utf-8") as j:
            json.dump([{"methode": x[0], x[1]: x[2], "libelle": x[3], "art": x[4], "avant": x[5], "apres": x[6]} for x in a_faire],
                      j, ensure_ascii=False, indent=1)
        for meth, cle, ident, lib, k, v, e in a_faire:
            if rpc("Player.GetActivePlayers", delai=10):
                print(f"lecture démarrée : {faits} adresse(s) réparée(s), la suite au prochain passage"); return 0
            rpc(meth, {cle: ident, "art": {k: e}}, 30)
            faits += 1
    finally:
        kv.rendre(tient)
    print(f"terminé : {faits} adresse(s) réparée(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
