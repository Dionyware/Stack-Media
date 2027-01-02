#!/usr/bin/env python3
"""kodi-coherence.py (chaine-kodi-20261228) : rapport de cohérence entre la bibliothèque rangée de la station et la bibliothèque Kodi de la box.

Ce que ni le rattrapage (kodi-rattrapage.py : seulement les fichiers connus de Radarr/Sonarr) ni le nettoyage (kodi-nettoyage-cible.py :
seulement les fiches sans fichier) ne disent, en un seul relevé :
  1. fichiers de la station absents de Kodi, par dossier, avec la cause probable (nom d'origine jamais identifié, lien mort, fiche à créer) ;
  2. fiches Kodi dont le fichier a disparu de la station (périmées) ;
  3. illustrations : affiche ou fond manquant (films, séries, saisons), adresses http avec un espace que Kodi refuse (kodi-art-reparer.py),
     image locale disparue ;
  4. fiches d'épisode pas en français, par série : titre générique (« Épisode 12 »), titre resté en anglais, résumé absent ou en anglais
     (estimation par les mots : sert à choisir les séries à reprendre, pas à juger un épisode) ;
  5. doublons et fiches sans identifiant TMDb.

usage : kodi-coherence.py --simuler [--detail] [--releve FICHIER]   lit, affiche le rapport, n'écrit rien
        kodi-coherence.py --appliquer [--detail] [--releve FICHIER] idem, puis écrit le rapport sur la STATION :
                                                                    sauvegardes/kodi-coherence/AAAAMMJJ.json et dernier.txt
        --releve FICHIER : relevé Kodi déjà enregistré (JSON {movies, tvshows, seasons, episodes} : réponses brutes de VideoLibrary.Get*) ;
                           la box n'est alors pas interrogée du tout.
Box : LECTURE SEULE, quatre appels JSON-RPC (GetMovies, GetTVShows, GetSeasons, GetEpisodes), jamais d'écriture, jamais de scan, jamais de
Clean. Rien n'est lu si KODI-VERROU est présent, si une lecture est en cours (pause comprise) ou si la télécommande a servi depuis moins de
2 min (lib_commun.kodi_libre) ; la lecture est revérifiée avant chaque appel. Box injoignable ou occupée : report, code 0.
Station : seuls les dossiers que Kodi connaît sont parcourus (library/movies, library/tv, Films/ et Séries/ du Trident) ; les dossiers
privés du Trident ne sont ni listés ni lus. Une racine indisponible (disque absent) = périmètre sauté et signalé, jamais « tout a disparu ».
Code 0 : relevé fait (ou reporté) ; 1 : erreur ; 2 : usage. Les écarts ne sont pas une erreur : ils sont dans le rapport.

contre-lecture-20261229 (M2) : la plupart des fichiers de la bibliothèque sont des LIENS vers le montage AllDebrid (lecteur FUSE de
Decypharr). Montage tombé ou figé, chaque lien paraissait mort : le rapport annonçait des milliers de fiches périmées qui ne l'étaient
pas. Avant de juger une fiche liée au débrideur, le point de montage réel est contrôlé (montage_debrid : /proc/self/mountinfo, puis un
« ls » de sa racine dans un sous-processus borné, comme controle-nuit.py : un montage figé ne fige pas le rapport). S'il ne répond pas,
aucune cible n'est lue sur lui et le rapport dit « montage AllDebrid indisponible, fiches débrideur non jugées », avec leur nombre.

kodi-coherence-series-20261229 : « trident-series : 3853 fichiers sur la station, 4180 fiches Kodi » laissait croire à 327 fiches en trop.
Deux défauts de comptage, aucune fiche fautive : (1) six séries du Trident sont des LIENS DE DOSSIER vers le pool
(Séries/<Série> -> /data/library/trident-series/<Série>), que os.walk ne parcourt pas : 322 fichiers jamais comptés, et jamais cherchés
dans Kodi non plus ; (2) un fichier de deux épisodes (S01E01-E02) porte deux fiches : 12 fiches de plus que de fichiers. Les liens de
dossier sont maintenant suivis (jamais deux fois le même dossier réel, jamais vers le débrideur quand son montage ne répond pas ; un lien
de dossier mort est signalé), et chaque périmètre dit sur combien de FICHIERS portent ses fiches : c'est ce nombre qui se compare à
celui de la station.

chemins-conteneur-hote-20261229 : ces six liens sont écrits avec le chemin des conteneurs (/data/library/…), qui ne se lit sur la station
que par un lien de compatibilité posé à la main (/data/library -> /srv/media/library). Sans lui, les 322 fiches de ces séries auraient
été dites périmées et leurs dossiers « liens sans cible ». Les liens sont maintenant suivis par lib_commun.chemin_reel, qui traduit les
cibles d'après les montages de compose.yaml : le rapport ne dépend plus de ce lien, et la racine du débrideur vient de la même table."""
import collections, json, os, re, subprocess, sys, time, urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc

