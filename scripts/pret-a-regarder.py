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
Doublons : l'envoi passe par lib_commun.ntfy, dont la politique (règle « pret-a-regarder ») ignore un épisode déjà annoncé dans les 24 h
(« Disponible » de la page, « Nouvel épisode »). Quand media-pret-a-regarder.timer est posée, episodes-recents.py n'envoie plus son
« Nouvel épisode » (ce serait annoncer trop tôt un épisode VO sans sous-titre) ; sa recherche des épisodes manquants continue.
Lecture seule sur Sonarr et Bazarr (GET). État : /var/lib/media-pret-a-regarder/etat.json (PRET_ETAT pour les essais).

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


def sous_titre_fr(bz, ep_id, etat_st):
    """(prêt, détail) d'après Bazarr : sous-titre français non forcé utilisable."""
    d = ((bz.get("/api/episodes", {"episodeid[]": [ep_id]}) or {}).get("data") or [{}])[0]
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
