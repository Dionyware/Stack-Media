#!/usr/bin/env python3
"""bazarr-profil-audio.py : profil de sous-titres Bazarr selon la langue AUDIO (préférence jmorin, 13/12/2026).

Règle :
  - audio contenant une autre langue que le français (VO anglaise, MULTI VF+VO, VO japonaise...) ou inconnue
      -> profil 2 « Francais + forces FR + anglais » (FR, FR forcés, EN : Kodi retombe sur EN si pas de FR) ;
  - seule(s) piste(s) audio françaises
      -> profil 3 « VF seule : forces FR uniquement (auto) » (aucun sous-titre complet, seulement FR forcés).
Production française (23/12/2026, chantier bazarr-etiquettes-20261223 : « forcé seulement s'il a un sens ») : un film OU une série de
langue originale française dont l'audio connu n'est que français (pistes réelles, écoute, ou langue audio de Bazarr) passe en profil 5
« Rien à chercher » : un « FR forcé » n'existe pas pour une œuvre déjà en français, il restait « manquant » et cherché à chaque passage.
Une VF d'une œuvre étrangère reste en profil 3 (forcés FR : passages en langue étrangère). La règle du 22/12 ci-dessous (profil 3)
est ainsi remplacée par le profil 5 ; retour : remettre P_VF dans cible() (ligne « production française »).
Correction du 22/12/2026 (décision de jmorin) : un FILM dont la langue originale (Radarr, originalLanguage) est le français et dont
les pistes réelles connues sont uniquement françaises est en profil 3, même si le champ audio_language de Bazarr est vide ou inconnu
(le film est déjà dans sa langue : chercher des ST FR et EN complets est inutile). Retour : --retour (journal) ou profil 2 à la main.
Source des langues (18/12/2026) : le champ audio_language de Bazarr vient du NOM de la version (MULTi/VFF -> French),
pas des pistes réelles. Les pistes réelles sont lues dans Radarr (movieFile.mediaInfo.audioLanguages) et Sonarr
(episodefile.mediaInfo.audioLanguages, tous épisodes de la série) : une piste réelle dans une autre langue que le
français (eng, jpn...) impose le profil 2. Une piste « und » (non étiquetée, cas des .avi) ne prouve rien : elle est
ignorée et la règle retombe sur audio_language de Bazarr. Les pistes réelles ne font donc jamais passer un titre en
profil 3 à elles seules. Radarr ou Sonarr injoignable : le type concerné est sauté (aucun changement), sans échec.
PROFILS GÉRÉS (relu sur le code le 29/12/2026, controles-episodes-profils-20261229) : GERES = {2, 3, 4, 5, 6, 7}. Un titre dont le profil
actuel est l'un de ces six est recalculé par cible() à CHAQUE passage --appliquer, c'est-à-dire par la minuterie media-bazarr-profils
(10 min après le démarrage, puis toutes les 30 min) : si le profil posé n'est pas celui de la règle, il est remis (au plus MAX_CHANGEMENTS
= 500 changements par passage, chacun noté au journal). Un profil 2 à 7 choisi à la main contre la règle est donc défait au passage suivant.
Ne sont jamais modifiés par les règles : le profil 1, tout autre numéro hors de GERES, et « aucun profil » (sauf --inclure-sans-profil).
SEULE façon de garder un profil contre la règle : une entrée dans config/bazarr-profils-exceptions.json (bloc « EXCEPTIONS » plus bas) ;
un titre en exception n'est jamais recalculé, quel que soit son profil actuel, et seul le profil écrit dans son entrée peut lui être posé
(« profil » : null = ne jamais toucher). Fichier d'exceptions mal formé : le passage ne lit ni n'écrit rien dans Bazarr.
--controler (bloc plus bas) ne fait que lire et signaler : il ne pose, ne remet et ne corrige aucun profil.
Changer de profil ne lance AUCUNE recherche : Bazarr recalcule seulement la liste des manquants ;
la recherche suit son planning normal (toutes les 6 h).

Animés japonais (suites du 23/12/2026, chantier langues-suite-20261223 ; animé = genre Animation ou Anime et langue originale japonaise,
séries Sonarr comme films Radarr) : le « FR forcé » n'existe pas pour un animé, et une VF d'animé ne demande aucun sous-titre :
  - profil 4 « Animé VO : FR, secours EN (sans forcés) » (seuil : FR complet) pour un animé dont l'audio n'est pas que français ;
  - profil 5 « Rien à chercher : ST FR incrustés ou animé en VF » (aucune langue voulue) pour un animé en VF seule (pistes réelles,
    langue audio de Bazarr, ou écoute de l'audit du 22/12 : liste ANIMES_VF, tant qu'aucune piste japonaise n'apparaît) et, sans
    condition, pour les séries à sous-titres FR incrustés dans l'image vues par l'audit (liste ST_INCRUSTES : Bazarr ne peut pas les voir).
Le profil 2 garde le FR forcé, mais seulement quand l'audio connu de Bazarr contient du français (MULTi : passages étrangers d'une VF) ;
ce réglage est dans le profil (Bazarr), pas dans ce script. Profils gérés : voir « PROFILS GÉRÉS » plus haut (2 à 7 ; 1 et « aucun » jamais).

Langue ENTENDUE (chantier bazarr-etiquettes-20261223, 23/12/2026) : beaucoup de pistes sont sans étiquette (.avi) ou mal étiquetées
(VF marquée « eng ») ; l'étape d'écoute (scripts/ecoute-langues.py, minuterie media-ecoute-langues) range la langue réellement
entendue dans un fichier d'état (scripts/langues_entendues.py). Règle de prudence : la langue entendue remplace les étiquettes d'un
fichier seulement si TOUTES ses pistes ont été écoutées avec une confiance HAUTE et que le fichier n'a pas changé (même taille) ;
sinon rien ne change (étiquettes, puis langue audio de Bazarr, comme avant). Un titre passe alors en « VF » (profil 3 ; animé : 5)
sur la foi de l'écoute seulement si tous ses fichiers à pistes inconnues ont été écoutés, qu'au moins un (série : trois, ou tous s'il
y en a moins) l'a été et que rien d'autre que du français n'est entendu ni étiqueté ; une langue étrangère entendue impose la VO.

SÉRIES en VF (chantier bazarr-force-series-20261223, 23/12/2026, décision de jmorin) : le « français forcé » n'est plus réclamé pour une
SÉRIE en VF (il n'existe presque jamais pour une série : 1 047 épisodes le cherchaient en vain à chaque passage) ; il reste voulu
pour les FILMS en VF. Une série non animée dont l'audio est :
  - en VF seule (ce qui donnait le profil 3) -> profil 7 « Série en VF : rien à chercher (sans forcés) » ;
  - en VF + VO (piste française connue, ou langue audio de Bazarr contenant le français, avec une autre langue ; aussi les séries
    à saisons VF et VO mêlées : House, Teen Wolf) -> profil 6
    « Série VF + VO : FR + EN (sans forcés) » (FR complet et EN comme le profil 2, sans le forcé) ;
  - en VO sans français connu -> profil 2 comme avant (le forcé du profil 2 n'y est de toute façon voulu que si l'audio de Bazarr
    contient du français). Animés, ST incrustés et productions françaises : inchangés (profils 4 / 5).
Un forcé déjà présent (intégré ou externe) reste utilisé : changer de profil ne supprime aucun sous-titre.
Retour : remettre P_SERIE_* par P_VF / P_VO dans cible() (lignes « serie »), ou le retour du chantier
(scripts/qualite/bazarr-force-series-20261223/retour.sh).

Option --inclure-sans-profil (réparation ponctuelle du 13/12/2026) : traite aussi les titres SANS profil.
Modes (un seul, obligatoire : sans argument, le script s'arrête sur son usage) : --simuler (n'écrit rien) | --appliquer |
--retour (d'après le journal, dernière ligne de chaque titre hors lignes « exception » : un titre passé en profil 3 est remis en profil 2,
les autres dans leur profil d'avant ; les titres en exception sont laissés). Clé API lue dans secrets/apps.env, jamais affichée.
Journal : /srv/media-stack/sauvegardes/bazarr-profil-audio/journal.tsv
Bazarr injoignable à la lecture des listes (redémarrage ou recréation du conteneur, 19/12 11:52 et 22/12 10:28 ; echecs-unites-20261222) :
un nouvel essai 30 s plus tard, puis passage reporté SANS échec (code 0) ; l'échec (code 1, alerte OnFailure) n'est rendu qu'au
3e passage consécutif sans Bazarr (≈ 1 h avec la minuterie de 30 min). Compteur : sauvegardes/bazarr-profil-audio/injoignable.compte

Mode --controler (controles-episodes-profils-20261229, trou n° 6 de l'audit du 29/12) : LECTURE SEULE, ne change AUCUN profil. Les règles
ci-dessus raisonnent sur la série entière : une seule piste étrangère (ou une écoute douteuse) sur des centaines d'épisodes en VF la laisse
en profil « VO », et tous ses épisodes cherchent alors des sous-titres pour rien ; rien ne le disait. Le contrôle compte, fichier par
fichier (mediaInfo de Sonarr, langue entendue quand elle est sûre), les épisodes en français seul, sans français, et les deux, puis signale :
  - une série dont le profil réclame des sous-titres français complets alors que ses épisodes sont en français seul (« vf-en-profil-vo » :
    tous, à CONTROLE_EXCEPTIONS près ; « surtout-vf » : plus de la moitié ; une série VF + VO en profil 6, choisi exprès pour ce mélange
    le 23/12, n'est pas signalée : elle est seulement listée « mélange voulu » dans le rapport) ;
  - l'inverse : une série dont le profil ne réclame aucun sous-titre complet alors que des épisodes n'ont pas de piste française
    (« vo-en-profil-vf » ; les séries à sous-titres incrustés de ST_INCRUSTES sont hors contrôle : c'est voulu).
Ce que réclame un profil est lu dans Bazarr (GET /api/system/languages/profiles), pas dans les numéros ci-dessus. Pour chaque série signalée,
un échantillon de fichiers (CONTROLE_ECHANTILLON, jamais un lien du débrideur) est relu par `docker exec -i media-bazarr ffprobe` :
étiquettes d'accord (« confirmé »), contraires (« contredit » : la série sort du compte et passe en « douteux »), ou absentes.
Options : --json (dernière ligne = résumé JSON, lu par controle-nuit.py), --ecrire (rapport /var/lib/media-controle/profils-audio.json et
.md ; sans elle rien n'est écrit), --sans-ffprobe. Code de retour : 0 contrôle fait ; 1 Bazarr ou Sonarr injoignable.
Essais : scripts/tests/bazarr-profil-controle-test.py (faux Bazarr, faux Sonarr, faux ffprobe).

EXCEPTIONS décidées par le propriétaire (controles-episodes-profils-20261229) : config/bazarr-profils-exceptions.json (variable
BAZARR_PROFILS_EXCEPTIONS pour un autre chemin), écrit à la main, suivi par git mais HORS de la copie publique (titres réels : retiré de
liste_blanche() dans scripts/publier-github.sh). Forme : {"_lisezmoi": "...", "exceptions": [ ... ]} (une liste nue est aussi lue), une entrée
par titre : {"type": "film" | "serie", "id": radarrId | sonarrSeriesId, "titre": "...", "profil": numéro voulu ou null (= ne jamais
toucher), "raison": "...", "decide_le": "AAAA-MM-JJ", "par": "le propriétaire"}. « type », « id », « profil » et « raison » sont obligatoires.
  - --appliquer / --simuler : un titre en exception n'est JAMAIS changé par les règles ci-dessus, quel que soit son profil actuel (même 1 ou
    « aucun ») ; seule écriture possible : vers le profil de l'exception s'il en a un, qu'il n'est pas déjà posé et qu'il existe dans Bazarr.
    Journal : motif « exception (raison) » (changement fait), ou « exception (raison) : laissé » une fois par état (titre gardé tel quel).
  - --retour : un titre en exception n'est pas remis ; les lignes « exception » du journal ne sont jamais rejouées.
  - --controler : les titres en exception sont listés « décision du propriétaire », hors du compte et jamais relus par ffprobe.
  - fichier absent ou vide : rien ne change par rapport à avant. Fichier MAL FORMÉ (JSON invalide, entrée incomplète, doublon) : le passage
    s'arrête SANS AUCUN changement, message sur la sortie d'erreur (journal de l'unité), code 0 (pas d'alerte toutes les 30 min) ; le contrôle
    de la nuit le dit « à voir » (--controler --json : champ « alerte »). Jamais de passage « sans exceptions » sur un fichier illisible.
Les sous-titres déjà présents ne comptent nulle part : le profil voulu ne dépend que de la langue AUDIO (un film en profil 3 qui a aussi
un .fr.srt complet reste en profil 3 et n'est signalé par aucun mode).
Essais : scripts/tests/bazarr-profil-vf-test.py (partie 2, faux Bazarr) et bazarr-profil-controle-test.py (partie 4).
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
import langues_entendues as LE  # noqa: E402

PILE = "/srv/media-stack"
URL = "http://10.0.0.10:6767"
RADARR = "http://127.0.0.1:7878/api/v3"
SONARR = "http://127.0.0.1:8989/api/v3"
FR = {"fre", "fra", "fr", "french"}
NEUTRES = {"", "und", "unknown"}
P_VO, P_VF, P_ANIME, P_RIEN = 2, 3, 4, 5
P_SERIE_MULTI, P_SERIE_VF = 6, 7   # séries en VF + VO / en VF seule : sans « FR forcé » (chantier bazarr-force-series-20261223)
GERES = {P_VO, P_VF, P_ANIME, P_RIEN, P_SERIE_MULTI, P_SERIE_VF}
# Séries Sonarr (id) : sous-titres FR incrustés dans l'image (audit du 22/12, vérifié à l'image) -> profil 5 sans condition.
ST_INCRUSTES = {76: "Dragon Ball Super (S05 VOSTFR incrustés ; S01-S04 en VF)", 97: "The Seven Deadly Sins (S03 VOSTFR incrustés)",
                21: "Prison School (S01 VOSTFR incrustés)", 85: "Super Dragon Ball Heroes (VOSTFR incrustés)"}
# Séries Sonarr (id) : animés en VF seule à l'écoute (audit du 22/12 ; pistes non étiquetées) -> profil 5 tant qu'aucune piste réelle
# non française n'apparaît (un remplacement par une VF + VO les fera passer d'eux-mêmes en profil 4).
ANIMES_VF = {96: "Naruto", 75: "Dragon Ball Z", 32: "Pokémon", 30: "Captain Tsubasa", 87: "The Adventures of Tom Sawyer"}
JOURNAL_DIR = f"{PILE}/sauvegardes/bazarr-profil-audio"
JOURNAL = f"{JOURNAL_DIR}/journal.tsv"
MAX_CHANGEMENTS = 500  # garde-fou par passage


EXCEPTIONS = os.environ.get("BAZARR_PROFILS_EXCEPTIONS", f"{PILE}/config/bazarr-profils-exceptions.json")


class ExceptionsIllisibles(Exception):
    """Fichier d'exceptions présent mais mal formé : le message ne reprend jamais le contenu du fichier."""


