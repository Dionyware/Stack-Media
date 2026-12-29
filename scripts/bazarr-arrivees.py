#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bazarr-arrivees.py (chaine-langues-20261228, audit du 28/12) : recherche Bazarr CIBLÉE des sous-titres dès l'ARRIVÉE d'un film
demandé ou d'un épisode suivi.

Pourquoi : Bazarr ne cherche les sous-titres manquants que toutes les 6 h (defer_search_signalr: true : l'arrivée d'un fichier ne
déclenche rien). Un épisode arrivé à 20:00 pouvait donc rester sans sous-titres français jusqu'à 02:00, alors que le fournisseur les
avait. Ici, toutes les 10 minutes, les fichiers ARRIVÉS depuis moins de FENETRE_H heures auxquels Bazarr dit qu'il manque le français
(ou l'anglais, source de la traduction de nuit) sont cherchés tout de suite, UNE fois chacun ; ensuite Bazarr et les files habituelles
(bazarr-prioritaires, bazarr-films-vo, bazarr-series-vo, traduction de nuit) reprennent la main.

API Bazarr SEULEMENT (ni Sonarr ni Radarr) :
  - GET /api/episodes/wanted et /api/movies/wanted (2 lectures par passage) ; le détail (chemin du fichier) n'est lu que pour les
    éléments NOUVEAUX dans ces listes : ceux déjà connus ne sont pas relus (état « connus ») ;
  - âge = date de l'entrée sur le disque (lstat, comme st-traduire-nuit.py : un lien de la bibliothèque compte à sa création) ;
  - PATCH /api/episodes/subtitles ou /api/movies/subtitles (langue, non forcé, non malentendant) : la recherche habituelle de Bazarr,
    avec ses fournisseurs et sa synchronisation ; rien n'est généré ici, aucun fichier vidéo touché, rien d'écrasé.
Ordre : épisodes des séries en cours (ancres de bazarr-prioritaires, priorite.json) et films de « Ma liste » ou de priorite.json
d'abord, puis les autres arrivées, la plus récente d'abord (fichiers locaux en LECTURE).
Rythme : PAR_PASSAGE éléments par passage (2 langues au plus chacun), PAUSE s entre deux demandes, PAR_JOUR éléments par jour au plus ;
un fichier lié à AllDebrid à la fois (la synchronisation de Bazarr lit le fichier entier) et AUCUN pendant une lecture sur la box
(lecture seule de son état) : il est repris au passage suivant. Un élément trop jeune (moins de AGE_MIN_S) attend le passage suivant.
Résultat : relevé au passage suivant (« trouvé » si Bazarr ne le dit plus manquant, « rien » après SUIVI_MIN minutes).
contre-lecture-st-20261229 : Bazarr muet (arrêté, en redémarrage) pendant une LECTURE : une ligne au journal, rien de cherché, code 0
(ce n'est pas un échec de la tâche : le passage suivant, 10 min plus tard, reprend). Délai d'une demande : DELAI_PATCH s ; aucune demande
n'est lancée au-delà de BUDGET_S secondes de passage (arrêt propre, le reste revient au passage suivant) : le passage tient toujours
sous le TimeoutStartSec de 15 min de l'unité. Une demande restée sans réponse dans le délai (« echec-delai ») est reprise UNE fois au
passage suivant ; un refus de Bazarr (« echec ») ne l'est pas. bazarr-series-vo.py et bazarr-prioritaires.py lisent cet état (lecture
seule) et sautent un épisode dont le français a été cherché ici depuis moins de 24 h.
État et journal : /var/lib/media-bazarr-arrivees (BAZARR_ARRIVEES_ETAT pour les essais). Aucune notification (« Prêt à regarder » le dit).

usage : python3 -I bazarr-arrivees.py --simuler | --appliquer | --etat | --retour
  --simuler   : dit ce qui serait cherché ; n'envoie rien, n'écrit rien.
  --appliquer : cherche (minuterie media-bazarr-arrivees.timer, toutes les 10 min).
  --etat      : derniers éléments cherchés et leur résultat.
  --retour    : arrête la minuterie (les sous-titres déjà posés restent)."""
import http.client, importlib.util, json, os, re, socket, subprocess, sys, time, urllib.error, urllib.parse

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import lib_commun as lc   # noqa: E402

_sp = importlib.util.spec_from_file_location("st_traduire_nuit", os.path.join(ICI, "st-traduire-nuit.py"))
st = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(st)

DOSSIER = os.environ.get("BAZARR_ARRIVEES_ETAT", "/var/lib/media-bazarr-arrivees")
ETAT, JOURNAL = DOSSIER + "/etat.json", DOSSIER + "/arrivees.log"
FENETRE_H, AGE_MIN_S = 6, 180          # arrivé depuis moins de 6 h ; moins de 3 min : Bazarr finit d'indexer, passage suivant
PAR_PASSAGE, PAUSE, PAR_JOUR = 3, 20, 40
# contre-lecture-st-20261229 : 180 s par demande donnaient 3 x 2 x 180 + 5 x 20 = 1 180 s au pire pour TimeoutStartSec=15min (900 s).
# 120 s par demande, et plus aucune demande lancée après BUDGET_S - DELAI_PATCH secondes de passage : fin au plus tard vers
# BUDGET_S (660 s), lectures comprises, soit 4 min de marge sous les 900 s.
DELAI_PATCH, BUDGET_S = 120, 660
MUET = (OSError, ValueError, http.client.HTTPException)   # Bazarr arrêté, en redémarrage, hors délai, ou réponse illisible
LANGUES = ("fr", "en")                 # français d'abord ; l'anglais sert de source à la traduction de nuit
SUIVI_MIN, GARDE_J = 30, 14            # résultat relevé pendant 30 min ; éléments cherchés gardés 14 jours dans l'état
PREFIXES_DEBRID = ("/mnt/debrid/", "/srv/media/debrid/")
SIMULATION = [False]


def log(m):
    lc.journal(m, None if SIMULATION[0] else JOURNAL)


def charger():
    try:
        with open(ETAT, encoding="utf-8") as f:
            e = json.load(f)
    except (OSError, ValueError):
        e = {}
    e.setdefault("connus", {"e": [], "m": []}); e.setdefault("cherches", {}); e.setdefault("jour", {})
    return e


def sauver(e):
    os.makedirs(DOSSIER, mode=0o700, exist_ok=True)
    tmp = ETAT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(e, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ETAT)


def manquantes(w):
    """Langues (LANGUES, non forcées) que Bazarr dit manquantes pour un élément de sa liste « wanted », dans l'ordre de LANGUES. Pure."""
    m = {x.get("code2") for x in w.get("missing_subtitles") or [] if not x.get("forced")}
    return [l for l in LANGUES if l in m]


def lien_debrid(chemin_conteneur):
    """Vrai si le fichier est un lien vers le montage AllDebrid (lecture du lien seulement, jamais du montage)."""
    try:
        return os.readlink(st.vers_hote(chemin_conteneur or "")).startswith(PREFIXES_DEBRID)
    except OSError:
        return False


def nouveaux(voulus, connus):
    """(identifiants nouveaux, identifiants encore voulus). connus : identifiants déjà examinés ; un élément sorti de la liste de Bazarr
    en sort aussi (fichier remplacé plus tard : il redeviendra nouveau). Pure."""
    ids = [i for i in voulus if i is not None]
    c = set(connus or [])
    return [i for i in ids if i not in c], set(ids)


def classer(genre, w, d, maintenant, suivis, a_voir, rangs):
    """-> (« candidat » | « ancien » | « jeune » | « absent », fiche). genre : « e » ou « m » ; w : élément wanted ; d : détail Bazarr."""
    chemin = (d or {}).get("path")
    if not chemin:
        return "absent", None
    a = st.age_h(st.vers_hote(chemin), maintenant)
    if a is None:
        return "absent", None
    if a > FENETRE_H:
        return "ancien", None
    if a * 3600 < AGE_MIN_S:
        return "jeune", None
    if genre == "e":
        ident = w["sonarrEpisodeId"]
        titre = "%s %s" % (w.get("seriesTitle"), w.get("episode_number"))
        prio = st.norm(w.get("seriesTitle")) in suivis or st.rang_de(rangs, w.get("seriesTitle")) < 10 ** 6
        champs = {"seriesid": w.get("sonarrSeriesId"), "episodeid": ident}
    else:
        ident = w["radarrId"]
        titre = "%s (film)" % w.get("title")
        g = re.search(r"\{tmdb-(\d+)\}", chemin)
        prio = bool(g) and (g.group(1) in a_voir or st.rang_de(rangs, "movie:" + g.group(1)) < 10 ** 6) or st.rang_de(rangs, w.get("title")) < 10 ** 6
        champs = {"radarrid": ident}
    return "candidat", {"cle": "%s%d" % (genre, ident), "genre": genre, "id": ident, "titre": titre, "chemin": chemin, "age_h": a,
                        "prio": bool(prio), "langues": manquantes(w), "champs": champs, "lien": lien_debrid(chemin)}


def choisir(cands, n, lecture, restant_jour):
    """Les n premiers : prioritaires d'abord, puis l'arrivée la plus récente ; un seul lien AllDebrid par passage, aucun pendant une
    lecture sur la box. -> (lot, remis : [(fiche, raison)]). Les remis ne sont pas notés : ils reviennent au passage suivant. Pure."""
    lot, remis, liens = [], [], 0
    for c in sorted(cands, key=lambda x: (not x["prio"], x["age_h"])):
        if len(lot) >= min(n, max(0, restant_jour)):
            remis.append((c, "plafond du passage ou du jour")); continue
        if c["lien"] and lecture:
            remis.append((c, "lien AllDebrid et lecture en cours sur la box")); continue
        if c["lien"] and liens >= 1:
            remis.append((c, "un seul lien AllDebrid par passage")); continue
        liens += c["lien"]
        lot.append(c)
    return lot, remis


def chercher(bz, c, langue):
    """PATCH de recherche Bazarr pour une langue. -> « ok », « délai » (pas de réponse en DELAI_PATCH s : repris une fois) ou la raison
    de l'échec (jamais d'exception)."""
    q = urllib.parse.urlencode(dict(c["champs"], language=langue, forced="False", hi="False"))
    chemin = "/api/episodes/subtitles?" if c["genre"] == "e" else "/api/movies/subtitles?"
    try:
        st.http(st.BAZARR + chemin + q, bz.h, "PATCH", delai=DELAI_PATCH)
        return "ok"
    except urllib.error.HTTPError as e:
        return "HTTP %d" % e.code
    except Exception as e:
        if isinstance(e, (TimeoutError, socket.timeout)) or isinstance(getattr(e, "reason", None), (TimeoutError, socket.timeout)):
            return "délai"
        return type(e).__name__


def a_reprendre(x):
    """Vrai pour un élément déjà demandé dont la seule issue a été le délai, et pas encore repris (une reprise, pas plus). Pure."""
    return bool(x) and x.get("res") == "echec-delai" and not x.get("repris")


def issue(res, ancien=None):
    """Résultat noté d'un élément d'après ses demandes (« fr ok », « en délai »…) -> (res, repris).
    « cherche » dès qu'une demande est partie ; « echec-delai » si aucune n'a abouti et qu'au moins une est restée sans réponse ;
    « echec » sinon. repris : vrai si c'était déjà la reprise d'un « echec-delai ». Pure."""
    repris = bool(ancien) and ancien.get("res") == "echec-delai"
    if any(r.endswith(" ok") for r in res):
        return "cherche", repris
    return ("echec-delai" if any(r.endswith(" délai") for r in res) else "echec"), repris


def relever(etat, voulus, maintenant):
    """Résultat des recherches précédentes : « trouvé » si Bazarr ne dit plus le français (ou la langue cherchée) manquant, « rien » après
    SUIVI_MIN minutes. voulus : {clé: langues encore manquantes}. -> lignes de journal. Modifie etat["cherches"]."""
    lignes = []
    for cle, x in etat["cherches"].items():
        if x.get("res") != "cherche":
            continue
        reste = set(voulus.get(cle, ()))
        trouvees = [l for l in x.get("langues") or [] if l not in reste]
        if trouvees and (LANGUES[0] in trouvees or LANGUES[0] not in (x.get("langues") or [])):
            x["res"] = "trouve"; x["trouvees"] = trouvees
            lignes.append("%s : TROUVÉ (%s) %d min après la demande" % (x.get("titre"), ", ".join(trouvees), (maintenant - x["t"]) // 60))
        elif maintenant - x["t"] > SUIVI_MIN * 60:
            x["res"] = "rien"; x["trouvees"] = trouvees
            lignes.append("%s : rien pour l'instant%s (Bazarr et les files habituelles reprennent)"
                          % (x.get("titre"), (" en français, %s trouvé" % ", ".join(trouvees)) if trouvees else ""))
    return lignes


def passage(appliquer, maintenant=None, dormir=time.sleep, horloge=time.monotonic):
    maintenant = maintenant or time.time()
    SIMULATION[0] = not appliquer
    try:
        return _passage(appliquer, maintenant, dormir, horloge)
    except _BazarrMuet as e:
        log("Bazarr muet (%s) : rien de lu, rien de cherché à ce passage ; repris au passage suivant" % e)
        return 0


class _BazarrMuet(Exception):
    pass


def _lire(bz, chemin, params):
    """GET Bazarr ; Bazarr arrêté, en redémarrage ou hors délai -> _BazarrMuet (le passage s'arrête sans rien écrire, code 0)."""
    try:
        return bz.get(chemin, params) or {}
    except MUET as e:
        raise _BazarrMuet("%s : %s" % (chemin, getattr(e, "reason", None) or str(e) or type(e).__name__)) from None


def _passage(appliquer, maintenant, dormir, horloge):
    depart = horloge()
    etat, bz = charger(), st.Bazarr()
    premiere = not etat.get("initialise")
    voulus = {"e": _lire(bz, "/api/episodes/wanted", {"start": 0, "length": -1}).get("data") or [],
              "m": _lire(bz, "/api/movies/wanted", {"start": 0, "length": -1}).get("data") or []}
    cle_id = {"e": "sonarrEpisodeId", "m": "radarrId"}
    par_cle = {"%s%d" % (g, w[cle_id[g]]): manquantes(w) for g in voulus for w in voulus[g] if w.get(cle_id[g]) is not None}
    for l in relever(etat, par_cle, maintenant):
        log(l)
    suivis, a_voir, rangs = st.series_en_cours(), st.films_a_voir(), st.rangs()
    cands, compte = [], {"ancien": 0, "jeune": 0, "absent": 0, "candidat": 0, "sans_langue": 0}
    for g in ("e", "m"):
        utiles = {w[cle_id[g]]: w for w in voulus[g] if w.get(cle_id[g]) is not None and manquantes(w)}
        neufs, encore = nouveaux(list(utiles), etat["connus"].get(g))
        connus = set(etat["connus"].get(g) or []) & encore
        details = {}
        for i in range(0, len(neufs), 100):
            lot = neufs[i:i + 100]
            d = _lire(bz, "/api/episodes", {"episodeid[]": lot}) if g == "e" else _lire(bz, "/api/movies", {"radarrid[]": lot})
            for x in d.get("data") or []:
                details[x.get(cle_id[g])] = x
        for i in neufs:
            quoi, fiche = classer(g, utiles[i], details.get(i), maintenant, suivis, a_voir, rangs)
            compte[quoi] += 1
            deja = etat["cherches"].get("%s%d" % (g, i))
            if quoi == "candidat" and not premiere and (deja is None or a_reprendre(deja)):
                cands.append(fiche)
            elif quoi != "jeune":
                connus.add(i)                       # ancien, absent, déjà cherché, ou première passe : plus relu tant qu'il reste voulu
        etat["connus"][g] = sorted(connus)
    jour = time.strftime("%Y-%m-%d", time.localtime(maintenant))
    if etat["jour"].get("date") != jour:
        etat["jour"] = {"date": jour, "n": 0}
    lecture = False
    if any(c["lien"] for c in cands):
        lecture = bool(st.lecture_en_cours()[0])
    lot, remis = choisir(cands, PAR_PASSAGE, lecture, PAR_JOUR - etat["jour"]["n"])
    if premiere:
        log("première passe : %d élément(s) voulus notés sans recherche (pas de rattrapage du passé)" % sum(len(v) for v in etat["connus"].values()))
    elif cands or compte["jeune"]:
        log("arrivées de moins de %d h sans sous-titres : %d ; cherchées à ce passage : %d ; remises : %d ; trop jeunes : %d%s"
            % (FENETRE_H, len(cands), len(lot), len(remis), compte["jeune"], "" if appliquer else "  [simulation]"))
    for c, raison in remis:
        log("  remis : %s (%s)" % (c["titre"], raison))
    for n, c in enumerate(lot):
        if not appliquer:
            log("  chercherait %s [%s]%s : %s" % (c["titre"], "suivi ou demandé" if c["prio"] else "arrivée", " [lien AllDebrid]" if c["lien"] else "",
                                                   ", ".join(c["langues"])))
            continue
        res = []
        for k, l in enumerate(c["langues"]):
            if horloge() - depart > BUDGET_S - DELAI_PATCH:
                break                                   # budget du passage épuisé : plus aucune demande lancée
            if k:
                dormir(PAUSE)
            res.append("%s %s" % (l, chercher(bz, c, l)))
        if not res:
            log("  budget du passage épuisé (%d s) : arrêt propre, %d élément(s) remis au passage suivant (%s)"
                % (BUDGET_S, len(lot) - n, ", ".join(x["titre"] for x in lot[n:])))
            break
        ancien = etat["cherches"].get(c["cle"])
        quoi, repris = issue(res, ancien)
        etat["cherches"][c["cle"]] = {"t": int(time.time()), "date": time.strftime("%F %T"), "titre": c["titre"],
                                      "langues": [r.split(" ")[0] for r in res], "res": quoi, "prio": c["prio"], "lien": c["lien"]}
        if repris:
            etat["cherches"][c["cle"]]["repris"] = True
        if a_reprendre(etat["cherches"][c["cle"]]):     # sans réponse dans le délai : laissé « nouveau », repris une fois au passage suivant
            etat["connus"][c["genre"]] = sorted(set(etat["connus"][c["genre"]]) - {c["id"]})
        else:
            etat["connus"][c["genre"]] = sorted(set(etat["connus"][c["genre"]]) | {c["id"]})
        etat["jour"]["n"] += 1
        sauver(etat)
        log("  %s [%s]%s, arrivé il y a %d min : recherche demandée (%s)%s" % (
            c["titre"], "suivi ou demandé" if c["prio"] else "arrivée", " [lien AllDebrid]" if c["lien"] else "", c["age_h"] * 60, ", ".join(res),
            " ; reprise d'une demande restée sans réponse" if repris else " ; sans réponse dans le délai : reprise une fois au passage suivant"
            if quoi == "echec-delai" else ""))
        if n < len(lot) - 1 and horloge() - depart <= BUDGET_S - DELAI_PATCH:
            dormir(PAUSE)
    if appliquer:
        etat["initialise"] = etat.get("initialise") or time.strftime("%F %T", time.localtime(maintenant))
        etat["cherches"] = {k: v for k, v in etat["cherches"].items() if maintenant - v.get("t", 0) <= GARDE_J * 86400}
        sauver(etat)
    return 0


def montrer():
    e = charger()
    c = sorted(e["cherches"].values(), key=lambda x: x.get("t", 0))
    par = {}
    for x in c:
        par[x.get("res")] = par.get(x.get("res"), 0) + 1
    print("éléments cherchés à l'arrivée (%d jours) : %d (%s) ; aujourd'hui : %s sur %d" % (
        GARDE_J, len(c), ", ".join("%s %d" % kv for kv in sorted(par.items())) or "aucun", (e.get("jour") or {}).get("n", 0), PAR_JOUR))
    for x in c[-15:]:
        print("  %s  %-8s %s (%s)" % (x.get("date"), x.get("res"), x.get("titre"), ", ".join(x.get("trouvees") or x.get("langues") or [])))
    return 0


def retour():
    subprocess.run(["systemctl", "disable", "--now", "media-bazarr-arrivees.timer"], check=False)
    print("minuterie arrêtée ; les sous-titres déjà posés restent, Bazarr reprend seul ses recherches toutes les 6 h")
    return 0


def main(a):
    if not a or a[0] not in ("--simuler", "--appliquer", "--etat", "--retour"):
        print(__doc__.split("usage :")[1], file=sys.stderr)
        return 2
    if a[0] == "--etat":
        return montrer()
    if a[0] == "--retour":
        return retour()
    return passage(a[0] == "--appliquer")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
