#!/usr/bin/env python3
"""delais-chaine.py (chaine-import-20261228) : délai par titre entre la demande, la version reçue, l'arrivée, les sous-titres et la box.

Données seulement (JSON et texte), aucun affichage dans la page, aucune notification. Lecture seule :
  - demande   : date d'ajout du film ou de la série dans Radarr / Sonarr (seulement si elle tombe dans la fenêtre et précède la prise :
                un remplacement par une meilleure version n'a pas de « demande ») ;
  - prise     : événement « grabbed » (la version envoyée au débrideur), nom de la version et indexeur ;
  - arrivée   : dernier événement « downloadFolderImported » du même identifiant de téléchargement (fichier rangé) ;
  - échec     : événement « downloadFailed » du même identifiant ;
  - st        : premier sous-titre français noté par Bazarr pour ce film ou l'un de ces épisodes, après l'arrivée ;
  - box       : premier passage de la bibliothèque Kodi sur le dossier après l'arrivée (sauvegardes/kodi-biblio-file/AAAAMMJJ.jsonl).
Une ligne par téléchargement (un film, un épisode ou un pack). Appels : 1 GET /history/since par application ; Bazarr : une page de
BAZARR_PAGE lignes par historique (films, épisodes), puis les suivantes tant que la fenêtre demandée n'est pas couverte, BAZARR_PAGES_MAX
pages au plus par historique (contre-lecture-20261229 M4 : avant, 400 lignes en tout : sur une fenêtre chargée, les sous-titres les plus
anciens manquaient sans que rien ne le dise). Borne atteinte avant la fenêtre : dit dans « erreurs ».

usage : python3 -I delais-chaine.py [--jours N] [--texte | --json] [--ecrire]
  --jours N  : fenêtre (défaut 7)
  --texte    : tableau lisible (défaut) ; --json : tout en JSON (clés : genere, fenetre_j, titres, resume, erreurs)
  --ecrire   : écrit aussi le JSON dans /var/lib/media-chaine/delais.json (DELAIS_CHAINE_SORTIE pour un autre chemin). Sans --ecrire,
               rien n'est écrit nulle part (mode simulation).
Depuis un autre script : releve(jours) -> dictionnaire.
Code 0 : lu ; 1 : une source n'a pas répondu (dit dans « erreurs ») ; 2 : usage.
Essais : python3 -I scripts/tests/delais-chaine-test.py
"""
import datetime, glob, json, os, statistics, sys, time, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chaine_lib as cl   # noqa: E402
import lib_commun as lc   # noqa: E402

SORTIE = os.environ.get("DELAIS_CHAINE_SORTIE", "/var/lib/media-chaine/delais.json")
JOURNAL_KODI = os.environ.get("DELAIS_CHAINE_KODI", lc.RACINE + "/sauvegardes/kodi-biblio-file")
BAZARR = os.environ.get("CHAINE_BAZARR_URL", "http://127.0.0.1:6767/api")
ETAPES = (("demande_prise_s", "demande", "prise"), ("prise_arrivee_s", "prise", "arrivee"), ("arrivee_st_s", "arrivee", "st"),
          ("arrivee_box_s", "arrivee", "box"))


BAZARR_PAGE, BAZARR_PAGES_MAX = 400, 25      # 10 000 lignes au plus par historique (films, épisodes)


def _bazarr_date(x):
    try:
        return time.mktime(datetime.datetime.strptime(x.get("parsed_timestamp") or "", "%m/%d/%y %H:%M:%S").timetuple())
    except (ValueError, AttributeError):
        return None