def charger_exceptions(chemin=None):
    """-> {(type, id): entrée} des décisions du propriétaire ; {} si le fichier est absent ou vide. Lève ExceptionsIllisibles s'il est mal formé
    (tout ou rien : une seule entrée douteuse rend le fichier illisible, pour ne jamais « oublier » une exception en silence)."""
    try:
        with open(chemin or EXCEPTIONS, encoding="utf-8") as f:
            texte = f.read()
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as e:
        raise ExceptionsIllisibles(f"lecture impossible ({type(e).__name__})")
    if not texte.strip():
        return {}
    try:
        d = json.loads(texte)
    except ValueError:
        raise ExceptionsIllisibles("JSON invalide")
    if isinstance(d, dict):
        if [c for c in d if c != "exceptions" and not str(c).startswith("_")]:
            raise ExceptionsIllisibles("clé inconnue à la racine (attendu : « exceptions », clés « _… » libres)")
        d = d.get("exceptions", [])
    if not isinstance(d, list):
        raise ExceptionsIllisibles("une liste d'exceptions est attendue")
    out = {}
    for n, e in enumerate(d, 1):
        if not isinstance(e, dict):
            raise ExceptionsIllisibles(f"entrée n° {n} : objet attendu")
        t, i = e.get("type"), e.get("id")
        if t not in ("film", "serie"):
            raise ExceptionsIllisibles(f"entrée n° {n} : « type » doit être « film » ou « serie »")
        if type(i) is not int or i <= 0:
            raise ExceptionsIllisibles(f"entrée n° {n} : « id » doit être un entier positif")
        if "profil" not in e or not (e["profil"] is None or (type(e["profil"]) is int and e["profil"] > 0)):
            raise ExceptionsIllisibles(f"entrée n° {n} : « profil » doit être un numéro de profil ou null")
        if not isinstance(e.get("raison"), str) or not e["raison"].strip():
            raise ExceptionsIllisibles(f"entrée n° {n} : « raison » manquante")
        if any(not isinstance(e.get(c, ""), str) for c in ("titre", "decide_le", "par")):
            raise ExceptionsIllisibles(f"entrée n° {n} : « titre », « decide_le » et « par » sont des textes")
        if (t, i) in out:
            raise ExceptionsIllisibles(f"entrée n° {n} : doublon ({t} {i})")
        out[(t, i)] = e
    return out


