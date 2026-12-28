# -*- coding: utf-8 -*-
"""chaine : « La chaîne, en ce moment » dans le Bilan (chaine-page-20261228). LECTURE SEULE, aucune action, aucune requête en plus.
GET /w/chaine (identifiants web) -> {ok, maj, resume, a_voir, etapes[{id, titre, etat bon|a_voir|souci|inconnu, phrase}]}
Cinq étapes, dans l'ordre du chemin d'une demande, chacune dite en une phrase :
  recherche  : titres cherchés, pas encore trouvés, en attente de leur sortie ; recherches de fond en pause (plafond horaire, heures calmes) ;
  route      : titres en route vers la maison, en attente d'une meilleure version, récupérations en échec ;
  rangement  : titres en cours de rangement ; rangements BLOQUÉS avec la raison (progression.blocage) ;
  releve     : dernier relevé de la médiathèque par la station (fonctions/etat.json) ;
  box        : dernière lecture de la médiathèque de la box (biblio-releve.json), pause d'absence.
Sources : la liste « Mes demandes » déjà calculée (serveur.demandes, gardée 2 s ; listes Radarr / Sonarr gardées 60 s) et trois fichiers écrits par
la station (/data/hote-etat.json, chaque minute ; /data/fonctions/etat.json ; /data/biblio-releve.json). Lecture TOLÉRANTE : fichier absent ou
abîmé -> étape « inconnu », jamais une erreur. Aucun nom de logiciel, de fichier ni de source dans les phrases.
Profil Enfants : rien (filtre_enfants.VIDES, et l'onglet Bilan n'existe pas). Page : chaine.js."""
import json, os, time

CTX = {}
ROUTE = "/w/chaine"
DATA = os.path.dirname(os.environ.get("DEMANDES_ETAT", "/data/etat.db"))
HOTE, RELEVE, BOX = os.path.join(DATA, "hote-etat.json"), os.path.join(DATA, "fonctions", "etat.json"), os.path.join(DATA, "biblio-releve.json")
BOX_ABSENTE = os.environ.get("BOX_ABSENTE", os.path.join(DATA, "box-absente.json"))
HOTE_MAX = 10 * 60          # la station écrit son état chaque minute : au-delà de 10 min, elle ne donne plus de nouvelles
RELEVE_MAX = 13 * 3600      # relevé de la médiathèque : plusieurs fois par jour
BOX_MAX = 50 * 3600         # la box est relue chaque nuit (jamais pendant une lecture) : deux nuits manquées = à voir
TITRES_MAX = 4
_MEMO = {}


def init(ctx):
    CTX.update(ctx or {})


def _lire(f):
    """dict d'un fichier JSON, relu quand il change ; {} s'il manque ou n'est pas lisible."""
    try:
        m = os.stat(f).st_mtime_ns
    except OSError:
        return {}
    c = _MEMO.get(f)
    if c and c[0] == m:
        return c[1]
    try:
        with open(f, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError, RecursionError):
        d = {}
    d = d if isinstance(d, dict) else {}
    _MEMO[f] = (m, d)
    return d


