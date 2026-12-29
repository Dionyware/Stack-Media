#!/usr/bin/env python3
"""bazarr-series-vo.py (chantiers-fond-20261225 ; accord de jmorin du 25/12 : 30 par jour, fichiers posés à côté, rien de remplacé) :
même file que bazarr-films-vo.py, pour les ÉPISODES : sous-titres français EXTERNES (.fr.srt à côté du fichier) cherchés par Bazarr, étalés.
Minuterie media-bazarr-series-vo (11:20 et 16:20, hors 17:00-23:00 et hors nuit) : PAR_PASSAGE x PASSAGES_JOUR = 30 recherches par jour.

Épisodes retenus : série d'origine non française (Sonarr), fichier présent, piste de la langue d'origine présente (Sonarr, ou langue
entendue par ecoute-langues.py ; « und » non écoutée : retenue, un .srt français ne gêne pas), AUCUN sous-titre français non forcé
(intégré ou externe, d'après Bazarr). Les séries où la VO manque (VF seule) ne sont pas cherchées : il faut un autre fichier.
Écartés aussi : les épisodes qui ont reçu un sous-titre RECALÉ (journal de scripts/qualite/recaler-sous-titres.py, tous lots : on ne
pose pas un second .fr.srt de Bazarr à côté d'un sous-titre recalé à la main, même si ce dernier a été retiré par son retour) et ceux que
bazarr-prioritaires.py a cherchés depuis moins de RELANCE_J jours (série en cours : à sa charge).
contre-lecture-st-20261229 : écartés aussi, pour ARRIVEES_H heures, les épisodes dont bazarr-arrivees.py vient de demander le français
(lecture seule de son état ; sans cela, la même recherche partait deux fois chez les fournisseurs). Aucune recherche de plus.
Ordre : séries bientôt regardées (intelligence/anticiper/priorite.json), puis Ma liste, puis le reste ; dans une série, dans l'ordre
des saisons et des épisodes.
Recherche : Bazarr seul (PATCH /api/episodes/subtitles, fr, non forcé, non malentendant), synchronisation habituelle de Bazarr ;
aucun sous-titre généré, aucun fichier vidéo touché, rien d'écrasé. Rythme : PAR_PASSAGE recherches par passage, PAUSE s d'écart,
PASSAGES_JOUR passages par jour. Un épisode sans résultat est relancé après RELANCE_J jours, ESSAIS_MAX fois au plus.
audits-20261227 : au-delà, il est inscrit dans <DOSSIER>/introuvables.json (série, SxxEyy, chemin vu de Sonarr), à reprendre par
sous-titres-ia ou à la main (--etat l'affiche) ; jamais d'orientation vers un remplacement du fichier. Rendement noté par passage.
audits-20261227 (reprise après contre-vérification) : aucun autre script ne lit introuvables.json (ni sous-titres-ia, outil manuel, ni le
Bilan du matin) : la liste est montrée par --etat et sert à lancer sous-titres-ia à la main.
usage : python3 -I bazarr-series-vo.py --etat | --simuler [--n N] [--json FICHIER] | --appliquer [--n N] | --retour
        (--simuler : sortie standard seulement, rien dans series-vo.log ni dans l'état ; --json écrit le fichier demandé)
        --retour : arrête la minuterie (les .srt déjà posés restent : fichiers à côté, sans effet sur la vidéo)."""
import importlib.util, json, os, re, subprocess, sys, time, urllib.error, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_s = importlib.util.spec_from_file_location("bfv", os.path.join(os.path.dirname(os.path.abspath(__file__)), "bazarr-films-vo.py"))
BFV = importlib.util.module_from_spec(_s); _s.loader.exec_module(BFV)
JE = BFV.JE                                                       # ia-autour-20261225 : la décision est DITE (journal de nuit), jamais devinée