def motif_exception(e):
    """« exception (raison) » sur une ligne, sans tabulation (journal .tsv)."""
    return "exception (%s)" % re.sub(r"\s+", " ", e["raison"]).strip()[:160]


def dernieres_lignes_journal():
    """(type, id) -> colonnes de sa dernière ligne du journal ; {} si le journal manque."""
    out = {}
    try:
        with open(JOURNAL, encoding="utf-8") as f:
            for l in f:
                c = l.rstrip("\n").split("\t")
                if len(c) >= 6:
                    out[(c[1], c[2])] = c
    except OSError:
        pass
    return out


def cle(nom="BAZARR_API_KEY"):
    with open(f"{PILE}/secrets/apps.env", encoding="utf-8") as f:
        for ligne in f:
            if ligne.startswith(nom + "="):
                return ligne.split("=", 1)[1].strip()
    sys.exit(f"ERREUR : {nom} absent de secrets/apps.env")


def arr(base, k, chemin):
    req = urllib.request.Request(base + chemin, headers={"X-Api-Key": k})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


def pistes(audio_languages):
    """« eng/eng/fre » -> {"eng", "fr"} ; les pistes non étiquetées (und) sont ignorées."""
    s = set()
    for x in (audio_languages or "").split("/"):
        x = x.strip().lower()
        if x in NEUTRES:
            continue
        s.add("fr" if x in FR else x)
    return s


def effectives(audio_languages, entendues):
    """Langues d'un fichier : celles entendues (confiance haute sur toutes les pistes) si connues, sinon les étiquettes (pistes())."""
    if entendues is None:
        return pistes(audio_languages)
    return {"fr" if x == "fre" else x for x in entendues}


def inconnu(audio_languages):
    """Vrai si une piste du fichier est sans étiquette (ou s'il n'y a aucune étiquette)."""
    toks = [x.strip().lower() for x in (audio_languages or "").split("/")]
    return not audio_languages or any(x in NEUTRES for x in toks)