def _n(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and abs(x) != float("inf") else None


def _s(n):
    return "s" if n > 1 else ""


def quand(ts, maintenant):
    """Instant -> « à 12:40 », « hier à 03:20 », « le 26/12 à 03:20 »."""
    a, b = time.localtime(ts), time.localtime(maintenant)
    h = time.strftime("%H:%M", a)
    if (a.tm_year, a.tm_yday) == (b.tm_year, b.tm_yday):
        return "à " + h
    hier = time.localtime(maintenant - 86400)
    if (a.tm_year, a.tm_yday) == (hier.tm_year, hier.tm_yday):
        return "hier à " + h
    return "le %s à %s" % (time.strftime("%d/%m", a), h)


def duree(sec):
    sec = max(0, int(sec))
    if sec < 5400:
        return "%d min" % max(1, round(sec / 60))
    if sec < 48 * 3600:
        return "%d h" % round(sec / 3600)
    return "%d jours" % round(sec / 86400)


def _phrases(*p):
    return " ".join(x for x in p if x)


def etapes(demandes, hote, releve, box, absente=False, maintenant=None):
    """[pur] listes et états déjà lus -> les cinq étapes."""
    now = time.time() if maintenant is None else maintenant
    hote, releve, box = (x if isinstance(x, dict) else {} for x in (hote, releve, box))
    D = [d for d in (demandes if isinstance(demandes, list) else []) if isinstance(d, dict)]
    par = lambda *codes: [d for d in D if d.get("code") in codes]
    out = []

    # 1. recherche
    avenir = [d for d in par("introuvable", "pause") if d.get("a_venir") is True]
    cherche = [d for d in par("introuvable") if d.get("a_venir") is not True]
    encours = par("recherche")
    p = []
    if encours:
        p.append("%d recherche%s en cours." % (len(encours), _s(len(encours))))
    if cherche:
        p.append("%d titre%s pas encore trouvé%s : la station réessaie toute seule." % (len(cherche), _s(len(cherche)), _s(len(cherche))))
    if avenir:
        p.append("%d attend%s %s sortie." % (len(avenir), "ent" if len(avenir) > 1 else "", "leur" if len(avenir) > 1 else "sa"))
    pause = [d for d in par("pause") if d.get("a_venir") is not True]
    if pause:
        p.append("%d en pause : rien n'est cherché pour %s." % (len(pause), "eux" if len(pause) > 1 else "lui"))
    etat = "bon"
    hm = _n(hote.get("maj"))
    if hm is None:
        etat = "inconnu"
        p.append("État des recherches de fond pas encore relevé.")
    elif now - hm > HOTE_MAX:
        etat = "a_voir"
        p.append("La station n'a plus donné de nouvelles depuis %s : les recherches de fond attendent son retour." % duree(now - hm))
    elif hote.get("nuit_calme_coupe") is True:
        p.append("Recherches de fond en pause pendant les heures calmes ; tes demandes passent quand même.")
    elif hote.get("budget_fond_ok") is False:
        p.append("Recherches de fond en pause jusqu'à la prochaine heure (plafond horaire atteint) ; tes demandes passent quand même.")
    if not (encours or cherche or avenir or pause) and etat == "bon":
        p.insert(0, "Rien à chercher en ce moment.")
    out.append({"id": "recherche", "titre": "Recherche", "etat": etat, "phrase": _phrases(*p)})

    # 2. en route
    route, attente, echec = par("telechargement"), par("attente"), par("echec")
    p = []
    if route:
        p.append("%d titre%s en route vers chez toi." % (len(route), _s(len(route))))
    if attente:
        p.append("%d en attente d'une meilleure version." % len(attente))
    if echec:
        p.append("%d récupération%s en échec : « Relancer la recherche », dans Demandes, essaie une autre version." % (len(echec), _s(len(echec))))
    out.append({"id": "route", "titre": "En route", "etat": "souci" if echec else "bon", "phrase": _phrases(*p) or "Rien en route en ce moment."})

    # 3. rangement
    rang, bloque = par("import"), par("bloque")
    p = []
    if rang:
        p.append("%d titre%s en cours de rangement, l'affaire de quelques minutes." % (len(rang), _s(len(rang))))
    for d in bloque[:TITRES_MAX]:
        p.append("« %s » est arrivé mais n'a pas pu être rangé%s." % (str(d.get("titre") or "Un titre")[:80], " : " + d["blocage"] if isinstance(d.get("blocage"), str) and d["blocage"] else ""))
    if len(bloque) > TITRES_MAX:
        p.append("Et %d autre%s." % (len(bloque) - TITRES_MAX, _s(len(bloque) - TITRES_MAX)))
    if bloque:
        p.append("La station a besoin d'un coup de main.")
    out.append({"id": "rangement", "titre": "Rangement", "etat": "souci" if bloque else "bon", "phrase": _phrases(*p) or "Rien à ranger en ce moment."})

    # 4. relevé de la médiathèque
    rm, err = _n(releve.get("maj")), releve.get("erreurs")
    nerr = len(err) if isinstance(err, (dict, list)) else 0
    if rm is None:
        e, ph = "inconnu", "Pas encore de relevé de la médiathèque."
    elif now - rm > RELEVE_MAX:
        e, ph = "a_voir", "Dernier relevé de la médiathèque %s, il y a %s : les rayons et le bilan datent de ce moment-là." % (quand(rm, now), duree(now - rm))
    elif nerr:
        e, ph = "a_voir", "Médiathèque relevée %s ; %d partie%s n'%s pas pu être mise%s à jour." % (quand(rm, now), nerr, _s(nerr), "ont" if nerr > 1 else "a", _s(nerr))
    else:
        e, ph = "bon", "Médiathèque relevée %s : rayons, sorties et bilan sont à jour." % quand(rm, now)
    out.append({"id": "releve", "titre": "Médiathèque", "etat": e, "phrase": ph})

    # 5. la box
    bm = _n(box.get("maj"))
    nf, ne = (len(box.get(k)) if isinstance(box.get(k), list) else 0 for k in ("films", "series"))
    if absente:
        e, ph = "bon", "La box est en pause d'absence : rien ne lui est envoyé jusqu'à ton retour."
    elif bm is None:
        e, ph = "inconnu", "La box n'a pas encore été relue."
    elif now - bm > BOX_MAX:
        e, ph = "a_voir", "La box n'a pas été relue depuis %s (dernière fois %s) : éteinte ou absente ? Ce qui est arrivé depuis s'y affichera à son retour." % (duree(now - bm), quand(bm, now))
    else:
        e, ph = "bon", "Box relue %s%s." % (quand(bm, now), (" : %d film%s et %d série%s" % (nf, _s(nf), ne, _s(ne))) if nf or ne else "")
    out.append({"id": "box", "titre": "Sur la box", "etat": e, "phrase": ph})
    return out


def vue(maintenant=None):
    now = time.time() if maintenant is None else maintenant
    try:
        D = CTX["demandes"]()
    except Exception:
        D = None
    E = etapes(D or [], _lire(HOTE), _lire(RELEVE), _lire(BOX), os.path.exists(BOX_ABSENTE), now)
    if D is None:      # liste illisible (station occupée) : les trois premières étapes ne sont pas affirmées
        for x in E[:3]:
            x.update(etat="inconnu", phrase="Suivi indisponible pour l'instant.")
    soucis, a_voir = sum(1 for x in E if x["etat"] == "souci"), sum(1 for x in E if x["etat"] == "a_voir")
    resume = ("%d souci%s" % (soucis, _s(soucis))) if soucis else ("%d point%s à voir" % (a_voir, _s(a_voir))) if a_voir else "Tout roule"
    return {"ok": True, "maj": int(now), "resume": resume, "a_voir": soucis + a_voir, "etapes": E}


def route(h, meth, chemin):
    if chemin != ROUTE or meth != "GET":
        return False
    if not h.exiger_web():
        return True
    try:
        r = vue()
    except Exception:
        r = {"ok": False, "message": "Suivi indisponible pour l'instant."}
    h.envoyer(200, r)
    return True
