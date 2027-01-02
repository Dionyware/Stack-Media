#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pistes-defaut.py (st-suite-20261228) : RAPPORT des fichiers dont le drapeau « default » des pistes contredit les préférences de la maison.
LECTURE SEULE : aucun fichier vidéo n'est modifié, rien n'est demandé à Radarr, Sonarr ou Bazarr en écriture (GET seulement), aucune
recherche, aucun remux. Le rapport dit ; la correction éventuelle sera une autre décision.

Préférences (les mêmes règles que scripts/pistes-audio.py, essai de parité dans pistes-defaut-test.py) :
  prises de vues réelles     : VO par défaut (anglaise le plus souvent : la langue d'origine de Radarr/Sonarr), avec sous-titres français
  films et séries français   : VF
  animés (japonais)          : japonais, avec sous-titres français
  dessins animés occidentaux : VO (anglais), avec sous-titres français ; dessin animé d'origine française : VF

Ce qui est jugé, par fichier (pistes lues par ffprobe ; langue = étiquette de la piste, corrigée par la langue ENTENDUE quand l'écoute
est de confiance haute, scripts/langues_entendues.py) :
  SON  « contredit »    : la piste marquée par défaut (la première s'il y en a plusieurs) n'est pas dans la langue voulue alors qu'une
                          piste de cette langue est dans le fichier ; ou c'est une piste de commentaire ;
       « sans drapeau » : aucune piste son par défaut, et la première piste n'est pas dans la langue voulue (présente plus loin) ;
       « absente »      : la langue voulue n'est pas dans le fichier (VF seule…) : ce n'est pas une affaire de drapeau, seulement compté ;
  SOUS-TITRES (seulement quand la règle veut des sous-titres français et que la VO est là) :
       « contredit »    : le sous-titre par défaut est dans une autre langue, ou c'est le français FORCÉ (pancartes, prévu pour la VF)
                          alors qu'un français complet est dans le fichier ;
       « sans drapeau » : un français complet est dans le fichier mais aucun sous-titre n'est marqué par défaut.
  Un sous-titre français EXTERNE (.fr.srt) n'a pas de drapeau : il n'est pas jugé. Les 326 .fr.srt vidés exprès (français gravé dans
  l'image) ne sont ni lus ni touchés. Langue non étiquetée et non entendue : « non jugé ».

Lecture : ffprobe DANS le conteneur Bazarr (mêmes chemins que Radarr et Sonarr, en-têtes seulement), en priorité basse
(nice 19, ionice idle, 60 s au plus par fichier). CACHE : DONNEES/cache.json, par chemin + taille + date d'ajout du fichier (données de
Radarr/Sonarr) : un fichier inchangé n'est jamais relu ; une lecture en erreur est retentée après RELIRE_ERREUR_J jours. Au plus
--limite nouvelles lectures par passage (défaut 400 ; 0 = sans limite) et --duree-max minutes (défaut 20) : le rapport dit ce qui
reste à lire ; le cache est écrit toutes les 250 lectures (un passage interrompu ne perd rien). Mesuré le 28/12 : 4 235 fichiers locaux
lus en 7 min 13 s, puis 4 s par passage une fois le cache plein.
Fichiers sur AllDebrid (liens vers /mnt/debrid) : non lus sauf --debrid (lecture réseau). Périmètre : /data/library, /data/trident/films,
/data/trident/series (et /mnt/debrid avec --debrid) ; tout autre chemin est refusé (jamais les dossiers privés du Trident).

usage : python3 -I pistes-defaut.py [--simuler] [--limite N] [--duree-max MIN] [--debrid] [--tout] [--films | --series] [--sans-cache]
        python3 -I pistes-defaut.py --appliquer [mêmes options]
        python3 -I pistes-defaut.py --retour
  --simuler   (défaut) : rapport sur la sortie standard. Seule écriture : le cache des lectures (DONNEES/cache.json), pour ne pas relire
              au passage suivant ; --sans-cache : rien n'est écrit du tout (le cache existant est lu quand même).
  --appliquer : écrit en plus le rapport sous DONNEES (rapport.json complet, rapport.txt lisible). Ne modifie AUCUN fichier vidéo.
  --tout      : liste aussi les « sans drapeau » (par défaut seulement comptés) et tous les épisodes (par défaut 3 exemples par série).
  --retour    : supprime DONNEES (cache et rapports) ; rien d'autre n'a jamais été écrit.
Variables d'essai : PISTES_DEFAUT_DONNEES, PISTES_DEFAUT_RADARR_URL, PISTES_DEFAUT_SONARR_URL, PISTES_DEFAUT_CLE (clé factice),
PISTES_DEFAUT_FFPROBE (commande JSON, ex. ["python3", "faux-ffprobe.py"]), PISTES_DEFAUT_RACINES (JSON {conteneur: hôte}),
PISTES_DEFAUT_ENTENDUES (état de l'écoute). Codes : 0 rapport fait, 2 usage ou passage en cours."""
import datetime, fcntl, json, os, re, shutil, subprocess, sys, time, urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import langues_entendues as LE   # noqa: E402
import lib_commun as lc          # noqa: E402

PILE = "/srv/media-stack"
DONNEES = os.environ.get("PISTES_DEFAUT_DONNEES", "/var/lib/media-pistes-defaut")
RADARR = os.environ.get("PISTES_DEFAUT_RADARR_URL", "http://127.0.0.1:7878/api/v3")
SONARR = os.environ.get("PISTES_DEFAUT_SONARR_URL", "http://127.0.0.1:8989/api/v3")
FFPROBE = json.loads(os.environ.get("PISTES_DEFAUT_FFPROBE") or "null") or \
    ["docker", "exec", "media-bazarr", "nice", "-n", "19", "ionice", "-c3", "timeout", "60", "ffprobe"]
CHAMPS = "stream=index,codec_type,codec_name:stream_tags=language,title:stream_disposition=default,forced,comment,hearing_impaired"
# conteneur -> hôte (les mêmes montages dans Radarr, Sonarr et Bazarr) ; sert seulement à reconnaître un lien AllDebrid (lstat, sans lecture)
RACINES = json.loads(os.environ.get("PISTES_DEFAUT_RACINES") or "null") or {
    "/data/library/": "/srv/media/library/", "/data/trident/films/": "/srv/media/trident/Films/",
    "/data/trident/series/": "/srv/media/trident/Séries/"}
DEBRID = ("/mnt/debrid/", "/srv/media/debrid/")
LIMITE_DEFAUT, DUREE_MAX_DEFAUT, DELAI_SONDE, RELIRE_ERREUR_J = 400, 20, 90, 7
SAUVE_TOUS_LES = 250            # nouvelles lectures entre deux écritures du cache : un passage interrompu ne perd pas ce qu'il a lu
ERREURS_DE_SUITE = 5            # autant de lectures en erreur de suite : ce n'est pas les fichiers (conteneur arrêté, montage absent) ->
                                # la lecture s'arrête pour ce passage et ces erreurs ne sont PAS gardées en cache
VERSION_CACHE = 1
INCONNUES = {"", "und", "unk", "unknown", "mul", "mis", "zxx", "none"}
CODE3 = {"fra": "fre", "fr": "fre", "french": "fre", "en": "eng", "english": "eng", "ja": "jpn", "japanese": "jpn", "deu": "ger", "de": "ger",
         "es": "spa", "it": "ita", "ko": "kor", "zh": "chi", "zho": "chi", "nl": "dut", "nld": "dut", "pt": "por", "ru": "rus"}
# langue d'origine (nom Radarr/Sonarr) -> code ; = ISO1_2 de pistes-audio.py (parité essayée)
ORIGINES = {"English": "eng", "French": "fre", "Japanese": "jpn", "German": "ger", "Spanish": "spa", "Chinese": "chi", "Italian": "ita",
            "Danish": "dan", "Russian": "rus", "Norwegian": "nor", "Korean": "kor", "Swedish": "swe", "Dutch": "dut", "Turkish": "tur",
            "Finnish": "fin", "Polish": "pol", "Hebrew": "heb", "Czech": "cze", "Arabic": "ara", "Romanian": "rum", "Portuguese": "por",
            "Hindi": "hin", "Thai": "tha", "Icelandic": "ice", "Greek": "gre", "Hungarian": "hun", "Ukrainian": "ukr"}
NOMS = {"fre": "français", "eng": "anglais", "jpn": "japonais", "ger": "allemand", "spa": "espagnol", "ita": "italien", "kor": "coréen",
        "chi": "chinois", "und": "non étiquetée"}
CATEGORIES = {"vo-stfr": "prises de vues réelles (VO + ST FR)", "francais": "français (VF)", "anime": "animés (japonais + ST FR)",
              "dessin-anime": "dessins animés occidentaux (VO anglaise + ST FR)", "inconnue": "langue d'origine inconnue (non jugé)"}
RE_COMMENTAIRE = re.compile(r"(?i)comment")
RE_FORCE = re.compile(r"(?i)\bforc|pancarte|signs?\b")


def nom_langue(l):
    return NOMS.get(l, l or "?")


def code3(l):
    l = re.split(r"[-_]", (l or "").strip().lower())[0]      # « fr-CA » -> fr
    return CODE3.get(l, l)


# ------------------------------------------------------------------------------------------------ règles (pures)
def regle(anim, japonais, vo):
    """-> (catégorie, langue du son voulue par défaut, sous-titres français voulus). Mêmes cas que pistes-audio.py:regle (profil Parent).
    anim : genre Animation (ou série « anime ») ; japonais : origine japonaise ou série « anime » ; vo : code de la langue d'origine."""
    if anim and japonais:
        return "anime", "jpn", True
    if vo in INCONNUES:
        return "inconnue", None, False
    if anim:
        return "dessin-anime", vo, vo != "fre"
    if vo == "fre":
        return "francais", "fre", False
    return "vo-stfr", vo, True


def pistes(sonde, entendues=None):
    """Sortie JSON de ffprobe -> {"son": [...], "st": [...]} dans l'ordre du fichier. son[i] : n (rang parmi les pistes son, base 0),
    index, langue, defaut, commentaire ; st[i] : index, langue, defaut, force, codec. entendues : {n: langue} (écoute de confiance haute)."""
    son, st = [], []
    for s in (sonde or {}).get("streams") or []:
        d, t = s.get("disposition") or {}, s.get("tags") or {}
        titre = t.get("title") or t.get("TITLE") or ""
        langue = code3(t.get("language") or t.get("LANGUAGE"))
        langue = "und" if langue in INCONNUES else langue
        if s.get("codec_type") == "audio":
            n = len(son)
            if entendues and n in entendues:
                langue = code3(entendues[n])
            son.append({"n": n, "index": s.get("index"), "langue": langue, "defaut": bool(d.get("default")),
                        "commentaire": bool(d.get("comment")) or bool(RE_COMMENTAIRE.search(titre))})
        elif s.get("codec_type") == "subtitle":
            st.append({"index": s.get("index"), "langue": langue, "defaut": bool(d.get("default")),
                       "force": bool(d.get("forced")) or bool(RE_FORCE.search(titre)), "codec": s.get("codec_name") or ""})
    return {"son": son, "st": st}


def juger(voulue, st_fr, p):
    """-> liste de constats {"quoi": son | st, "niveau": contredit | sans-drapeau | absente | non-juge, "texte"} ; liste vide = conforme.
    voulue : langue du son voulue par défaut ; st_fr : la règle veut des sous-titres français ; p : pistes()."""
    c = []
    son = p["son"]
    if not son or not voulue:
        return c
    utiles = [x for x in son if not x["commentaire"]]
    voulues = [x for x in utiles if x["langue"] == voulue]
    defauts = [x for x in son if x["defaut"]]
    vo_la = bool(voulues)
    if not voulues:
        if utiles and all(x["langue"] == "und" for x in utiles):
            c.append({"quoi": "son", "niveau": "non-juge", "texte": "pistes son sans étiquette de langue (ni écoute sûre)"})
        else:
            c.append({"quoi": "son", "niveau": "absente", "texte": "pas de piste son en %s (présentes : %s)" % (
                nom_langue(voulue), ", ".join(sorted({nom_langue(x["langue"]) for x in utiles})) or "aucune")})
    elif defauts:
        d = defauts[0]
        if d["commentaire"]:
            c.append({"quoi": "son", "niveau": "contredit", "texte": "son par défaut : piste de commentaire (piste %d) ; attendu : %s (piste %d)"
                      % (d["index"], nom_langue(voulue), voulues[0]["index"])})
        elif d["langue"] == "und":
            c.append({"quoi": "son", "niveau": "non-juge", "texte": "piste son par défaut sans étiquette de langue (piste %d)" % d["index"]})
        elif d["langue"] != voulue:
            c.append({"quoi": "son", "niveau": "contredit", "texte": "son par défaut : %s (piste %d) ; attendu : %s (piste %d)"
                      % (nom_langue(d["langue"]), d["index"], nom_langue(voulue), voulues[0]["index"])})
    else:
        d = son[0]
        if d["langue"] != voulue and d["langue"] != "und" or d["commentaire"]:
            c.append({"quoi": "son", "niveau": "sans-drapeau", "texte": "aucune piste son par défaut ; la première est en %s (piste %d) ; attendu : %s (piste %d)"
                      % (nom_langue(d["langue"]), d["index"], nom_langue(voulue), voulues[0]["index"])})
    if not (st_fr and vo_la):
        return c
    st = p["st"]
    complets = [x for x in st if x["langue"] == "fre" and not x["force"]]
    defauts = [x for x in st if x["defaut"]]
    if defauts:
        d = defauts[0]
        if d["langue"] == "fre" and d["force"] and complets:
            c.append({"quoi": "st", "niveau": "contredit", "texte": "sous-titre par défaut : français forcé (piste %d) ; attendu : français complet (piste %d)"
                      % (d["index"], complets[0]["index"])})
        elif d["langue"] == "und":
            c.append({"quoi": "st", "niveau": "non-juge", "texte": "sous-titre par défaut sans étiquette de langue (piste %d)" % d["index"]})
        elif d["langue"] != "fre":
            c.append({"quoi": "st", "niveau": "contredit", "texte": "sous-titre par défaut : %s%s (piste %d) ; attendu : français%s" % (
                nom_langue(d["langue"]), " forcé" if d["force"] else "", d["index"],
                (" (piste %d)" % complets[0]["index"]) if complets else " (aucun français complet intégré au fichier)")})
    elif complets:
        c.append({"quoi": "st", "niveau": "sans-drapeau", "texte": "aucun sous-titre par défaut ; français complet présent (piste %d)" % complets[0]["index"]})
    return c


def niveau(constats):
    """Niveau du fichier : le plus grave de ses constats."""
    for n in ("contredit", "sans-drapeau", "absente", "non-juge"):
        if any(x["niveau"] == n for x in constats):
            return n
    return "conforme"


# ------------------------------------------------------------------------------------------------ lecture (GET seulement)
def cle(nom):
    if os.environ.get("PISTES_DEFAUT_CLE"):
        return os.environ["PISTES_DEFAUT_CLE"]
    for fic in ("apps.env", "media.env"):
        try:
            for l in open("%s/secrets/%s" % (PILE, fic), encoding="utf-8"):
                if l.startswith(nom + "="):
                    return l.rstrip("\n").split("=", 1)[1].strip().strip('"')
        except OSError:
            pass
    return ""


def get(base, k, chemin, delai=300):
    """GET seulement (aucune autre méthode n'existe dans ce script)."""
    req = urllib.request.Request(base + chemin, method="GET", headers={"X-Api-Key": k})
    with urllib.request.urlopen(req, timeout=delai) as r:
        return json.loads(r.read() or b"null")


def hors_perimetre(chemin):
    """Vrai si le chemin (vu des conteneurs) n'est pas dans la bibliothèque (ni sous /mnt/debrid) : jamais lu (dossiers privés du Trident,
    chemins inattendus, « .. »)."""
    c = os.path.normpath(chemin or "")
    if c != (chemin or "").rstrip("/") or ".." in c.split("/"):
        return True
    return not any(c.startswith(r) for r in list(RACINES) + ["/mnt/debrid/"])


def sur_debrid(chemin):
    """Vrai si le fichier est sur AllDebrid : chemin sous /mnt/debrid, ou lien symbolique qui y mène (lstat/readlink : aucune lecture réseau)."""
    if chemin.startswith(DEBRID):
        return True
    for c, h in RACINES.items():
        if chemin.startswith(c):
            try:
                hote = lc.chemin_lisible(h + chemin[len(c):])      # chemins-conteneur-hote-20261229 : série du Trident déplacée, sans le lien /data/library
                return os.path.islink(hote) and os.readlink(hote).startswith(DEBRID)
            except OSError:
                return False
    return False


def lister(films=True, series=True):
    """-> [{genre, groupe, titre, etiquette, chemin, taille, date, categorie, voulue, st_fr}] d'après Radarr et Sonarr (GET)."""
    out = []
    if films:
        k = cle("RADARR_API_KEY")
        for f in get(RADARR, k, "/movie") or []:
            mf = f.get("movieFile") or {}
            if not f.get("hasFile") or not mf.get("path"):
                continue
            vo = ORIGINES.get((f.get("originalLanguage") or {}).get("name"), "und")
            cat, voulue, st_fr = regle("Animation" in (f.get("genres") or []), vo == "jpn", vo)
            t = "%s (%s)" % (f.get("title"), f.get("year"))
            out.append({"genre": "film", "groupe": t, "titre": t, "etiquette": "", "chemin": mf["path"], "taille": mf.get("size"),
                        "date": mf.get("dateAdded"), "categorie": cat, "voulue": voulue, "st_fr": st_fr})
    if series:
        k = cle("SONARR_API_KEY")
        for s in get(SONARR, k, "/series") or []:
            if not (s.get("statistics") or {}).get("episodeFileCount"):
                continue
            vo = ORIGINES.get((s.get("originalLanguage") or {}).get("name"), "und")
            g = s.get("genres") or []
            est_anime = s.get("seriesType") == "anime"
            cat, voulue, st_fr = regle(est_anime or "Animation" in g or "Anime" in g, est_anime or vo == "jpn", vo)
            for ef in get(SONARR, k, "/episodefile?seriesId=%d" % s["id"]) or []:
                if not ef.get("path"):
                    continue
                m = re.search(r"(?i)S(\d{1,4})E(\d{1,4}(?:-?E?\d{1,4})*)", os.path.basename(ef["path"]))
                et = m.group(0).upper() if m else os.path.basename(ef["path"])[:40]
                out.append({"genre": "episode", "groupe": s.get("title"), "titre": "%s %s" % (s.get("title"), et), "etiquette": et,
                            "chemin": ef["path"], "taille": ef.get("size"), "date": ef.get("dateAdded"), "categorie": cat, "voulue": voulue,
                            "st_fr": st_fr})
    return out


def sonder(chemin):
    """ffprobe (en-têtes, priorité basse) -> (json, None) ou (None, erreur)."""
    try:
        r = subprocess.run(FFPROBE + ["-v", "error", "-show_entries", CHAMPS, "-of", "json", chemin], capture_output=True, text=True,
                           timeout=DELAI_SONDE, preexec_fn=lambda: os.nice(19))
    except subprocess.TimeoutExpired:
        return None, "délai dépassé"
    except OSError as e:
        return None, "ffprobe introuvable (%s)" % type(e).__name__
    if r.returncode != 0:
        return None, ("ffprobe code %d : %s" % (r.returncode, (r.stderr or "").strip()[:160])).strip(" :")
    try:
        d = json.loads(r.stdout or "{}")
    except ValueError:
        return None, "sortie de ffprobe illisible"
    if not d.get("streams"):
        return None, "aucune piste lue"
    return {"streams": [{k: s.get(k) for k in ("index", "codec_type", "codec_name", "disposition", "tags")} for s in d["streams"]
                        if s.get("codec_type") in ("audio", "subtitle")]}, None


# ------------------------------------------------------------------------------------------------ cache
def lire_cache():
    try:
        with open(os.path.join(DONNEES, "cache.json"), encoding="utf-8") as f:
            d = json.load(f)
        return d["fichiers"] if isinstance(d, dict) and d.get("version") == VERSION_CACHE and isinstance(d.get("fichiers"), dict) else {}
    except (OSError, ValueError, KeyError):
        return {}


def ecrire(chemin, texte):
    os.makedirs(os.path.dirname(chemin), mode=0o700, exist_ok=True)
    with open(chemin + ".tmp", "w", encoding="utf-8") as f:
        f.write(texte)
    os.replace(chemin + ".tmp", chemin)


def ecrire_cache(cache):
    ecrire(os.path.join(DONNEES, "cache.json"), json.dumps({
        "version": VERSION_CACHE, "format": "Cache de pistes-defaut.py : chemin (vu des conteneurs) -> taille, date (dateAdded de Radarr/Sonarr), "
        "sonde (pistes son et sous-titres lues par ffprobe) ou erreur, lu (secondes Unix). Supprimable sans dommage : tout est relu.",
        "fichiers": cache}, ensure_ascii=False))


def en_cache(cache, e, maintenant):
    """Entrée du cache encore valable pour ce fichier (même taille, même date), sinon None. Une erreur vaut RELIRE_ERREUR_J jours."""
    x = cache.get(e["chemin"])
    if not isinstance(x, dict) or x.get("taille") != e["taille"] or x.get("date") != e["date"]:
        return None
    if x.get("erreur") and maintenant - (x.get("lu") or 0) > RELIRE_ERREUR_J * 86400:
        return None
    return x


# ------------------------------------------------------------------------------------------------ rapport
def collecter(o, maintenant=None, horloge=time.time, sauver=None):
    """-> (rapport, cache). o : options (limite, duree_max, debrid, films, series). sauver : fonction appelée avec le cache en cours
    toutes les SAUVE_TOUS_LES nouvelles lectures (None : rien n'est écrit en route)."""
    maintenant = maintenant or time.time()
    liste = lister(o["films"], o["series"])
    cache = lire_cache()
    try:
        entendues = LE.charger(os.environ.get("PISTES_DEFAUT_ENTENDUES") or None)
    except Exception:
        entendues = {}
    cpt = {"fichiers": len(liste), "films": sum(e["genre"] == "film" for e in liste), "episodes": sum(e["genre"] == "episode" for e in liste),
           "du_cache": 0, "lus": 0, "a_lire": 0, "debrid_non_lus": 0, "illisibles": 0, "hors_perimetre": 0, "lecture_arretee": ""}
    lignes, debut, nouveau, suite = [], horloge(), {}, []
    for e in liste:
        if hors_perimetre(e["chemin"]):
            cpt["hors_perimetre"] += 1; continue
        x = en_cache(cache, e, maintenant)
        if x is None:
            if not o["debrid"] and sur_debrid(e["chemin"]):
                cpt["debrid_non_lus"] += 1; continue
            if cpt["lecture_arretee"] or (o["limite"] and cpt["lus"] >= o["limite"]) or horloge() - debut > o["duree_max"] * 60:
                cpt["a_lire"] += 1; continue
            sonde, err = sonder(e["chemin"])
            x = {"taille": e["taille"], "date": e["date"], "lu": int(maintenant)}
            x.update({"erreur": err} if err else {"sonde": sonde})
            cpt["lus"] += 1
            if sauver and not err and cpt["lus"] % SAUVE_TOUS_LES == 0:
                sauver(dict(cache, **dict(nouveau, **{e["chemin"]: x})))
            suite = suite + [e["chemin"]] if err else []
            if len(suite) >= ERREURS_DE_SUITE:          # panne d'ensemble : ces erreurs ne valent rien, on les oublie et on s'arrête de lire
                cpt["lecture_arretee"] = "%d lectures en erreur de suite (%s)" % (len(suite), err)
                for ch in suite[:-1]:
                    nouveau.pop(ch, None)
                lignes[:] = [l for l in lignes if l["chemin"] not in suite]
                cpt["lus"] -= len(suite); cpt["illisibles"] -= len(suite) - 1; cpt["a_lire"] += len(suite)
                continue
        else:
            cpt["du_cache"] += 1
        nouveau[e["chemin"]] = x
        if x.get("erreur"):
            cpt["illisibles"] += 1
            lignes.append(dict(e, niveau="illisible", constats=[{"quoi": "fichier", "niveau": "illisible", "texte": x["erreur"]}]))
            continue
        p = pistes(x["sonde"], LE.pistes_hautes(entendues, e["chemin"], e["taille"]))
        c = juger(e["voulue"], e["st_fr"], p)
        lignes.append(dict(e, niveau=niveau(c) if e["voulue"] else "non-juge", constats=c))
    # le cache garde aussi les fichiers non revus à ce passage (portée réduite --films / --series, AllDebrid non lu) ; un fichier disparu
    # de Radarr et de Sonarr en sort quand le passage a tout listé
    if not (o["films"] and o["series"]):
        nouveau = dict(cache, **nouveau)
    else:
        listes = {e["chemin"] for e in liste}
        nouveau = dict({k: v for k, v in cache.items() if k in listes}, **nouveau)
    par = {}
    for l in lignes:
        d = par.setdefault(l["categorie"], {})
        d[l["niveau"]] = d.get(l["niveau"], 0) + 1
    rapport = {"date": datetime.datetime.fromtimestamp(maintenant).strftime("%Y-%m-%d %H:%M"), "compteurs": cpt, "par_categorie": par,
               "contredisent": [l for l in lignes if l["niveau"] == "contredit"],
               "sans_drapeau": [l for l in lignes if l["niveau"] == "sans-drapeau"],
               "illisibles": [l for l in lignes if l["niveau"] == "illisible"]}
    return rapport, nouveau


def sans_numeros(t):
    return re.sub(r" \(piste \d+\)", "", t)


def regrouper(lignes, tout=False):
    """Lignes du rapport : un film par ligne ; les épisodes d'une série qui ont le même constat sur une ligne (3 exemples, tous avec --tout)."""
    out, groupes = [], {}
    for l in lignes:
        txt = " ; ".join(x["texte"] for x in l["constats"] if x["niveau"] == l["niveau"])
        if l["genre"] == "film":
            out.append((l["categorie"], l["titre"], "  %s — %s" % (l["titre"], txt)))
        else:
            groupes.setdefault((l["categorie"], l["groupe"], sans_numeros(txt)), []).append(l["etiquette"])
    for (cat, serie, txt), eps in groupes.items():
        eps = sorted(eps)
        montres = eps if tout or len(eps) <= 3 else eps[:3] + ["…"]
        out.append((cat, serie, "  %s — %d épisode(s) (%s) : %s" % (serie, len(eps), ", ".join(montres), txt)))
    return sorted(out)


def texte(r, tout=False):
    c = r["compteurs"]
    L = ["Pistes par défaut : rapport du %s (lecture seule, aucun fichier modifié)" % r["date"],
         "Fichiers : %d (films %d, épisodes %d) ; jugés %d (%d depuis le cache, %d lus à ce passage) ; restent à lire %d ; sur AllDebrid non lus %d ; "
         "illisibles %d ; hors périmètre %d" % (c["fichiers"], c["films"], c["episodes"], c["du_cache"] + c["lus"] - c["illisibles"], c["du_cache"],
                                                 c["lus"], c["a_lire"], c["debrid_non_lus"], c["illisibles"], c["hors_perimetre"]),
         "Par catégorie (conforme / contredit / sans drapeau / langue voulue absente / non jugé) :"]
    for cat in CATEGORIES:
        d = r["par_categorie"].get(cat)
        if d:
            L.append("  %-52s %5d / %5d / %5d / %5d / %5d" % (CATEGORIES[cat], d.get("conforme", 0), d.get("contredit", 0), d.get("sans-drapeau", 0),
                                                              d.get("absente", 0), d.get("non-juge", 0)))
    L.append("")
    L.append("CONTREDISENT la préférence : %d fichier(s)" % len(r["contredisent"]))
    cat_av = None
    for cat, _t, ligne in regrouper(r["contredisent"], tout):
        if cat != cat_av:
            L.append(" [%s]" % CATEGORIES.get(cat, cat)); cat_av = cat
        L.append(ligne)
    L.append("")
    L.append("Sans drapeau là où la préférence en voudrait un : %d fichier(s)%s" % (len(r["sans_drapeau"]), "" if tout or not r["sans_drapeau"] else " (liste : --tout)"))
    if tout:
        cat_av = None
        for cat, _t, ligne in regrouper(r["sans_drapeau"], True):
            if cat != cat_av:
                L.append(" [%s]" % CATEGORIES.get(cat, cat)); cat_av = cat
            L.append(ligne)
    if r["illisibles"]:
        L.append("")
        L.append("Illisibles (relus dans %d jours) : %d" % (RELIRE_ERREUR_J, len(r["illisibles"])))
        for l in r["illisibles"][:20 if not tout else None]:
            L.append("  %s — %s" % (l["titre"], l["constats"][0]["texte"]))
    if c.get("lecture_arretee"):
        L.append("")
        L.append("LECTURE ARRÊTÉE : %s ; ces erreurs ne sont pas gardées, le passage suivant reprendra." % c["lecture_arretee"])
    if c["a_lire"]:
        L.append("")
        L.append("%d fichier(s) pas encore lus (limite de ce passage) : relancer pour continuer, le cache garde ce qui est lu." % c["a_lire"])
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------------------------------------ commande
def principal(a):
    connus = {"--simuler", "--appliquer", "--retour", "--debrid", "--tout", "--films", "--series", "--sans-cache", "--limite", "--duree-max"}
    val = lambda nom, defaut: int(a[a.index(nom) + 1]) if nom in a else defaut
    try:
        o = {"limite": val("--limite", LIMITE_DEFAUT), "duree_max": val("--duree-max", DUREE_MAX_DEFAUT), "debrid": "--debrid" in a,
             "films": "--series" not in a, "series": "--films" not in a}
    except (IndexError, ValueError):
        o = None
    inconnus = [x for i, x in enumerate(a) if x not in connus and not (i and a[i - 1] in ("--limite", "--duree-max"))]
    if o is None or inconnus or len({"--simuler", "--appliquer", "--retour"} & set(a)) > 1 or ("--films" in a and "--series" in a):
        print(__doc__.split("usage :")[1].split("Variables d'essai")[0], file=sys.stderr)
        return 2
    if "--retour" in a:
        d = os.path.realpath(DONNEES)
        if "pistes-defaut" not in os.path.basename(d) or d.startswith("/srv/media/"):
            print("REFUS : %s ne ressemble pas au dossier de ce script" % d, file=sys.stderr); return 2
        shutil.rmtree(d, ignore_errors=True)
        print("supprimé : %s (cache et rapports ; aucun fichier vidéo n'a jamais été touché)" % d)
        return 0
    appliquer, ecrit_cache = "--appliquer" in a, "--sans-cache" not in a
    verrou = None
    if appliquer or ecrit_cache:
        os.makedirs(DONNEES, mode=0o700, exist_ok=True)
        verrou = open(os.path.join(DONNEES, ".verrou"), "w")
        try:
            fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print("un autre passage est en cours", file=sys.stderr); return 2
    r, cache = collecter(o, sauver=ecrire_cache if ecrit_cache else None)
    if ecrit_cache:
        ecrire_cache(cache)
    t = texte(r, "--tout" in a)
    sys.stdout.write(t)
    if appliquer:
        ecrire(os.path.join(DONNEES, "rapport.json"), json.dumps(r, ensure_ascii=False, indent=1))
        ecrire(os.path.join(DONNEES, "rapport.txt"), texte(r, True))
        print("rapport écrit : %s/rapport.txt et rapport.json" % DONNEES)
    else:
        print("[simulation] rapport non écrit (--appliquer pour le garder sous %s)%s" % (DONNEES, "" if ecrit_cache else " ; cache non écrit"))
    return 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