def bilan_fichiers(fichiers, etat):
    """fichiers : [(chemin, taille, audioLanguages)] -> (langues réelles, vf_entendue).
    vf_entendue : seul le français est entendu ou étiqueté, assez de fichiers écoutés (3, ou tous s'il y en a moins), et aucun
    fichier à piste inconnue n'est resté sans écoute de confiance haute (règle de prudence du 23/12)."""
    reelles, ecoutes, inconnus_restants = set(), 0, 0
    for chemin, taille, langues in fichiers:
        ent = LE.langues_fichier(etat, chemin, taille) if etat else None
        if ent is not None:
            ecoutes += 1
        elif inconnu(langues):
            inconnus_restants += 1
        reelles |= effectives(langues, ent)
    vf = bool(fichiers) and reelles == {"fr"} and inconnus_restants == 0 and ecoutes >= min(3, len(fichiers))
    return reelles, vf


def est_anime_ja(t):
    """Animé japonais (même règle que scripts/qualite/ameliorer.py) : genre Animation ou Anime et langue originale japonaise."""
    g = {x.lower() for x in t.get("genres") or []}
    return bool(g & {"animation", "anime"}) and ((t.get("originalLanguage") or {}).get("name") or "").lower() == "japanese"


def vf_etiquetee(reelles, langues):
    """profil-vf-20261228 : TOUTES les pistes du film sont étiquetées français (aucune sans étiquette) et rien d'autre n'y est entendu.
    Radarr note « Unknown » pour ces fichiers (Shaun le mouton, Robinson Crusoé...) et Bazarr n'a alors aucune langue audio : sans cette
    règle ils réclamaient un ST FR complet. Vérifié à l'écoute le 28/12 : 34 films écoutés sur 34 contiennent bien du français."""
    return reelles == {"fr"} and not inconnu(langues)


def pistes_films(etat=None):
    """(radarrId -> (pistes réelles connues, vf_entendue), films de langue originale française, animés japonais) ;
    None si Radarr est injoignable. Les pistes réelles tiennent compte de la langue entendue (bilan_fichiers)."""
    try:
        films = arr(RADARR, cle("RADARR_API_KEY"), "/movie")
    except (OSError, ValueError) as e:
        print(f"Radarr injoignable ({type(e).__name__}) : films sautés")
        return None
    out = {}
    for m in films:
        f = m.get("movieFile") or {}
        langues = (f.get("mediaInfo") or {}).get("audioLanguages")
        reelles, vf = bilan_fichiers([(f.get("path"), f.get("size"), langues)], etat) if f.get("path") else (pistes(langues), False)
        out[m["id"]] = (reelles, vf or vf_etiquetee(reelles, langues))
    return out, \
           {m["id"] for m in films if ((m.get("originalLanguage") or {}).get("name") or "").lower() == "french"}, \
           {m["id"] for m in films if est_anime_ja(m)}


def animes_series(k):
    """(ids Sonarr des séries animées japonaises, ids des séries de langue originale française) ; None si Sonarr ne répond pas
    (règles animé et production française alors non appliquées : rien ne change)."""
    try:
        series = arr(SONARR, k, "/series")
        return {s["id"] for s in series if est_anime_ja(s)}, \
               {s["id"] for s in series if ((s.get("originalLanguage") or {}).get("name") or "").lower() == "french"}
    except (OSError, ValueError, TypeError):
        return None


def pistes_serie(k, sid, etat=None):
    """(pistes réelles de tous les épisodes, vf_entendue) d'une série ; None si Sonarr ne répond pas."""
    try:
        return bilan_fichiers([(e.get("path"), e.get("size"), (e.get("mediaInfo") or {}).get("audioLanguages"))
                               for e in arr(SONARR, k, f"/episodefile?seriesId={int(sid)}")], etat)
    except (OSError, ValueError, TypeError):
        return None


def api(k, chemin, data=None):
    req = urllib.request.Request(URL + chemin, headers={"X-API-KEY": k})
    if data is not None:
        req.data = urllib.parse.urlencode(data, doseq=True).encode()
        req.method = "POST"
    with urllib.request.urlopen(req, timeout=60) as r:
        corps = r.read()
        return json.loads(corps) if corps.strip() else None


COMPTE = f"{JOURNAL_DIR}/injoignable.compte"
SEUIL_INJOIGNABLE = 3   # passages consécutifs sans Bazarr avant de rendre un échec


def lire_bazarr(k, chemin, pause=30):
    """GET d'une liste Bazarr avec un nouvel essai ; None si Bazarr reste injoignable (connexion refusée, délai, 5xx)."""
    for essai in (1, 2):
        try:
            return api(k, chemin)
        except (OSError, ValueError) as e:   # URLError, HTTPError, TimeoutError, ConnectionError sont des OSError
            if isinstance(e, urllib.error.HTTPError) and e.code < 500:
                raise   # 401, 404… : configuration, pas une indisponibilité passagère
            cause = f"{type(e).__name__} {getattr(e, 'code', '') or getattr(e, 'reason', '') or ''}".strip()
            if essai == 1:
                print(f"Bazarr ne répond pas ({cause}) : nouvel essai dans {pause} s", flush=True)
                time.sleep(pause)
    print(f"Bazarr injoignable ({cause})")
    return None


def compte_injoignable(remettre=False):
    """Incrémente (ou remet à zéro) le nombre de passages consécutifs sans Bazarr ; renvoie la nouvelle valeur."""
    try:
        n = int(open(COMPTE).read().strip() or 0)
    except (OSError, ValueError):
        n = 0
    n = 0 if remettre else n + 1
    try:
        if remettre and not os.path.exists(COMPTE):
            return 0
        os.makedirs(JOURNAL_DIR, mode=0o700, exist_ok=True)
        with open(COMPTE, "w") as f:
            f.write(f"{n}\n")
    except OSError:
        pass
    return n


def langs_fr(audio):
    return {a.get("code2") for a in (audio or []) if a.get("code2")} == {"fr"}


