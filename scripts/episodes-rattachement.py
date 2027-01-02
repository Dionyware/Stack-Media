#!/usr/bin/env python3
"""episodes-rattachement.py (controles-episodes-profils-20261229, trou n° 4 de l'audit du 29/12) : fichiers d'épisode rattachés au
MAUVAIS épisode dans Sonarr. LECTURE SEULE : GET /series, /episodefile?seriesId=, /episode?seriesId= (et /history/series?seriesId=
avec --contenu) sur 127.0.0.1, rien d'autre.
AUCUNE correction : ni renommage, ni rattachement, ni commande, ni recherche. Le constat se corrige à la main (Sonarr, Import manuel).

Pour chaque fichier connu de Sonarr, la saison et l'épisode LUS DANS LE NOM sont comparés à ceux des épisodes qui pointent sur ce fichier
(episodeFileId). Formes lues, dans cet ordre (la première trouvée gagne) :
  1. « S02E17 », « S02E17E18 », « S02E17-E18 », « S02E17-18 » (épisodes doubles ou triples) ;
  2. « 2x17 », « 02x17-18 » (jamais une définition d'image : 1 ou 2 chiffres avant le x, pas de chiffre ni de lettre autour) ;
  3. « Saison 2 … Épisode 17 » (aussi Season / Episode / Ép.) dans le nom ;
  et, à part, la saison du DOSSIER du fichier (« Season 02 », « Saison 2 », « Une Série Saison 2 FR », « Specials » = 0).
Un numéro seul (« Série - 083 », numéro absolu d'un animé) n'est JAMAIS lu comme saison/épisode : le fichier est compté « sans numéro
lisible » et laissé tranquille. Le numéro absolu qui suit un SxxEyy (« S02E01 - 083 - Titre ») est ignoré.

Écarts signalés (un seul par fichier, le plus précis) :
  - inversion          : le nom dit SaaEbb, Sonarr a rattaché SbbEaa ;
  - inversion-dossier  : le nom est « AAxB », Sonarr l'a lu « saison AA, épisode B », mais le dossier dit « saison B » : c'est un épisode
                         de la saison B (cas réel du 29/12 : 18 fichiers « NNx2 » d'un dossier « … Saison 2 FR »). Le numéro AA n'est
                         qu'une piste : relevé du 29/12, les 18 suivaient l'ordre de la diffusion française, décalé de 3 puis mélangé
                         par rapport à Sonarr ; l'épisode exact se décide AU TITRE, le constat le dit ;
  - saison / episode   : le nom dit une autre saison, ou un autre épisode de la même saison ;
  - dossier            : le nom s'accorde (ou ne dit rien), mais le dossier de saison n'est pas celui de l'épisode rattaché.
Pas d'écart quand : le nom s'accorde avec la numérotation « scène » de Sonarr (sceneSeasonNumber / sceneEpisodeNumber) ; le nom ne porte
qu'un numéro seul et ce numéro est le numéro ABSOLU de l'épisode rattaché (absoluteEpisodeNumber / sceneAbsoluteEpisodeNumber) : le dossier
« Saison 1 » d'une intégrale d'animé découpée autrement que Sonarr n'est alors pas un écart « dossier » ; un fichier double
est rattaché à tous ses épisodes ou un fichier au nom simple à un épisode double (les épisodes du nom sont parmi les rattachés, ou
l'inverse) ; le fichier n'est rattaché à aucun épisode (compté « sans épisode », Sonarr le montre déjà).

Option --contenu (rattachement-titre-duree-20261230) : les numéros peuvent s'accorder alors que le contenu ne s'accorde pas. Lit en plus
GET /history/series?seriesId= (nom d'origine : import, renommages ; à défaut sceneName, puis nom actuel) et mediaInfo.runTime (déjà dans
/episodefile : le fichier n'est jamais lu). Constats, toujours « à vérifier », confiance dite en mots (forte, moyenne, faible) :
  - decalage-probable : le titre du nom d'origine colle mieux (au moins 2 mots) à un épisode voisin (±3 autour de l'épisode rattaché
    et de l'épisode lu dans le nom) qu'à l'épisode rattaché ; titres normalisés (accents, ponctuation, articles, « (1) », « Partie N »,
    mots du titre de la série) ; titres génériques (« Épisode 5 », « TBA ») jamais comparés ; un seul mot commun : écarté, compté à part ;
  - double-possible : le fichier dure plus de 1,7 fois la durée prévue de l'épisode (à défaut celle de la série ; médiane des fichiers
    de la saison si elle est plus longue que prévu) : les épisodes qu'il couvrirait sont donnés ;
  - numero-ambigu : nom en numéro seul N rattaché par l'absolu N, alors que l'épisode N de la même saison existe tout près avec un autre
    absolu (absolus permutés par TVDB) ;
  - lot-douteux : numéro d'accord, mais au moins 3 sur 4 des autres fichiers du même lot (dossier d'origine, forme de nom) ne le sont pas.
Sonarr ne connaît qu'un titre par épisode (TVDB, anglais le plus souvent) : un titre français ne se rapproche que par mots proches.
Modes : --simuler (défaut : n'écrit rien) | --appliquer (écrit le rapport). Option --json : dernière ligne de la sortie = résumé JSON
(lu par controle-nuit.py). Rapport : /var/lib/media-controle/episodes-rattachement.json et .md (EPISODES_SORTIE pour les essais).
Code de retour : 0 contrôle fait (avec ou sans écart) ; 1 Sonarr injoignable ; 2 usage.
Essais : scripts/tests/episodes-rattachement-test.py (faux Sonarr)."""
import json, os, re, sys, time, unicodedata, urllib.request

PILE = os.environ.get("EPISODES_PILE", "/srv/media-stack")
SONARR = os.environ.get("EPISODES_SONARR_URL", "http://127.0.0.1:8989").rstrip("/")
SECRETS = os.environ.get("EPISODES_SECRETS", PILE + "/secrets")
SORTIE = os.environ.get("EPISODES_SORTIE", "/var/lib/media-controle")
PLAFOND = 500   # écarts détaillés dans le rapport JSON