DOSSIER = os.environ.get("BAZARR_SERIES_VO_ETAT", "/var/lib/media-bazarr-series-vo")
ETAT = DOSSIER + "/etat.json"
JOURNAL = DOSSIER + "/series-vo.log"
INTROUVABLES = DOSSIER + "/introuvables.json"     # audits-20261227 : épisodes sans sous-titre français après ESSAIS_MAX recherches
RECALES = os.environ.get("RECALER_JOURNAL", "/var/lib/autre-service/sauvegardes/recaler-sous-titres/journal.jsonl")
PRIO = os.environ.get("BAZARR_PRIO_ETAT", "/var/lib/media-bazarr-prio/etat.json")
ARRIVEES = os.environ.get("BAZARR_ARRIVEES_ETAT", "/var/lib/media-bazarr-arrivees") + "/etat.json"   # état de bazarr-arrivees.py, LECTURE seule
ARRIVEES_H = 24                                    # épisode dont le français a été demandé à l'arrivée depuis moins de 24 h : pas redemandé ici
HOTE_VERS_CONTENEUR = (("/srv/media/trident/Films", "/data/trident/films"), ("/srv/media/trident/Séries", "/data/trident/series"),
                       ("/srv/media/library", "/data/library"), ("/srv/media/debrid", "/mnt/debrid"))   # = qualite_lib.HOTE_VERS_CONTENEUR
BAZARR, SONARR = "http://127.0.0.1:6767", "http://127.0.0.1:8989/api/v3"
PAR_PASSAGE, PAUSE, PASSAGES_JOUR, ATTENTE = 15, 60, 2, 90   # 15 x 2 = 30 recherches par jour (accord du 25/12)
RELANCE_J, ESSAIS_MAX = 14, 3
STERILE_MIN, STERILE_J, STERILE_PART = 15, 30, 3   # chaine-langues-20261228 : série sans aucun résultat en 15 recherches : 3 par passage


def code_origine(serie):
    n = ((serie.get("originalLanguage") or {}).get("name") or "").strip().lower()
    return "fre" if n == "french" else BFV.LANGUES.get(n, n[:3] if n else "")


def vo_presente(o, langues_sonarr, langues_entendues=()):
    """La VO est (ou peut être) dans le fichier. Langues connues sans la VO (VF seule) : non. « und » non écoutée : oui."""
    ls = [x.strip().lower() for x in (langues_sonarr or "").split("/") if x.strip()]
    alt = BFV.ALTERNES.get(o, (o,))
    if any(x in alt for x in ls) or any(x in alt for x in langues_entendues or ()):
        return True
    if langues_entendues:
        return False
    return bool(ls) and any(x in ("und", "unk", "unknown") for x in ls)


def fr_present(ep_bazarr):
    """Un sous-titre français non forcé, intégré OU externe, d'après Bazarr."""
    return any(s.get("code2") == "fr" and not s.get("forced") for s in ep_bazarr.get("subtitles") or [])


def rangs_series(priorite, ma_liste):
    out = {}
    for n, t in enumerate((priorite or {}).get("titres") or []):
        c = str((t or {}).get("cle") or "")
        if c.startswith("serie-") and c[6:].isdigit():
            out.setdefault(int(c[6:]), (0, n))
    n = 0
    for profil in sorted((ma_liste or {}).keys()):
        for x in (ma_liste or {}).get(profil) or []:
            if x.get("type") in ("tv", "serie") and x.get("tmdb"):
                out.setdefault(int(x["tmdb"]), (1, n)); n += 1
    return out


def vers_conteneur(chemin):
    for h, c in HOTE_VERS_CONTENEUR:
        if chemin == h or chemin.startswith(h + "/"):
            return c + chemin[len(h):]
    return chemin


def recales(lignes):
    """Chemins (vus de Sonarr) des vidéos qui ont reçu un sous-titre recalé, d'après les lignes du journal de recaler-sous-titres.py."""
    out = set()
    for l in lignes:
        try:
            d = json.loads(l)
        except ValueError:
            continue
        if d.get("cible"):
            out.add(vers_conteneur(d["cible"]))
        if d.get("sortie"):                       # cible = .wav de mesure (lot naruto-dvd) : la vidéo est celle à côté du .srt posé
            out.add(vers_conteneur(re.sub(r"(\.[a-z]{2,3})?\.(srt|ass)$", "", d["sortie"])))
    return out


def charger_recales():
    try:
        with open(RECALES, encoding="utf-8") as f:
            return recales(f)
    except OSError:
        return set()


def charger_prio():
    try:
        return {k: v.get("t", 0) for k, v in (json.load(open(PRIO)).get("ep") or {}).items()}
    except (OSError, ValueError, AttributeError):
        return {}