def bazarr_historique(depuis=None, longueur=None, pages_max=None, avertir=None):
    """{('radarr', id film) | ('sonarr', id épisode): [dates des sous-titres français]}. Bazarr donne l'heure locale « MM/JJ/AA HH:MM:SS »,
    du plus récent au plus ancien. Lu page par page jusqu'à dépasser `depuis` (début de la fenêtre ; None : une seule page), la fin de
    l'historique, ou `pages_max` pages ; dans ce dernier cas une phrase est ajoutée à `avertir` (liste)."""
    longueur, pages_max = longueur or BAZARR_PAGE, pages_max or BAZARR_PAGES_MAX
    cle = os.environ.get("CHAINE_BAZARR_CLE") or lc.env("BAZARR_API_KEY")
    sortie = {}
    for chemin, app, champ in (("/movies/history", "radarr", "radarrId"), ("/episodes/history", "sonarr", "sonarrEpisodeId")):
        debut, pages, couvert, plus_ancien = 0, 0, False, None
        while not couvert and pages < pages_max:
            req = urllib.request.Request("%s%s?start=%d&length=%d" % (BAZARR, chemin, debut, longueur), headers={"X-API-KEY": cle})
            with urllib.request.urlopen(req, timeout=60) as r:
                d = json.load(r)
            pages += 1
            lignes = (d.get("data") if isinstance(d, dict) else None) or []
            for x in lignes:
                t = _bazarr_date(x)
                if t is None:
                    continue
                plus_ancien = t if plus_ancien is None else min(plus_ancien, t)
                if ((x.get("language") or {}).get("code2") != "fr" or (x.get("language") or {}).get("forced") or not x.get("subtitles_path")
                        or x.get(champ) is None):
                    continue
                sortie.setdefault((app, x[champ]), []).append(t)
            debut += len(lignes)
            total = d.get("total") if isinstance(d, dict) else None
            couvert = (depuis is None or len(lignes) < longueur or (isinstance(total, int) and debut >= total)
                       or (plus_ancien is not None and plus_ancien < depuis))
        if not couvert and avertir is not None:
            avertir.append("Bazarr : historique des %s lu sur %d lignes seulement (jusqu'au %s) : sous-titres plus anciens non comptés" % (
                "films" if app == "radarr" else "épisodes", debut,
                time.strftime("%d/%m %H:%M", time.localtime(plus_ancien)) if plus_ancien else "date inconnue"))
    return sortie


def kodi_passages(depuis, dossier=None):
    """[(t, nom du dossier du titre)] : passages de la bibliothèque Kodi (journal de kodi-biblio-file.py), depuis `depuis`."""
    out = []
    for f in sorted(glob.glob(os.path.join(dossier or JOURNAL_KODI, "2???????.jsonl"))):
        try:
            if time.mktime(time.strptime(os.path.basename(f)[:8], "%Y%m%d")) < depuis - 86400:
                continue
            with open(f, encoding="utf-8") as h:
                for l in h:
                    try:
                        x = json.loads(l)
                    except ValueError:
                        continue
                    if x.get("dossier") and x.get("t"):
                        parts = [p for p in x["dossier"].split("/") if p]
                        # smb://hôte/partage/racine/Titre/[Season NN/] : le dossier du titre est le 4e élément après « smb: »
                        out.append((float(x["t"]), parts[4] if len(parts) > 4 else parts[-1]))
        except (OSError, ValueError):
            continue
    return out


def _dossier_titre(chemin):
    """/data/library/movies/Titre (2015) {tmdb-1}/fichier.mkv ou /data/library/tv/Série/Season 01/f.mkv -> « Titre (2015) {tmdb-1} » / « Série »."""
    parts = [p for p in (chemin or "").split("/") if p]
    return parts[3] if len(parts) > 3 else ""