PILE = "/srv/media-stack"
SORTIE = PILE + "/sauvegardes/kodi-coherence"
STATION = os.environ.get("KIT_STATION_IP", "10.0.0.10")
# (préfixe Kodi, dossier station, nom, genre, racines qui doivent répondre, point de montage attendu)
PERIMETRES = [
    (f"smb://{STATION}/media/movies/", "/srv/media/library/movies/", "pool-films", "film", ["/srv/media/library/movies"], "/srv/media/library"),
    (f"smb://{STATION}/media/tv/", "/srv/media/library/tv/", "pool-series", "serie", ["/srv/media/library/tv"], "/srv/media/library"),
    (f"smb://{STATION}/trident/films/", "/srv/media/trident/Films/", "trident-films", "film", ["/srv/media/trident/Films"], "/srv/media/trident"),
    (f"smb://{STATION}/trident/series/", "/srv/media/trident/Séries/", "trident-series", "serie", ["/srv/media/trident/Séries"], "/srv/media/trident"),
]
# cible d'un lien vue du conteneur -> vue de l'hôte : lue dans compose.yaml ; /srv/media/debrid seulement si compose.yaml ne se lit pas
DEBRID = ("/mnt/debrid/", (lc.chemin_hote("/mnt/debrid") if lc.chemin_hote("/mnt/debrid") != "/mnt/debrid" else "/srv/media/debrid") + "/")
MONTAGE_DEBRID = "alldebrid"                             # point de montage réel du lecteur FUSE, sous DEBRID[1] (comme controle-nuit.py)
SONDE_DELAI_S = 15
VIDEOS = (".mkv", ".mp4", ".avi", ".m2ts", ".ts", ".iso", ".m4v", ".wmv", ".mov", ".mpg", ".divx", ".webm")
BONUS = re.compile(r"(?:^|[-._ ])(trailer|sample|featurette|behindthescenes|deleted|deletedscene|interview|scene|short|extra|other|bonus)$", re.I)
DOSSIERS_BONUS = {"extras", "trailers", "featurettes", "behind the scenes", "deleted scenes", "interviews", "scenes", "shorts", "other",
                  "backdrops", "theme-music"}
GENERIQUE = re.compile(r"^(?:(?:episode|épisode|ep\.?|chapitre|chapter|part|partie)\s*#?\d+|tba|tbd|\d+)?$", re.I)
MOTS_EN = re.compile(r"\b(the|and|of|with|you|your|my|is|are|to|for|from|what|who|when|his|her|their|it's|don't)\b", re.I)
MOTS_FR = re.compile(r"\b(le|la|les|des|du|un|une|et|est|au|aux|qui|que|dans|pour|sur|son|ses|leur)\b|[éèêàçùôîâû]|\b[ldjnsc]['’]", re.I)
SXXEYY = re.compile(r"\bS\d{1,3}[-_. ]?E\d{1,4}", re.I)


def brute(v):
    return urllib.parse.unquote(v[len("image://"):].rstrip("/")) if (v or "").startswith("image://") else (v or "")


def anglais(texte, seuil_fr=1):
    """Vrai si le texte porte des mots anglais courants et moins de `seuil_fr` marques de français. Estimation, pas un verdict."""
    return bool(texte) and bool(MOTS_EN.search(texte)) and len(MOTS_FR.findall(texte)) < seuil_fr


def local_de(chemin, perimetres):
    """Chemin Kodi -> (nom du périmètre, chemin sur la station) ou (None, None) : disque USB de la box, plugin://, etc."""
    for p in perimetres:
        if chemin.startswith(p[0]):
            return p[2], p[1] + chemin[len(p[0]):]
    return None, None


