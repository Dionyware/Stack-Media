#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pret-a-regarder.py (notifs-20261227, point 4) : UNE notification « Prêt à regarder » quand un nouvel épisode d'une série SUIVIE est
disponible ET, si la série est en VO, a un sous-titre français.

Série suivie : monitorée dans Sonarr ET (en cours de visionnage d'après intelligence/anticiper/priorite.json, lecture seule, OU un épisode
diffusé ou à diffuser dans la quinzaine). Nouvel épisode : diffusé dans les DIFFUSION_J (21) derniers jours (un ancien épisode importé ou remplacé n'en est pas un), fichier arrivé (dateAdded de Sonarr) depuis moins de FENETRE_J jours, après la
première passe (la première passe ne notifie rien : pas de rattrapage du passé).
  - série française, ou épisode avec une piste audio française (VF, MULTi) : prêt dès qu'il est disponible ;
  - série en VO : prêt quand Bazarr a un sous-titre français non forcé : intégré en texte (jamais PGS / VobSub), fichier externe, ou traduction
    de nuit (st-traduire-nuit.py) APRÈS son contrôle de qualité du bilan de 07:05 (une traduction non contrôlée n'est pas comptée) ;
  - au bout de ATTENTE_MAX_H (6 h) sans sous-titre : on prévient quand même, avec la mention « sous-titres pas encore là » ;
  - REGROUPEMENT : un épisode attend SOSIE_MIN minutes après son arrivée ; tout ce qui est prêt au même passage forme UNE notification
    (un titre par série si une seule série, sinon « Prêt à regarder : N épisodes » avec une ligne par série).
Doublons : l'envoi passe par lib_commun.ntfy, dont la politique (règle « pret-a-regarder ») ignore un épisode OU UN FILM déjà annoncé sur
le téléphone dans les 24 h (« Disponible » de la page, « Nouvel épisode ») : rien n'est publié, il n'y a pas de fusion, et ntfy rend True
(l'élément est noté « notifié »). Pour un film demandé depuis la page, « Disponible » part à l'import : « prêt à regarder » ne sonne donc
plus une seconde fois (bilan-juste-20261229, I4 ; avant, lib_commun.objets ne reconnaissait pas le film). La nuit, rien ne sonne : les deux
messages vont au bilan du matin. Quand media-pret-a-regarder.timer est posée, episodes-recents.py n'envoie plus son
« Nouvel épisode » (ce serait annoncer trop tôt un épisode VO sans sous-titre) ; sa recherche des épisodes manquants continue.
FILMS (chaine-langues-20261228, audit du 28/12) : un film EN VO (origine non française, aucune piste audio française) arrivé depuis
moins de FENETRE_J jours est annoncé « <Titre (année)> : prêt à regarder » quand son sous-titre français est là (mêmes règles que pour
un épisode), ou au bout de ATTENTE_MAX_H (6 h) avec la mention « sans sous-titres français pour l'instant ». Un film en VF ou français
n'est pas annoncé ici (la page dit déjà « Disponible ») ; un film en VO que la page a déjà dit « Disponible » dans les 24 h non plus
(voir « Doublons »). Nouveau film = identifiant Radarr jamais vu avec un fichier : la première
passe note tous les films présents sans rien annoncer, et un fichier REMPLACÉ (mise à niveau) n'est jamais annoncé. Une notification
par film (3 au plus par passage), en plus de celle des épisodes.
Lecture seule sur Sonarr, Radarr et Bazarr (GET). État : /var/lib/media-pret-a-regarder/etat.json (PRET_ETAT pour les essais).

usage : python3 -I pret-a-regarder.py --simuler | --appliquer | --retour [--appliquer]
  --simuler   : lit tout, dit ce qui serait annoncé, n'écrit rien, n'envoie rien.
  --appliquer : annonce (UNE notification par passage au plus) et note l'état. Minuterie media-pret-a-regarder.timer, toutes les 15 min.
  --retour    : arrête la minuterie ; avec --appliquer, efface l'état. episodes-recents.py reprend alors ses « Nouvel épisode »."""
import datetime, importlib.util, json, os, re, subprocess, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc   # noqa: E402

_spec = importlib.util.spec_from_file_location("st_traduire_nuit", os.path.join(os.path.dirname(os.path.abspath(__file__)), "st-traduire-nuit.py"))
st = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(st)

DOSSIER = os.environ.get("PRET_ETAT", "/var/lib/media-pret-a-regarder")
ETAT, JOURNAL = DOSSIER + "/etat.json", DOSSIER + "/journal.log"
TIMER = "/etc/systemd/system/media-pret-a-regarder.timer"
FENETRE_J, ATTENTE_MAX_H, SOSIE_MIN, QUINZAINE_J, MENAGE_J, DIFFUSION_J = 3, 6, 10, 15, 10, 21


SIMULATION = [False]


def log(m):
    lc.journal(m, None if SIMULATION[0] else JOURNAL)


def iso(t):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def epoch(s):
    return datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() if s else 0.0


def charger():
    try:
        with open(ETAT, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"episodes": {}}


def sauver(e):
    os.makedirs(DOSSIER, mode=0o700, exist_ok=True)
    tmp = ETAT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(e, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ETAT)


def suivie(s, rangs, maintenant):
    if not s.get("monitored"):
        return False
    if st.rang_de(rangs, s.get("tvdbId"), s.get("title")) < 10 ** 6:
        return True
    for k in ("previousAiring", "nextAiring"):
        if s.get(k) and abs(epoch(s[k]) - maintenant) <= QUINZAINE_J * 86400:
            return True
    return False


def doit_avoir_sous_titre(s, fichier):
    """True si l'épisode est en VO sans voix française : série non française et aucune piste audio française."""
    if st.origine(s) == "french":
        return False
    audio = ((fichier.get("mediaInfo") or {}).get("audioLanguages") or "").lower()
    noms = " ".join((x.get("name") or "") for x in fichier.get("languages") or []).lower()
    return not re.search(r"\bfre\b|\bfra\b|french|français|\bfr\b", audio + " " + noms)


def sous_titre_fr(bz, ep_id, etat_st, film=False):
    """(prêt, détail) d'après Bazarr : sous-titre français non forcé utilisable. film=True : ep_id est un identifiant Radarr."""
    d = ((bz.get("/api/movies", {"radarrid[]": [ep_id]}) if film else bz.get("/api/episodes", {"episodeid[]": [ep_id]})) or {}).get("data") or [{}]
    d = d[0]
    chemin_video = d.get("path") or ""
    traduits = {f.get("fichier"): f for f in etat_st.get("faits", [])}
    attente = ""
    for x in d.get("subtitles") or []:
        if (x.get("code2") or "") != "fr" or x.get("forced"):
            continue
        p = x.get("path")
        if p:
            h = st.vers_hote(p)
            if not os.path.exists(h):
                continue
            if st.marque_lingarr(h):
                if (traduits.get(h) or {}).get("controle") == "ok":
                    return True, "traduction contrôlée"
                attente = "traduction pas encore contrôlée"
                continue
            return True, "fichier " + os.path.basename(h)
        if x.get("embedded_track_id") is not None and chemin_video:
            if st.codecs_integres(chemin_video).get(int(x["embedded_track_id"]), "") in st.CODECS_TEXTE:
                return True, "piste intégrée en texte"
    return False, attente or "aucun sous-titre français"


def options_serie(s):
    """Options ntfy d'une série Sonarr déjà lue : fiche de la page et affiche (comme qualite_lib.options_titre). {} si inconnu."""
    o = {}
    if s.get("tmdbId"):
        o["fiche"] = ("tv", s["tmdbId"])
    img = next((i.get("remoteUrl") for i in s.get("images") or [] if i.get("coverType") == "poster" and i.get("remoteUrl")), "")
    if img:
        o["affiche"] = img
    return o


def lignes_serie(eps):
    """[(saison, épisode)] -> « saison 1, épisodes 2 et 3 ; saison 2, épisode 1 »."""
    par = {}
    for s, e in eps:
        par.setdefault(s, []).append(e)
    return lc._eps_texte(par)


def composer(prets):
    """prets : [{serie, s, e, sans_st, objet}] -> (titre, message, options ntfy). Une seule série : titre « X : … », sinon liste."""
    series = {}
    for x in prets:
        series.setdefault(x["serie"], []).append(x)
    n = len(prets)
    sans = [x for x in prets if x["sans_st"]]
    if len(series) == 1:
        nom, xs = next(iter(series.items()))
        titre = "%s : prêt à regarder" % nom if n == 1 else "%s : %d épisodes prêts à regarder" % (nom, n)
        msg = "%s. Tu peux %s regarder sur la TV ou sur ton téléphone." % (lignes_serie([(x["s"], x["e"]) for x in xs]).capitalize(), "le" if n == 1 else "les")
        if sans:
            msg += " Sous-titres français pas encore là%s : ils arriveront tout seuls." % ("" if len(sans) == n else " pour %s" % lignes_serie([(x["s"], x["e"]) for x in sans]))
        return titre, msg, xs[0].get("options") or {}
    titre = "Prêt à regarder : %d épisodes" % n
    L = []
    for nom, xs in sorted(series.items()):
        l = "• %s : %s" % (nom, lignes_serie([(x["s"], x["e"]) for x in xs]))
        if any(x["sans_st"] for x in xs):
            l += " (sous-titres pas encore là)"
        L.append(l)
    return titre, "\n".join(L), {}


FILMS_MAX = 3                  # films annoncés par passage (les suivants au passage d'après)


def film_vo(f):
    """Film en VO sans voix française (même règle que doit_avoir_sous_titre pour un épisode)."""
    return doit_avoir_sous_titre(f, f.get("movieFile") or {})


def composer_film(x):
    """-> (titre, message, options ntfy) pour UN film. Le titre garde la forme « X : prêt à regarder » (règle « pret-a-regarder »)."""
    nom = "%s (%s)" % (x["titre"], x["annee"]) if x.get("annee") else x["titre"]
    if x["sans_st"]:
        msg = "Film en version originale, sans sous-titres français pour l'instant : ils arriveront tout seuls. Tu peux déjà le regarder sur la TV ou sur ton téléphone."
    else:
        msg = "Film en version originale, sous-titres français prêts. Tu peux le regarder sur la TV ou sur ton téléphone."
    return "%s : prêt à regarder" % nom, msg, x.get("options") or {}


def options_film(f):
    o = {}
    if f.get("tmdbId"):
        o["fiche"] = ("movie", f["tmdbId"])
    img = next((i.get("remoteUrl") for i in f.get("images") or [] if i.get("coverType") == "poster" and i.get("remoteUrl")), "")
    if img:
        o["affiche"] = img
    return o


def films_prets(etat, bz, etat_st, films, maintenant):
    """chaine-langues-20261228 : -> (prêts, en attente). Met à jour etat["films"] (fiches des films récents en VO) et etat["films_vus"]
    (identifiants Radarr déjà vus avec un fichier : jamais annoncés, ni à la première passe ni après une mise à niveau)."""
    premiere = "films_vus" not in etat
    vus = set(etat.get("films_vus") or [])
    fiches = etat.setdefault("films", {})
    prets, attente = [], []
    for f in films or []:
        mf = f.get("movieFile") or {}
        if not f.get("hasFile") or not mf.get("dateAdded"):
            continue
        k = str(f["id"])
        nouveau = f["id"] not in vus
        vus.add(f["id"])
        fiche = fiches.get(k)
        if fiche is None:
            arrive = epoch(mf["dateAdded"])
            if premiere or not nouveau or maintenant - arrive > FENETRE_J * 86400 or not film_vo(f):
                continue          # déjà là, fichier remplacé, arrivé il y a longtemps, VF ou film français : rien à annoncer ici
            fiche = fiches[k] = {"titre": f.get("title") or "?", "annee": f.get("year"), "arrive": iso(arrive)}
        if fiche.get("notifie"):
            continue
        age = maintenant - epoch(fiche["arrive"])
        nom = "%s (%s)" % (fiche["titre"], fiche.get("annee") or "?")
        if age < SOSIE_MIN * 60:
            attente.append("%s (arrivé il y a %d min)" % (nom, age // 60))
            continue
        sans_st = False
        ok, detail = sous_titre_fr(bz, f["id"], etat_st, film=True)
        if not ok:
            if age < ATTENTE_MAX_H * 3600:
                attente.append("%s : %s (attente %d min sur %d h)" % (nom, detail, age // 60, ATTENTE_MAX_H))
                continue
            sans_st, detail = True, "plus de %d h sans sous-titre : on prévient quand même" % ATTENTE_MAX_H
        log("prêt : %s (%s)" % (nom, detail))
        prets.append({"id": k, "titre": fiche["titre"], "annee": fiche.get("annee"), "sans_st": sans_st, "options": options_film(f)})
    etat["films_vus"] = sorted(vus)
    return prets, attente


def passage(appliquer, maintenant=None):
    maintenant = maintenant or time.time()
    SIMULATION[0] = not appliquer
    etat, bz, etat_st = charger(), st.Bazarr(), st.charger()
    premiere = not etat.get("initialise")
    rangs = st.rangs()
    series = [s for s in st.arr(st.SONARR, "SONARR_API_KEY", "/series") or [] if suivie(s, rangs, maintenant)]
    log("%d série(s) suivie(s)%s" % (len(series), " ; première passe : l'existant est noté sans notification" if premiere else ""))
    prets, attente = [], []
    for s in series:
        for ep in st.arr(st.SONARR, "SONARR_API_KEY", "/episode?seriesId=%d&includeEpisodeFile=true" % s["id"]) or []:
            f = ep.get("episodeFile") or {}
            if not ep.get("hasFile") or not ep.get("monitored") or not ep.get("seasonNumber") or not f.get("dateAdded"):
                continue
            if abs(epoch(ep.get("airDateUtc")) - maintenant) > DIFFUSION_J * 86400:
                continue          # ancien épisode importé ou fichier remplacé (mise à niveau) : pas un nouvel épisode
            arrive = epoch(f["dateAdded"])
            if maintenant - arrive > FENETRE_J * 86400:
                continue
            k = str(ep["id"])
            fiche = etat["episodes"].get(k)
            if fiche is None:
                fiche = etat["episodes"][k] = {"serie": s["title"], "s": ep["seasonNumber"], "e": ep["episodeNumber"], "arrive": iso(arrive)}
                if premiere:
                    fiche["notifie"] = "initial"
            if fiche.get("notifie"):
                continue
            age = maintenant - arrive
            if age < SOSIE_MIN * 60:
                attente.append("%s S%02dE%02d (arrivé il y a %d min : attente de regroupement)" % (s["title"], ep["seasonNumber"], ep["episodeNumber"], age // 60))
                continue
            sans_st, detail = False, "VF ou série française : prêt dès l'arrivée"
            if doit_avoir_sous_titre(s, f):
                ok, detail = sous_titre_fr(bz, ep["id"], etat_st)
                if not ok:
                    if age < ATTENTE_MAX_H * 3600:
                        attente.append("%s S%02dE%02d : %s (attente %d min sur %d h)" % (s["title"], ep["seasonNumber"], ep["episodeNumber"], detail, age // 60, ATTENTE_MAX_H))
                        continue
                    sans_st, detail = True, "plus de %d h sans sous-titre : on prévient quand même" % ATTENTE_MAX_H
            log("prêt : %s S%02dE%02d (%s)" % (s["title"], ep["seasonNumber"], ep["episodeNumber"], detail))
            prets.append({"id": k, "serie": s["title"], "s": ep["seasonNumber"], "e": ep["episodeNumber"], "sans_st": sans_st,
                          "options": options_serie(s)})
    try:                                              # chaine-langues-20261228 : films en VO ; Radarr muet : les épisodes passent quand même
        films = st.arr(st.RADARR, "RADARR_API_KEY", "/movie")
    except Exception as e:
        films = None
        log("films : Radarr injoignable (%s), rien pour les films à ce passage" % type(e).__name__)
    if films is not None:
        if "films_vus" not in etat:
            log("films : première passe, %d film(s) présents notés sans notification" % sum(1 for f in films if f.get("hasFile")))
        fprets, fattente = films_prets(etat, bz, etat_st, films, maintenant)
        attente += fattente
        for x in fprets[:FILMS_MAX]:
            titre, msg, opts = composer_film(x)
            if appliquer:
                envoye = lc.ntfy(titre, msg, 3, ["movie_camera"], categorie="ajout", **opts)
                log("notification %s : %s" % ("envoyée" if envoye else "NON envoyée (réessai au prochain passage)", titre))
                if envoye:
                    etat["films"][x["id"]]["notifie"] = iso(maintenant)
            else:
                print("SIMULATION, rien n'est envoyé :\n  %s\n  %s" % (titre, msg))
    for a in attente:
        log("en attente : " + a)
    if prets:
        titre, msg, opts = composer(prets)
        if appliquer:
            envoye = lc.ntfy(titre, msg, 3, ["tv"], categorie="ajout", **opts)
            log("notification %s : %s" % ("envoyée" if envoye else "NON envoyée (réessai au prochain passage)", titre))
            if envoye:
                for x in prets:
                    etat["episodes"][x["id"]]["notifie"] = iso(maintenant)
        else:
            print("SIMULATION, rien n'est envoyé :\n  %s\n  %s" % (titre, msg.replace("\n", "\n  ")))
    else:
        log("rien à annoncer")
    if appliquer:
        etat["initialise"] = etat.get("initialise") or iso(maintenant)
        etat["episodes"] = {k: v for k, v in etat["episodes"].items() if maintenant - epoch(v["arrive"]) <= MENAGE_J * 86400}
        etat["films"] = {k: v for k, v in (etat.get("films") or {}).items() if maintenant - epoch(v["arrive"]) <= MENAGE_J * 86400}
        sauver(etat)
    return 0


def retour(appliquer):
    subprocess.run(["systemctl", "disable", "--now", "media-pret-a-regarder.timer"], check=False)
    log("retour : minuterie media-pret-a-regarder.timer arrêtée ; episodes-recents.py reprend ses « Nouvel épisode »")
    if appliquer and os.path.exists(ETAT):
        os.remove(ETAT)
        log("retour : état effacé")
    return 0


def main(a):
    if not a or a[0] not in ("--simuler", "--appliquer", "--retour"):
        print(__doc__.split("usage :")[1], file=sys.stderr)
        return 2
    if a[0] == "--retour":
        return retour("--appliquer" in a)
    return passage(a[0] == "--appliquer")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