def chaines(app, historique, maintenant, debut):
    """Regroupe l'historique d'une application par identifiant de téléchargement."""
    par = {}
    for x in sorted(historique, key=lambda x: x.get("date") or ""):
        dl = (x.get("downloadId") or "").upper()
        ev = x.get("eventType")
        if not dl or ev not in ("grabbed", "downloadFolderImported", "downloadFailed"):
            continue
        t = cl.epoch(x.get("date"))
        titre = (x.get("movie") if app == "radarr" else x.get("series")) or {}
        c = par.setdefault(dl, {"app": app, "download_id": dl, "id": x.get("movieId") if app == "radarr" else x.get("seriesId"),
                                "titre": titre.get("title") or x.get("sourceTitle") or "?", "ajoute": cl.epoch(titre.get("added")),
                                "chemin": titre.get("path") or "", "episodes": set(), "version": "", "indexeur": "", "prise": None,
                                "arrivee": None, "echec": None, "dossier": ""})
        if app == "sonarr" and x.get("episodeId"):
            c["episodes"].add(x["episodeId"])
            e = x.get("episode") or {}
            if e.get("seasonNumber") is not None:
                c.setdefault("numeros", set()).add((e["seasonNumber"], e.get("episodeNumber")))
        d = x.get("data") or {}
        if ev == "grabbed":
            c["prise"] = c["prise"] or t
            c["version"], c["indexeur"] = x.get("sourceTitle") or "", (d.get("indexer") or "").replace(" (Prowlarr)", "")
        elif ev == "downloadFolderImported":
            c["arrivee"] = t
            c["dossier"] = _dossier_titre(d.get("importedPath")) or c["dossier"]
        else:
            c["echec"] = t
    return [c for c in par.values() if (c["prise"] or c["arrivee"] or c["echec"] or 0) >= debut]


def nom(c):
    n = sorted(c.get("numeros") or [])
    if c["app"] == "radarr" or not n:
        return c["titre"]
    if len(n) == 1:
        return "%s S%02dE%02d" % (c["titre"], n[0][0], n[0][1] or 0)
    saisons = sorted({s for s, _ in n})
    return "%s saison%s %s (%d épisodes)" % (c["titre"], "s" if len(saisons) > 1 else "", ", ".join(str(s) for s in saisons), len(n))


def releve(jours=7, maintenant=None, arrs=None, st=None, kodi=None):
    """`arrs`, `st`, `kodi` : sources imposées par les essais."""
    maintenant = maintenant or time.time()
    debut = maintenant - jours * 86400
    arrs = arrs or {a: cl.Arr(a) for a in cl.APPS}
    erreurs, lignes = [], []
    if st is None:
        try:
            st = bazarr_historique(debut - 3600, avertir=erreurs)      # une heure de marge (heure locale de Bazarr, changement d'heure)
        except Exception as e:
            st, _ = {}, erreurs.append("Bazarr illisible (%s)" % type(e).__name__)
    kodi = kodi_passages(debut) if kodi is None else kodi
    for app in ("radarr", "sonarr"):
        try:
            inclure = {"includeMovie": True} if app == "radarr" else {"includeSeries": True, "includeEpisode": True}
            h = arrs[app].get("/history/since", date=cl.iso(debut), **inclure) or []
        except Exception as e:
            erreurs.append("%s illisible (%s)" % (app.capitalize(), type(e).__name__))
            continue
        cs = chaines(app, h, maintenant, debut)
        premiers = {}                                   # première prise de chaque titre : la seule qui répond à une demande
        for c in sorted(cs, key=lambda c: c["prise"] or 0):
            if c["prise"]:
                premiers.setdefault(c["id"], c["download_id"])
        for c in cs:
            demande = c["ajoute"] if (c["ajoute"] >= debut and c["prise"] and c["ajoute"] <= c["prise"]
                                      and premiers.get(c["id"]) == c["download_id"]) else None
            x = {"app": app, "titre": nom(c), "id": c["id"], "download_id": c["download_id"], "version": c["version"],
                 "indexeur": c["indexeur"], "trident": cl.sur_trident(c["chemin"]), "demande": demande, "prise": c["prise"],
                 "arrivee": c["arrivee"], "echec": c["echec"] if not c["arrivee"] else None, "st": None, "box": None}
            if c["arrivee"]:
                cles = [("radarr", c["id"])] if app == "radarr" else [("sonarr", e) for e in c["episodes"]]
                dates = [t for k in cles for t in st.get(k, []) if t >= c["arrivee"] - 60]
                x["st"] = min(dates) if dates else None
                passages = [t for t, d in kodi if d and d == c["dossier"] and t >= c["arrivee"] - 60]
                x["box"] = min(passages) if passages else None
            x["etat"] = "arrivé" if x["arrivee"] else "échec" if x["echec"] else "en route"
            x["delais"] = {k: (int(x[b] - x[a]) if x[a] and x[b] else None) for k, a, b in ETAPES}
            fin = x["arrivee"] or (maintenant if x["etat"] == "en route" else None)
            depart = x["demande"] or x["prise"]
            x["delais"]["total_s"] = int(fin - depart) if fin and depart else None
            for k in ("demande", "prise", "arrivee", "echec", "st", "box"):
                x[k] = cl.iso(x[k]) if x[k] else None
            lignes.append(x)
    lignes.sort(key=lambda x: x["prise"] or x["arrivee"] or x["echec"] or "", reverse=True)
    resume = {"titres": len(lignes), "arrives": sum(1 for x in lignes if x["etat"] == "arrivé"),
              "echecs": sum(1 for x in lignes if x["etat"] == "échec"), "en_route": sum(1 for x in lignes if x["etat"] == "en route")}
    for k, _, _ in ETAPES + (("total_s", None, None),):
        v = [x["delais"][k] for x in lignes if x["delais"].get(k) is not None and x["etat"] == "arrivé"]
        resume[k] = {"n": len(v), "mediane": int(statistics.median(v)) if v else None, "max": max(v) if v else None}
    return {"genere": cl.iso(maintenant), "fenetre_j": jours, "titres": lignes, "resume": resume, "erreurs": erreurs}