def reel(p, dernier=True, lire_debrid=True):
    """Chemin de la station réellement atteint par p, liens suivis comme media-samba les sert : une cible écrite avec le chemin d'un
    conteneur (/data/library/…, /mnt/debrid/…) est traduite d'après compose.yaml, sans passer par le lien /data/library de la station.
    dernier=False : le dernier élément n'est pas suivi. lire_debrid=False : rien n'est lu sous la racine du débrideur."""
    return lc.chemin_reel(p, dernier=dernier, table=[(DEBRID[0].rstrip("/"), DEBRID[1].rstrip("/"))] + lc.montages_compose(),
                          arret=() if lire_debrid else (DEBRID[1],))


def cible_debrid(p):
    """Lien vers le débrideur (ou fichier d'un dossier lié au débrideur) -> chemin de sa cible sur l'hôte ; None pour tout autre
    fichier. Rien n'est lu sur le montage."""
    try:
        p = reel(p, dernier=False, lire_debrid=False)
        if p.startswith(DEBRID[1]):
            return p
        if os.path.islink(p):
            c = os.readlink(p)
            for racine in DEBRID:
                if c.startswith(racine):
                    return DEBRID[1] + c[len(racine):]
    except OSError:
        pass
    return None


def montage_debrid(racine=None, delai=None, mountinfo="/proc/self/mountinfo", commande=None):
    """-> "" si le montage AllDebrid répond, sinon la raison (texte court). Le point de montage est cherché dans /proc/self/mountinfo
    (rien n'est lu sur le montage), puis sa racine est listée par « ls -1 -f » dans un sous-processus à part, tué au bout de `delai`
    secondes et jamais attendu ensuite : un lecteur FUSE bloqué ne bloque pas le rapport."""
    racine = (racine or DEBRID[1] + MONTAGE_DEBRID).rstrip("/")
    try:
        with open(mountinfo, encoding="utf-8", errors="replace") as f:
            monte = any(len(l.split()) > 4 and l.split()[4].replace("\\040", " ") == racine for l in f)
    except OSError:
        monte = False
    if not monte:
        return "%s n'est pas monté" % racine
    delai = SONDE_DELAI_S if delai is None else delai
    try:
        p = subprocess.Popen(commande or ["ls", "-1", "-f", "--", racine], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             start_new_session=True, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
    except OSError as e:
        return "sonde impossible (%s)" % type(e).__name__
    try:
        out, _ = p.communicate(timeout=delai)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, 9)
        except OSError:
            pass
        try:
            p.stdout.close()
        except OSError:
            pass
        try:
            p.wait(timeout=1)
        except subprocess.TimeoutExpired:
            pass
        return "figé : la racine ne répond pas en %g s" % delai
    if p.returncode != 0:
        return "illisible (ls : code %d)" % p.returncode
    if not [x for x in out.split(b"\n") if x and x not in (b".", b"..")]:
        return "monté mais vide"
    return ""


def existe(p):
    """Fichier présent sur la station ; les liens (du fichier comme de ses dossiers) sont suivis comme media-samba les voit
    (/mnt/debrid = /srv/media/debrid, /data/library = le pool : table de compose.yaml). Doute = présent."""
    try:
        return os.path.exists(reel(p))
    except OSError:
        return True


def racine_saine(p):
    for d in p[4]:
        try:
            if not os.path.isdir(d) or not os.listdir(d):
                return False
        except OSError:
            return False
    return p[5] is None or os.path.ismount(p[5])