def cherches_arrivees(etat_arrivees):
    """contre-lecture-st-20261229 : {identifiant Sonarr de l'épisode (texte): date de la demande} des épisodes dont bazarr-arrivees.py a
    demandé le FRANÇAIS à Bazarr. Un refus de Bazarr (« echec » : aucune recherche n'est partie) ne compte pas ; une demande restée sans
    réponse (« echec-delai ») compte : Bazarr l'a reçue. Films (clés « m… ») et demandes d'anglais seul ignorés. Pure."""
    out = {}
    for k, x in ((etat_arrivees or {}).get("cherches") or {}).items():
        if isinstance(x, dict) and k[:1] == "e" and k[1:].isdigit() and x.get("res") != "echec" and "fr" in (x.get("langues") or []):
            out[k[1:]] = x.get("t") or 0
    return out


def charger_arrivees():
    try:
        with open(ARRIVEES, encoding="utf-8") as f:
            return cherches_arrivees(json.load(f))
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def profils_sans_fr(profils):
    """chaine-langues-20261228 : identifiants des profils de langue Bazarr qui ne veulent AUCUN sous-titre français complet (non forcé) :
    « Rien à chercher : ST FR incrustés ou animé en VF », « Série en VF », « VF seule : forcés ». Pure."""
    out = set()
    for p in profils or []:
        if not any((i.get("language") or "") == "fr" and str(i.get("forced")) != "True" for i in p.get("items") or []):
            out.add(p.get("profileId"))
    return out


def series_sans_fr(kb):
    """chaine-langues-20261228 : {id Sonarr} des séries dont le profil Bazarr ne veut pas de français complet (bazarr-profil-audio.py :
    sous-titres FR INCRUSTÉS dans l'image, animé en VF). Le 28/12, 108 des 175 épisodes de la file étaient de ces séries (Dragon Ball
    Super, The Seven Deadly Sins, Super Dragon Ball Heroes, Prison School) : un .fr.srt trouvé se serait affiché PAR-DESSUS le français
    gravé. Lecture seule (2 GET) ; Bazarr muet : ensemble vide, comme avant."""
    try:
        sans = profils_sans_fr(BFV.http(BAZARR, kb, "/api/system/languages/profiles", "X-API-KEY") or [])
        d = BFV.http(BAZARR, kb, "/api/series?start=0&length=-1", "X-API-KEY") or {}
        return {x.get("sonarrSeriesId") for x in d.get("data") or [] if x.get("profileId") in sans and x.get("profileId") is not None}
    except Exception:
        return set()


def candidats(series, episodes_par_serie, bazarr_par_episode, etat, rangs, entendues=None, maintenant=None, recale=(), prio=None, sans_fr=(),
              arrivees=None):
    """-> (liste ordonnée, compteurs). Pure (testée hors ligne).
    series : Sonarr /series ; episodes_par_serie : {sid: [(épisode Sonarr, fichier Sonarr)]} ; bazarr_par_episode : {sonarrEpisodeId: épisode Bazarr} ;
    recale : chemins Sonarr des vidéos à sous-titre recalé (écartées) ; prio : {eid: t} des recherches de bazarr-prioritaires.py ;
    arrivees : {eid: t} des demandes de français de bazarr-arrivees.py (écartées ARRIVEES_H heures)."""
    maintenant = maintenant or time.time()
    entendues, prio, arrivees = entendues or {}, prio or {}, arrivees or {}
    out, cpt = [], {"episodes_vo": 0, "avec_fr": 0, "sans_fr": 0, "vf_seule": 0, "attente": 0, "abandon": 0, "absent_bazarr": 0,
                    "recale": 0, "prio": 0, "profil": 0, "arrivees": 0}
    for s in series:
        o = code_origine(s)
        if o in ("fre", ""):
            continue
        if s["id"] in sans_fr:                    # profil Bazarr sans français voulu (ST incrustés, animé en VF) : jamais cherché ici
            cpt["profil"] += sum(1 for _e, f in episodes_par_serie.get(s["id"]) or [] if f)
            continue
        palier, rang = rangs.get(int(s.get("tmdbId") or 0), (2, 0))
        for e, f in episodes_par_serie.get(s["id"]) or []:
            if not f:
                continue
            if not vo_presente(o, (f.get("mediaInfo") or {}).get("audioLanguages"), entendues.get(f.get("path")) or ()):
                cpt["vf_seule"] += 1; continue
            cpt["episodes_vo"] += 1
            if f.get("path") in recale or os.path.splitext(f.get("path") or "")[0] in recale:
                cpt["recale"] += 1; continue
            b = bazarr_par_episode.get(e["id"])
            if b is None:
                cpt["absent_bazarr"] += 1; continue
            if fr_present(b):
                cpt["avec_fr"] += 1; continue
            cpt["sans_fr"] += 1
            d = (etat.get("episodes") or {}).get(str(e["id"])) or {}
            if d.get("essais", 0) >= ESSAIS_MAX:
                cpt["abandon"] += 1; continue
            if d.get("t") and maintenant - d["t"] < RELANCE_J * 86400:
                cpt["attente"] += 1; continue
            if maintenant - (prio.get(str(e["id"])) or 0) < RELANCE_J * 86400:
                cpt["prio"] += 1; continue
            if arrivees.get(str(e["id"])) and maintenant - arrivees[str(e["id"])] < ARRIVEES_H * 3600:
                cpt["arrivees"] += 1; continue
            out.append({"sid": s["id"], "eid": e["id"], "serie": s.get("title"), "s": e["seasonNumber"], "e": e["episodeNumber"],
                        "palier": palier, "rang": rang, "essais": d.get("essais", 0), "chemin": f.get("path")})
    out.sort(key=lambda x: (x["palier"], x["rang"], x["essais"], x["serie"] or "", x["s"], x["e"]))
    return out, cpt


