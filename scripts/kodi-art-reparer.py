#!/usr/bin/env python3
"""Répare dans la bibliothèque Kodi les illustrations dont l'adresse http(s) contient un espace non encodé.

Kodi refuse ces adresses (« URL using bad/illegal format »), retente à chaque affichage et remplit kodi.log, alors que l'image
existe une fois l'adresse encodée (cas des « seasonthumb » de fanart.tv : « Greys Anatomy (10).jpg »). Le script encode
l'adresse, vérifie que l'image répond (HEAD 200, type image), puis la réécrit par VideoLibrary.Set*Details. Rien n'est supprimé.

  kodi-art-reparer.py --simuler | --appliquer
  kodi-art-reparer.py --retour FICHIER [--simuler]     remet les adresses d'avant notées dans FICHIER (sauvegardes/kodi-art-reparer/<date>.json)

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
par la même méthode). KODI_ART_SANS_CONTROLE=1 : pas de contrôle HEAD de l'image (essais hors ligne seulement).

contre-lecture-20261229 (M3) : mêmes gardes que les autres écrivains de la bibliothèque :
  - box AU REPOS seulement (lib_commun.kodi_libre : aucune lecture, pause comprise, et télécommande au repos depuis 2 min) : avant, seule
    une lecture en cours reportait le passage ;
  - la lecture de la bibliothèque est gardée : box qui cesse de répondre ou réponse sans résultat = report, code 0, pas d'erreur brute ;
  - --retour FICHIER : remet l'adresse « avant » de chaque ligne du journal, par la même méthode, sous les mêmes gardes (KODI-VERROU
    respecté puis pris, box au repos, arrêt si une lecture démarre). Une adresse qui n'est plus celle que le script avait écrite
    (« apres ») est laissée : rien d'autre n'est défait. Rien à remettre = aucune écriture, aucun verrou."""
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


METHODES = {"VideoLibrary.SetMovieDetails": "movieid", "VideoLibrary.SetTVShowDetails": "tvshowid", "VideoLibrary.SetSeasonDetails": "seasonid"}
USAGE = "usage : kodi-art-reparer.py --simuler | --appliquer | --retour FICHIER [--simuler]"


def box_prete():
    """-> None si la bibliothèque peut être lue, sinon la raison du report. Aucune requête si KODI-VERROU est présent."""
    if os.path.exists(kv.chemin()):
        return "KODI-VERROU présent (%s)" % kv.porteur()
    try:
        rpc("JSONRPC.Ping", delai=8)
        lecture = rpc("Player.GetActivePlayers", delai=10)
    except Exception as e:
        return f"Kodi injoignable ({type(e).__name__})"
    if lecture:
        return "lecture en cours : la bibliothèque n'est pas lue"
    if not lc.kodi_libre():
        return "box occupée (télécommande utilisée depuis moins de 2 min, ou lecture qui démarre) : la bibliothèque n'est pas lue"
    return None


def ecrire_sous_verrou(motif, ecritures, journal=None):
    """ecritures : [(méthode, clé, identifiant, type d'art, adresse à écrire)]. KODI-VERROU pris par création exclusive, arrêt si une
    lecture démarre. -> (nombre d'écritures faites, raison de l'arrêt ou None)."""
    verrous.sigterm()                                   # SIGTERM -> SystemExit : le bloc finally rend le verrou
    tient = kv.prendre("kodi-art-reparer", motif)
    if not tient:
        return 0, "KODI-VERROU pris entre-temps (%s) : reporté" % kv.porteur()
    faits = 0
    try:
        if journal:
            journal()
        for meth, cle, ident, k, adresse in ecritures:
            if rpc("Player.GetActivePlayers", delai=10):
                return faits, "lecture démarrée"
            rpc(meth, {cle: ident, "art": {k: adresse}}, 30)
            faits += 1
    finally:
        kv.rendre(tient)
    return faits, None