def fichiers_station(p, debrid="", liens=None):
    """-> [(chemin Kodi, chemin local)] des vidéos d'un périmètre, hors bonus et dossiers cachés.
    Un dossier qui est un LIEN est parcouru comme media-samba le sert (follow symlinks) : le chemin rendu reste celui du lien, celui que
    Kodi connaît. Un même dossier réel n'est parcouru qu'une fois (boucle de liens, deux liens vers le même dossier) ; un lien de dossier
    vers le débrideur n'est pas suivi si son montage ne répond pas (`debrid` = raison).
    liens : dict facultatif rempli ici : "suivis" (liens de dossier parcourus), "morts" (liens sans cible hors fichiers vidéo, chemins relatifs),
    "non_suivis" (débrideur indisponible ou dossier déjà parcouru)."""
    out = []
    liens = {} if liens is None else liens
    liens.update(suivis=0, morts=[], non_suivis=0)
    base = p[1].rstrip("/")
    racine_debrid = DEBRID[1].rstrip("/") + "/"
    vus = {reel(base)}
    pile = [(base, reel(base))]                      # (chemin que Kodi connaît, dossier réellement lu)
    while pile:
        logique, vrai = pile.pop()
        try:
            noms = sorted(os.listdir(vrai))
        except OSError:
            continue
        dossiers = []
        for n in noms:
            if n.startswith("."):
                continue
            ch, cible = logique + "/" + n, vrai + "/" + n
            video = n.lower().endswith(VIDEOS)
            lien = os.path.islink(cible)
            if lien:
                cible = reel(cible, lire_debrid=False)
                if debrid and (cible + "/").startswith(racine_debrid):      # montage indisponible : la cible n'est pas lue
                    if video:
                        if not BONUS.search(os.path.splitext(n)[0]):
                            out.append((p[0] + ch[len(base) + 1:], ch))
                    elif n.lower() not in DOSSIERS_BONUS:
                        liens["non_suivis"] += 1
                    continue
            if os.path.isdir(cible):
                if n.lower() in DOSSIERS_BONUS:
                    continue
                if cible in vus:
                    liens["non_suivis"] += 1
                    continue
                vus.add(cible)
                liens["suivis"] += lien
                dossiers.append((ch, cible))
                continue
            if lien and not video and not os.path.exists(cible):
                liens["morts"].append(ch[len(base) + 1:])       # lien sans cible et sans extension vidéo : un dossier lié disparu
            if video and not BONUS.search(os.path.splitext(n)[0]):
                out.append((p[0] + ch[len(base) + 1:], ch))
        pile.extend(reversed(dossiers))                    # même ordre qu'os.walk : les sous-dossiers dans l'ordre des noms
    return out


def cause_absence(genre, rel, loc, debrid=""):
    if debrid and cible_debrid(loc):
        return "lien AllDebrid non jugé (montage indisponible)"
    vrai = reel(loc, dernier=False, lire_debrid=not debrid)        # le dossier peut être un lien écrit avec un chemin de conteneur
    if os.path.islink(vrai) and not existe(loc):
        return "lien mort (cible introuvable)"
    if genre == "film":
        return "à analyser (dossier rangé)" if "{tmdb-" in rel else "jamais identifié (nom d'origine, hors Radarr)"
    if not SXXEYY.search(os.path.basename(rel)):
        return "jamais identifié (pas de SxxEyy dans le nom)"
    return "à analyser (fiche .nfo présente)" if os.path.lexists(os.path.splitext(vrai)[0] + ".nfo") else "à analyser (sans fiche .nfo)"