def steriles(etat, seuil=None, maintenant=None):
    """chaine-langues-20261228 : séries dont les STERILE_MIN dernières recherches (STERILE_J jours) n'ont RIEN trouvé et aucune n'a trouvé.
    Le 28/12 : 105 recherches en 7 passages, toutes sur Naruto Shippuden (première de la file), 0 trouvé ; les 7 autres séries en attente
    (Dragon Ball Super, The Seven Deadly Sins…) n'avaient jamais été essayées. -> {titre de série}. Pure."""
    seuil = STERILE_MIN if seuil is None else seuil
    maintenant = maintenant or time.time()
    par = {}
    for v in (etat.get("episodes") or {}).values():
        if isinstance(v, dict) and v.get("serie") and maintenant - (v.get("t") or 0) <= STERILE_J * 86400:
            d = par.setdefault(v["serie"], [0, 0])
            d[0 if v.get("res") == "trouve" else 1] += 1
    return {s for s, (trouves, riens) in par.items() if not trouves and riens >= seuil}


def repartir(liste, n, sterile=(), part=None):
    """chaine-langues-20261228 : les n épisodes du passage. Une série stérile (steriles()) n'en reçoit plus que `part` (STERILE_PART) :
    le reste du passage va aux séries suivantes de la file, dans l'ordre ; s'il reste de la place, elle est complétée par les stériles.
    Aucune recherche de plus ni de moins, rien n'est abandonné (les relances et ESSAIS_MAX ne changent pas). Pure."""
    part = STERILE_PART if part is None else part
    lot, pris, reserve = [], {}, []
    for x in liste:
        if len(lot) >= n:
            break
        if x["serie"] in sterile and pris.get(x["serie"], 0) >= part:
            reserve.append(x); continue
        pris[x["serie"]] = pris.get(x["serie"], 0) + 1
        lot.append(x)
    return lot + reserve[:max(0, n - len(lot))]


# st-suite-20261228 : --simuler n'écrit JAMAIS dans le journal de production (series-vo.log) : ses lignes vont sur la sortie standard seulement
# (les blocs « [simulation] » du 28/12 à 13:19 s'y mêlaient aux vrais passages). Le journal ne contient plus que ce qui a été fait.
SIMULATION = [False]


def log(m):
    BFV.lc.journal(m, None if SIMULATION[0] else JOURNAL)


def charger():
    try:
        e = json.load(open(ETAT))
        e.setdefault("episodes", {}); e.setdefault("passages", [])
        return e
    except (OSError, ValueError):
        return {"episodes": {}, "passages": []}


def sauver(e):
    os.makedirs(DOSSIER, mode=0o700, exist_ok=True)
    json.dump(e, open(ETAT + ".tmp", "w"), ensure_ascii=False, indent=1)
    os.replace(ETAT + ".tmp", ETAT)