def texte(r):
    L = ["Délais de la chaîne sur %d jour(s) : %d téléchargement(s), %d arrivé(s), %d en échec, %d en route." % (
        r["fenetre_j"], r["resume"]["titres"], r["resume"]["arrives"], r["resume"]["echecs"], r["resume"]["en_route"])]
    noms = {"demande_prise_s": "demande -> version prise", "prise_arrivee_s": "version prise -> fichier rangé",
            "arrivee_st_s": "fichier rangé -> sous-titres français", "arrivee_box_s": "fichier rangé -> box", "total_s": "du début au fichier rangé"}
    for k, n in noms.items():
        d = r["resume"][k]
        if d["n"]:
            L.append("  %-38s médiane %-9s plus long %-9s (%d mesure(s))" % (n, cl.duree_fr(d["mediane"]), cl.duree_fr(d["max"]), d["n"]))
    L.append("")
    L.append("%-9s %-46s %-9s %-9s %-9s %-9s" % ("état", "titre", "demande", "arrivée", "ST", "box"))
    for x in r["titres"]:
        d = x["delais"]
        f = lambda v: cl.duree_fr(v) if v is not None else "-"   # noqa: E731
        L.append("%-9s %-46s %-9s %-9s %-9s %-9s" % (x["etat"], x["titre"][:46], f(d["demande_prise_s"]), f(d["prise_arrivee_s"]),
                                                     f(d["arrivee_st_s"]), f(d["arrivee_box_s"])))
    for e in r["erreurs"]:
        L.append("attention : " + e)
    return "\n".join(L)


def main(a):
    jours, mode, ecrire = 7, "--texte", False
    i = 0
    while i < len(a):
        if a[i] == "--jours" and i + 1 < len(a) and a[i + 1].isdigit() and 0 < int(a[i + 1]) <= 90:
            jours, i = int(a[i + 1]), i + 1
        elif a[i] in ("--texte", "--json"):
            mode = a[i]
        elif a[i] == "--ecrire":
            ecrire = True
        else:
            print(__doc__.split("usage :")[1].split("Depuis un autre")[0], file=sys.stderr)
            return 2
        i += 1
    r = releve(jours)
    if ecrire:
        os.makedirs(os.path.dirname(SORTIE), mode=0o700, exist_ok=True)
        with open(SORTIE + ".tmp", "w", encoding="utf-8") as f:
            json.dump(r, f, ensure_ascii=False, indent=1)
        os.replace(SORTIE + ".tmp", SORTIE)
    print(json.dumps(r, ensure_ascii=False, indent=1) if mode == "--json" else texte(r))
    return 1 if r["erreurs"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