def cible(audio, reelles=None, original_fr=False, anime=False, incruste=False, anime_vf=False, vf_entendue=False, serie=False):
    """Profil voulu. serie=True : une série en VF (seule ou + VO) ne réclame plus le « FR forcé » (profils 7 / 6, 23/12/2026)."""
    if incruste:
        return P_RIEN  # sous-titres FR incrustés dans l'image : rien à chercher (liste ST_INCRUSTES)
    if anime:
        langs = {a.get("code2") for a in (audio or []) if a.get("code2")}
        if reelles and reelles - {"fr"}:
            return P_ANIME  # piste réelle japonaise (ou autre) : FR complet voulu, secours EN, pas de forcés
        if anime_vf or vf_entendue or reelles == {"fr"} or langs == {"fr"}:
            return P_RIEN  # animé en VF seule : aucun sous-titre à chercher
        return P_ANIME
    langs = {a.get("code2") for a in (audio or []) if a.get("code2")}
    if reelles and reelles - {"fr"}:
        if serie and ("fr" in reelles or "fr" in langs):
            # série VF + VO (piste française réelle, ou épisodes français selon Bazarr à côté de pistes VO : saisons VF et VO
            # mêlées, Teen Wolf) : FR complet + EN, sans forcé (23/12/2026, avant : profil 2)
            return P_SERIE_MULTI
        return P_VO  # une vraie piste non française (eng, jpn...) : VO
    if original_fr and (reelles == {"fr"} or vf_entendue or langs_fr(audio)):
        return P_RIEN  # production française en français : ni ST complet ni « FR forcés » (sans objet) ; 23/12/2026, avant : profil 3
    if vf_entendue:
        # VF entendue à l'écoute (confiance haute, tous les fichiers à pistes inconnues écoutés ; 23/12/2026)
        return P_SERIE_VF if serie else P_VF
    if langs == {"fr"}:
        return P_SERIE_VF if serie else P_VF  # série en VF seule : rien à chercher (23/12/2026, avant : profil 3 « forcés seulement »)
    if serie and ("fr" in langs or reelles == {"fr"}):
        return P_SERIE_MULTI  # série MULTi selon Bazarr (ou piste FR connue, autres pistes sans étiquette) : sans forcé
    return P_VO


def journaliser(lignes):
    os.makedirs(JOURNAL_DIR, mode=0o700, exist_ok=True)
    with open(JOURNAL, "a", encoding="utf-8") as f:
        for l in lignes:
            f.write("\t".join(str(x) for x in l) + "\n")
    os.chmod(JOURNAL, 0o600)


# ---------------------------------------------------------------- --controler : lecture seule (controles-episodes-profils-20261229)
RAPPORT_DIR = os.environ.get("PROFILS_SORTIE", "/var/lib/media-controle")
CONTROLE_EXCEPTIONS = (3, 0.03)   # « tous les épisodes » : au plus 3 fichiers contraires ET au plus 3 % (une écoute peut se tromper)
CONTROLE_ECHANTILLON = 3          # fichiers relus par ffprobe pour une série signalée
CONTROLE_SERIES_SONDEES = 12      # au plus tant de séries relues par ffprobe à chaque passage
# chemins vus des conteneurs -> hôte : sert seulement à écarter les liens du débrideur (jamais lus : pas de requête au débrideur)
CHEMINS_HOTE = (("/data/trident/series/", "/srv/media/trident/Séries/"), ("/data/library/", "/srv/media/library/"))
DEBRID_HOTE, DEBRID_CONTENEUR = "/srv/media/debrid/", "/mnt/debrid/"
GENRES = {"vf-en-profil-vo": "en français seul, profil qui cherche des sous-titres",
          "surtout-vf": "surtout en français seul, profil qui cherche des sous-titres",
          "vo-en-profil-vf": "épisodes sans piste française, profil qui ne cherche rien"}


def classe_fichier(langues, entendues):
    """« fr » (français seul), « vo » (aucun français), « multi » (français et autre) ou « inconnu » (piste sans étiquette non écoutée)."""
    if entendues is None and inconnu(langues):
        return "inconnu"
    l = effectives(langues, entendues)
    if not l:
        return "inconnu"
    return "fr" if l == {"fr"} else ("multi" if "fr" in l else "vo")


def veut_complet(profil):
    """Vrai si le profil Bazarr réclame au moins un sous-titre complet (une langue non « forcée »)."""
    return any(str(i.get("forced")).lower() != "true" for i in (profil or {}).get("items") or [] if isinstance(i, dict))


def peu(n, total):
    """n fichiers contraires sur total : dans la tolérance CONTROLE_EXCEPTIONS."""
    return n <= CONTROLE_EXCEPTIONS[0] and n <= CONTROLE_EXCEPTIONS[1] * total


def juger_serie(veut, c):
    """veut : le profil réclame des ST complets ; c : comptes {"fr", "vo", "multi", "inconnu"}. -> genre signalé ou None."""
    connus = c["fr"] + c["vo"] + c["multi"]
    if not connus:
        return None
    if veut:
        autres = c["vo"] + c["multi"]
        if c["fr"] and (autres == 0 or peu(autres, connus)):
            return "vf-en-profil-vo"
        if c["fr"] * 2 > connus:
            return "surtout-vf"
        return None
    if c["vo"] and not peu(c["vo"], connus):
        return "vo-en-profil-vf"
    return None


def sondable(chemin):
    """Vrai si le fichier (chemin vu des conteneurs) est local : jamais un lien vers le montage du débrideur."""
    if not chemin or chemin.startswith(DEBRID_CONTENEUR):
        return False
    for cont, hote in CHEMINS_HOTE:
        if chemin.startswith(cont):
            reel = os.path.realpath(hote + chemin[len(cont):])
            return os.path.isfile(reel) and not (reel + "/").startswith(DEBRID_HOTE)
    return False