def analyser(releve, perimetres=None, maintenant=None, debrid=None):
    """Relevé Kodi + disques de la station -> rapport (dict sérialisable). Aucune requête réseau.
    debrid : "" = montage AllDebrid sain, texte = raison de son indisponibilité (les fiches liées au débrideur ne sont alors pas jugées) ;
    None = contrôlé ici (montage_debrid)."""
    perimetres = PERIMETRES if perimetres is None else perimetres
    debrid = montage_debrid() if debrid is None else debrid
    non_jugees = 0
    films = (releve.get("movies") or {}).get("movies") or []
    series = (releve.get("tvshows") or {}).get("tvshows") or []
    saisons = (releve.get("seasons") or {}).get("seasons") or []
    episodes = (releve.get("episodes") or {}).get("episodes") or []
    noms = {t["tvshowid"]: t.get("title") or t.get("label") or "?" for t in series}
    sain = {p[2]: racine_saine(p) for p in perimetres}
    R = {"date": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(maintenant or time.time())),
         "kodi": {"films": len(films), "series": len(series), "saisons": len(saisons), "episodes": len(episodes)},
         "perimetres": {}, "racines_indisponibles": sorted(n for n, ok in sain.items() if not ok)}

    # 1 et 2 : station <-> Kodi, par chemin de fichier
    connus = {x.get("file") for x in films} | {x.get("file") for x in episodes}
    hors = 0
    perimees = []
    par_perimetre = collections.Counter()
    fichiers_kodi = collections.defaultdict(set)      # un fichier de deux épisodes porte deux fiches : les fichiers se comptent à part
    for typ, liste in (("film", films), ("épisode", episodes)):
        for x in liste:
            nom, loc = local_de(x.get("file") or "", perimetres)
            if nom is None:
                hors += 1
                continue
            par_perimetre[nom] += 1
            fichiers_kodi[nom].add(x.get("file"))
            if sain[nom] and debrid and cible_debrid(loc):
                non_jugees += 1                     # montage indisponible : la cible n'est pas lue, la fiche n'est pas dite périmée
                continue
            if sain[nom] and not existe(loc):
                serie = noms.get(x.get("tvshowid"), "") if typ == "épisode" else ""
                perimees.append({"type": typ, "titre": ((serie + " : ") if serie else "") + (x.get("label") or x.get("title") or "?"),
                                 "chemin": x.get("file"), "perimetre": nom})
    absents = []
    for p in perimetres:
        n_station = None
        liens = {}
        if sain[p[2]]:
            fichiers = fichiers_station(p, debrid, liens)
            n_station = len(fichiers)
            for k, loc in fichiers:
                if k not in connus:
                    rel = loc[len(p[1]):]
                    absents.append({"perimetre": p[2], "dossier": rel.split("/")[0] if "/" in rel else "(racine)", "fichier": rel,
                                    "cause": cause_absence(p[3], rel, loc, debrid)})
        R["perimetres"][p[2]] = {"fiches_kodi": par_perimetre.get(p[2], 0), "fichiers_kodi": len(fichiers_kodi[p[2]]),
                                 "fichiers_station": n_station, "sain": sain[p[2]], "dossiers_lies": liens.get("suivis", 0),
                                 "dossiers_lies_non_suivis": liens.get("non_suivis", 0), "liens_de_dossier_morts": liens.get("morts", [])}
    groupes = collections.OrderedDict()
    for a in absents:
        g = groupes.setdefault((a["perimetre"], a["dossier"]), {"perimetre": a["perimetre"], "dossier": a["dossier"], "nombre": 0,
                                                                "causes": collections.Counter(), "exemple": a["fichier"]})
        g["nombre"] += 1
        g["causes"][a["cause"]] += 1
    R["absents_de_kodi"] = {"nombre": len(absents),
                            "dossiers": sorted(({**g, "causes": dict(g["causes"])} for g in groupes.values()), key=lambda g: (-g["nombre"], g["dossier"])),
                            "fichiers": absents}
    R["fiches_perimees"] = {"nombre": len(perimees), "fiches": perimees}
    R["montage_debrid"] = {"disponible": not debrid, "raison": debrid, "fiches_non_jugees": non_jugees}
    R["hors_perimetre"] = hors

    # 3 : illustrations
    def art_de(x, cle):
        return (x.get("art") or {}).get(cle) or ""
    manque = []
    for typ, liste, cles in (("film", films, ("poster", "fanart")), ("série", series, ("poster", "fanart"))):
        for x in liste:
            m = [c for c in cles if not art_de(x, c)]
            if m and local_de(x.get("file") or "", perimetres)[0]:      # un disque USB de la box n'est pas de la chaîne de la station
                manque.append({"type": typ, "titre": x.get("title") or x.get("label") or "?", "manque": m})
    for s in saisons:
        if not art_de(s, "poster") and not art_de(s, "tvshow.poster"):
            manque.append({"type": "saison", "titre": "%s S%02d" % (noms.get(s.get("tvshowid"), "?"), s.get("season", 0)), "manque": ["poster"]})
    fautives, disparues = [], []
    for typ, liste, nomme in (("film", films, lambda x: x.get("title") or x.get("label") or "?"),
                              ("série", series, lambda x: x.get("title") or x.get("label") or "?"),
                              ("saison", saisons, lambda s: "%s S%02d" % (noms.get(s.get("tvshowid"), "?"), s.get("season", 0)))):
        for x in liste:
            for k, v in (x.get("art") or {}).items():
                if "." in k:                       # illustration héritée (set.*, tvshow.*) : comptée sur sa propre fiche
                    continue
                u = brute(v)
                if u.startswith(("http://", "https://")) and " " in u:
                    fautives.append({"type": typ, "titre": nomme(x), "art": k, "adresse": u})
                nom, loc = local_de(u, perimetres)
                if nom and sain[nom] and not os.path.lexists(reel(loc, dernier=False, lire_debrid=not debrid)):
                    disparues.append({"type": typ, "titre": nomme(x), "art": k, "fichier": u})
    R["illustrations"] = {"manquantes": manque, "adresses_fautives": fautives, "images_locales_disparues": disparues}

    # 4 : fiches d'épisode pas en français, par série
    par_serie = collections.OrderedDict()
    for e in episodes:
        nom, _ = local_de(e.get("file") or "", perimetres)
        if nom is None:
            continue                                # disque USB de la box : hors de la chaîne de la station
        c = par_serie.setdefault(noms.get(e.get("tvshowid"), "?"), collections.Counter())
        c["episodes"] += 1
        titre, resume = (e.get("title") or "").strip(), (e.get("plot") or "").strip()
        if GENERIQUE.match(titre):
            c["titre_generique"] += 1
        elif anglais(titre):
            c["titre_anglais"] += 1
        if not resume:
            c["sans_resume"] += 1
        elif anglais(resume, 2):
            c["resume_anglais"] += 1
    lignes = [dict(serie=s, **c) for s, c in par_serie.items()
              if c["titre_generique"] + c["titre_anglais"] + c["sans_resume"] + c["resume_anglais"]]
    lignes.sort(key=lambda x: -(x.get("titre_generique", 0) + x.get("titre_anglais", 0) + x.get("sans_resume", 0) + x.get("resume_anglais", 0)))
    tot = collections.Counter()
    for c in par_serie.values():
        tot.update(c)
    R["episodes_fr"] = {"total": dict(tot), "series": lignes}

    # 5 : doublons, identifiants
    par_tmdb = collections.defaultdict(list)
    for m in films:
        t = (m.get("uniqueid") or {}).get("tmdb")
        if t:
            par_tmdb[str(t)].append(m)
    R["films_plusieurs_versions"] = [{"tmdb": t, "titre": l[0].get("title") or l[0].get("label"), "fichiers": [os.path.basename(x.get("file") or "") for x in l]}
                                     for t, l in sorted(par_tmdb.items()) if len(l) > 1]
    par_ep = collections.defaultdict(set)
    for e in episodes:
        par_ep[(e.get("tvshowid"), e.get("season"), e.get("episode"))].add(e.get("file"))
    R["episodes_en_double"] = [{"serie": noms.get(k[0], "?"), "code": "S%02dE%02d" % (k[1] or 0, k[2] or 0), "fichiers": sorted(os.path.basename(f or "") for f in v)}
                               for k, v in sorted(par_ep.items(), key=lambda kv: (noms.get(kv[0][0], ""), kv[0][1] or 0, kv[0][2] or 0)) if len(v) > 1]
    R["sans_tmdb"] = ([{"type": "film", "titre": m.get("title") or m.get("label")} for m in films
                       if local_de(m.get("file") or "", perimetres)[0] and not (m.get("uniqueid") or {}).get("tmdb")]
                      + [{"type": "série", "titre": t.get("title") or t.get("label")} for t in series
                         if local_de(t.get("file") or "", perimetres)[0] and not (t.get("uniqueid") or {}).get("tmdb")])
    R["series_vides"] = [t.get("title") or t.get("label") for t in series if "episode" in t and not t.get("episode")]
    ef = R["episodes_fr"]["total"]
    R["resume"] = {"absents_de_kodi": len(absents), "fiches_perimees": len(perimees), "fiches_debrid_non_jugees": non_jugees,
                   "illustrations_manquantes": len(manque),
                   "adresses_fautives": len(fautives), "images_locales_disparues": len(disparues),
                   "titres_generiques": ef.get("titre_generique", 0), "titres_anglais": ef.get("titre_anglais", 0),
                   "sans_resume": ef.get("sans_resume", 0), "resumes_anglais": ef.get("resume_anglais", 0),
                   "episodes_en_double": len(R["episodes_en_double"]), "sans_tmdb": len(R["sans_tmdb"]), "series_vides": len(R["series_vides"])}
    return R