_SE = re.compile(r"(?<![A-Za-z0-9])S(\d{1,3})[ ._-]?E(\d{1,4})((?:(?:[ ._]?-?[ ._]?E\d{1,4})|(?:-\d{1,4}(?![\dA-Za-z])))*)", re.I)
_X = re.compile(r"(?<![A-Za-z0-9])(\d{1,2})x(\d{1,3})((?:-\d{1,3}|x\d{1,3})*)(?![A-Za-z0-9])", re.I)
_MOTS = re.compile(r"(?<![A-Za-z])(?:saison|season)[ ._-]*(\d{1,3})(?!\d).{0,40}?(?<![A-Za-z])(?:[ée]pisode|[ée]p\.?)[ ._-]*(\d{1,4})(?!\d)", re.I)
_DOSSIER = re.compile(r"(?<![A-Za-z])(?:saison|season|staffel|temporada)[ ._-]*(\d{1,3})(?!\d)", re.I)
_DOSSIER_S = re.compile(r"^S(\d{1,3})$", re.I)
_SPECIAUX = re.compile(r"^(specials?|sp[ée]ciaux|hors[ -]s[ée]rie)$", re.I)
ECART_MAX_PLAGE = 5   # « S01E01-03 » : au plus 5 épisodes dans un même fichier ; au-delà le second nombre n'est pas un épisode


def _suite(premier, reste, motif):
    """Épisodes d'un nom double : (épisodes écrits, épisodes en comptant la plage « 01-03 » = 1, 2, 3)."""
    ecrits = [premier]
    for n in re.findall(motif, reste or ""):
        n = int(n)
        if ecrits[-1] < n <= ecrits[-1] + ECART_MAX_PLAGE:
            ecrits.append(n)
    return set(ecrits), set(range(min(ecrits), max(ecrits) + 1))


def lire_nom(nom):
    """Nom de fichier (sans dossier) -> (saison, épisodes écrits, épisodes avec plage, forme) ou None si rien de lisible."""
    base = re.sub(r"\.[A-Za-z0-9]{2,4}$", "", nom or "")
    m = _SE.search(base)
    if m:
        e, p = _suite(int(m.group(2)), m.group(3), r"(\d{1,4})")
        return int(m.group(1)), e, p, "SxxEyy"
    m = _X.search(base)
    if m:
        e, p = _suite(int(m.group(2)), m.group(3), r"(\d{1,3})")
        return int(m.group(1)), e, p, "NxNN"
    m = _MOTS.search(base)
    if m:
        return int(m.group(1)), {int(m.group(2))}, {int(m.group(2))}, "Saison N épisode M"
    return None


def saison_dossier(chemin_relatif):
    """Saison dite par le dossier du fichier (dernier dossier qui en dit une) ; None s'il n'en dit pas."""
    for d in reversed([x for x in re.split(r"[\\/]", chemin_relatif or "")[:-1] if x]):
        if _SPECIAUX.match(d.strip()):
            return 0
        m = _DOSSIER_S.match(d.strip()) or _DOSSIER.search(d)
        if m:
            return int(m.group(1))
    return None


def absolu_dans_nom(nom, absolus):
    """Vrai si le nom porte, en nombre isolé (« - 083 - », « .083. », « E083 », « Épisode 83 »), un des numéros absolus donnés."""
    base = re.sub(r"\.[A-Za-z0-9]{2,4}$", "", nom or "")
    vus = {int(n) for n in re.findall(r"(?<![A-Za-z0-9])(?:E|Ep\.?[ ._]?)?(\d{1,4})(?![0-9A-Za-z])", base, re.I)}
    return any(a in vus for a in absolus if a is not None)


def comparer(chemin_relatif, rattaches, scene=(), absolus=()):
    """rattaches : [(saison, épisode)] des épisodes de Sonarr qui pointent sur le fichier ; scene : idem en numérotation « scène » ;
    absolus : numéros absolus (et absolus « scène ») de ces épisodes.
    -> (verdict, détail) ; verdict : ok | sans-numero | sans-episode | inversion | inversion-dossier | saison | episode | dossier."""
    if not rattaches:
        return "sans-episode", ""
    nom = re.split(r"[\\/]", chemin_relatif or "")[-1]
    lu, sd = lire_nom(nom), saison_dossier(chemin_relatif)
    saisons = {s for s, _ in rattaches}
    eps = {e for _, e in rattaches}
    dit = "S%sE%s" % ("/".join("%02d" % s for s in sorted(saisons)), "-".join("%02d" % e for e in sorted(eps)))
    if lu is None:
        if sd is not None and sd not in saisons and not absolu_dans_nom(nom, absolus):
            return "dossier", "dossier « saison %d », rattaché à %s" % (sd, dit)
        return "sans-numero", ""   # numéro absolu qui tient : le dossier suit un autre découpage en saisons, pas un écart
    s, ecrits, plage, forme = lu
    lu_txt = "S%02dE%s" % (s, "-".join("%02d" % e for e in sorted(ecrits)))

    def accord(paires):
        return bool(paires) and {x for x, _ in paires} == {s} and ({y for _, y in paires} <= plage or ecrits <= {y for _, y in paires})

    if accord(rattaches):
        # le nom s'accorde ; reste le dossier, et le cas « AAxB » lu à la lettre alors que le dossier dit « saison B »
        if sd is not None and sd not in saisons:
            if forme == "NxNN" and len(ecrits) == 1 and ecrits == {sd}:
                return "inversion-dossier", ("nom « %dx%d » dans un dossier « saison %d », rattaché à %s : épisode de la saison %d, "
                                             "peut-être S%02dE%02d (à vérifier au titre)") % (s, sd, sd, dit, sd, sd, s)
            return "dossier", "dossier « saison %d », nom %s, rattaché à %s" % (sd, lu_txt, dit)
        return "ok", ""
    if accord(list(scene)):
        return "ok", ""   # numérotation « scène » connue de Sonarr : rattachement voulu
    if len(ecrits) == 1 and len(rattaches) == 1 and (next(iter(ecrits)), s) == tuple(rattaches[0]) and s != rattaches[0][0]:
        return "inversion", "nom %s, rattaché à %s (saison et épisode inversés)" % (lu_txt, dit)
    if s not in saisons:
        return "saison", "nom %s, rattaché à %s" % (lu_txt, dit)
    return "episode", "nom %s, rattaché à %s" % (lu_txt, dit)