def collecter():
    ks, kb = BFV.cle("SONARR_API_KEY"), BFV.cle("BAZARR_API_KEY")
    series = BFV.http(SONARR, ks, "/series", "X-Api-Key") or []
    eps, bz = {}, {}
    for s in series:
        if code_origine(s) in ("fre", ""):
            continue
        fs = {f["id"]: f for f in BFV.http(SONARR, ks, "/episodefile?seriesId=%d" % s["id"], "X-Api-Key") or []}
        eps[s["id"]] = [(e, fs.get(e.get("episodeFileId"))) for e in BFV.http(SONARR, ks, "/episode?seriesId=%d" % s["id"], "X-Api-Key") or []
                        if e.get("seasonNumber", 0) > 0]
        for b in (BFV.http(BAZARR, kb, "/api/episodes?seriesid%5B%5D=" + str(s["id"]), "X-API-KEY") or {}).get("data") or []:
            bz[b.get("sonarrEpisodeId")] = b
    try:
        import langues_entendues as LE
        ent = {k: sorted({p.get("langue") for p in v.get("pistes") or [] if p.get("confiance") in ("haute", "moyenne")})
               for k, v in ((json.load(open(LE.ETAT)) or {}).get("fichiers") or {}).items()}
    except Exception:
        ent = {}
    return series, eps, bz, ent, kb


def fr_externe_ep(b):
    return any(s.get("code2") == "fr" and not s.get("forced") and s.get("path") for s in (b or {}).get("subtitles") or [])


def bilan():
    e = charger()
    t = sum(1 for v in e["episodes"].values() if v.get("res") == "trouve")
    print("épisodes cherchés : %d ; .srt français trouvés : %d ; derniers passages :" % (len(e["episodes"]), t))
    for p in e["passages"][-6:]:
        print("  %s : %s cherchés, %s trouvés, %s restants" % (p.get("date"), p.get("cherches"), p.get("trouves"), p.get("restants"))
              + (" (rendement %d %%)" % round(100 * p["rendement"]) if p.get("rendement") is not None else ""))
    BFV.montrer_introuvables(INTROUVABLES)


def retour():
    subprocess.run(["systemctl", "disable", "--now", "media-bazarr-series-vo.timer"])
    print("minuterie arrêtée ; les .srt déjà posés restent (fichiers à côté, la vidéo n'est jamais touchée)")