def pl(n, mot, pluriel=None):
    return "%d %s" % (n, mot if n == 1 else (pluriel or mot + "s"))


def texte(R, detail=False):
    """Rapport en français, lisible sans connaître le code."""
    k, r = R["kodi"], R["resume"]
    L = ["Cohérence station / Kodi, relevé du %s" % R["date"],
         "Kodi : %s, %s, %s." % (pl(k["films"], "film"), pl(k["series"], "série"), pl(k["episodes"], "épisode"))
         + (" %s sur un disque de la box ou ailleurs (hors de ce rapport)." % pl(R["hors_perimetre"], "fiche") if R["hors_perimetre"] else "")]
    for nom, p in R["perimetres"].items():
        if not p["sain"]:
            L.append("  %-15s RACINE INDISPONIBLE : périmètre non comparé (%d fiches Kodi gardées telles quelles)" % (nom, p["fiches_kodi"]))
            continue
        nk = p.get("fichiers_kodi", p["fiches_kodi"])
        plusieurs = p["fiches_kodi"] - nk               # fiches en plus des fichiers : fichiers de plusieurs épisodes (S01E01-E02)
        L.append("  %-15s %d fichiers sur la station, %d fiches Kodi" % (nom, p["fichiers_station"], p["fiches_kodi"])
                 + (" sur %d fichiers (%s de plus pour les fichiers de plusieurs épisodes)" % (nk, pl(plusieurs, "fiche")) if plusieurs else "")
                 + (" ; %s" % pl(p["dossiers_lies"], "dossier lié suivi", "dossiers liés suivis") if p.get("dossiers_lies") else ""))
        if p.get("dossiers_lies_non_suivis"):
            L.append("  %-15s   %s (débrideur indisponible ou dossier déjà parcouru)"
                     % ("", pl(p["dossiers_lies_non_suivis"], "dossier lié non suivi", "dossiers liés non suivis")))
        for m in p.get("liens_de_dossier_morts") or []:
            L.append("  %-15s   lien sans cible (dossier lié disparu ? son contenu n'est pas compté) : %s" % ("", m))
    L.append("")
    a = R["absents_de_kodi"]
    L.append("1. Fichiers de la station absents de Kodi : %d" % a["nombre"] + ("" if a["nombre"] else " (rien ne manque)"))
    for g in a["dossiers"][:None if detail else 15]:
        L.append("   %4d  %s / %s : %s" % (g["nombre"], g["perimetre"], g["dossier"], " ; ".join("%s × %d" % (c, n) for c, n in sorted(g["causes"].items(), key=lambda x: -x[1]))))
        if detail:
            L += ["           " + f["fichier"] for f in a["fichiers"] if (f["perimetre"], f["dossier"]) == (g["perimetre"], g["dossier"])]
    if not detail and len(a["dossiers"]) > 15:
        L.append("   … %d autre(s) dossier(s) : --detail" % (len(a["dossiers"]) - 15))
    p = R["fiches_perimees"]
    L.append("2. Fiches Kodi dont le fichier a disparu de la station : %d" % p["nombre"]
             + (" (retirées par kodi-nettoyage-cible.py au prochain passage)" if p["nombre"] else ""))
    for f in p["fiches"][:None if detail else 10]:
        L.append("         %s : %s" % (f["type"], f["titre"]))
    m = R.get("montage_debrid") or {}
    if m.get("raison"):
        L.append("   montage AllDebrid indisponible, fiches débrideur non jugées : %d (%s) ; les fiches périmées ci-dessus ne comptent que "
                 "les fichiers hors débrideur" % (m.get("fiches_non_jugees", 0), m["raison"]))
    il = R["illustrations"]
    L.append("3. Illustrations : %s, %s, %s" % (pl(len(il["manquantes"]), "fiche sans affiche ou sans fond", "fiches sans affiche ou sans fond"),
                                              pl(len(il["adresses_fautives"]), "adresse refusée par Kodi (espace)", "adresses refusées par Kodi (espace)"),
                                              pl(len(il["images_locales_disparues"]), "image locale disparue", "images locales disparues")))
    for m in il["manquantes"][:None if detail else 12]:
        L.append("         %s %s : sans %s" % (m["type"], m["titre"], " ni ".join({"poster": "affiche", "fanart": "fond"}[c] for c in m["manque"])))
    if il["adresses_fautives"]:
        c = collections.Counter(x["titre"].rsplit(" S", 1)[0] if x["type"] == "saison" else x["titre"] for x in il["adresses_fautives"])
        L.append("         adresses refusées : " + ", ".join("%s (%d)" % kv for kv in c.most_common()) + " ; réparation : kodi-art-reparer.py --appliquer")
    for m in il["images_locales_disparues"][:None if detail else 8]:
        L.append("         %s %s [%s] : %s" % (m["type"], m["titre"], m["art"], m["fichier"]))
    e = R["episodes_fr"]
    t = e["total"]
    L.append("4. Fiches d'épisode pas en français (estimation) sur %d : %s, %s, %s, %s" % (
        t.get("episodes", 0), pl(t.get("titre_generique", 0), "titre générique", "titres génériques"), pl(t.get("titre_anglais", 0), "titre anglais", "titres anglais"),
        "%d sans résumé" % t.get("sans_resume", 0), pl(t.get("resume_anglais", 0), "résumé anglais", "résumés anglais")))
    if e["series"]:
        L.append("         %-40s %6s %8s %8s %8s %8s" % ("série", "épis.", "générique", "t. angl.", "sans rés.", "r. angl."))
    for s in e["series"][:None if detail else 20]:
        L.append("         %-40s %6d %8d %8d %8d %8d" % (s["serie"][:40], s.get("episodes", 0), s.get("titre_generique", 0), s.get("titre_anglais", 0),
                                                         s.get("sans_resume", 0), s.get("resume_anglais", 0)))
    if not detail and len(e["series"]) > 20:
        L.append("         … %d autre(s) série(s) : --detail" % (len(e["series"]) - 20))
    L.append("5. Divers : %s ; %s ; %s ; %s" % (
        pl(len(R["films_plusieurs_versions"]), "film en plusieurs versions (IMAX, version longue, autre langue : à garder)", "films en plusieurs versions (IMAX, version longue, autre langue : à garder)"),
        pl(len(R["episodes_en_double"]), "épisode en double", "épisodes en double"),
        pl(len(R["sans_tmdb"]), "fiche sans identifiant TMDb", "fiches sans identifiant TMDb"), pl(len(R["series_vides"]), "série vide", "séries vides")))
    for x in R["episodes_en_double"][:None if detail else 8]:
        L.append("         %s %s : %s" % (x["serie"], x["code"], " | ".join(x["fichiers"])))
    for x in R["sans_tmdb"][:None if detail else 8]:
        L.append("         sans TMDb : %s %s" % (x["type"], x["titre"]))
    for x in R["series_vides"]:
        L.append("         série vide : %s" % x)
    return "\n".join(L)