ECARTS = ("inversion", "inversion-dossier", "saison", "episode", "dossier")
LIBELLES = {"inversion": "saison et épisode inversés", "inversion-dossier": "épisode et saison inversés (le dossier dit la saison)",
            "saison": "autre saison que celle du nom", "episode": "autre épisode que celui du nom", "dossier": "dossier d'une autre saison"}


# ---------------------------------------------------------------- contrôle du CONTENU (--contenu, rattachement-titre-duree-20261230)
# Les numéros du nom peuvent s'accorder alors que le contenu ne s'accorde pas (fichier double qui décale les suivants, lot numéroté
# dans un autre ordre). Trois constats, toujours « à vérifier », jamais corrigés, confiance dite en mots (forte, moyenne, faible) :
#   - decalage-probable : le titre lu dans le NOM D'ORIGINE (historique de Sonarr : import, renommages ; à défaut nom de publication,
#     puis nom actuel) colle mieux au titre d'un épisode voisin (±3 autour de l'épisode rattaché et de l'épisode lu dans le nom) qu'à
#     celui de l'épisode rattaché ;
#   - double-possible : le fichier dure plus de 1,7 fois la durée prévue (mediaInfo.runTime de Sonarr, sans lire le fichier ;
#     durée de l'épisode chez Sonarr, à défaut celle de la série) ;
#   - lot-douteux : le numéro du fichier s'accorde, mais au moins 3 sur 4 des autres fichiers de son LOT (même dossier d'origine, même
#     forme de nom, 4 fichiers au moins) sont rattachés de travers : l'accord peut n'être qu'une coïncidence de numéro.
# Sonarr ne connaît qu'un titre par épisode (celui de TVDB, en anglais le plus souvent) : un titre français ne se compare que par les
# mots proches (« Cristal » / « Crystal », « Super-Héros » / « Superheroes ») ; le reste ne se voit pas au titre.
SEUIL_DUREE = 1.7          # fichier > 1,7 × la durée prévue : double épisode possible
SEUIL_TITRE = 0.5          # ressemblance minimale avec l'épisode proposé
MARGE_TITRE = 0.35         # avance minimale sur l'épisode rattaché
VOISINS = 3
LOT_MIN, LOT_PART = 4, 0.75
PERMUTATION_MAX = 5        # absolus permutés : écart maximal entre le numéro du nom, l'épisode rattaché et l'absolu de l'autre
_VIDES = set("the a an of to and or in on at for by with is le la les l un une des de du d et ou en au aux a sur pour dans par avec "
             "se sa son ses ce cet cette il elle".split())
_GENERIQUES = set("episode episodes ep chapter chapitre part partie pt tba tbd untitled sans titre special speciale season saison "
                  "vol volume pilot pilote finale final".split())
_TECH = re.compile(r"(?<![a-z0-9])(?:2160p|1080p|1080i|720p|576p|480p|4k|uhd|web|webdl|web-dl|webrip|hdtv|pdtv|sdtv|bluray|blu-ray|"
                   r"bdrip|brrip|dvdrip|dvd|hdrip|remux|x264|x265|h264|h 264|hevc|xvid|divx|multi|french|truefrench|vff|vfq|vfi|vf2|vf|"
                   r"vostfr|subfrench|amzn|dsnp|hmax|atvp|proper|repack|internal|aac|aac2|ac3|eac3|dts|ddp|ddp5|dd5|10bit|8bit|"
                   r"complete|integrale|www)(?![a-z0-9])", re.I)
_PARTIE = re.compile(r"(?<![a-z0-9])(?:partie|part|pt|chapitre|chapter)\s*(?:\d{1,2}|[ivx]{1,4}|one|two|three|four|un|une|deux|trois|quatre)"
                     r"(?![a-z0-9])")
_NOMBRE = re.compile(r"(?<![A-Za-z0-9(])(?:E|Ep\.?[ ._]?)?\d{1,4}(?![0-9A-Za-z)])")


def titre_du_nom(nom):
    """Nom de fichier ou de publication -> titre d'épisode qu'il porte (après le numéro, avant les marques techniques), ou ""."""
    base = re.sub(r"\.[A-Za-z0-9]{2,4}$", "", re.split(r"[\\/]", nom or "")[-1])
    m = _SE.search(base) or _X.search(base) or _MOTS.search(base) or _NOMBRE.search(base)
    if not m:
        return ""
    reste = re.sub(r"[._]", " ", base[m.end():])
    reste = re.sub(r"^[\s\-–:]*(?:\d{1,4}(?:-\d{1,4})?\s*-\s+)?", "", reste)        # « - 083 - Titre » : absolu après le numéro
    coupe = [len(reste)] + [x.start() for x in (re.search(r"[\[{]|\((?!\d\))", reste), _TECH.search(reste)) if x]
    return re.sub(r"[\s\-–:]+$", "", reste[:min(coupe)]).strip()