def ffprobe_bazarr(chemin):
    """Étiquettes de langue des pistes audio, lues par ffprobe DANS le conteneur Bazarr (lecture seule) ; None si la sonde échoue."""
    try:
        o = subprocess.run(["docker", "exec", "-i", "media-bazarr", "ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
                            "stream=index:stream_tags=language", "-of", "json", chemin],
                           capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
        if o.returncode != 0:
            return None
        return [str((s.get("tags") or {}).get("language") or "und") for s in json.loads(o.stdout).get("streams") or []]
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def echantillon(fichiers, classe):
    """Fichiers à relire : un dont Sonarr connaît les étiquettes, puis le premier et le dernier sans étiquette (ordre des chemins)."""
    lot = sorted((f for f in fichiers if f["classe"] == classe and f["chemin"]), key=lambda f: f["chemin"])
    sans = [f for f in lot if inconnu(f["langues"])]
    choix = [f for f in lot if not inconnu(f["langues"])][:1] + sans[:1] + sans[-1:] + lot
    vus, out = set(), []
    for f in choix:
        if f["chemin"] not in vus:
            vus.add(f["chemin"])
            out.append(f)
    return out


def sonder_serie(fichiers, genre, sonder, local=None):
    """-> (verdict, [(fichier, étiquettes)]) ; verdict : confirmé | contredit | sans étiquette | non relu."""
    classe = "vo" if genre == "vo-en-profil-vf" else "fr"
    lus = []
    for f in echantillon(fichiers, classe):
        if len(lus) >= CONTROLE_ECHANTILLON:
            break
        if not (local or sondable)(f["chemin"]):
            continue
        tags = sonder(f["chemin"])
        if tags is not None:
            lus.append((os.path.basename(f["chemin"]), tags))
    if not lus:
        return "non relu", lus
    etiquetees = [pistes("/".join(t)) for _, t in lus]
    if classe == "fr":
        contredit = any(l - {"fr"} for l in etiquetees)
    else:
        contredit = any("fr" in l for l in etiquetees)
    if contredit:
        return "contredit", lus
    return ("confirmé" if any(etiquetees) else "sans étiquette"), lus


def controler_profils(k, sk, etat, sonder=None, local=None, exceptions=None):
    """Contrôle en lecture seule (GET). sonder : fonction chemin -> étiquettes (ffprobe_bazarr), None = aucune relecture.
    exceptions : charger_exceptions() ; ces titres vont dans « decisions » (décision du propriétaire), hors compte, jamais relus par ffprobe.
    -> résumé (dict). Lève OSError / ValueError si Bazarr ou Sonarr ne répond pas."""
    profils = {p.get("profileId"): p for p in api(k, "/api/system/languages/profiles") or [] if isinstance(p, dict)}
    series = (api(k, "/api/series") or {}).get("data") or []
    signales, douteux, voulues, vues, sondees = [], [], [], 0, 0
    exceptions = exceptions or {}
    decisions, series_vues = [], set()

    def decision(t, i, e, titre=None, pid=None, genre=None, comptes=None, absent=False):
        decisions.append({"type": t, "id": i, "titre": titre or e.get("titre") or "?", "profil": pid,
                          "profil_nom": (profils.get(pid) or {}).get("name") or "", "profil_decide": e["profil"], "raison": e["raison"],
                          "decide_le": e.get("decide_le") or "", "par": e.get("par") or "", "genre": genre, "comptes": comptes,
                          "absent": absent, "a_poser": bool(t == "serie" and not absent and e["profil"] is not None and e["profil"] != pid)})

    for it in sorted(series, key=lambda x: x.get("sonarrSeriesId") or 0):
        sid, pid = it.get("sonarrSeriesId"), it.get("profileId")
        ex = exceptions.get(("serie", sid))
        if ex is not None:
            series_vues.add(sid)
        if sid is None or pid not in profils or sid in ST_INCRUSTES:
            if ex is not None:
                decision("serie", sid, ex, it.get("title"), pid)
            continue
        fichiers = [{"chemin": e.get("path"), "langues": (e.get("mediaInfo") or {}).get("audioLanguages"),
                     "classe": classe_fichier((e.get("mediaInfo") or {}).get("audioLanguages"),
                                              LE.langues_fichier(etat, e.get("path"), e.get("size")) if etat else None)}
                    for e in arr(SONARR, sk, f"/episodefile?seriesId={int(sid)}")]
        if not fichiers:
            if ex is not None:
                decision("serie", sid, ex, it.get("title"), pid)
            continue
        vues += 1
        c = {x: sum(1 for f in fichiers if f["classe"] == x) for x in ("fr", "vo", "multi", "inconnu")}
        genre = juger_serie(veut_complet(profils[pid]), c)
        if ex is not None:
            decision("serie", sid, ex, it.get("title"), pid, genre, c)   # décision du propriétaire : hors compte, même si le constat existe
            continue
        if not genre:
            continue
        ligne = {"genre": genre, "serie": it.get("title") or "?", "serie_id": sid, "profil": pid, "profil_nom": profils[pid].get("name") or "",
                 "fichiers": len(fichiers), "comptes": c, "ffprobe": "non relu", "echantillon": []}
        if genre == "surtout-vf" and pid == P_SERIE_MULTI:
            voulues.append(ligne)   # série VF + VO dans le profil fait pour elle (décision du 23/12) : information seulement
            continue
        if sonder and sondees < CONTROLE_SERIES_SONDEES:
            sondees += 1
            verdict, lus = sonder_serie(fichiers, genre, sonder, local)
            ligne["ffprobe"], ligne["echantillon"] = verdict, [{"fichier": n, "pistes": t} for n, t in lus]
        (douteux if ligne["ffprobe"] == "contredit" else signales).append(ligne)
    for (t, i), e in sorted(exceptions.items()):
        if t == "film":
            decision("film", i, e)   # le contrôle ne lit que les séries : les films en exception sont listés d'après le fichier
        elif i not in series_vues:
            decision("serie", i, e, absent=True)
    return {"quand": int(time.time()), "quand_fr": time.strftime("%d/%m/%Y %H:%M"), "series": vues, "signales": signales, "douteux": douteux,
            "voulues": voulues, "decisions": decisions}


def _part(l):
    c = l["comptes"]
    return "%d/%d" % (c["vo"] if l["genre"] == "vo-en-profil-vf" else c["fr"], l["fichiers"])


def phrase_profils(res):
    """Une ligne pour le contrôle de la nuit."""
    return (("fichier d'exceptions illisible (%s) : le passage de 30 min ne change plus aucun profil ; " % res["alerte"]) if res.get("alerte") else "") \
        + _phrase_profils(res) + ((" ; %d décision(s) du propriétaire hors compte" % len(res["decisions"])) if res.get("decisions") else "")


def _phrase_profils(res):
    s = res["signales"]
    if not s:
        return "%d séries, profils d'accord avec la langue des épisodes%s" % (
            res["series"], " (%d douteuse(s), voir le rapport)" % len(res["douteux"]) if res["douteux"] else "")
    vf = [l for l in s if l["genre"] != "vo-en-profil-vf"]
    vo = [l for l in s if l["genre"] == "vo-en-profil-vf"]
    bouts = (["%d série(s) en VF dont le profil cherche des sous-titres" % len(vf)] if vf else []) + \
            (["%d série(s) en VO dont le profil ne cherche rien" % len(vo)] if vo else [])
    noms = ["%s (%s en VF)" % (l["serie"][:24], _part(l)) for l in vf[:2]] + ["%s (%s sans français)" % (l["serie"][:24], _part(l)) for l in vo[:1]]
    return "%s ; rapport : %s/profils-audio.md ; séries : %s%s" % (" et ".join(bouts), RAPPORT_DIR, ", ".join(noms), " …" if len(s) > len(noms) else "")


def markdown_profils(res):
    l = ["# Profils de sous-titres Bazarr contre la langue réelle des épisodes", "",
         "Relevé du %s, %d séries. Lecture seule : aucun profil n'est changé ici (Bazarr, Séries, modifier le profil de la série)." % (
             res["quand_fr"], res["series"]), ""]
    if not res["signales"] and not res["douteux"]:
        l += ["Rien à signaler.", ""]
    for titre, lot in (("Signalées", res["signales"]), ("Douteuses (ffprobe contredit Sonarr ou l'écoute : hors compte)", res["douteux"]),
                       ("Mélange voulu : séries VF + VO en profil « VF + VO » (information, hors compte)", res.get("voulues") or [])):
        if not lot:
            continue
        l += ["## %s (%d)" % (titre, len(lot)), "",
              "| Série | Profil | Constat | Français seul | Sans français | Les deux | Inconnu | ffprobe (échantillon) |", "|---|---|---|---|---|---|---|---|"]
        for x in lot:
            c = x["comptes"]
            ech = " ; ".join("%s" % "/".join(e["pistes"]) for e in x["echantillon"]) or "—"
            l.append("| %s | %s « %s » | %s | %d | %d | %d | %d | %s : %s |" % (
                x["serie"].replace("|", "/"), x["profil"], x["profil_nom"].replace("|", "/"), GENRES[x["genre"]], c["fr"], c["vo"], c["multi"],
                c["inconnu"], x["ffprobe"], ech))
        l.append("")
    dec = res.get("decisions") or []
    if res.get("alerte"):
        l += ["**Fichier d'exceptions illisible (%s)** : aucune exception n'est connue de ce relevé, et le passage de 30 min ne change plus aucun"
              % res["alerte"], "profil tant que config/bazarr-profils-exceptions.json n'est pas corrigé.", ""]
    if dec:
        l += ["## Décision du propriétaire : exceptions (%d, hors compte)" % len(dec), "",
              "| Type | Titre | Profil actuel | Profil décidé | Raison | Décidé le | Constat |", "|---|---|---|---|---|---|---|"]
        for x in dec:
            actuel = "absent de Bazarr" if x["absent"] else ("—" if x["type"] == "film" else "%s « %s »" % (x["profil"], x["profil_nom"].replace("|", "/")))
            voulu = "ne jamais toucher" if x["profil_decide"] is None else "%s%s" % (x["profil_decide"], " (à poser au prochain passage)" if x["a_poser"] else "")
            l.append("| %s | %s (%s) | %s | %s | %s | %s | %s |" % (
                "film" if x["type"] == "film" else "série", x["titre"].replace("|", "/"), x["id"], actuel, voulu, x["raison"].replace("|", "/"),
                x["decide_le"] or "—", GENRES.get(x["genre"], "—")))
        l.append("")
    l += ["« Surtout en français seul » : la série mêle des épisodes en VF et en VO ; le profil vaut pour toute la série, à choisir en",
          "connaissance de cause (les épisodes en VO perdraient leur recherche de sous-titres avec un profil « rien à chercher »).", ""]
    return "\n".join(l) + "\n"


def mode_controler(options):
    en_json = "--json" in options
    alerte = None
    try:
        exceptions = charger_exceptions()
    except ExceptionsIllisibles as e:
        exceptions, alerte = {}, str(e)
        print(f"fichier d'exceptions illisible ({alerte}) : {EXCEPTIONS}", file=sys.stderr)
    try:
        res = controler_profils(cle(), cle("SONARR_API_KEY"), LE.charger(), None if "--sans-ffprobe" in options else ffprobe_bazarr,
                                exceptions=exceptions)
        if alerte:
            res["alerte"] = alerte
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
        print(f"Bazarr ou Sonarr injoignable ({type(e).__name__}) : contrôle non fait")
        if en_json:
            print(json.dumps({"erreur": type(e).__name__}))
        return 1
    for x in res["signales"] + res["douteux"]:
        c = x["comptes"]
        print(f"  {x['genre']:<16} série {x['serie_id']} « {x['serie']} » profil {x['profil']} : fr seul {c['fr']}, sans fr {c['vo']}, "
              f"les deux {c['multi']}, inconnu {c['inconnu']} ; ffprobe : {x['ffprobe']}")
    for x in res["decisions"]:
        print(f"  décision du propriétaire    {x['type']} {x['id']} « {x['titre']} » : "
              + ("ne jamais toucher" if x["profil_decide"] is None else f"profil {x['profil_decide']}") + f" ; {motif_exception(x)}"
              + (" ; absent de Bazarr" if x["absent"] else ""))
    print(phrase_profils(res))
    if "--ecrire" in options:
        os.makedirs(RAPPORT_DIR, exist_ok=True)
        for nom, texte in (("profils-audio.json", json.dumps(res, ensure_ascii=False, indent=1)), ("profils-audio.md", markdown_profils(res))):
            with open(os.path.join(RAPPORT_DIR, nom + ".tmp"), "w", encoding="utf-8") as f:
                f.write(texte)
            os.replace(os.path.join(RAPPORT_DIR, nom + ".tmp"), os.path.join(RAPPORT_DIR, nom))
        print(f"rapport : {RAPPORT_DIR}/profils-audio.md")
    else:
        print("(rien écrit, aucun profil changé)")
    if en_json:
        print(json.dumps(dict({"signales": len(res["signales"]), "douteux": len(res["douteux"]), "voulues": len(res["voulues"]),
                               "decisions": len(res["decisions"]), "phrase": phrase_profils(res)},
                              **({"alerte": "exceptions illisibles"} if alerte else {})), ensure_ascii=False))
    return 0


def main():
    modes = {"--simuler", "--appliquer", "--retour"}
    args = sys.argv[1:]
    if args[:1] == ["--controler"]:
        if set(args[1:]) - {"--json", "--ecrire", "--sans-ffprobe"}:
            sys.exit("usage : bazarr-profil-audio.py --controler [--json] [--ecrire] [--sans-ffprobe]")
        sys.exit(mode_controler(args[1:]))
    sans_profil = "--inclure-sans-profil" in args
    args = [a for a in args if a != "--inclure-sans-profil"]
    if len(args) != 1 or args[0] not in modes:
        sys.exit("usage : bazarr-profil-audio.py --simuler | --appliquer | --retour [--inclure-sans-profil]")
    mode = args[0]
    try:
        exceptions = charger_exceptions()
    except ExceptionsIllisibles as e:
        # jamais de passage « sans exceptions » sur un fichier illisible : rien n'est lu ni écrit dans Bazarr
        print(f"fichier d'exceptions illisible ({e}) : {EXCEPTIONS} ; passage SANS AUCUN changement, à corriger", file=sys.stderr)
        print("passage sans changement (fichier d'exceptions illisible)")
        return
    k = cle()
    types = (("film", "/api/movies", "radarrId", "radarrid"),
             ("serie", "/api/series", "sonarrSeriesId", "seriesid"))
    horo = time.strftime("%Y-%m-%d %H:%M:%S")

    if mode == "--retour":
        if not os.path.exists(JOURNAL):
            print("journal absent : rien à remettre")
            return
        vus = {}
        with open(JOURNAL, encoding="utf-8") as f:
            for l in f:
                c = l.rstrip("\n").split("\t")
                if len(c) >= 5 and not (len(c) >= 6 and c[5].startswith("exception")):   # une décision du propriétaire ne se rejoue pas
                    vus[(c[1], c[2])] = (c[3], c[4])  # (avant, posé) : dernier changement fait par ce script
        for (t, i), (avant, pose) in vus.items():
            ex = exceptions.get((t, int(i))) if i.isdigit() else None
            if ex is not None:
                print(f"{motif_exception(ex)} : {t} {i} laissé tel quel")
                continue
            if pose == str(P_VO) and avant in ("None", str(P_VO)):
                continue  # rien à défaire de significatif
            remettre = str(P_VO) if pose == str(P_VF) else avant
            _, chemin, _, champ = next(x for x in types if x[0] == t)
            api(k, chemin, {champ: [int(i)], "profileid": [remettre if remettre != "None" else ""]})
            journaliser([(horo, t, i, pose, remettre, "retour")])
            print(f"retour : {t} {i} -> profil {remettre}")
        return

    total, changes = 0, []
    laisses, ex_vues, types_lus, profils_bazarr = [], set(), set(), None
    etat = LE.charger()
    r = pistes_films(etat)
    films_pistes, films_fr, films_anime = r if r else (None, set(), set())
    sk = None
    series_anime = series_fr = None
    for t, chemin, idc, champ in types:
        if t == "film" and films_pistes is None:
            continue
        liste = lire_bazarr(k, chemin)
        if liste is None:
            if mode == "--simuler":
                print("[simulation] Bazarr injoignable : rien lu, compteur inchangé")
                return
            n = compte_injoignable()
            if n >= SEUIL_INJOIGNABLE:
                sys.exit(f"ERREUR : Bazarr injoignable depuis {n} passages consécutifs (conteneur media-bazarr à vérifier)")
            print(f"passage reporté sans changement ({n}/{SEUIL_INJOIGNABLE - 1} toléré(s) ; alerte au {SEUIL_INJOIGNABLE}e)")
            return
        types_lus.add(t)
        for it in (liste or {}).get("data", []):
            total += 1
            actuel = it.get("profileId")
            i = it.get(idc)
            ex = exceptions.get((t, i))
            if ex is not None:
                # décision du propriétaire : les règles ne s'appliquent pas à ce titre, quel que soit son profil actuel
                ex_vues.add((t, i))
                voulu = ex["profil"]
                if voulu is not None and voulu != actuel:
                    if profils_bazarr is None:
                        try:
                            profils_bazarr = {p.get("profileId") for p in api(k, "/api/system/languages/profiles") or [] if isinstance(p, dict)}
                        except (OSError, ValueError, TypeError, AttributeError):
                            profils_bazarr = set()
                    if voulu in profils_bazarr:
                        changes.append((t, i, it.get("title", "?"), actuel, voulu, motif_exception(ex), chemin, champ, motif_exception(ex)))
                        continue
                    print(f"{motif_exception(ex)} : {t} {i} : profil {voulu} introuvable dans Bazarr (ou liste des profils illisible), "
                          "titre laissé tel quel", file=sys.stderr)
                laisses.append((t, i, it.get("title", "?"), actuel, motif_exception(ex), voulu != actuel))   # dernier champ : à noter au journal
                continue
            if actuel not in GERES and not (sans_profil and actuel is None):
                continue
            if t == "film":
                reelles, vf_ent = films_pistes.get(i, (set(), False))
                anime, incruste, anime_vf = i in films_anime, False, False
            else:
                sk = sk or cle("SONARR_API_KEY")
                r_s = pistes_serie(sk, i, etat)
                if r_s is None:
                    print(f"  Sonarr sans réponse pour la série {i} : sautée")
                    continue
                reelles, vf_ent = r_s
                if series_anime is None:
                    r_a = animes_series(sk)
                    series_anime, series_fr = r_a if r_a else (None, None)
                    if series_anime is None:
                        print("  Sonarr sans réponse (liste des séries) : séries sautées")
                        break
                anime, incruste, anime_vf = i in series_anime, i in ST_INCRUSTES, i in ANIMES_VF
            ofr = i in films_fr if t == "film" else i in series_fr
            voulu = cible(it.get("audio_language"), reelles, ofr, anime, incruste, anime_vf, vf_ent, serie=(t == "serie"))
            if voulu != actuel:
                langs = ",".join(a.get("code2") or "?" for a in it.get("audio_language") or []) or "inconnue"
                langs += " pistes=" + (",".join(sorted(reelles)) or "?") + (" (VF entendue)" if vf_ent else "")
                changes.append((t, it[idc], it.get("title", "?"), actuel, voulu, langs, chemin, champ, "appliquer"))

    if mode != "--simuler":
        compte_injoignable(remettre=True)
    print(f"{total} titres lus ; {len(changes)} changement(s) de profil à faire")
    for t, i, titre, a, motif, _ in laisses:
        print(f"  {motif} : {t} {i} « {titre} » laissé en profil {a}")
    for t, i in sorted(set(exceptions) - ex_vues):
        if t in types_lus:
            print(f"  {motif_exception(exceptions[(t, i)])} : {t} {i} absent de Bazarr (identifiant à vérifier)")
    for t, i, titre, a, v, langs, *_ in changes[:50]:
        print(f"  {t} {i} « {titre} » audio={langs} : profil {a} -> {v}")
    if len(changes) > 50:
        print(f"  ... et {len(changes) - 50} autres")
    if mode == "--simuler":
        print("[simulation] rien n'a été modifié")
        return
    if any(l[5] for l in laisses):   # trace d'un titre gardé CONTRE la règle ou faute de profil : une ligne par état (pas une toutes les 30 min)
        dernieres = dernieres_lignes_journal()
        nouvelles = [(horo, t, i, a, a, motif + " : laissé") for t, i, titre, a, motif, noter in laisses
                     if noter and (dernieres.get((t, str(i))) or [])[3:6] != [str(a), str(a), motif + " : laissé"]]
        if nouvelles:
            journaliser(nouvelles)
    for t, i, titre, a, v, langs, chemin, champ, motif in changes[:MAX_CHANGEMENTS]:
        api(k, chemin, {champ: [i], "profileid": [str(v)]})
        journaliser([(horo, t, i, a, v, motif)])
    print(f"{min(len(changes), MAX_CHANGEMENTS)} changement(s) appliqué(s)")


if __name__ == "__main__":
    main()