def relever():
    """Quatre lectures JSON-RPC, box libre seulement. -> relevé, ou None (avec la raison affichée) si la box ne doit pas être lue."""
    import lib_commun as lc, kodi_verrou as kv
    if os.path.exists(kv.chemin()):
        print("KODI-VERROU présent (%s) : relevé reporté" % kv.porteur()); return None
    try:
        lc.kodi_rpc("JSONRPC.Ping", timeout=8)
    except Exception as e:
        print("Kodi injoignable (%s) : relevé reporté" % type(e).__name__); return None
    if not lc.kodi_libre():
        print("box occupée (lecture en cours ou télécommande utilisée depuis moins de 2 min) : relevé reporté"); return None
    out = {}
    for cle, methode, props, delai in (
            ("movies", "VideoLibrary.GetMovies", ["title", "file", "art", "uniqueid", "year"], 180),
            ("tvshows", "VideoLibrary.GetTVShows", ["title", "file", "art", "uniqueid", "episode"], 120),
            ("seasons", "VideoLibrary.GetSeasons", ["season", "art", "tvshowid"], 120),
            ("episodes", "VideoLibrary.GetEpisodes", ["title", "file", "tvshowid", "season", "episode", "plot"], 300)):
        if lc.kodi_rpc("Player.GetActivePlayers", timeout=10):
            print("lecture démarrée pendant le relevé : reporté"); return None
        out[cle] = lc.kodi_rpc(methode, {"properties": props}, timeout=delai) or {}
    return out


def main(a):
    if not a or a[0] not in ("--simuler", "--appliquer"):
        print(__doc__, file=sys.stderr); return 2
    detail = "--detail" in a
    if "--releve" in a:
        if a.index("--releve") + 1 >= len(a):
            print("--releve : fichier attendu", file=sys.stderr); return 2
        with open(a[a.index("--releve") + 1], encoding="utf-8") as f:
            releve = json.load(f)
    else:
        releve = relever()
        if releve is None:
            return 0
    R = analyser(releve)
    t = texte(R, detail)
    print(t)
    if a[0] == "--appliquer":
        os.makedirs(SORTIE, exist_ok=True)
        for nom, contenu in (("%s.json" % time.strftime("%Y%m%d"), json.dumps(R, ensure_ascii=False, indent=1)), ("dernier.txt", texte(R, True) + "\n")):
            tmp = "%s/.%s.tmp" % (SORTIE, nom)
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(contenu)
            os.replace(tmp, "%s/%s" % (SORTIE, nom))
        print("rapport écrit : %s/%s.json et dernier.txt" % (SORTIE, time.strftime("%Y%m%d")))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as e:
        print("ERREUR : %s : %s" % (type(e).__name__, e), file=sys.stderr); sys.exit(1)