def mots(titre, exclus=(), soude=False):
    """Titre -> mots utiles : sans accents ni ponctuation, sans articles, sans « (1) » / « (2) » / « Partie N » / chiffre final
    (« Titre 2 » des noms de Sonarr), sans les mots du titre de la série. soude=True : « Super-Héros » -> « superheros »."""
    t = unicodedata.normalize("NFKD", titre or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = re.sub(r"(?<![a-z])(qu|[ldjmnstc])['’`]", " ", t)          # élision : l'île, d'or, qu'il
    t = re.sub(r"['’`]", "", t).replace("&", " and ")              # she's -> shes
    t = re.sub(r"\(\s*\d{1,2}\s*\)", " ", t)
    t = _PARTIE.sub(" ", t)
    t = re.sub(r"(?<=[a-z])-(?=[a-z])", "" if soude else " ", t)
    l = [w for w in re.sub(r"[^a-z0-9]+", " ", t).split() if w not in _VIDES and w not in exclus]
    while l and re.fullmatch(r"\d", l[-1]):
        l.pop()
    return l


def signifiant(l):
    """Faux pour un titre vide ou générique (« Épisode 5 », « TBA », « Partie 2 », « Saison 1 »)."""
    return any(len(w) >= 3 and w not in _GENERIQUES and not w.isdigit() for w in l)


def _proches(a, b):
    if a == b:
        return True
    if min(len(a), len(b)) < 5 or abs(len(a) - len(b)) > 2:
        return False
    if a.startswith(b) or b.startswith(a):
        return True
    if abs(len(a) - len(b)) == 1:                                 # une lettre en plus
        c, l = (a, b) if len(a) < len(b) else (b, a)
        return any(l[:i] + l[i + 1:] == c for i in range(len(l)))
    return len(a) == len(b) and sum(x != y for x, y in zip(a, b)) == 1


def _dice(a, b):
    if not a or not b:
        return 0.0, 0
    reste, n = list(b), 0
    for w in a:
        for i, v in enumerate(reste):
            if _proches(w, v):
                n += 1
                del reste[i]
                break
    return 2.0 * n / (len(a) + len(b)), n


def ressemblance(t1, t2, exclus=(), avec_mots=False):
    """Deux titres -> 0 à 1 (mots en commun, mots proches comptés ; 1 = mêmes mots). avec_mots=True : (note, mots en commun)."""
    r = max(_dice(mots(t1, exclus, s1), mots(t2, exclus, s2)) for s1 in (False, True) for s2 in (False, True))
    return r if avec_mots else r[0]


def _mediane(l):
    l = sorted(l)
    return (l[len(l) // 2] + l[(len(l) - 1) // 2]) / 2.0 if l else None


def duree_minutes(texte):
    """mediaInfo.runTime de Sonarr (« 43:13 », « 1:22:35 ») -> minutes ; None si illisible ou nul."""
    try:
        p = [int(x) for x in str(texte or "").strip().split(":")]
    except ValueError:
        return None
    if not p or len(p) > 3:
        return None
    s = sum(v * 60 ** i for i, v in enumerate(reversed(p)))
    return s / 60.0 if s > 0 else None


def noms_origine(fichiers, historique):
    """id du fichier -> [(nom, provenance)] du plus ancien au plus récent : nom du téléchargement à l'import (droppedPath), nom
    d'avant le premier renommage (chaîne des episodeFileRenamed), nom de publication (sceneName), nom actuel."""
    imports, renommes = {}, {}
    for h in sorted(historique or [], key=lambda x: x.get("date") or ""):
        d = h.get("data") or {}
        if h.get("eventType") == "downloadFolderImported" and d.get("fileId") and d.get("droppedPath"):
            imports.setdefault(str(d["fileId"]), d["droppedPath"])
        elif h.get("eventType") == "episodeFileRenamed" and d.get("path") and d.get("sourcePath"):
            renommes.setdefault(d["path"], d.get("sourceRelativePath") or d["sourcePath"])
            renommes.setdefault("abs:" + d["path"], d["sourcePath"])
    out = {}
    for f in fichiers:
        l = []
        if str(f.get("id")) in imports:
            l.append((imports[str(f.get("id"))], "import"))
        p, vus, avant = f.get("path") or "", set(), None
        while p in renommes and p not in vus:
            vus.add(p)
            avant, p = renommes[p], renommes["abs:" + p]
        if avant:
            l.append((avant, "renommage"))
        if f.get("sceneName"):
            l.append((f["sceneName"], "publication"))
        l.append((f.get("relativePath") or os.path.basename(f.get("path") or ""), "nom actuel"))
        out[f.get("id")] = l
    return out


def _rel(chemin):
    """Dernier dossier + nom : de quoi lire la saison du dossier et le nom."""
    p = [x for x in re.split(r"[\\/]", chemin or "") if x]
    return "/".join(p[-2:])


def _ep(e):
    return "S%02dE%02d « %s »" % (e.get("seasonNumber") or 0, e.get("episodeNumber") or 0, e.get("title") or "sans titre")


def analyser_contenu(serie, fichiers, episodes, historique):
    """-> liste de constats (dict) pour une série. Rien n'est écrit nulle part."""
    exclus = set(mots(serie.get("title")))
    par_cle = {(e.get("seasonNumber"), e.get("episodeNumber")): e for e in episodes}
    par_fichier, scene, absolus = {}, {}, {}
    for e in episodes:
        f = e.get("episodeFileId")
        if f:
            par_fichier.setdefault(f, []).append(e)
            if e.get("sceneSeasonNumber") is not None and e.get("sceneEpisodeNumber") is not None:
                scene.setdefault(f, []).append((e["sceneSeasonNumber"], e["sceneEpisodeNumber"]))
            absolus.setdefault(f, []).extend(x for x in (e.get("absoluteEpisodeNumber"), e.get("sceneAbsoluteEpisodeNumber")) if isinstance(x, int))
    noms = noms_origine(fichiers, historique)
    fiches, constats, ecartes, stats = {}, [], [], {"titre-lisible": 0, "titre-confirme": 0}
    durees = {}                                                    # saison -> durées des fichiers d'UN épisode (médiane de référence)
    for f in fichiers:
        d, n = duree_minutes((f.get("mediaInfo") or {}).get("runTime")), len(par_fichier.get(f.get("id"), []))
        if d and n == 1:
            durees.setdefault(f.get("seasonNumber"), []).append(d)
    for f in fichiers:
        eps = sorted(par_fichier.get(f.get("id"), []), key=lambda e: (e.get("seasonNumber") or 0, e.get("episodeNumber") or 0))
        if not eps:
            continue
        cands = noms[f.get("id")]
        origine, provenance = cands[0]
        for n, p in cands:                                         # premier nom qui porte un vrai titre
            if signifiant(mots(titre_du_nom(n), exclus)):
                titre_nom, nom_titre, prov_titre = titre_du_nom(n), n, p
                break
        else:
            titre_nom, nom_titre, prov_titre = "", "", ""
        rattaches = [(e.get("seasonNumber"), e.get("episodeNumber")) for e in eps]
        verdict = comparer(_rel(origine), rattaches, scene.get(f.get("id"), ()), absolus.get(f.get("id"), ()))[0]
        lu, sd = lire_nom(re.split(r"[\\/]", origine)[-1]), saison_dossier(_rel(origine))
        lu_pos = None
        if lu:
            lu_pos = (sd, lu[0]) if (lu[3] == "NxNN" and len(lu[1]) == 1 and lu[1] == {sd} and sd != lu[0]) else (lu[0], min(lu[1]))
        fiche = {"f": f, "eps": eps, "verdict": verdict, "lu": lu_pos, "forme": lu and lu[3], "decalage": None, "confirme": None, "un_mot": None,
                 "origine": origine, "provenance": provenance, "lot": (re.split(r"[\\/]", _rel(origine))[0] if "/" in _rel(origine) else "",
                                                                       lu and re.split(r"\d", re.split(r"[\\/]", origine)[-1])[0], lu and lu[3])}
        fiches[f.get("id")] = fiche
        # 1. titre
        stats["titre-lisible"] += bool(titre_nom)
        if titre_nom:
            positions = set(rattaches) | ({lu_pos} if lu_pos else set())
            voisins = {(s, e + d) for s, e in positions for d in range(-VOISINS, VOISINS + 1)} & set(par_cle)
            mots_c = {c: ressemblance(titre_nom, par_cle[c].get("title"), exclus, True) for c in voisins
                      if signifiant(mots(par_cle[c].get("title"), exclus))}
            notes = {c: v[0] for c, v in mots_c.items()}
            r = max([notes.get(c, 0.0) for c in rattaches] or [0.0])
            autres = sorted(((v, c) for c, v in notes.items() if c not in rattaches), key=lambda x: (-x[0], x[1]))
            meilleur = max(notes.items(), key=lambda x: x[1]) if notes else None
            if meilleur and meilleur[1] >= SEUIL_TITRE:
                fiche["confirme"] = (meilleur[0], meilleur[1])
                stats["titre-confirme"] += meilleur[0] in rattaches
            if autres and autres[0][0] >= SEUIL_TITRE and autres[0][0] - r >= MARGE_TITRE and mots_c[autres[0][1]][1] < 2:
                # un seul mot en commun (« finale », « dragon », un nom de personnage) : coïncidence trop fréquente pour un constat ;
                # gardé comme piste (décalage d'un lot, numéro ambigu), compté à part
                fiche["un_mot"] = autres[0][1]
                ecartes.append({"fichier_id": f.get("id"), "titre": titre_nom, "propose": list(autres[0][1])})
            elif autres and autres[0][0] >= SEUIL_TITRE and autres[0][0] - r >= MARGE_TITRE:
                v, c = autres[0]
                ex_aequo = len(autres) > 1 and autres[1][0] == v
                conf = "faible" if ex_aequo else ("forte" if v >= 0.9 and r == 0 else "moyenne")
                fiche["decalage"] = c
                constats.append({"genre": "decalage-probable", "fichier_id": f.get("id"), "confiance": conf, "propose": [list(c)],
                                 "detail": "titre « %s » (%s : %s) plus proche de %s que de l'épisode rattaché %s%s ; décalage probable, "
                                           "à vérifier" % (titre_nom, prov_titre, os.path.basename(nom_titre), _ep(par_cle[c]),
                                                          " + ".join(_ep(e) for e in eps), " (autre épisode aussi proche)" if ex_aequo else ""),
                                 "note": round(v, 2), "note_rattache": round(r, 2)})
        # 2. durée
        duree = duree_minutes((f.get("mediaInfo") or {}).get("runTime"))
        unite = [e.get("runtime") or serie.get("runtime") or 0 for e in eps]
        med = _mediane(durees.get(f.get("seasonNumber"), [])) if len(durees.get(f.get("seasonNumber"), [])) >= 3 else None
        par_mediane = bool(med and all(unite) and med > max(unite))
        if par_mediane:
            # la saison entière dure plus que prévu (durée annoncée fausse, ou durées mal lues dans des AVI) : la médiane fait foi
            unite = [med] * len(eps)
        if duree and all(unite) and duree > SEUIL_DUREE * sum(unite):
            u = sum(unite) / len(unite)
            n = max(len(eps) + 1, min(6, int(round(duree / u))))
            s0, e0 = rattaches[0]
            couverts = [par_cle[(s0, e0 + i)] for i in range(n) if (s0, e0 + i) in par_cle]
            if len(couverts) > len(eps):
                occupes = [e for e in couverts if e not in eps and e.get("episodeFileId")]
                ratio = duree / sum(unite)
                conf = "faible" if ratio > 2.3 else "moyenne"
                constats.append({"genre": "double-possible", "fichier_id": f.get("id"), "confiance": conf,
                                 "propose": [[e.get("seasonNumber"), e.get("episodeNumber")] for e in couverts],
                                 "detail": "%d min pour %d min %s (× %.1f) : %s possible, couvrirait %s%s ; à vérifier" % (
                                     round(duree), round(sum(unite)), "(médiane de la saison)" if par_mediane else "prévues", ratio, "double épisode" if n == 2 else "plusieurs épisodes ou un bonus",
                                     " + ".join(_ep(e) for e in couverts),
                                     " (%s %s déjà un fichier)" % (", ".join("S%02dE%02d" % (e["seasonNumber"], e["episodeNumber"]) for e in occupes),
                                                                                   "a" if len(occupes) == 1 else "ont")
                                     if occupes else ""), "duree": round(duree, 1), "prevue": round(sum(unite), 1)})
    # double + décalage du suivant : les deux constats se confirment
    for c in constats:
        if c["genre"] == "double-possible" and c["confiance"] == "moyenne":
            suivants = [par_cle[tuple(p)].get("episodeFileId") for p in c["propose"][1:]]
            if any(s in fiches and fiches[s]["decalage"] for s in suivants):
                c["confiance"] = "forte"
                c["detail"] = c["detail"].replace(" ; à vérifier", " ; le fichier de l'épisode suivant porte le titre d'un épisode plus loin ; à vérifier")
    # 3. numéro ambigu : nom en numéro seul N, rattaché par son numéro ABSOLU N à SaaEbb (b ≠ N), alors que SaaEN existe tout près
    # (|b - N| ≤ 5) avec un autre absolu, lui aussi proche de N : TVDB a permuté les absolus de cette zone (cas réel du 30/12 : six
    # épisodes d'une saison 1, E65 à E70, absolus 67 68 69 70 65 66) ; N peut être l'épisode et non l'absolu. Une saison 2 entière décalée (S02E01 = absolu 36,
    # S02E36 = absolu 71) n'est pas une permutation : laissée tranquille. Deux appuis possibles : l'absolu « scène » de SaaEN vaut
    # N ; un titre de la même série désigne l'épisode de son numéro pour un fichier « N ». Deux appuis : forte ; un : moyenne ; aucun : faible.
    appuis = {fi["f"].get("id") for fi in fiches.values() if fi["lu"] is None and (fi["decalage"] or fi["un_mot"])
              and _numero_seul(fi["origine"]) == (fi["decalage"] or fi["un_mot"])[1]}
    for fi in fiches.values():
        n = _numero_seul(fi["origine"])
        if fi["lu"] is not None or n is None or len(fi["eps"]) != 1 or fi["f"].get("id") in {c["fichier_id"] for c in constats}:
            continue
        e = fi["eps"][0]
        autre = par_cle.get((e.get("seasonNumber"), n))
        if (n in (e.get("absoluteEpisodeNumber"), e.get("sceneAbsoluteEpisodeNumber")) and e.get("episodeNumber") != n and autre
                and abs((e.get("episodeNumber") or 0) - n) <= PERMUTATION_MAX and isinstance(autre.get("absoluteEpisodeNumber"), int)
                and autre["absoluteEpisodeNumber"] != n and abs(autre["absoluteEpisodeNumber"] - n) <= PERMUTATION_MAX):
            zone = [x for x in appuis if x != fi["f"].get("id")]
            points = bool(zone) + (autre.get("sceneAbsoluteEpisodeNumber") == n)
            constats.append({"genre": "numero-ambigu", "fichier_id": fi["f"].get("id"), "confiance": ("faible", "moyenne", "forte")[points],
                             "propose": [[e.get("seasonNumber"), n]],
                             "detail": "nom « %d » rattaché par le numéro absolu à %s, mais %s existe (absolu %s) : numéro d'épisode plutôt "
                                       "qu'absolu ?%s ; à vérifier au titre" % (n, _ep(e), _ep(autre), autre.get("absoluteEpisodeNumber"),
                                       "".join(x for x in (" appui : l'absolu « scène » de %s vaut %d ;" % ("S%02dE%02d" % (autre["seasonNumber"], n), n)
                                                           if autre.get("sceneAbsoluteEpisodeNumber") == n else "",
                                                           " %d autre(s) fichier(s) de la série portent le titre de l'épisode de leur numéro ;"
                                                           % len(zone) if zone else "")).rstrip(" ;"))})
    # 4. lot douteux
    lots = {}
    for fi in fiches.values():
        if fi["lot"][2]:
            lots.setdefault(fi["lot"], []).append(fi)
    deja = {c["fichier_id"] for c in constats if c["genre"] == "decalage-probable"}
    for cle_lot, membres in lots.items():
        if len(membres) < LOT_MIN:
            continue
        de_travers = [m for m in membres if m["verdict"] in ECARTS or m["decalage"]]
        decalages = {}
        for m in membres:                                          # décalage entre le numéro lu et l'épisode que le titre désigne
            if m["confirme"] and m["lu"] and m["confirme"][0][0] == m["lu"][0] and m["confirme"][0] != m["lu"]:
                d = m["confirme"][0][1] - m["lu"][1]
                decalages[d] = decalages.get(d, 0) + 1
        for m in membres:
            fid = m["f"].get("id")
            if m in de_travers or fid in deja or (m["confirme"] and tuple(m["confirme"][0]) in
                                                  {(e.get("seasonNumber"), e.get("episodeNumber")) for e in m["eps"]}):
                continue
            autres = len(membres) - 1
            if autres and len([x for x in de_travers if x is not m]) >= LOT_PART * autres:
                prop, piste = [], ""
                d, n = max(decalages.items(), key=lambda x: (x[1], -abs(x[0]))) if decalages else (0, 0)
                if n >= 2 and d and m["lu"] and (m["lu"][0], m["lu"][1] + d) in par_cle:
                    cible = par_cle[(m["lu"][0], m["lu"][1] + d)]
                    prop, piste = [[m["lu"][0], m["lu"][1] + d]], " ; piste : %s (%d fichiers du lot ont un titre décalé de %+d)" % (_ep(cible), n, d)
                constats.append({"genre": "lot-douteux", "fichier_id": fid, "confiance": "faible", "propose": prop,
                                 "detail": "numéro d'accord avec %s, mais %d des %d autres fichiers du lot « %s » ne correspondent pas, par "
                                           "leur numéro ou leur titre, à l'épisode rattaché : accord peut-être fortuit%s ; à vérifier au titre" % (" + ".join(_ep(e) for e in m["eps"]),
                                           len([x for x in de_travers if x is not m]), autres, cle_lot[0] or "racine", piste)})
    for c in constats:
        fi = fiches[c["fichier_id"]]
        c.update({"serie": serie.get("title") or "?", "serie_id": serie.get("id"), "fichier": fi["f"].get("relativePath") or "",
                  "nom_origine": fi["origine"], "provenance": fi["provenance"],
                  "rattache": [[e.get("seasonNumber"), e.get("episodeNumber")] for e in fi["eps"]],
                  "deja_signale": comparer(fi["f"].get("relativePath") or "", [(e.get("seasonNumber"), e.get("episodeNumber")) for e in fi["eps"]],
                                           scene.get(c["fichier_id"], ()), absolus.get(c["fichier_id"], ()))[0] in ECARTS})
    return constats, ecartes, stats


def _numero_seul(chemin):
    """Nom en numéro seul (« Série 068 - Titre ») -> 68 ; None sinon (année entre parenthèses et définition d'image ignorées)."""
    nom = re.split(r"[\\/]", chemin or "")[-1]
    if lire_nom(nom):
        return None
    m = _NOMBRE.search(re.sub(r"\.[A-Za-z0-9]{2,4}$", "", nom))
    return int(re.sub(r"\D", "", m.group(0))) if m and re.sub(r"\D", "", m.group(0)) else None


GENRES_CONTENU = ("decalage-probable", "double-possible", "numero-ambigu", "lot-douteux")
LIBELLES_CONTENU = {"decalage-probable": "décalage probable (titre d'un épisode voisin)", "double-possible": "double épisode possible (durée)",
                    "numero-ambigu": "numéro d'épisode lu comme absolu (absolus permutés)",
                    "lot-douteux": "accord peut-être fortuit (lot rattaché de travers)"}


def cle():
    try:
        for l in open(SECRETS + "/apps.env", encoding="utf-8"):
            if l.startswith("SONARR_API_KEY="):
                return l.split("=", 1)[1].strip()
    except OSError:
        pass
    return ""


def get(chemin, k):
    req = urllib.request.Request(SONARR + "/api/v3" + chemin, headers={"X-Api-Key": k})   # GET : aucune donnée envoyée
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


def controler(lire, contenu=False):
    """lire(chemin) -> JSON de Sonarr. -> résumé (dict). Lève si Sonarr ne répond pas. contenu=True : aussi le titre et la durée
    (lit en plus /history/series?seriesId=, GET)."""
    comptes = {"series": 0, "fichiers": 0, "ok": 0, "sans-numero": 0, "sans-episode": 0}
    comptes.update({k: 0 for k in ECARTS})
    formes, ecarts, constats, ecartes_titre, stats_titre = {}, [], [], [], {}
    for s in sorted(lire("/series"), key=lambda x: x.get("id") or 0):
        sid = s.get("id")
        fichiers = lire("/episodefile?seriesId=%d" % int(sid))
        if not fichiers:
            continue
        comptes["series"] += 1
        par_fichier, scene, absolus = {}, {}, {}
        episodes = lire("/episode?seriesId=%d" % int(sid))
        if contenu:
            c, x, st = analyser_contenu(s, fichiers, episodes, lire("/history/series?seriesId=%d" % int(sid)))
            constats += c
            for k_, v_ in st.items():
                stats_titre[k_] = stats_titre.get(k_, 0) + v_
            ecartes_titre += [dict(y, serie=s.get("title") or "?") for y in x]
        for e in episodes:
            f = e.get("episodeFileId")
            if not f:
                continue
            par_fichier.setdefault(f, []).append((e.get("seasonNumber"), e.get("episodeNumber")))
            if e.get("sceneSeasonNumber") is not None and e.get("sceneEpisodeNumber") is not None:
                scene.setdefault(f, []).append((e["sceneSeasonNumber"], e["sceneEpisodeNumber"]))
            absolus.setdefault(f, []).extend(x for x in (e.get("absoluteEpisodeNumber"), e.get("sceneAbsoluteEpisodeNumber")) if isinstance(x, int))
        for f in fichiers:
            comptes["fichiers"] += 1
            rel = f.get("relativePath") or os.path.basename(f.get("path") or "")
            v, detail = comparer(rel, par_fichier.get(f.get("id"), []), scene.get(f.get("id"), ()), absolus.get(f.get("id"), ()))
            comptes[v] += 1
            lu = lire_nom(re.split(r"[\\/]", rel)[-1])
            if lu:
                formes[lu[3]] = formes.get(lu[3], 0) + 1
            if v in ECARTS:
                ecarts.append({"genre": v, "serie": s.get("title") or "?", "serie_id": sid, "fichier_id": f.get("id"),
                               "fichier": rel, "detail": detail})
    n = len(ecarts)
    par_serie = {}
    for e in ecarts:
        par_serie[e["serie"]] = par_serie.get(e["serie"], 0) + 1
    res = {"quand": int(time.time()), "quand_fr": time.strftime("%d/%m/%Y %H:%M"), "comptes": comptes, "formes": formes,
           "ecarts_total": n, "par_serie": par_serie, "ecarts": ecarts[:PLAFOND]}
    if contenu:
        cc = {g: len([c for c in constats if c["genre"] == g]) for g in GENRES_CONTENU}
        cc["nouveaux"] = len({c["fichier_id"] for c in constats if not c["deja_signale"]})
        cc["un-seul-mot"] = len(ecartes_titre)
        cc.update(stats_titre)
        res["contenu"] = {"comptes": cc, "total": len(constats), "constats": constats[:PLAFOND], "un_seul_mot": ecartes_titre[:PLAFOND]}
    return res


def phrase(res):
    """Une ligne pour le contrôle de la nuit."""
    c = res["comptes"]
    if not res["ecarts_total"]:
        return "%d fichiers de %d séries, aucun écart (%d sans numéro lisible)" % (c["fichiers"], c["series"], c["sans-numero"])
    series = sorted(res["par_serie"].items(), key=lambda x: -x[1])
    inv = c["inversion"] + c["inversion-dossier"]
    return "%d fichier(s) rattaché(s) à un autre épisode que celui de leur nom%s ; rapport : %s/episodes-rattachement.md ; séries : %s%s" % (
        res["ecarts_total"], ", dont %d inversion(s) saison/épisode" % inv if inv else "", SORTIE,
        ", ".join("%s %d" % (t[:24], n) for t, n in series[:2]), " …" if len(series) > 2 else "")


def markdown(res):
    c = res["comptes"]
    l = ["# Fichiers d'épisode rattachés à un autre épisode que celui de leur nom", "",
         "Relevé du %s. Lecture seule de Sonarr : rien n'est corrigé ici." % res["quand_fr"], "",
         "- %d fichiers de %d séries comparés ; %d d'accord ; %d sans numéro lisible dans le nom (numéro absolu, titre seul) ; "
         "%d rattachés à aucun épisode." % (c["fichiers"], c["series"], c["ok"], c["sans-numero"], c["sans-episode"]),
         "- Formes lues : %s." % (", ".join("%s × %d" % kv for kv in sorted(res["formes"].items())) or "aucune"),
         "- **%d écart(s).**" % res["ecarts_total"], ""]
    if res["ecarts"]:
        l += ["Pour corriger : Sonarr, la série, « Import manuel », choisir le bon épisode fichier par fichier (rien n'est supprimé). "
              "L'épisode proposé ici n'est qu'une piste : le décider au titre.", ""]
    for g in ECARTS:
        lot = [e for e in res["ecarts"] if e["genre"] == g]
        if not lot:
            continue
        l += ["## %s (%d)" % (LIBELLES[g].capitalize(), c[g]), "", "| Série | Fichier | Constat |", "|---|---|---|"]
        l += ["| %s | `%s` | %s |" % (e["serie"].replace("|", "/"), e["fichier"].replace("|", "/").replace("`", "'"), e["detail"]) for e in lot]
        l.append("")
    if res["ecarts_total"] > len(res["ecarts"]):
        l.append("… et %d autre(s) (plafond du rapport)." % (res["ecarts_total"] - len(res["ecarts"])))
    if "contenu" in res:
        k = res["contenu"]
        l += ["", "# Contrôle du contenu (titre et durée, --contenu)", "",
              "Les numéros s'accordent, mais le titre du nom d'origine ou la durée du fichier disent peut-être un autre épisode. "
              "Chaque constat est **à vérifier** (regarder le début du fichier) ; rien n'est corrigé ici.", "",
              "- %d constat(s) : %s ; %d fichier(s) que le contrôle des numéros ne signale pas." % (
                  k["total"], ", ".join("%s %d" % (LIBELLES_CONTENU[g], k["comptes"][g]) for g in GENRES_CONTENU), k["comptes"]["nouveaux"]),
              "- Titre lisible dans le nom d'origine : %d fichier(s), dont %d confirmé(s) par le titre de l'épisode rattaché ; %d rapprochement(s) "
              "sur un seul mot écarté(s) (coïncidence trop fréquente)." % (k["comptes"].get("titre-lisible", 0), k["comptes"].get("titre-confirme", 0),
                                                                           k["comptes"]["un-seul-mot"]), ""]
        for g in GENRES_CONTENU:
            lot = [c for c in k["constats"] if c["genre"] == g]
            if not lot:
                continue
            l += ["## %s (%d)" % (LIBELLES_CONTENU[g].capitalize(), k["comptes"][g]), "",
                  "| Série | Fichier | Confiance | Constat |", "|---|---|---|---|"]
            l += ["| %s | `%s` | %s | %s%s |" % (c["serie"].replace("|", "/"), c["fichier"].replace("|", "/").replace("`", "'"), c["confiance"],
                                                c["detail"].replace("|", "/"), " (déjà signalé par les numéros)" if c["deja_signale"] else "")
                  for c in lot]
            l.append("")
    return "\n".join(l) + "\n"


def ecrire(res):
    os.makedirs(SORTIE, exist_ok=True)
    for nom, texte in (("episodes-rattachement.json", json.dumps(res, ensure_ascii=False, indent=1)), ("episodes-rattachement.md", markdown(res))):
        tmp = os.path.join(SORTIE, nom + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(texte)
        os.replace(tmp, os.path.join(SORTIE, nom))


def main():
    args = sys.argv[1:]
    en_json, contenu = "--json" in args, "--contenu" in args
    args = [a for a in args if a not in ("--json", "--contenu")]
    if len(args) > 1 or (args and args[0] not in ("--simuler", "--appliquer")):
        print("usage : episodes-rattachement.py [--simuler | --appliquer] [--contenu] [--json]", file=sys.stderr)
        return 2
    mode = args[0] if args else "--simuler"
    k = cle()
    try:
        res = controler(lambda chemin: get(chemin, k), contenu)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
        print("Sonarr injoignable ou réponse illisible (%s) : contrôle non fait" % type(e).__name__)
        if en_json:
            print(json.dumps({"erreur": type(e).__name__}))
        return 1
    for e in res["ecarts"][:40]:
        print("  %-18s %s : %s — %s" % (e["genre"], e["serie"], e["fichier"], e["detail"]))
    print(phrase(res))
    if contenu:
        for c in res["contenu"]["constats"][:60]:
            print("  %-18s %-7s %s : %s — %s" % (c["genre"], c["confiance"], c["serie"], c["fichier"], c["detail"]))
        print("contenu : %d constat(s) à vérifier (%s), dont %d fichier(s) non signalé(s) par les numéros" % (
            res["contenu"]["total"], ", ".join("%s %d" % (g, res["contenu"]["comptes"][g]) for g in GENRES_CONTENU), res["contenu"]["comptes"]["nouveaux"]))
    if mode == "--appliquer":
        ecrire(res)
        print("rapport : %s/episodes-rattachement.md" % SORTIE)
    else:
        print("(simulation : rien écrit)")
    if en_json:
        r = {"ecarts": res["ecarts_total"], "phrase": phrase(res), "comptes": res["comptes"]}
        if contenu:
            r["contenu"] = res["contenu"]["comptes"]
        print(json.dumps(r, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