def retour(fichier, simuler=False):
    """Remet les adresses d'avant d'un journal. Seules les adresses encore égales à celle que le script avait écrite sont remises."""
    try:
        with open(fichier, encoding="utf-8") as f:
            lignes = json.load(f)
        if not isinstance(lignes, list):
            raise ValueError("liste attendue")
        prevues = []
        for x in lignes:
            cle = METHODES[x["methode"]]
            if not (isinstance(x[cle], int) and all(isinstance(x[c], str) and x[c] for c in ("art", "avant", "apres"))):
                raise ValueError("ligne incomplète")
            prevues.append((x["methode"], cle, x[cle], x.get("libelle") or "?", x["art"], x["avant"], x["apres"]))
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"journal illisible ({type(e).__name__}) : {fichier}", file=sys.stderr); return 2
    raison = box_prete()
    if raison:
        print(raison + " : reporté"); return 0
    try:
        actuel = {(meth, ident, k): v for meth, _, ident, _, k, v in lire_cibles()}
    except Exception as e:
        print(f"lecture de la bibliothèque impossible ({type(e).__name__}) : reporté"); return 0
    a_remettre, laissees = [], 0
    for meth, cle, ident, lib, k, avant, apres in prevues:
        if brute(actuel.get((meth, ident, k)) or "") == apres:
            a_remettre.append((meth, cle, ident, k, brute(avant)))
            print(f"  à remettre : {lib} [{k}] {brute(avant)}")
        else:
            laissees += 1
            print(f"  laissée (absente, ou changée depuis la réparation) : {lib} [{k}]")
    print(f"{len(prevues)} ligne(s) au journal ; {len(a_remettre)} adresse(s) à remettre ; {laissees} laissée(s)")
    if simuler or not a_remettre:
        return 0
    faits, arret = ecrire_sous_verrou("retour des adresses d'illustrations", a_remettre)
    if arret and not faits and "KODI-VERROU" in arret:
        print(arret); return 0
    print(f"lecture démarrée : {faits} adresse(s) remise(s), relancer la même commande pour la suite" if arret
          else f"terminé : {faits} adresse(s) remise(s)")
    return 0


def main():
    a = sys.argv[1:]
    if a[:1] == ["--retour"] and len(a) in (2, 3) and not a[1].startswith("--") and a[2:] in ([], ["--simuler"]):
        return retour(a[1], simuler=len(a) == 3)
    if len(a) != 1 or a[0] not in ("--simuler", "--appliquer"):
        print(USAGE, file=sys.stderr); return 2
    appliquer = a[0] == "--appliquer"
    raison = box_prete()
    if raison:
        print(raison + (", reporté" if raison.startswith("lecture") else " : reporté")); return 0
    try:
        cibles = lire_cibles()
        a_faire, introuvables = trier(cibles)
    except Exception as e:                              # box qui cesse de répondre, réponse sans résultat : report, pas une erreur brute
        print(f"lecture de la bibliothèque impossible ({type(e).__name__}) : reporté"); return 0
    print(f"{len(cibles)} illustrations examinées ; {len(a_faire)} à réparer ; {len(introuvables)} dont l'image reste introuvable")
    for x in introuvables:
        print(f"  introuvable, laissée : {x[3]} [{x[4]}] {brute(x[5])}")
    for x in a_faire:
        print(f"  à réparer : {x[3]} [{x[4]}] … {x[6].rsplit('/', 1)[1]}")
    if not appliquer or not a_faire:
        return 0

    def journal():
        os.makedirs(JOURNAL, exist_ok=True)
        nom, n = f"{JOURNAL}/{time.strftime('%Y%m%d-%H%M%S')}", 0
        while os.path.exists(nom + (f"-{n}" if n else "") + ".json"):      # jamais d'écrasement d'un journal d'avant
            n += 1
        with open(nom + (f"-{n}" if n else "") + ".json", "x", encoding="utf-8") as j:
            json.dump([{"methode": x[0], x[1]: x[2], "libelle": x[3], "art": x[4], "avant": x[5], "apres": x[6]} for x in a_faire],
                      j, ensure_ascii=False, indent=1)
        print(f"valeurs d'avant : {j.name} (retour : kodi-art-reparer.py --retour {j.name})")

    faits, arret = ecrire_sous_verrou("adresses d'illustrations", [(x[0], x[1], x[2], x[4], x[6]) for x in a_faire], journal)
    if arret and "KODI-VERROU" in arret:
        print(arret); return 0
    if arret:
        print(f"lecture démarrée : {faits} adresse(s) réparée(s), la suite au prochain passage"); return 0
    print(f"terminé : {faits} adresse(s) réparée(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