def main(a):
    if "--etat" in a:
        bilan(); return 0
    if "--retour" in a:
        retour(); return 0
    if not {"--simuler", "--appliquer"} & set(a):
        print("modes : --etat | --simuler [--n N] [--json FICHIER] | --appliquer [--n N] | --retour"); return 2
    simuler = "--simuler" in a
    SIMULATION[0] = simuler
    n = int(a[a.index("--n") + 1]) if "--n" in a else PAR_PASSAGE
    series, eps, bz, ent, kb = collecter()
    def lire(p):
        try:
            return json.load(open(p))
        except (OSError, ValueError):
            return {}
    rangs = rangs_series(lire(BFV.PRIORITE), lire(BFV.MA_LISTE))
    etat = charger()
    liste, cpt = candidats(series, eps, bz, etat, rangs, ent, recale=charger_recales(), prio=charger_prio(), sans_fr=series_sans_fr(kb),
                           arrivees=charger_arrivees())
    par_jour = PAR_PASSAGE * PASSAGES_JOUR
    par_serie = {}
    for x in liste:
        par_serie[x["serie"]] = par_serie.get(x["serie"], 0) + 1
    log("épisodes en VO : %d ; avec sous-titre français : %d ; sans : %d (dont en attente %d, abandonnés %d, cherchés par la file prioritaire %d, cherchés à l'arrivée depuis moins de %d h %d) ; "
        "sous-titre recalé (écartés) : %d ; VF seule (hors file) : %d ; absents de Bazarr : %d ; profil Bazarr sans français voulu "
        "(ST incrustés, animé en VF : hors file) : %d%s"
        % (cpt["episodes_vo"], cpt["avec_fr"], cpt["sans_fr"], cpt["attente"], cpt["abandon"], cpt["prio"], ARRIVEES_H, cpt["arrivees"], cpt["recale"], cpt["vf_seule"],
           cpt["absent_bazarr"], cpt["profil"], "  [simulation]" if simuler else ""))
    log("file : %d épisodes ; budget %d recherches par jour (%d passages de %d, %d s d'écart) : %d jours pour un premier tour"
        % (len(liste), par_jour, PASSAGES_JOUR, PAR_PASSAGE, PAUSE, -(-len(liste) // par_jour) if liste else 0))
    if "--json" in a:
        json.dump({"compteurs": cpt, "file": len(liste), "par_jour": par_jour, "par_serie": par_serie, "premiers": liste[:50]},
                  open(a[a.index("--json") + 1], "w"), ensure_ascii=False, indent=1)
    st_ = steriles(etat)
    lot = repartir(liste, n, st_)
    if st_ & set(par_serie):
        log("séries sans aucun résultat en %d recherches ou plus (au plus %d par passage, le reste aux séries suivantes) : %s"
            % (STERILE_MIN, STERILE_PART, ", ".join(sorted(st_ & set(par_serie)))))
    if simuler:
        for t_, k in sorted(par_serie.items(), key=lambda kv: -kv[1])[:20]:
            log("  %4d  %s" % (k, t_))
        for x in lot:
            log("  chercherait %s S%02dE%02d" % (x["serie"], x["s"], x["e"]))
        log("simulation seulement : aucune recherche lancée")
        return 0
    trouves = []
    for i, x in enumerate(lot):
        debut = time.time()
        q = urllib.parse.urlencode({"seriesid": x["sid"], "episodeid": x["eid"], "language": "fr", "forced": "False", "hi": "False"})
        res = "ok"
        try:
            BFV.http(BAZARR, kb, "/api/episodes/subtitles?" + q, "X-API-KEY", "PATCH", delai=600)
        except urllib.error.HTTPError as ex:
            res = "HTTP %d" % ex.code
        except Exception as ex:
            res = type(ex).__name__
        ok, t0 = False, time.time()
        while True:                                   # la recherche Bazarr se termine en tâche de fond : on attend le .fr.srt
            try:
                ok = fr_externe_ep(BFV.http(BAZARR, kb, "/api/episodes?episodeid%5B%5D=" + str(x["eid"]), "X-API-KEY")["data"][0])
            except Exception:
                ok = False
            if ok or time.time() - t0 > ATTENTE:
                break
            time.sleep(10)
        d = etat["episodes"].get(str(x["eid"])) or {}
        etat["episodes"][str(x["eid"])] = {"t": time.time(), "date": time.strftime("%F %T"), "res": "trouve" if ok else "rien",
                                           "essais": d.get("essais", 0) + (0 if ok else 1), "serie": x["serie"], "code": "S%02dE%02d" % (x["s"], x["e"]),
                                           "chemin": x.get("chemin")}
        sauver(etat)
        if ok:
            trouves.append("%s S%02dE%02d" % (x["serie"], x["s"], x["e"]))
            JE.decision("sous-titres-series", "sous_titres_trouves", "langue", "il manquait des sous-titres français", "serie-s%s" % x["sid"],
                        titre=x["serie"], saison=x["s"], episode=x["e"], langue="fre", detail="S%02dE%02d" % (x["s"], x["e"]))
        log("  %s S%02dE%02d : %s%s" % (x["serie"], x["s"], x["e"], "TROUVÉ" if ok else "rien pour l'instant", "" if res == "ok" or ok else " [" + res + "]"))
        if i < len(lot) - 1:
            time.sleep(max(0, PAUSE - (time.time() - debut)))
    # audits-20261227 : épisodes sans résultat après ESSAIS_MAX recherches -> liste « introuvables » (sous-titres-ia ou à la main)
    chemins = {str(e_["id"]): (f or {}).get("path") for lst in eps.values() for e_, f in lst}
    perdus = BFV.introuvables(etat["episodes"], ESSAIS_MAX, resolus={str(k) for k, b in bz.items() if fr_present(b)})
    for x in perdus:
        x["chemin"] = x.get("chemin") or chemins.get(x["cle"])
    BFV.ecrire_introuvables(INTROUVABLES, "episodes", perdus, ESSAIS_MAX)
    cherches = len(lot)
    etat["passages"] = etat["passages"][-60:] + [{"date": time.strftime("%F %T"), "cherches": cherches, "trouves": len(trouves),
                                                  "restants": max(0, len(liste) - n), "rendement": round(len(trouves) / cherches, 2) if cherches else None,
                                                  "introuvables": len(perdus)}]
    sauver(etat)
    log("passage : %d cherchés, %d trouvés, %d restants ; introuvables après %d recherches : %d (%s)"
        % (cherches, len(trouves), max(0, len(liste) - n), ESSAIS_MAX, len(perdus), INTROUVABLES))
    if trouves:
        BFV.lc.ntfy("Sous-titres français ajoutés (épisodes) : %d" % len(trouves), ", ".join(trouves[:8]) + (" …" if len(trouves) > 8 else ""),
                    categorie="soustitres")
    return 0


if __name__ == "__main__":
    try:
        os.nice(10)
    except OSError:
        pass
    sys.exit(main(sys.argv[1:]))
