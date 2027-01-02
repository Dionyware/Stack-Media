#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""st-traduire-nuit.py (lingarr-20261227, accord de jmorin du 27/12 « oui installe lingarr avec qwen4 ») : traduction LOCALE, la nuit,
de sous-titres anglais vers le français pour les épisodes et films qui n'ont toujours pas de sous-titre français après 48 h.

Chaîne : ce script -> Bazarr (PATCH /api/subtitles action=translate, fr) -> Lingarr (conteneur media-lingarr) -> relais
media-lingarr-relais (172.31.90.1:11435) -> Ollama 127.0.0.1:11434, modèle qwen4:35b-a3b. Bazarr écrit « <vidéo>.fr.srt » à côté
de la vidéo, avec une première réplique « # Subtitles translated with Lingarr # » (translator_info), et l'inscrit dans son historique
(action « traduit », score = default_score 50 %) : la mise à niveau de Bazarr (upgrade_subs, upgrade_manual, days_to_upgrade_subs)
le remplace par un vrai sous-titre français dès qu'un fournisseur en propose un.

Choix (préférences de la maison) :
  - Bazarr dit qu'il MANQUE le français (non forcé) ; la vidéo est là depuis plus de AGE_MIN_H heures (date de l'entrée sur le disque) ;
  - langue d'origine (Sonarr/Radarr, lecture seule) : prise de vues réelles en VO ANGLAISE (piste anglaise présente),
    ou animé JAPONAIS (série « anime » ou origine japonaise, piste japonaise présente) ;
  - écartés : fichier entendu tout en français (langues_entendues.py), origine française, et dessins animés (genre Animation, hors animés japonais) qui ont déjà une piste française (MULTi) ;
  - il faut un sous-titre anglais TEXTE non forcé : externe .srt, ou intégré en texte (subrip, ass…) ; jamais PGS ni VobSub ;
  - un élément déjà tenté ESSAIS_MAX fois n'est plus repris ; un échec est retenté après RELANCE_J jours.
  Ordre (st-films-20261228, par paliers) : 0. épisodes des séries EN COURS (vues sur la box depuis 30 jours d'après bazarr-prioritaires,
    ou « série en cours » de intelligence/anticiper/priorite.json) ; 1. films « à voir » (Ma liste de tous les profils, priorite.json) ou
    ajoutés depuis moins de FILM_RECENT_J jours ; 2. le reste (épisodes et films). Dans un palier : rang de priorite.json (reconnu par sa
    clé TMDB, pas seulement par le titre), puis le plus récent. Tout est lu, rien n'est écrit hors de l'état de ce script.
Garde : UN par UN, au plus N par nuit (6, puis 20 si les contrôles du matin sont tous bons : rythme()), dont FILMS_MAX_NUIT (2) films au plus ;
rien de nouveau après l'HEURE LIMITE (st-suite-20261228 : 02:30 par défaut, --jusqua HH:MM ; aucun film dans le quart d'heure d'avant) :
la traduction tient le verrou commun de nuit /run/media-nuit-gpu.lock et le rend alors aux tâches suivantes (OCR de 02:10, qui l'attend
jusqu'à 02:50, puis synchro Bazarr, remux, son, skin, DV) ; l'élément en cours se termine, le reste de la file attend la nuit suivante.
Dans tous les cas rien de nouveau après 06:30 (MARGE_MIN avant HEURE_FIN 07:00) ni de film après 06:00 (MARGE_FILM_MIN, bilan de 07:05) ;
arrêt dès que la station est occupée (GET /etat du relais :
modèle réseau pro chargé, GPU occupé, images ComfyUI…) ou qu'une lecture est en cours sur la box (JSON-RPC Player.GetActivePlayers,
LECTURE SEULE ; box en pause d'absence ou injoignable = pas de lecture). Rien n'est modifié sur la box, ni dans Sonarr ou Radarr.
Trace : /var/lib/media-st-traduire/journal.log (et la sortie standard) ; état : etat.json. Au plus UNE notification ntfy récapitulative.

usage : python3 -I st-traduire-nuit.py --simuler [--n N] [--tous]
        python3 -I st-traduire-nuit.py --simuler --couverture-films
        python3 -I st-traduire-nuit.py --appliquer [--n N] [--hors-nuit] [--jusqua HH:MM]
        python3 -I st-traduire-nuit.py --appliquer --hors-nuit --jour [--n N]
        python3 -I st-traduire-nuit.py --menage-residus [--simuler | --appliquer | --retour]
        python3 -I st-traduire-nuit.py --retour [--appliquer]
        python3 -I st-traduire-nuit.py --bilan --simuler | --bilan --appliquer
  --simuler   : liste ce qui serait traduit cette nuit (et les raisons d'écart avec --tous) ; n'envoie rien. Avec --jour : ce que
                prendrait le prochain passage de jour.
  --couverture-films : (avec --simuler, lecture seule) couverture française des films en VO : FR texte, FR image (OCR de st-ocr-pgs.py
                fait ou à faire), EN seul (dans la file de nuit ou pourquoi pas), EN en image seulement, rien.
  --appliquer : traduit. Hors de la nuit (07:00 -> 01:00), refuse sauf --hors-nuit (essai à la main).
  --jusqua HH:MM : heure limite de prise d'un nouvel élément (défaut HEURE_LIMITE 02:30, ou variable ST_TRADUIRE_JUSQUA) ; entre 01:00 et
                06:30. « --jusqua 06:30 » rend le comportement d'avant (la traduction garde alors le verrou de nuit jusqu'au matin).
                Sans effet avec --hors-nuit (essai à la main, hors du planning de nuit).
  --jour      : (st-debit-20261229 ; minuterie media-st-traduire-jour.timer, 10:05, 12:05, 14:05) passage de JOUR, avec --hors-nuit :
                N_JOUR (4) traductions au plus par passage (--n : N_JOUR_MAX 6 au plus), un film au plus, rien hors de 08:00 -> 17:30
                (la nuit reste au passage de nuit, la soirée reste libre). Mêmes gardes que la nuit avant CHAQUE élément : station
                libre d'après le relais (autre modèle chargé, images ComfyUI, mémoire vidéo ou GPU occupés : arrêt) et pas de lecture
                sur la box (pause d'absence ou box muette : pas de lecture). N'écrit JAMAIS la mémoire de la nuit (derniere_nuit) :
                ses échecs vont dans « jour » (etat.json), dits par le bilan du matin. Une traduction coupée parce que la station
                s'est mise au travail ne compte pas comme un essai (reprise au passage suivant).
  --menage-residus : (st-debit-20261229) fichiers anglais « <vidéo>.en.ass » que Bazarr a extraits d'une piste intégrée pour une
                traduction et laissés à côté de la vidéo. Reconnus par le JOURNAL de ce script (ligne « source intégré piste N »,
                fichier écrit pendant cette traduction-là) et par son état, jamais par leur seul nom ; traduction réussie et contrôlée
                bonne seulement. --simuler (défaut) : liste. --appliquer : DÉPLACE vers la corbeille du Trident
                (.corbeille-doublons/<horodatage>/, purge à 30 jours avec avertissement), rien n'est supprimé. --retour : remet en place.
                Depuis ce chantier, le passage note lui-même le fichier extrait et le bilan du matin le supprime une fois la
                traduction contrôlée bonne ; un fichier qui existait avant la demande n'est jamais touché.
  --retour    : arrête la minuterie media-st-traduire.timer et liste les traductions encore en place (marque Lingarr) ;
                avec --appliquer, les fait aussi supprimer par Bazarr (DELETE, inscrit dans son historique) ; arrête aussi
                media-st-traduire-bilan.timer.
  --bilan     : (notifs-20261227, point 3 ; minuterie media-st-traduire-bilan.timer, 07:05) contrôle de qualité de chaque traduction de
                la nuit contre sa source anglaise : même nombre de répliques, horodatages identiques (à 20 ms près), aucune réplique vide ni restée en
                anglais, aucun texte parasite (balise inconnue, « Voici la traduction »…), longueur raisonnable. Traduction ratée : Bazarr
                la supprime (DELETE, comme --retour) et l'élément est remis en file pour la nuit suivante (ESSAIS_MAX essais au plus).
                Un fichier qui ne porte plus la marque de Lingarr n'est dit « remplacé » (gardé, ni comparé à l'anglais ni supprimé)
                que si l'historique de Bazarr, LU seulement, ne dit pas que son dernier contenu est notre traduction : fournisseur
                = remplacé ; historique illisible = gardé dans le doute et dit « à vérifier » ; traduction = contrôlé comme les autres.
                Un fichier gardé passe quand même le contrôle de langue, qui signale sans rien retirer (st-rapide-20261229).
                st-cache-20261229 : après un rejet, Lingarr OUBLIE la demande de ce titre (sa voie prévue, POST
                /api/translationrequest/remove, clé que Bazarr détient) : sans cela il resservait telle quelle la traduction rejetée à
                l'essai suivant (« Completed content-translation request reused »). Seules les demandes TERMINÉES dont le fichier
                traduit est exactement celui du titre ; Lingarr muet : noté, le bilan continue. Le contrôle lit aussi (LECTURE seule)
                le cache de Lingarr : une réplique dont un passage entre accolades a disparu du fichier (Bazarr, par pysubs2, efface
                tout « {…} » à l'écriture du .srt, texte traduit compris) est SIGNALÉE au journal et dans la notification (titre, numéro
                de la réplique, texte perdu) ; ce n'est pas un défaut : ni suppression ni nouvel essai (décision du propriétaire, 29/12).
                Puis UNE notification « Sous-titres de la nuit : N traduits, R réussis, X retirés » avec les titres.
                --simuler : contrôle et affiche, ne supprime rien, n'écrit rien, n'envoie rien.
                Quand cette minuterie est posée, le passage de nuit n'envoie plus sa propre notification (une seule par matin)."""
import datetime, json, os, re, stat, subprocess, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import langues_entendues as LE   # noqa: E402
import lib_commun as lc   # noqa: E402
import st_controle_langue as SL   # noqa: E402  (st-qualite-20261228)

RACINE = lc.RACINE
DOSSIER = os.environ.get("ST_TRADUIRE_ETAT", "/var/lib/media-st-traduire")
ETAT, JOURNAL = DOSSIER + "/etat.json", DOSSIER + "/journal.log"
BAZARR = "http://127.0.0.1:6767"
SONARR, RADARR = "http://127.0.0.1:8989/api/v3", "http://127.0.0.1:7878/api/v3"
RELAIS = os.environ.get("ST_TRADUIRE_RELAIS", "http://172.31.90.1:11435")
# st-cache-20261229 : Lingarr lui-même (IP fixe du conteneur, compose.yaml), pour lui faire oublier une traduction rejetée ; sa base, LECTURE seule
LINGARR = os.environ.get("ST_TRADUIRE_LINGARR", "http://172.31.90.240:9876")
LINGARR_BASE = os.environ.get("ST_TRADUIRE_LINGARR_BASE", RACINE + "/config/lingarr/local.db")
LINGARR_PAGES_MAX = 25          # pages de 20 demandes lues au plus (Lingarr purge lui-même les demandes de plus d'une semaine)
PRIORITE = RACINE + "/config/demandes/data/intelligence/anticiper/priorite.json"
N_DEFAUT, AGE_MIN_H, HEURE_FIN, HEURE_DEBUT = 6, 48, 7, 1
ATTENTE_MAX_S, SONDE_S, MARGE_MIN = 45 * 60, 15, 30
ESSAIS_MAX, RELANCE_J = 2, 7
DEPASSE_S = 30                  # st-source-20261228 : au-delà, la source anglaise n'est pas celle de cette vidéo
# st-rythme-20261228 : N_RAPIDE par nuit quand les dernières traductions contrôlées au bilan sont toutes bonnes, sinon N_DEFAUT
N_RAPIDE, PREUVES_MIN, PREUVES_J = 20, 5, 4
# st-films-20261228 : paliers de la file (séries en cours, puis films récents ou « à voir », puis le reste) et films limités par nuit
FILMS_MAX_NUIT = 2              # un film est long (jusqu'à une demi-heure de traduction) : 2 au plus par nuit, dans le plafond N
MARGE_FILM_MIN = 60             # aucun film commencé après 06:00 : fini avant 07:00, donc contrôlé par le bilan de 07:05
FILM_RECENT_J = 30              # film « ajouté récemment » : entré sur le disque depuis moins de 30 jours
# st-suite-20261228 : budget de temps sous le verrou commun de nuit (/run/media-nuit-gpu.lock, une tâche lourde à la fois).
# Calcul de l'heure limite, d'après les horaires de scripts/tests/planning-nuit-test.py (HORAIRES_ATTENDUS) et les attentes « flock -w » :
#   tâche suivante        départ   attend le verrou   le verrou doit être rendu avant
#   media-st-ocr          02:10    2400 s             02:50   <- la plus proche : c'est elle qui fixe la limite
#   bazarr-synchro-lot    02:50    3600 s             03:50
#   media-remux-file      03:10    2700 s             03:55
#   media-son-animation   03:02    1500 s             03:27   (03:20 avant le 29/12, coherence-calendrier-20261229)
#   media-skin-suivi      04:00    1800 s             04:30
#   media-dv-cm           04:35    1800 s             05:05
# Durées réelles (/var/lib/media-durees et etat.json de ce script, relevés du 27 et du 28/12) : un épisode traduit en 135 à 342 s,
# un échec « travail introuvable » en 120 s, la nuit du 28/12 en 258 s ; aucun film mesuré encore (estimé à une demi-heure).
# L'élément en cours se termine : on compte 20 min pour un épisode (3,5 fois le plus long mesuré) et 35 min pour un film.
#   02:50 - 20 min = 02:30 : plus aucun nouvel élément ; 02:50 - 35 min = 02:15 : plus aucun film.
# De 01:30 à 02:30, cela laisse passer une dizaine d'épisodes au moins (342 s chacun) ; le reste attend la nuit suivante.
# planning-nuit-test.py refait ce calcul sur les unités du dépôt : si un horaire ou une attente bouge, il le dit.
HEURE_LIMITE = "02:30"          # défaut ; --jusqua HH:MM ou ST_TRADUIRE_JUSQUA pour régler
DUREE_ELEMENT_MAX_MIN = 20      # temps laissé à l'élément en cours pour finir après l'heure limite (épisode)
MARGE_FILM_LIMITE_MIN = 15      # aucun film commencé dans le quart d'heure avant l'heure limite (un film : 35 min comptées)
# st-debit-20261229 : passages de JOUR (media-st-traduire-jour.timer). La file avance de N_DEFAUT par nuit (une quarantaine de nuits pour
# 243 candidats) ; trois passages de jour de N_JOUR éléments la raccourcissent sans toucher au planning de nuit.
N_JOUR, N_JOUR_MAX = 4, 6       # par passage de jour ; --n ne dépasse jamais N_JOUR_MAX
FILMS_MAX_JOUR = 1              # un film au plus par passage de jour (une demi-heure de GPU en journée)
JOUR_DEBUT, JOUR_FIN = "08:00", "17:30"   # rien de nouveau hors de cette fenêtre (nuit : passage de nuit ; soirée : laissée libre)
JOUR_MEMOIRE = 12               # derniers passages de jour gardés dans etat["jour"] (jamais dans derniere_nuit)
EN_COURS = "une traduction est en cours"   # raison du relais quand c'est NOTRE traduction qui tient le modèle
# st-debit-20261229 : fichier anglais extrait par Bazarr d'une piste intégrée (« <vidéo>.en.ass ») et laissé à côté de la vidéo
EXT_EXTRAITS = ("ass", "ssa", "srt", "vtt")
CORBEILLES = [("/srv/media/trident", "/srv/media/trident/.corbeille-doublons")]   # (racine, corbeille du même disque) : scripts/trident
MENAGE = DOSSIER + "/menage-residus.json"   # déplacements faits par --menage-residus --appliquer (pour --retour)
PRIO_SERIES = os.environ.get("ST_TRADUIRE_PRIO_SERIES", "/var/lib/media-bazarr-prio/etat.json")   # ancres des séries vues (lecture)
MA_LISTE = os.environ.get("ST_TRADUIRE_MA_LISTE", RACINE + "/config/demandes/data/ma-liste.json")  # « à voir » de tous les profils (lecture)
PALIERS = {0: "série en cours", 1: "film à voir ou récent", 2: "reste"}
# notifs-20261227 (point 3) : bilan du matin et contrôle de qualité des traductions
BILAN_TIMER = "/etc/systemd/system/media-st-traduire-bilan.timer"   # posée : le passage de nuit ne notifie plus (le bilan le fait)
BILAN_FENETRE_H = 26            # traductions à contrôler : depuis le bilan de la veille, passages de jour compris (st-debit-20261229 : 20 h
                                # laissaient hors contrôle une traduction faite avant 11:05 la veille)
SEUIL_ANGLAIS = (3, 0.03)       # au plus max(3 répliques, 3 %) restées en anglais (noms propres, chansons, onomatopées)
SEUIL_LONGUEUR = (0.6, 2.0)     # longueur totale traduite / source
SEUIL_ECARTS = (2, 0.02)        # répliques de longueur aberrante : au plus max(2, 2 %)
TOLERANCE_HORO_MS = 20          # st-rapide-20261229 : écart d'arrondi entre la piste relue par ffmpeg et le fichier de Bazarr (1 ms relevé)
BALISES_SRT = {"i", "b", "u", "font"}
PARASITES = (r"voici (la|une|ma|votre) traduction", r"here(?:'s| is) (?:the |your )?translation", r"^\s*(traduction|translation)\s*:",
             r"</?think>", r"```", r"en tant qu'(ia|assistant|intelligence)", r"\bas an ai\b", r"<\|", r"\[/?inst\]",
             r"^\s*(note|remarque) ?:", r"je ne peux pas (traduire|aider)", r"\bi cannot translate\b", r"texte (original|source) ?:",
             r"subtitles translated with lingarr")
MOTS_EN = set("""the and you to is it that of what i'm don't this with have are was not for my your we he she me be do can know
just it's i'll you're that's there they them his her him our will would could should been were did does want need get got gonna going
here where when why how who all about out up if so from but or because yeah okay oh hey well right now think thank thanks sorry please
let's can't won't didn't isn't aren't wasn't we're they're i've you've""".split())
MOTS_FR = set("""le la les de des du et je tu il elle on nous vous ils elles est sont suis es pas ne que qui quoi un une ce ça cette
ces mais pour dans avec sur au aux en mon ma mes ton ta tes son sa ses notre votre leur oui non c'est j'ai très bien fait
faire être avoir tout tous rien plus moins où quand comment pourquoi alors donc parce merci voilà vais va allez""".split())
CALAGE_JOURNAL = os.environ.get("ST_TRADUIRE_CALAGE", "/var/lib/media-st-calage/journal.json")   # journal de st-calage.py, LECTURE seule
MARQUE = "Subtitles translated with Lingarr"
CODECS_TEXTE = {"subrip", "srt", "ass", "ssa", "webvtt", "mov_text", "text"}
HOTE_VERS_CONTENEUR = (("/srv/media/trident/Films", "/data/trident/films"), ("/srv/media/trident/Séries", "/data/trident/series"),
                       ("/srv/media/library", "/data/library"), ("/srv/media/debrid", "/mnt/debrid"))   # = bazarr-series-vo.py
ANGLAIS, JAPONAIS, FRANCAIS = ("en", "eng"), ("ja", "jpn"), ("fr", "fre", "fra")
INCONNUES = ("und", "unk", "unknown", "")


# ------------------------------------------------------------------------------------------------------------------ outils
SIMULATION = [False]   # notifs-20261227 : --bilan --simuler n'écrit pas dans le journal


def log(m):
    lc.journal(m, None if SIMULATION[0] else JOURNAL)


def cle_bazarr():
    with open(RACINE + "/config/bazarr/config/config.yaml", encoding="utf-8") as f:
        for l in f:
            m = re.match(r"^\s*apikey: *['\"]?([^'\"\s]+)", l)
            if m:
                return m.group(1)
    raise SystemExit("clé d'API Bazarr introuvable")


def http(url, entetes=None, methode="GET", donnees=None, delai=60):
    r = urllib.request.Request(url, data=donnees, method=methode, headers=entetes or {})
    with urllib.request.urlopen(r, timeout=delai) as rep:
        b = rep.read()
        return rep.status, (json.loads(b) if b and b[:1] in (b"{", b"[") else None)


def jeton_lingarr():
    """Clé de Lingarr telle que Bazarr la détient (translator.lingarr_token de sa configuration) ; "" si absente. Jamais affichée."""
    try:
        with open(RACINE + "/config/bazarr/config/config.yaml", encoding="utf-8") as f:
            for l in f:
                m = re.match(r"^\s*lingarr_token: *['\"]?([^'\"\s]+)", l)
                if m:
                    return m.group(1)
    except OSError:
        pass
    return ""


class Lingarr:
    """st-cache-20261229 : demandes de traduction de Lingarr (/api/translationrequest). Lecture, et « remove » (sa voie prévue pour oublier)."""
    def __init__(self, jeton):
        self.h = {"X-Api-Key": jeton}

    def get(self, chemin, params=None):
        q = ("?" + urllib.parse.urlencode(params)) if params else ""
        return http(LINGARR + "/api/translationrequest" + chemin + q, self.h, delai=20)[1]

    def post(self, chemin, corps):
        return http(LINGARR + "/api/translationrequest" + chemin, dict(self.h, **{"Content-Type": "application/json"}), "POST",
                    json.dumps(corps).encode(), delai=30)[0]


class Bazarr:
    def __init__(self):
        self.h = {"X-API-KEY": cle_bazarr()}
        # st-cache-20261229 : le client Lingarr est porté par Bazarr, qui en détient la clé. Un faux Bazarr d'essai n'en a pas :
        # rien n'est alors demandé à Lingarr (oublier_dans_lingarr).
        j = jeton_lingarr()
        self.lingarr = Lingarr(j) if j else None

    def get(self, chemin, params=None):
        q = ("?" + urllib.parse.urlencode(params, doseq=True)) if params else ""
        return http(BAZARR + chemin + q, self.h, delai=120)[1]

    def patch(self, chemin, champs):
        return http(BAZARR + chemin, dict(self.h, **{"Content-Type": "application/x-www-form-urlencoded"}), "PATCH",
                    urllib.parse.urlencode(champs).encode(), delai=60)[0]

    def delete(self, chemin, champs):
        return http(BAZARR + chemin, dict(self.h, **{"Content-Type": "application/x-www-form-urlencoded"}), "DELETE",
                    urllib.parse.urlencode(champs).encode(), delai=60)[0]


def arr(base, cle, chemin):
    """Sonarr / Radarr en LECTURE seule (GET)."""
    return http(base + chemin, {"X-Api-Key": lc.env(cle)}, delai=120)[1]


def vers_hote(chemin):
    """chemins-conteneur-hote-20261229 : le résultat passe par lib_commun.chemin_lisible. Une série du Trident déplacée sur le pool est un
    lien écrit avec un chemin de conteneur (/data/library/…) : il est traduit d'après compose.yaml si la station ne le lit pas seule."""
    for h, c in HOTE_VERS_CONTENEUR:
        if chemin == c or chemin.startswith(c + "/"):
            return lc.chemin_lisible(h + chemin[len(c):])
    return chemin


def age_h(chemin_hote, maintenant):
    """Âge de l'entrée sur le disque (lstat : un lien de la bibliothèque compte à sa création). None si absente."""
    try:
        st = os.lstat(chemin_hote)
    except OSError:
        return None
    return (maintenant - max(st.st_mtime, st.st_ctime)) / 3600


def charger():
    try:
        with open(ETAT, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"tentatives": {}, "faits": []}


def sauver(e):
    os.makedirs(DOSSIER, mode=0o700, exist_ok=True)
    tmp = ETAT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(e, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ETAT)


def compter_repliques(chemin):
    try:
        with open(chemin, encoding="utf-8", errors="replace") as f:
            return sum(1 for l in f if "-->" in l)
    except OSError:
        return -1


def marque_lingarr(chemin):
    try:
        with open(chemin, encoding="utf-8", errors="replace") as f:
            return MARQUE in f.read(4000)
    except OSError:
        return False


# ------------------------------------------------------------------------------------------------------------------ gardes
def station_libre():
    """(libre, raison) d'après le relais (même logique que l'assistant de la page). Relais muet = occupé (prudence)."""
    try:
        d = http(RELAIS + "/etat", delai=15)[1] or {}
    except Exception as e:
        return False, "relais injoignable (%s)" % type(e).__name__
    return bool(d.get("pret")), d.get("raison") or ""


def lecture_en_cours():
    """(lecture, détail). LECTURE SEULE : Player.GetActivePlayers. Pause d'absence ou box injoignable : pas de lecture."""
    if lc.box_absente():
        return False, "box en pause d'absence"
    try:
        r = lc.rpc("Player.GetActivePlayers", timeout=8)
    except Exception as e:
        return False, "box injoignable (%s)" % type(e).__name__
    return bool(r), ("lecture en cours" if r else "aucune lecture")


def avant_fin(maintenant=None, marge=None):
    """Assez de temps avant HEURE_FIN pour UNE traduction : MARGE_MIN (rien de nouveau après 06:30) ; un film demande MARGE_FILM_MIN."""
    t = datetime.datetime.fromtimestamp(maintenant or time.time()) + datetime.timedelta(minutes=MARGE_MIN if marge is None else marge)
    return HEURE_DEBUT <= t.hour < HEURE_FIN or t.hour < HEURE_DEBUT


def lire_limite(texte):
    """« HH:MM » -> minutes depuis minuit ; None si ce n'est pas une heure entre HEURE_DEBUT et HEURE_FIN - MARGE_MIN (01:00 à 06:30)."""
    m = re.match(r"^(\d{1,2}):(\d{2})$", (texte or "").strip())
    if not m or int(m.group(2)) > 59:
        return None
    v = int(m.group(1)) * 60 + int(m.group(2))
    return v if HEURE_DEBUT * 60 <= v <= HEURE_FIN * 60 - MARGE_MIN else None


LIMITE = [lire_limite(os.environ.get("ST_TRADUIRE_JUSQUA", "")) or lire_limite(HEURE_LIMITE)]   # minutes ; --jusqua le remplace


def limite_texte(marge=0):
    return "%02d:%02d" % divmod(LIMITE[0] - marge, 60)


def limite_passee(maintenant=None, marge=0):
    """st-suite-20261228 : l'heure limite de PRISE est passée (ou le sera dans `marge` minutes) : on ne commence plus rien, le verrou
    commun de nuit est rendu dès que l'élément en cours est fini. Ne vaut que la nuit (01:00 -> 07:00, même jour)."""
    t = datetime.datetime.fromtimestamp(maintenant or time.time())
    return t.hour * 60 + t.minute + marge >= LIMITE[0]


def de_nuit(maintenant=None):
    t = datetime.datetime.fromtimestamp(maintenant or time.time())
    return HEURE_DEBUT <= t.hour < HEURE_FIN


def de_jour(maintenant=None):
    """st-debit-20261229 : dans la fenêtre des passages de jour (JOUR_DEBUT -> JOUR_FIN) ?"""
    t = datetime.datetime.fromtimestamp(maintenant or time.time())
    return JOUR_DEBUT <= "%02d:%02d" % (t.hour, t.minute) < JOUR_FIN


# ------------------------------------------------------------------------------------------------------------------ choix
def langues(liste):
    return {(x.get("code2") or x.get("code3") or "").lower() for x in liste or []} | {(x.get("code3") or "").lower() for x in liste or []}


def origine(o):
    n = ((o or {}).get("originalLanguage") or {}).get("name") or ""
    return n.strip().lower()


def decision(genre_anime, orig, genres, audio):
    """-> (retenu, raison). genre_anime : série « anime » de Sonarr. audio : codes des pistes d'après Bazarr."""
    animation = "animation" in {g.lower() for g in genres or []}
    if orig == "french":
        return False, "origine française"
    if genre_anime or orig == "japanese":
        if audio & set(JAPONAIS) or not (audio - set(INCONNUES)):
            return True, "animé japonais"
        return False, "animé sans piste japonaise"
    if animation and audio & set(FRANCAIS):
        return False, "dessin animé avec VF (MULTi)"
    if orig not in ("english", ""):
        return False, "VO %s (ni anglaise ni japonaise)" % (orig or "?")
    if audio & set(ANGLAIS) or not (audio - set(INCONNUES)):
        return True, "VO anglaise"
    return False, "pas de piste anglaise"


DEBRID_RACINES = ("/mnt/debrid", "/srv/media/debrid")   # st-traduire-debrid-20261230 : vu du conteneur / de la station
# debrid-sans-bride-20261231 : le volume lu chez le débrideur n'est pas une limite (31/12) ; les pistes intégrées des fichiers AllDebrid
# resservent par défaut. ST_TRADUIRE_EXCLURE_DEBRID=1 remet l'exclusion du 30/12.
EXCLURE_DEBRID = os.environ.get("ST_TRADUIRE_EXCLURE_DEBRID", "0") == "1"


def sur_debrid(chemin):
    """st-traduire-debrid-20261230 : vrai si la vidéo (chemin du conteneur ou de la station) est sur AllDebrid, lien compris.
    Les liens de la médiathèque visent /mnt/debrid/…, qui n'est monté QUE dans les conteneurs : realpath() sur la station ne le voit
    pas, d'où la lecture des cibles de lien une à une (5 au plus), sans exiger qu'elles existent."""
    vus = [chemin, vers_hote(chemin)]
    c = vus[-1]
    for _ in range(5):
        try:
            if not os.path.islink(c):
                break
            t = os.readlink(c)
        except OSError:
            break
        c = t if os.path.isabs(t) else os.path.normpath(os.path.join(os.path.dirname(c), t))
        vus.append(c)
    return any(v == r or v.startswith(r + "/") for v in vus for r in DEBRID_RACINES)


def codecs_integres(chemin_conteneur):
    """{index: codec} des pistes de sous-titres, par ffprobe DANS le conteneur Bazarr (lecture seule)."""
    try:
        p = subprocess.run(["docker", "exec", "media-bazarr", "ffprobe", "-v", "error", "-select_streams", "s", "-show_entries",
                            "stream=index,codec_name", "-of", "json", chemin_conteneur], capture_output=True, text=True, timeout=60)
        return {int(s["index"]): s.get("codec_name", "") for s in json.loads(p.stdout or "{}").get("streams", [])}
    except (OSError, ValueError, subprocess.SubprocessError, KeyError):
        return {}


def duree_video(chemin_conteneur):
    """Durée en secondes (ffprobe dans le conteneur Bazarr, lecture seule) ; None si inconnue."""
    try:
        p = subprocess.run(["docker", "exec", "media-bazarr", "ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                            chemin_conteneur], capture_output=True, text=True, timeout=60)
        return float(p.stdout.strip()) or None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def autre_version(texte, duree):
    """st-source-20261228 : vrai si ce .srt ne va pas avec la vidéo : dernière réplique plus de DEPASSE_S après la fin (décalé ou autre
    version : Naruto Shippuden 13x12, 16x6), ou avant la moitié (fichier tronqué : 18x3). Mesuré : bonnes sources au plus 3 s après la
    fin, mauvaises au moins 62 s. Durée ou horodatages inconnus : faux, on ne bloque pas."""
    fins = [int(h) * 3600 + int(m) * 60 + int(s) for h, m, s in re.findall(r"-->\s*(\d+):(\d+):(\d+)", texte or "")]
    return bool(duree and fins) and (max(fins) > duree + DEPASSE_S or max(fins) < duree / 2)


def externe_convient(srt_hote, chemin_video):
    try:
        with open(srt_hote, encoding="utf-8", errors="replace") as f:
            return not autre_version(f.read(), duree_video(chemin_video))
    except OSError:
        return False


def source_anglaise(subs, chemin_video):
    """-> (champs Bazarr, description, chemin hôte du .srt source ou None) ou None. Externe .srt d'abord, puis intégré texte."""
    en = [s for s in subs or [] if (s.get("code2") or "") == "en" and not s.get("forced")]
    for s in en:
        if s.get("path") and s["path"].lower().endswith(".srt") and os.path.exists(vers_hote(s["path"])) and externe_convient(vers_hote(s["path"]), chemin_video):
            return {"path": s["path"]}, "externe " + os.path.basename(s["path"]), vers_hote(s["path"])
    integres = [s for s in en if s.get("embedded_track_id") is not None and s.get("id") is not None]
    # st-traduire-debrid-20261230 : une piste intégrée d'un fichier AllDebrid, c'est le fichier ENTIER lu par le réseau (ffmpeg de Bazarr :
    # environ 40 Go pour un Remux 2160p le 30/12 à 01:31). Pas de piste intégrée sur AllDebrid : il faut un .srt externe.
    if integres and not (EXCLURE_DEBRID and sur_debrid(chemin_video)):
        codecs = codecs_integres(chemin_video)
        for s in integres:
            c = codecs.get(int(s["embedded_track_id"]), "")
            if c in CODECS_TEXTE:
                return {"subtitles_id": str(s["id"])}, "intégré piste %s (%s)" % (s["embedded_track_id"], c), None
    return None


def lire_json(chemin):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def norm(t):
    """Titre comparable : sans accents, minuscules, ponctuation réduite (« L'Attaque des Titans » = « l attaque des titans »)."""
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def rangs():
    """Rang de priorite.json (anticiper). st-films-20261228 : la clé « serie-<tmdb> » / « film-<tmdb> » compte d'abord (le titre y est
    en français, « L'Attaque des Titans », quand Sonarr dit « Attack on Titan » : la série tombait en fin de file) ; titre normalisé ensuite.
    Les séries notées « série en cours » sont reprises par series_en_cours()."""
    p = lire_json(PRIORITE) or {}
    out = {}
    for n, t in enumerate(p.get("titres") or [] if isinstance(p, dict) else []):
        if not isinstance(t, dict):
            continue
        g = re.match(r"^(serie|film)-(\d+)$", str(t.get("cle") or ""))
        if g:
            out.setdefault("%s:%s" % ("tv" if g.group(1) == "serie" else "movie", g.group(2)), n)
        for k in ("tvdbId", "tmdbId"):
            if t.get(k):
                out.setdefault(str(t[k]).lower(), n)
        for k in ("titre", "title"):
            if t.get(k):
                out.setdefault(norm(t[k]), n)
    return out


def rang_de(r, *cles):
    """Plus petit rang parmi les clés données (identifiants « tv:<tmdb> », « movie:<tmdb> », ou titres, normalisés ici)."""
    vus = []
    for c in cles:
        if not c:
            continue
        c = str(c)
        k = c if re.match(r"^(tv|movie):\d+$", c) else norm(c)
        if k in r:
            vus.append(r[k])
    return min(vus or [10**6])


def series_en_cours():
    """st-films-20261228 : séries regardées en ce moment, LECTURE seule. -> ensemble de clés « tvdb:<id> », « tv:<tmdb> » et titres
    normalisés. Sources : ancres de bazarr-prioritaires.py (épisodes vus sur la box depuis 30 jours : la même définition que
    « séries en cours » du bilan de santé) et priorite.json (« série en cours »)."""
    out = set()
    e = lire_json(PRIO_SERIES) or {}
    for tvdb, v in ((e.get("ancres") or {}) if isinstance(e, dict) else {}).items():
        if str(tvdb).isdigit():
            out.add("tvdb:%s" % tvdb)
        elif str(tvdb).startswith("t:"):
            out.add(norm(tvdb[2:]))
        if isinstance(v, list) and len(v) > 2 and v[2]:
            out.add(norm(v[2]))
    p = lire_json(PRIORITE) or {}
    for t in (p.get("titres") or [] if isinstance(p, dict) else []):
        if isinstance(t, dict) and "série en cours" in str(t.get("pourquoi_bientot") or ""):
            g = re.match(r"^serie-(\d+)$", str(t.get("cle") or ""))
            if g:
                out.add("tv:%s" % g.group(1))
            if t.get("titre"):
                out.add(norm(t["titre"]))
    return out


def en_cours(ec, s, titre_bazarr=""):
    """Série Sonarr s (dict) dans l'ensemble series_en_cours() ? Identifiants d'abord, puis titres (titre, titres alternatifs, dossier)."""
    if s.get("tvdbId") and "tvdb:%s" % s["tvdbId"] in ec or s.get("tmdbId") and "tv:%s" % s["tmdbId"] in ec:
        return True
    noms = [titre_bazarr, s.get("title"), os.path.basename((s.get("path") or "").rstrip("/"))]
    noms += [a.get("title") for a in s.get("alternateTitles") or [] if isinstance(a, dict)]
    return any(n and norm(n) in ec for n in noms)


def films_a_voir():
    """st-films-20261228 : identifiants TMDB des films de « Ma liste » (tous profils), LECTURE seule."""
    d = lire_json(MA_LISTE) or {}
    out = set()
    for liste in (d.values() if isinstance(d, dict) else [d]):
        for x in liste if isinstance(liste, list) else []:
            if isinstance(x, dict) and x.get("type") == "movie" and x.get("tmdb"):
                out.add(str(x["tmdb"]))
    return out


def deja_vf(entendues, chemin):
    """st-vf-20261228 : vrai si TOUTES les pistes du fichier ont été entendues en français (confiance haute, fichier inchangé). Une piste
    sans étiquette est « japonaise » pour Bazarr (Pokémon, Naruto) ou mal étiquetée (House) : pas de sous-titre à traduire pour une VF.
    Fichier pas écouté, doute, ou autre langue présente : faux, on garde les étiquettes."""
    try:
        taille = os.path.getsize(vers_hote(chemin))
    except OSError:
        return False
    return LE.langues_fichier(entendues, chemin, taille) == {"fre"}


def candidats(bz, etat, maintenant, garder_ecartes=False):
    """Liste triée de dicts {type, id, titre, chemin, champs, source, source_hote, raison}. Écartés (si demandé) : (titre, raison)."""
    r, retenus, ecartes = rangs(), [], []
    entendues = LE.charger()
    ec, voir = series_en_cours(), films_a_voir()

    def ecarter(t, raison):
        if garder_ecartes:
            ecartes.append((t, raison))

    def deja(cle):
        t = etat["tentatives"].get(cle)
        if not t:
            return None
        if t.get("essais", 0) >= ESSAIS_MAX:
            return "déjà tenté %d fois" % t["essais"]
        if t.get("relancer"):                     # notifs-20261227 : traduction ratée retirée au bilan -> nouvel essai la nuit suivante
            return None
        if maintenant - t.get("dernier", 0) < RELANCE_J * 86400:
            return "tenté il y a moins de %d jours" % RELANCE_J
        return None

    # ---- épisodes
    son = {s["id"]: s for s in arr(SONARR, "SONARR_API_KEY", "/series") or []}
    voulus = (bz.get("/api/episodes/wanted", {"start": 0, "length": -1}) or {}).get("data") or []
    voulus = [w for w in voulus if any(m.get("code2") == "fr" and not m.get("forced") for m in w.get("missing_subtitles") or [])]
    ids = [w["sonarrEpisodeId"] for w in voulus]
    details = {}
    for i in range(0, len(ids), 100):
        for e in (bz.get("/api/episodes", {"episodeid[]": ids[i:i + 100]}) or {}).get("data") or []:
            details[e["sonarrEpisodeId"]] = e
    for w in voulus:
        e = details.get(w["sonarrEpisodeId"]) or {}
        s = son.get(w.get("sonarrSeriesId")) or {}
        titre = "%s %s" % (w.get("seriesTitle"), w.get("episode_number"))
        cle = "e%d" % w["sonarrEpisodeId"]
        if not e.get("path"):
            ecarter(titre, "chemin inconnu"); continue
        a = age_h(vers_hote(e["path"]), maintenant)
        if a is None:
            ecarter(titre, "fichier absent"); continue
        if a < AGE_MIN_H:
            ecarter(titre, "arrivé il y a %.0f h" % a); continue
        ok, raison = decision(w.get("seriesType") == "anime", origine(s), s.get("genres"), langues(e.get("audio_language")))
        if not ok:
            ecarter(titre, raison); continue
        if deja_vf(entendues, e["path"]):
            ecarter(titre, "déjà doublé en français (langue entendue)"); continue
        d = deja(cle)
        if d:
            ecarter(titre, d); continue
        retenus.append({"type": "episode", "id": w["sonarrEpisodeId"], "cle": cle, "titre": titre, "chemin": e["path"],
                        "subs": e.get("subtitles"), "raison": raison, "age_h": a, "groupe": "s%s" % w.get("sonarrSeriesId"),
                        "ordre": tuple(int(x) for x in re.findall(r"\d+", str(w.get("episode_number") or "0"))[:2]),
                        "rang": rang_de(r, "tv:%s" % s["tmdbId"] if s.get("tmdbId") else None, s.get("tvdbId"), w.get("seriesTitle"),
                                        s.get("title")),
                        "palier": 0 if en_cours(ec, s, w.get("seriesTitle")) else 2})
    # ---- films
    rad = {m["id"]: m for m in arr(RADARR, "RADARR_API_KEY", "/movie") or []}
    voulus = (bz.get("/api/movies/wanted", {"start": 0, "length": -1}) or {}).get("data") or []
    voulus = [w for w in voulus if any(m.get("code2") == "fr" and not m.get("forced") for m in w.get("missing_subtitles") or [])]
    ids = [w["radarrId"] for w in voulus]
    details = {}
    for i in range(0, len(ids), 100):
        for m in (bz.get("/api/movies", {"radarrid[]": ids[i:i + 100]}) or {}).get("data") or []:
            details[m["radarrId"]] = m
    for w in voulus:
        m = details.get(w["radarrId"]) or {}
        f = rad.get(w["radarrId"]) or {}
        titre = "%s (film)" % w.get("title")
        cle = "m%d" % w["radarrId"]
        if not m.get("path"):
            ecarter(titre, "chemin inconnu"); continue
        a = age_h(vers_hote(m["path"]), maintenant)
        if a is None:
            ecarter(titre, "fichier absent"); continue
        if a < AGE_MIN_H:
            ecarter(titre, "arrivé il y a %.0f h" % a); continue
        ok, raison = decision(False, origine(f), f.get("genres"), langues(m.get("audio_language")))
        if not ok:
            ecarter(titre, raison); continue
        if deja_vf(entendues, m["path"]):
            ecarter(titre, "déjà doublé en français (langue entendue)"); continue
        d = deja(cle)
        if d:
            ecarter(titre, d); continue
        rg = rang_de(r, "movie:%s" % f["tmdbId"] if f.get("tmdbId") else None, f.get("tmdbId"), w.get("title"))
        a_voir = str(f.get("tmdbId") or "") in voir
        retenus.append({"type": "movie", "id": w["radarrId"], "cle": cle, "titre": titre, "chemin": m["path"], "subs": m.get("subtitles"),
                        "raison": raison, "age_h": a, "groupe": cle, "ordre": (0,), "rang": rg, "a_voir": a_voir or rg < 10**6,
                        "palier": 1 if a_voir or rg < 10**6 or a <= FILM_RECENT_J * 24 else 2})
    return ordonner(retenus), ecartes


def ordonner(retenus):
    """st-films-20261228 : palier d'abord (0 épisodes des séries en cours, 1 films « à voir » (Ma liste, priorite.json) ou ajoutés depuis
    moins de FILM_RECENT_J jours, 2 le reste, épisodes et films mêlés), puis rang de priorite.json, puis « à voir » avant « récent »,
    puis la série (ou le film) arrivée le plus récemment, puis saisons et épisodes dans l'ordre. Pure (essai hors ligne)."""
    recent = {}
    for x in retenus:
        recent[x["groupe"]] = min(recent.get(x["groupe"], 1e9), x["age_h"])
    return sorted(retenus, key=lambda x: (x.get("palier", 2), x["rang"], not x.get("a_voir", False), recent[x["groupe"]], x["groupe"], x["ordre"]))


def film_refuse(c, films, maintenant=None, hors_nuit=False, maxi=None):
    """st-films-20261228 : raison de ne PAS prendre ce film cette nuit (None = permis). films : nombre de films déjà pris cette nuit.
    maxi (st-debit-20261229) : plafond de films d'un passage de jour (FILMS_MAX_JOUR) ; None = celui de la nuit."""
    if c.get("type") != "movie":
        return None
    if maxi is not None and films >= maxi:
        return "déjà %d film(s) dans ce passage de jour (un film est long)" % maxi
    if films >= FILMS_MAX_NUIT:
        return "déjà %d film(s) cette nuit (un film est long)" % FILMS_MAX_NUIT
    if not hors_nuit and not avant_fin(maintenant, MARGE_FILM_MIN):
        return "moins de %d min avant %02d:00 : pas de film" % (MARGE_FILM_MIN, HEURE_FIN)
    if not hors_nuit and limite_passee(maintenant, MARGE_FILM_LIMITE_MIN):   # st-suite-20261228 : le verrou de nuit doit être rendu à temps
        return "moins de %d min avant l'heure limite %s : pas de film" % (MARGE_FILM_LIMITE_MIN, limite_texte())
    return None


def avec_source(liste, n, garder_ecartes=False, ecartes=None, maintenant=None, hors_nuit=True, films_max=None):
    """Ajoute la source anglaise aux premiers candidats (ffprobe seulement là où il le faut), jusqu'à n retenus, FILMS_MAX_NUIT films au plus
    (la simulation de jour ne juge pas l'heure : hors_nuit=True)."""
    out = []
    vus = set()
    for c in liste:
        if len(out) >= n:
            break
        if c["chemin"] in vus:                    # deux épisodes dans un fichier : une seule traduction (comme le passage réel)
            continue
        refus = film_refuse(c, sum(x.get("type") == "movie" for x in out), maintenant, hors_nuit, films_max)
        if refus:
            if garder_ecartes and ecartes is not None:
                ecartes.append((c["titre"], refus))
            continue
        s = source_anglaise(c["subs"], c["chemin"])
        if not s:
            if garder_ecartes and ecartes is not None:
                ecartes.append((c["titre"], "pas de sous-titre anglais texte qui aille avec la vidéo (image, aucun, décalé ou tronqué)"))
            continue
        c["champs"], c["source"], c["source_hote"] = s
        vus.add(c["chemin"])
        out.append(c)
    return out


# ------------------------------------------------------------------------------------------------------------------ action
def travail_de_traduction(nom, video=""):
    """st-integres-20261228 : noms successifs relevés dans Bazarr 1.6. Fichier externe : « Translating from … using Lingarr ». Piste
    intégrée : « Extracting and translating from … », puis « Extracted <vidéo>.en.ass » pendant TOUTE la traduction, et à la fin
    seulement « Translated from … using Lingarr »."""
    nom, base = nom or "", os.path.splitext(video or "")[0]
    return "Lingarr" in nom or nom.startswith("Extracting and translating") or bool(base) and nom.startswith("Extracted " + base)


def travaux(bz):
    j = bz.get("/api/system/jobs") or []
    return [x for x in (j.get("data", j) if isinstance(j, dict) else j) if x]


def attendre_travail(bz, debut, avant, video, note=None):
    """Attend la fin de la traduction demandée. `avant` : plus grand job_id d'avant la demande. Le travail est reconnu une fois par son
    nom parmi les nouveaux, puis suivi par son NUMÉRO (Bazarr le renomme en route). -> (completed|failed|introuvable|délai, détail).
    note (st-debit-20261229) : dict où est noté, AU MOMENT où Bazarr l'annonce (« Extracted <vidéo>.en.ass »), le chemin du fichier
    anglais qu'il extrait de la piste intégrée (clé « extrait », chemin vu du conteneur)."""
    limite = time.time() + ATTENTE_MAX_S
    vu = None
    base = os.path.splitext(video or "")[0]
    while time.time() < limite:
        time.sleep(SONDE_S)
        try:
            jobs = travaux(bz)
        except Exception:
            continue
        if note is not None and base and "extrait" not in note:
            for j in jobs:
                nom = j.get("job_name") or ""
                if (j.get("job_id") or 0) > avant and nom.startswith("Extracted " + base + "."):
                    note["extrait"] = nom[len("Extracted "):].strip()
        if vu is None:
            vu = max((j["job_id"] for j in jobs if (j.get("job_id") or 0) > avant and travail_de_traduction(j.get("job_name"), video)),
                     default=None)
        mien = next((j for j in jobs if vu is not None and j.get("job_id") == vu), None)
        if mien and mien.get("status") in ("completed", "failed"):
            return mien["status"], mien.get("progress_message") or ""
        if vu is None and time.time() - debut > 120:
            return "introuvable", "aucun travail de traduction dans la file de Bazarr"
    return "délai", "plus de %d min" % (ATTENTE_MAX_S // 60)


def destination(c):
    base = os.path.splitext(vers_hote(c["chemin"]))[0]
    return base + ".fr.srt"


def empreinte(chemin):
    """[taille, mtime en ns] d'un fichier ORDINAIRE (jamais un lien ni un dossier) ; None sinon."""
    try:
        s = os.lstat(chemin)
    except OSError:
        return None
    return [s.st_size, s.st_mtime_ns] if stat.S_ISREG(s.st_mode) else None


def voisins_anglais(chemin_video):
    """{chemin hôte: empreinte} des fichiers « <vidéo>.en.<ass|ssa|srt|vtt> » présents à côté de la vidéo (chemin vu de Bazarr)."""
    base = os.path.splitext(vers_hote(chemin_video))[0]
    return {p: e for p, e in ((base + ".en." + x, empreinte(base + ".en." + x)) for x in EXT_EXTRAITS) if e}


def extrait_du_passage(c, avant_ext, t0, note, tent):
    """st-debit-20261229 : le fichier anglais que CE passage a fait extraire par Bazarr (piste intégrée), ou None. Il faut tout à la fois :
    source intégrée ; fichier « <vidéo>.en.<ext> » ABSENT avant la demande et écrit depuis (ou bien c'est notre propre extrait d'un essai
    précédent de ce même élément, inchangé à la demande : même chemin, même empreinte notée dans etat.json) ; si Bazarr a annoncé le
    fichier (« Extracted … », noté pendant l'attente), c'est celui-là ; un seul fichier répond. Un .ass qui était là avant : jamais."""
    if avant_ext is None:
        return None
    apres, ancien = voisins_anglais(c["chemin"]), tent.get("extrait") or {}
    miens = [p for p, e in apres.items()
             if p not in avant_ext and e[1] >= (t0 - 2) * 1e9 or p in avant_ext and ancien.get("chemin") == p and ancien.get("empreinte") == avant_ext[p]]
    annonce = vers_hote((note or {}).get("extrait") or "")
    if annonce:
        miens = [p for p in miens if p == annonce]
    return {"chemin": miens[0], "empreinte": apres[miens[0]]} if len(miens) == 1 else None


def retirer_extrait(f, appliquer):
    """st-debit-20261229 : supprime le fichier anglais noté à l'extraction (f["extrait"]) une fois la traduction f contrôlée bonne.
    Seulement s'il est resté tel que noté (même taille, même date), à côté de SA vidéo ; modifié, remplacé ou déplacé : gardé."""
    x = f.get("extrait")
    if not isinstance(x, dict) or x.get("retire"):
        return False
    p, base = str(x.get("chemin") or ""), os.path.splitext(vers_hote(f.get("video") or ""))[0]
    if not base or p not in [base + ".en." + e for e in EXT_EXTRAITS]:
        log("    extrait anglais noté hors de sa vidéo : gardé")
        return False
    e = empreinte(p)
    if e is None:
        log("    extrait anglais déjà absent : %s" % os.path.basename(p))
        return False
    if e != x.get("empreinte"):
        log("    extrait anglais modifié depuis l'extraction : gardé (%s)" % os.path.basename(p))
        return False
    if not appliquer:
        log("    extrait anglais à supprimer (simulation : gardé) : %s" % os.path.basename(p))
        return False
    try:
        os.unlink(p)
    except OSError as err:
        log("    extrait anglais non supprimé (%s) : %s" % (type(err).__name__, os.path.basename(p)))
        return False
    x["retire"] = int(time.time())
    log("    extrait anglais supprimé (fait par ce script pour la traduction, traduction contrôlée bonne) : %s" % os.path.basename(p))
    return True


def traduire(bz, c, etat):
    t0 = time.time()
    dest = destination(c)
    if os.path.exists(dest):
        log("  %s : %s existe déjà, rien à faire" % (c["titre"], os.path.basename(dest)))
        return "existe"
    champs = dict(c["champs"], action="translate", language="fr", type=c["type"], id=str(c["id"]), forced="False", hi="False")
    tent = etat["tentatives"].setdefault(c["cle"], {"essais": 0})
    tent["essais"] = tent.get("essais", 0) + 1
    tent["dernier"] = int(t0)
    tent.pop("relancer", None)
    sauver(etat)
    # st-debit-20261229 : fichiers anglais déjà là AVANT la demande (ils ne seront jamais retirés) ; None = source externe, rien à noter
    avant_ext, note = (voisins_anglais(c["chemin"]) if "subtitles_id" in c["champs"] else None), {}
    try:
        avant = max((j.get("job_id") or 0 for j in travaux(bz)), default=0)
        code = bz.patch("/api/subtitles", champs)
    except urllib.error.HTTPError as e:
        code = e.code
    except Exception as e:
        log("  %s : Bazarr injoignable (%s)" % (c["titre"], type(e).__name__))
        return "echec"
    if code not in (200, 204):
        log("  %s : Bazarr refuse la demande (HTTP %s)" % (c["titre"], code))
        return "echec"
    statut, detail = attendre_travail(bz, t0, avant, c["chemin"], note)
    duree = time.time() - t0
    extrait = extrait_du_passage(c, avant_ext, t0, note, tent)
    if extrait:                                   # noté tout de suite, même en cas d'échec : l'essai suivant le reconnaîtra comme le nôtre
        tent["extrait"] = extrait
    if statut == "completed" and os.path.exists(dest) and marque_lingarr(dest):
        n_src = compter_repliques(c["source_hote"]) if c.get("source_hote") else None
        n_dst = compter_repliques(dest) - 1          # moins la réplique de marque
        egal = "" if n_src is None else (" (source %d : %s)" % (n_src, "identique" if n_src == n_dst else "ÉCART"))
        log("  %s : TRADUIT en %.1f min, %d répliques%s -> %s" % (c["titre"], duree / 60, n_dst, egal, os.path.basename(dest)))
        tent["resultat"] = "traduit"
        etat["faits"].append({"cle": c["cle"], "titre": c["titre"], "fichier": dest, "quand": int(time.time()), "type": c["type"],
                              "id": c["id"], "duree_s": int(duree),
                              # notifs-20261227 : source gardée pour le contrôle de qualité du bilan (chemins, jamais de texte)
                              "video": c["chemin"], "source": c.get("source") or "", "source_hote": c.get("source_hote")})
        if extrait:                               # st-debit-20261229 : retiré par le bilan du matin, une fois la traduction contrôlée bonne
            etat["faits"][-1]["extrait"] = tent.pop("extrait")
            log("    fichier anglais extrait par Bazarr noté : %s (retiré après le contrôle du matin)" % os.path.basename(extrait["chemin"]))
        sauver(etat)
        return "ok"
    log("  %s : ÉCHEC (%s : %s) après %.1f min" % (c["titre"], statut, detail[:200], duree / 60))
    tent["resultat"] = statut
    sauver(etat)
    return "echec"


def notifier(faits, echecs, arret):
    if not faits and not echecs:
        return
    lignes = ["%s" % f for f in faits] + ["échec : %s" % e for e in echecs]
    titre = "Sous-titres traduits cette nuit : %d" % len(faits)
    msg = "Traduction locale (qwen4) en attendant un vrai sous-titre français :\n" + "\n".join(lignes[:12])
    if arret:
        msg += "\nArrêt : %s" % arret
    lc.ntfy(titre, msg, categorie="soustitres", regrouper=False)


def rythme(etat, maintenant):
    """st-rythme-20261228 : (nombre par nuit, raison). N_RAPIDE seulement si au moins PREUVES_MIN traductions des PREUVES_J derniers
    jours ont passé le contrôle du matin, sans aucune ratée ni échec la nuit d'avant. Le moindre doute ramène à N_DEFAUT."""
    recents = [f for f in etat.get("faits") or [] if maintenant - f.get("quand", 0) <= PREUVES_J * 86400]
    rates = sum(f.get("controle") == "rate" for f in recents)
    bons = sum(f.get("controle") == "ok" for f in recents)
    if rates:
        return N_DEFAUT, "%d traduction(s) ratée(s) récemment" % rates
    if (etat.get("derniere_nuit") or {}).get("echecs"):
        return N_DEFAUT, "échec(s) la nuit précédente"
    if bons < PREUVES_MIN:
        return N_DEFAUT, "%d traduction(s) contrôlée(s) bonne(s), il en faut %d" % (bons, PREUVES_MIN)
    return N_RAPIDE, "%d traduction(s) contrôlée(s), toutes bonnes" % bons


def passage(n, hors_nuit, jour=False):
    maintenant = time.time()
    if jour and not de_jour(maintenant):          # st-debit-20261229
        log("passage de jour hors de %s -> %s : rien (la nuit reste au passage de nuit, la soirée reste libre)" % (JOUR_DEBUT, JOUR_FIN))
        return 0
    if not de_nuit(maintenant) and not hors_nuit:
        log("hors de la nuit (%02d:00 -> %02d:00) : rien (--hors-nuit pour un essai à la main)" % (HEURE_DEBUT, HEURE_FIN))
        return 0
    bz, etat = Bazarr(), charger()
    if n is None:
        n, pourquoi = rythme(etat, maintenant)
        log("rythme : %d par nuit (%s)" % (n, pourquoi))
    if jour:
        log("début (passage de jour) : au plus %d traduction(s), dont %d film au plus ; rien de nouveau après %s" % (n, FILMS_MAX_JOUR, JOUR_FIN))
    else:
        log("début : au plus %d traduction(s), arrêt à %02d:00%s" % (n, HEURE_FIN, "" if hors_nuit else
            " ; rien de nouveau après %s (aucun film après %s) : verrou de nuit rendu aux tâches suivantes" % (limite_texte(), limite_texte(MARGE_FILM_LIMITE_MIN))))
    faits, echecs, arret, films, coupes = [], [], "", 0, []
    libre, raison = station_libre()
    lecture, detail = lecture_en_cours()
    if not libre or lecture:
        arret = raison if not libre else detail
        log("arrêt avant de commencer : %s" % arret)
        return 0
    liste, _ = candidats(bz, etat, maintenant)
    log("%d candidat(s) avant contrôle des sous-titres anglais" % len(liste))
    for rang_c, c in enumerate(liste):
        if len(faits) >= n:
            break
        if hors_nuit is False and not avant_fin():
            arret = "moins de %d min avant %02d:00" % (MARGE_MIN, HEURE_FIN); break
        if hors_nuit is False and limite_passee():   # st-suite-20261228 : budget de temps sous le verrou commun de nuit
            arret = "heure limite %s passée, %d candidat(s) laissé(s) à la nuit suivante" % (limite_texte(), len(liste) - rang_c); break
        if jour and not de_jour():                # st-debit-20261229 : la soirée reste libre
            arret = "fin de la fenêtre de jour (%s), %d candidat(s) laissé(s) à la suite" % (JOUR_FIN, len(liste) - rang_c); break
        if film_refuse(c, films, None, hors_nuit, FILMS_MAX_JOUR if jour else None):   # st-films-20261228 : 2 films au plus, aucun après 06:00 ; les épisodes continuent
            continue
        libre, raison = station_libre()
        if not libre:
            arret = "station occupée (%s)" % raison; break
        lecture, detail = lecture_en_cours()
        if lecture:
            arret = "lecture en cours sur la box"; break
        s = source_anglaise(c["subs"], c["chemin"])
        if not s:
            continue
        c["champs"], c["source"], c["source_hote"] = s
        log("%s (%s, %s, source %s)" % (c["titre"], PALIERS.get(c.get("palier"), "?"), c["raison"], c["source"]))
        r = traduire(bz, c, etat)
        if c["type"] == "movie" and r in ("ok", "echec"):
            films += 1
        if r == "ok":
            faits.append(c["titre"])
        elif r == "echec":
            libre, raison = station_libre()
            if jour and not libre and raison != EN_COURS:
                # st-debit-20261229 : de jour, la station s'est mise au travail pendant la traduction (le relais a refusé la suite) : ce
                # n'est pas un échec de la traduction. L'essai est rendu (sinon ESSAIS_MAX coupures écartaient l'élément pour de bon,
                # et une seule pour RELANCE_J jours) ; le passage s'arrête, l'élément revient au passage suivant.
                tent = etat["tentatives"].setdefault(c["cle"], {"essais": 1})
                tent.update(essais=max(0, tent.get("essais", 1) - 1), relancer=True, resultat="coupé (station occupée)")
                sauver(etat)
                coupes.append(c["titre"])
                log("  %s : essai rendu, la station s'est mise au travail (%s)" % (c["titre"], raison))
                arret = "station occupée (%s)" % raison; break
            echecs.append(c["titre"])
            if not libre:
                arret = "station occupée (%s)" % raison; break
            if len(echecs) >= 2:
                arret = "deux échecs"; break
    log("fin : %d traduit(s), %d échec(s)%s" % (len(faits), len(echecs), (" ; arrêt : " + arret) if arret else ""))
    if os.path.exists(BILAN_TIMER):               # notifs-20261227 : le bilan de 07:05 fera UNE notification (contrôle compris)
        # audit-6-7-20261228 (point 6) : seul le passage de NUIT (minuterie, sans --hors-nuit) écrit la mémoire des échecs que lit
        # rythme() ; un essai à la main (--hors-nuit) la lit sans la modifier.
        if jour:
            # st-debit-20261229 : mémoire À PART des passages de jour (échecs dits par le bilan du matin) ; rythme() ne la lit pas
            etat["jour"] = [x for x in etat.get("jour") or [] if isinstance(x, dict)][-(JOUR_MEMOIRE - 1):] + [
                {"quand": int(maintenant), "faits": len(faits), "echecs": echecs, "coupes": coupes, "arret": arret}]
            sauver(etat)
            log("passage de jour : mémoire de la nuit (derniere_nuit) laissée telle quelle")
        elif hors_nuit:
            log("essai à la main (--hors-nuit) : mémoire de la nuit (derniere_nuit) laissée telle quelle")
        else:
            etat["derniere_nuit"] = {"quand": int(maintenant), "echecs": echecs, "arret": arret}
            sauver(etat)
        log("notification laissée au bilan du matin (%s)" % os.path.basename(BILAN_TIMER))
    else:
        notifier(faits, echecs, arret)
    return 0


def heure_limite(marge):
    t = datetime.datetime(2000, 1, 1, HEURE_FIN) - datetime.timedelta(minutes=marge)
    return "%02d:%02d" % (t.hour, t.minute)


def simuler(n, tous, jour=False):
    bz, etat = Bazarr(), charger()
    if n is None:
        n, pourquoi = rythme(etat, time.time())
        print("Rythme : %d par nuit (%s)" % (n, pourquoi))
    liste, ecartes = candidats(bz, etat, time.time(), garder_ecartes=tous)
    choisis = avec_source(liste, n, tous, ecartes, films_max=FILMS_MAX_JOUR if jour else None)
    par_palier = {}
    for c in liste:
        par_palier[c.get("palier", 2)] = par_palier.get(c.get("palier", 2), 0) + 1
    print("SIMULATION : rien n'est demandé à Bazarr. Station : %s ; box : %s" % (
        "libre" if station_libre()[0] else "occupée (%s)" % station_libre()[1], lecture_en_cours()[1]))
    print("%d candidat(s) avant contrôle des sous-titres anglais (%s)" % (len(liste), ", ".join(
        "%s : %d" % (PALIERS[k], par_palier[k]) for k in sorted(par_palier))))
    if jour:                                      # st-debit-20261229
        print("Au prochain passage de jour (au plus %d, dont %d film au plus, entre %s et %s, box sans lecture et station libre) :" % (
            n, FILMS_MAX_JOUR, JOUR_DEBUT, JOUR_FIN))
    else:
        print("Cette nuit (au plus %d, dont %d film(s) au plus, aucun film après %s, rien de nouveau après %s : heure limite, verrou de nuit "
              "rendu aux tâches suivantes) :" % (n, FILMS_MAX_NUIT, min(heure_limite(MARGE_FILM_MIN), limite_texte(MARGE_FILM_LIMITE_MIN)),
                                                 min(heure_limite(MARGE_MIN), limite_texte())))
    for c in choisis:
        print("  - %s [%s ; %s] source %s -> %s" % (c["titre"], PALIERS.get(c.get("palier"), "?"), c["raison"], c["source"],
                                                   os.path.basename(destination(c))))
    if tous:
        par = {}
        for t, r in ecartes:
            par.setdefault(r if not r.startswith("arrivé") else "arrivé depuis moins de 48 h", []).append(t)
        print("Écartés :")
        for r, ts in sorted(par.items(), key=lambda x: -len(x[1])):
            print("  %4d  %s (ex. %s)" % (len(ts), r, ", ".join(ts[:3])))
    return 0


def retour(appliquer):
    subprocess.run(["systemctl", "disable", "--now", "media-st-traduire.timer"], check=False)
    subprocess.run(["systemctl", "disable", "--now", "media-st-traduire-bilan.timer"], check=False, stderr=subprocess.DEVNULL)   # notifs-20261227
    subprocess.run(["systemctl", "disable", "--now", "media-st-traduire-jour.timer"], check=False, stderr=subprocess.DEVNULL)    # st-debit-20261229
    log("retour : minuteries media-st-traduire.timer, media-st-traduire-jour.timer et media-st-traduire-bilan.timer arrêtées")
    bz, etat = Bazarr(), charger()
    for f in etat.get("faits", []):
        p = f["fichier"]
        if not (os.path.exists(p) and marque_lingarr(p)):
            continue
        if not appliquer:
            print("encore en place : %s" % p)
            continue
        code = supprimer_par_bazarr(bz, f)
        log("retour : %s supprimé par Bazarr (HTTP %s)" % (os.path.basename(p), code))
    return 0


def supprimer_par_bazarr(bz, f):
    """Fait supprimer par Bazarr (DELETE, inscrit dans son historique) la traduction f (entrée de etat["faits"]). -> code HTTP."""
    cont = chemin_conteneur(f["fichier"])
    champs = {"language": "fr", "forced": "False", "hi": "False", "path": cont}
    try:
        if f["type"] == "episode":
            ep = (bz.get("/api/episodes", {"episodeid[]": [f["id"]]}) or {}).get("data") or [{}]
            champs.update(seriesid=str(ep[0].get("sonarrSeriesId", "")), episodeid=str(f["id"]))
            return bz.delete("/api/episodes/subtitles", champs)
        champs.update(radarrid=str(f["id"]))
        return bz.delete("/api/movies/subtitles", champs)
    except urllib.error.HTTPError as e:
        return e.code
    except Exception as e:
        return type(e).__name__


def chemin_conteneur(p):
    return next((c + p[len(h):] for h, c in HOTE_VERS_CONTENEUR if p.startswith(h + "/")), p)


def demandes_lingarr(lg, cont):
    """Demandes TERMINÉES de Lingarr, vers le français, dont le fichier traduit est EXACTEMENT cont (chemin vu du conteneur Bazarr).
    Jamais une demande en cours ni celle d'un autre titre : ni le titre affiché ni un chemin approchant ne suffisent."""
    out = []
    for page in range(1, LINGARR_PAGES_MAX + 1):
        d = lg.get("/requests", {"pageNumber": page})
        items = d.get("items") if isinstance(d, dict) else None
        if not items:
            break
        out += [x for x in items if isinstance(x, dict) and type(x.get("id")) is int and x.get("translatedSubtitle") == cont
                and x.get("targetLanguage") == "fr" and x.get("status") == "Completed"]
        if page * (d.get("pageSize") or len(items)) >= (d.get("totalCount") or 0):
            break
    return out


def oublier_dans_lingarr(bz, f):
    """st-cache-20261229 : fait oublier à Lingarr la traduction rejetée de f (entrée de etat["faits"]), par sa voie prévue (POST remove, qui
    emporte ses lignes). Sans cela Lingarr la ressert telle quelle à l'essai suivant et le titre échoue deux fois avec le même défaut.
    -> identifiants oubliés. Tolérant : Lingarr muet, clé absente, réponse inattendue = noté dans le journal, le bilan continue."""
    lg = getattr(bz, "lingarr", None)
    if lg is None:
        log("    Lingarr : pas de clé (configuration de Bazarr), traduction rejetée non oubliée : l'essai suivant peut la resservir")
        return []
    cont, faits = chemin_conteneur(f["fichier"]), []
    try:
        trouvees = demandes_lingarr(lg, cont)
        for x in trouvees:
            corps = lg.get("/%d" % x["id"])
            # relue juste avant l'envoi : c'est bien cette demande, de ce fichier, terminée
            if not isinstance(corps, dict) or corps.get("id") != x["id"] or corps.get("translatedSubtitle") != cont or corps.get("status") != "Completed":
                log("    Lingarr : demande n° %d changée entre-temps, laissée" % x["id"])
                continue
            for k in ("lines", "events", "progress"):
                corps.pop(k, None)
            code = lg.post("/remove", corps)
            try:
                lg.get("/%d" % x["id"])
                log("    Lingarr : demande n° %d toujours là après la demande d'oubli (HTTP %s)" % (x["id"], code))
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    raise
                faits.append(x["id"])
        if faits:
            log("    Lingarr : traduction rejetée oubliée (demande n° %s) : l'essai suivant retraduira" % ", ".join(str(i) for i in faits))
        elif not trouvees:
            log("    Lingarr : aucune demande terminée pour ce fichier, rien à oublier")
    except Exception as e:
        log("    Lingarr ne répond pas comme attendu (%s) : traduction rejetée non oubliée, l'essai suivant peut la resservir" % (
            "HTTP %s" % e.code if isinstance(e, urllib.error.HTTPError) else type(e).__name__))
    return faits


def cache_lingarr(f):
    """st-cache-20261229 : lignes traduites que Lingarr garde pour la traduction f -> [(position, texte)], dernière demande terminée de ce
    fichier exactement. LECTURE seule de sa base (mode=ro). None si base absente, illisible ou demande introuvable."""
    if not os.path.isfile(LINGARR_BASE):
        return None
    try:
        import sqlite3
        c = sqlite3.connect("file:" + urllib.parse.quote(LINGARR_BASE) + "?mode=ro", uri=True, timeout=5)
        try:
            r = c.execute("select id from translation_requests where translated_subtitle = ? and target_language = 'fr' and status = 2 "
                          "order by id desc limit 1", (chemin_conteneur(f["fichier"]),)).fetchone()
            if not r:
                return None
            return [(int(p), t or "") for p, t in c.execute(
                "select position, target from translation_request_lines where translation_request_id = ? order by position", (r[0],))]
        finally:
            c.close()
    except Exception:
        return None


RE_ACCOLADES = re.compile(r"\{([^{}]*)\}")


def serre(t):
    return re.sub(r"\s+", " ", texte_sans_balises(t)).strip().lower()


def texte_sans_balises(t):
    return re.sub(r"<[^>]*>", "", t)


def passages_perdus(cache, dst):
    """[(indice dans dst, texte perdu)] : répliques dont un passage ENTRE ACCOLADES rendu par Lingarr a disparu du fichier. Cause relevée le 29/12 : le modèle
    écrit parfois « {j'épargne} la vie à … » ; Bazarr range ce texte dans une réplique pysubs2 où « {…} » est un bloc de style ASS, et
    l'écriture en .srt efface tout le bloc : la réplique perd des mots sans qu'aucun autre contrôle le voie. Une vraie balise de style
    ({\\i1}, {\\an8}) n'est pas un passage : elle commence par « \\ »."""
    out = []
    for pos, cible in cache or []:
        if not 0 <= pos < len(dst):
            continue
        fichier = serre(dst[pos][2])
        for g in RE_ACCOLADES.findall(cible):
            if g.lstrip().startswith("\\") or not re.search(r"[^\W\d_]", g):
                continue
            if serre(g) not in fichier:
                out.append((pos, g.strip()))
                break
    return out


def signaler_amputees(f):
    """Répliques amputées de la traduction f, contrôlée bonne : -> [(numéro de réplique, texte perdu)], dit au journal. SIGNALE seulement
    (décision du propriétaire, 29/12) : ne change ni le résultat du contrôle, ni le rythme, ni le fichier, et ne demande aucun nouvel
    essai. Les positions de Lingarr sont les rangs des répliques de la source : appelée seulement quand le contrôle a trouvé le même
    nombre de répliques (ou pas de source). Toute erreur : rien à signaler."""
    try:
        cache = cache_lingarr(f)
        if not cache:
            return []
        with open(f["fichier"], encoding="utf-8", errors="replace") as fh:
            perdus = passages_perdus(cache, lire_srt(fh.read()))
        rang = 2 if marque_lingarr(f["fichier"]) else 1      # numéro tel qu'on le lit dans le fichier : la réplique de marque porte le 1
        perdus = [(i + rang, t) for i, t in perdus]
    except Exception as e:
        log("    contrôle des répliques amputées impossible (%s)" % type(e).__name__)
        return []
    for num, t in perdus:
        log("    %s : réplique %d amputée d'un passage entre accolades : « %s » (signalé, rien n'est retiré)" % (f["titre"], num, t[:120]))
    return perdus


# ------------------------------------------------------------------------------------------------------------------ bilan (notifs-20261227, point 3)
RE_HORO = re.compile(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)")


def lire_srt(texte):
    """Texte SRT -> [(début_ms, fin_ms, texte)] ; la réplique de marque de Lingarr est écartée. Tolérant (BOM, fins de ligne, numéros absents)."""
    out = []
    for bloc in re.split(r"\n\s*\n", texte.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")):
        lignes = bloc.strip("\n").split("\n")
        for i, l in enumerate(lignes):
            g = RE_HORO.search(l)
            if g:
                v = [int(x) for x in g.groups()]
                deb = ((v[0] * 60 + v[1]) * 60 + v[2]) * 1000 + v[3]
                fin = ((v[4] * 60 + v[5]) * 60 + v[6]) * 1000 + v[7]
                out.append((deb, fin, "\n".join(lignes[i + 1:]).strip()))
                break
    if out and MARQUE.lower() in out[0][2].lower():
        out = out[1:]
    return out


def mots(t):
    return re.findall(r"[a-zà-öø-ÿ]+(?:'[a-z]+)?", re.sub(r"<[^>]*>|\{[^}]*\}", " ", t.lower()))


def reste_anglais(t):
    """Réplique restée en anglais : au moins 4 mots, dont une nette majorité de mots anglais courants et presque aucun mot français courant."""
    m = mots(t)
    if len(m) < 4:
        return False
    en, fr = sum(w in MOTS_EN for w in m), sum(w in MOTS_FR for w in m)
    return en >= 2 and en >= 2 * fr + 1


def texte_nu(t):
    return re.sub(r"<[^>]*>|\{[^}]*\}", "", t).strip()


def recales():
    """chaine-langues-20261228 : sous-titres dont st-calage.py a changé les horodatages (journal, LECTURE seule ; remis par --retour exclus)."""
    j = lire_json(CALAGE_JOURNAL)
    return {x.get("fichier") for x in j if isinstance(x, dict) and not x.get("remis")} if isinstance(j, list) else set()


def controle_qualite(src, dst, recale=False):
    """Compare une traduction (liste lire_srt) à sa source (liste ou None si introuvable). -> liste de défauts (vide = bonne).
    recale (chaine-langues-20261228) : st-calage.py (06:20) a recalé la traduction ou sa source avant le bilan (07:05) ; les horodatages
    diffèrent alors EXPRÈS : sans cela la traduction était jugée ratée, supprimée, retraduite la nuit suivante, recalée, supprimée encore."""
    d, n = [], len(dst)
    if n == 0:
        return ["traduction vide"]
    if src is not None:
        if len(src) != n:
            d.append("répliques : %d au lieu de %d" % (n, len(src)))
        else:
            # st-rapide-20261229 : égalité stricte = une piste .ass relue 1 ms plus tard par ffmpeg faisait rater toute la traduction
            ecarts = sum(1 for a, b in zip(src, dst) if abs(a[0] - b[0]) > TOLERANCE_HORO_MS or abs(a[1] - b[1]) > TOLERANCE_HORO_MS)
            if ecarts and not recale:
                d.append("horodatages différents (%d répliques)" % ecarts)
    vides = sum(1 for i, x in enumerate(dst) if not texte_nu(x[2]) and (src is None or len(src) != n or texte_nu(src[i][2])))
    if vides:
        d.append("%d réplique(s) vide(s)" % vides)
    anglais = sum(1 for x in dst if reste_anglais(x[2]))
    if anglais > max(SEUIL_ANGLAIS[0], int(SEUIL_ANGLAIS[1] * n)):
        d.append("%d répliques restées en anglais" % anglais)
    meme = len(src) == n if src is not None else False
    parasites = balises = 0
    balises_vues = set()
    for i, x in enumerate(dst):
        bas = x[2].lower()
        autre = src[i][2].lower() if meme else ""
        if any(re.search(p, bas, re.M) and not re.search(p, autre, re.M) for p in PARASITES):
            parasites += 1
        for b in re.findall(r"</?([a-z][\w-]*)", bas):
            if b not in BALISES_SRT and ("<" + b) not in autre and ("</" + b) not in autre:
                balises += 1
                balises_vues.add(b)
    if parasites:
        d.append("texte parasite dans %d réplique(s)" % parasites)
    if balises:
        d.append("balises inconnues (%s)" % ", ".join(sorted(balises_vues)[:4]))
    if src:
        ls, ld = sum(len(texte_nu(x[2])) for x in src), sum(len(texte_nu(x[2])) for x in dst)
        if ls and not SEUIL_LONGUEUR[0] <= ld / ls <= SEUIL_LONGUEUR[1]:
            d.append("longueur totale %.0f %% de la source" % (100.0 * ld / ls))
        if meme:
            aberrantes = sum(1 for a, b in zip(src, dst) if len(texte_nu(a[2])) >= 20 and not 0.2 <= len(texte_nu(b[2])) / len(texte_nu(a[2])) <= 4)
            if aberrantes > max(SEUIL_ECARTS[0], int(SEUIL_ECARTS[1] * n)):
                d.append("%d répliques de longueur aberrante" % aberrantes)
    else:
        moy = sum(len(texte_nu(x[2])) for x in dst) / float(n)
        if moy > 120:
            d.append("répliques anormalement longues (moyenne %.0f caractères)" % moy)
    return d


def lire_source(f):
    """Texte SRT de la source anglaise de l'entrée f de etat["faits"] : fichier externe, sinon piste intégrée extraite par ffmpeg DANS le conteneur
    Bazarr (lecture seule). None si introuvable."""
    h = f.get("source_hote")
    if h:
        try:
            with open(h, encoding="utf-8", errors="replace") as fh:
                return fh.read()
        except OSError:
            return None
    g = re.search(r"intégré piste (\d+)", f.get("source") or "")
    if g and f.get("video") and not (EXCLURE_DEBRID and sur_debrid(f["video"])):   # st-traduire-debrid-20261230 : jamais relue sur AllDebrid (fichier entier)
        try:
            p = subprocess.run(["docker", "exec", "media-bazarr", "ffmpeg", "-v", "error", "-i", f["video"], "-map", "0:" + g.group(1), "-f", "srt", "-"],
                               capture_output=True, text=True, timeout=120)
            return p.stdout if p.returncode == 0 and p.stdout.strip() else None
        except (OSError, subprocess.SubprocessError):
            return None
    return None


def verifier_fait(f):
    """-> (défauts, avec_source). Fichier absent : défaut « traduction absente »."""
    try:
        with open(f["fichier"], encoding="utf-8", errors="replace") as fh:
            dst = lire_srt(fh.read())
    except OSError:
        return ["traduction absente"], False
    t = lire_source(f)
    src = lire_srt(t) if t else None
    return controle_qualite(src, dst, bool({f.get("fichier"), f.get("source_hote")} & recales())), src is not None


def signaler_langue(f):
    """st-qualite-20261228 : mots inexistants ou restés en anglais dans la traduction f. -> (à relire, mots). SIGNALE seulement : ne change
    ni le résultat du contrôle, ni le rythme, ni le fichier. Toute erreur : rien à signaler."""
    try:
        with open(f["fichier"], encoding="utf-8", errors="replace") as fh:
            dst = [x[2] for x in lire_srt(fh.read())]
        t = lire_source(f)
        relire, m = SL.a_relire(dst, [x[2] for x in lire_srt(t)] if t else None)
    except Exception as e:
        log("    contrôle de langue impossible (%s)" % type(e).__name__)
        return False, []
    if m is None:
        log("    contrôle de langue impossible (dictionnaire absent)")
    elif m:
        log("    mots douteux (%d)%s : %s" % (len(m), ", à relire" if relire else "", ", ".join(m[:12])))
    return relire, m or []


ACTIONS_FOURNISSEUR = {1, 2, 3, 4}   # historique de Bazarr : téléchargé, téléchargé à la main, mis à niveau, déposé à la main
ACTION_TRADUIT = 6                   # « translated » ; 0 (supprimé), 5 (synchronisé) et 7 (extrait) ne disent pas d'où vient le contenu


def origine_bazarr(bz, f):
    """st-rapide-20261229 : d'où vient le contenu ACTUEL du sous-titre français de f, d'après l'historique de Bazarr (GET, lecture seule ;
    le plus récent d'abord). -> "fournisseur", "traduction", ou None si l'historique est illisible ou muet. La marque seule ne suffit
    pas : une traduction ratée qui l'aurait perdue (marque coupée dans Bazarr, fichier réécrit) serait gardée pour toujours."""
    try:
        bz = bz or Bazarr()
        d = bz.get("/api/episodes/history", {"episodeid": f["id"]}) if f["type"] == "episode" else bz.get("/api/movies/history", {"radarrid": f["id"]})
        p = f["fichier"]
        cont = next((c + p[len(h):] for h, c in HOTE_VERS_CONTENEUR if p.startswith(h + "/")), p)
        for x in (d or {}).get("data") or []:
            lg = x.get("language")
            if not isinstance(lg, dict) or lg.get("code2") != "fr" or lg.get("forced") or x.get("subtitles_path") not in (None, "", cont):
                continue
            a = int(x.get("action"))
            if a == ACTION_TRADUIT:
                return "traduction"
            if a in ACTIONS_FOURNISSEUR:
                return "fournisseur"
    except (Exception, SystemExit):
        pass
    return None


def anglais_du_fichier(f):
    """Nombre de répliques restées en anglais dans le fichier de f s'il dépasse le seuil du contrôle de qualité, sinon 0. Lecture seule."""
    try:
        with open(f["fichier"], encoding="utf-8", errors="replace") as fh:
            dst = lire_srt(fh.read())
    except OSError:
        return 0
    n = sum(1 for x in dst if reste_anglais(x[2]))
    return n if n > max(SEUIL_ANGLAIS[0], int(SEUIL_ANGLAIS[1] * len(dst))) else 0


def liste_titres(titres, max_=8):
    t = sorted(titres)
    return ", ".join(t[:max_]) + (" et %d autre(s)" % (len(t) - max_) if len(t) > max_ else "")


def bilan(appliquer):
    """Contrôle de qualité des traductions de la nuit, retrait des ratées par Bazarr, UNE notification. --simuler : ne modifie ni n'envoie rien."""
    maintenant = time.time()
    SIMULATION[0] = not appliquer
    bz, etat = (Bazarr() if appliquer else None), charger()
    a_voir = [f for f in etat.get("faits", []) if f.get("controle") is None and maintenant - f.get("quand", 0) <= BILAN_FENETRE_H * 3600
              or f.get("controle") == "rate" and f.get("retire") is False]
    log("bilan%s : %d traduction(s) à contrôler" % ("" if appliquer else " (simulation)", len(a_voir)))
    reussis, retires, restants, a_relire, remplaces, douteux_origine, pas_francais, amputees = [], [], [], [], [], [], [], []
    for f in a_voir:
        # st-rapide-20261229 : le fichier n'est plus la traduction (Bazarr a posé à sa place un sous-titre français d'un fournisseur :
        # plus de réplique de marque). Le comparer à l'anglais le faisait juger « raté » et SUPPRIMER, puis retraduire. Il est gardé.
        # La marque ne décide pas seule : l'historique de Bazarr dit si le dernier contenu est un fournisseur ou notre traduction.
        if f.get("controle") is None and os.path.exists(f["fichier"]) and not marque_lingarr(f["fichier"]):
            orig = origine_bazarr(bz, f)
            if orig != "traduction":
                if orig:
                    log("  %s : remplacée par un sous-titre français d'un fournisseur (plus la marque de Lingarr, historique de Bazarr) : "
                        "gardé, pas comparé à l'anglais" % f["titre"])
                    remplaces.append(f["titre"])
                else:
                    log("  %s : plus la marque de Lingarr et historique de Bazarr illisible : gardé dans le doute, à vérifier" % f["titre"])
                    douteux_origine.append(f["titre"])
                f.update(controle="remplace", origine=orig or "inconnue")
                # le contrôle de langue reste actif sur un fichier sans marque : il signale, il ne retire jamais
                relire, douteux = signaler_langue(f)
                f["mots_douteux"] = len(douteux)
                if relire:
                    a_relire.append((f["titre"], douteux))
                en = anglais_du_fichier(f)
                if en:
                    log("    %d répliques en anglais dans ce fichier nommé français : signalé, rien n'est retiré" % en)
                    pas_francais.append("%s (%d répliques en anglais)" % (f["titre"], en))
                continue
            log("  %s : plus la marque de Lingarr, mais Bazarr dit que c'est toujours notre traduction : contrôlée comme les autres" % f["titre"])
        if f.get("controle") == "rate":
            defauts, avec = f.get("defauts") or ["défaut déjà constaté"], True
        else:
            defauts, avec = verifier_fait(f)
        if not defauts:
            log("  %s : bonne%s" % (f["titre"], "" if avec else " (source introuvable : comparaison aux horodatages impossible)"))
            f["controle"] = "ok"
            reussis.append(f["titre"])
            retirer_extrait(f, appliquer)         # st-debit-20261229 : le .en.ass extrait pour cette traduction, pas un autre
            relire, douteux = signaler_langue(f)
            f["mots_douteux"] = len(douteux)
            if relire:
                a_relire.append((f["titre"], douteux))
            perdus = signaler_amputees(f)         # st-cache-20261229 : signalé, jamais un motif de retrait
            f["amputees"] = len(perdus)
            if perdus:
                amputees.append((f["titre"], perdus))
            continue
        log("  %s : RATÉE (%s)" % (f["titre"], " ; ".join(defauts)))
        tent = etat["tentatives"].setdefault(f["cle"], {"essais": 1})
        essais = tent.get("essais", 1)
        suite = "nouvel essai la nuit suivante" if essais < ESSAIS_MAX else "abandon après %d essais" % essais
        if not appliquer:
            retires.append((f["titre"], defauts[0], suite + " (simulation : rien n'est supprimé)"))
            continue
        if not f.get("lingarr_oublie"):          # st-cache-20261229 : une fois par traduction rejetée, que Bazarr arrive ou non à supprimer le fichier
            f["lingarr_oublie"] = oublier_dans_lingarr(bz, f)
        code = supprimer_par_bazarr(bz, f) if os.path.exists(f["fichier"]) else 200
        if os.path.exists(f["fichier"]):
            log("    suppression par Bazarr refusée (HTTP %s) : le fichier reste, nouvel essai demain matin" % code)
            f.update(controle="rate", retire=False, defauts=defauts)
            restants.append((f["titre"], defauts[0]))
            continue
        log("    supprimée par Bazarr (HTTP %s) ; %s" % (code, suite))
        f.update(controle="rate", retire=True, defauts=defauts)
        if essais < ESSAIS_MAX:
            tent["relancer"] = True
            if isinstance(f.get("extrait"), dict):   # st-debit-20261229 : l'essai suivant reconnaîtra son propre extrait (rien n'est supprimé ici)
                tent["extrait"] = {k: f["extrait"].get(k) for k in ("chemin", "empreinte")}
        retires.append((f["titre"], defauts[0], suite))
    nuit = etat.get("derniere_nuit") or {}
    echecs = nuit.get("echecs") or [] if maintenant - nuit.get("quand", 0) <= BILAN_FENETRE_H * 3600 and not nuit.get("signale") else []
    # st-debit-20261229 : échecs des passages de jour depuis le dernier bilan (mémoire à part, jamais derniere_nuit)
    jours = [p for p in etat.get("jour") or [] if isinstance(p, dict) and not p.get("signale") and maintenant - p.get("quand", 0) <= BILAN_FENETRE_H * 3600]
    echecs_jour = [t for p in jours for t in p.get("echecs") or []]
    if appliquer:
        if nuit:
            nuit["signale"] = True
        for p in jours:
            p["signale"] = True
        sauver(etat)
    n = len(reussis) + len(retires) + len(restants) + len(remplaces) + len(douteux_origine)
    if not n and not echecs and not echecs_jour:
        log("bilan : rien à dire, aucune notification")
        return 0
    titre = "Sous-titres de la nuit : %d traduit%s, %d réussi%s, %d retiré%s" % (n, "s" if n > 1 else "", len(reussis), "s" if len(reussis) > 1 else "",
                                                                                 len(retires) + len(restants), "s" if len(retires) + len(restants) > 1 else "")
    lignes = []
    if reussis:
        lignes.append("Réussis : %s." % liste_titres(reussis))
    if a_relire:
        lignes.append("Français à relire (mots douteux, rien n'est retiré) : %s." % " ; ".join(
            "%s (%s)" % (t, ", ".join(m[:4])) for t, m in a_relire[:5]) + (" Et %d autre(s)." % (len(a_relire) - 5) if len(a_relire) > 5 else ""))
    if amputees:
        lignes.append("Répliques amputées d'un passage (signalé, rien n'est retiré) : %s." % " ; ".join(
            "%s (%s)" % (t, ", ".join("réplique %d : « %s »" % (n_, x[:60]) for n_, x in p[:3]) + (", et %d autre(s)" % (len(p) - 3) if len(p) > 3 else ""))
            for t, p in amputees[:5]) + (" Et %d autre(s) titre(s)." % (len(amputees) - 5) if len(amputees) > 5 else ""))
    if remplaces:
        lignes.append("Remplacée depuis par un autre sous-titre français (gardé tel quel) : %s." % liste_titres(remplaces))
    if douteux_origine:
        lignes.append("Sans la marque de traduction et origine non confirmée par Bazarr (gardé, à vérifier) : %s." % liste_titres(douteux_origine))
    if pas_francais:
        lignes.append("Gardé mais pas en français, à vérifier : %s." % " ; ".join(pas_francais[:5]))
    for t, raison, suite in retires:
        lignes.append("Retirée : %s (%s) ; %s." % (t, raison, suite))
    for t, raison in restants:
        lignes.append("À retirer : %s (%s), Bazarr n'a pas pu la supprimer." % (t, raison))
    if echecs:
        lignes.append("Pas traduits (échec de Bazarr ou Lingarr) : %s." % liste_titres(echecs))
    if nuit.get("arret") and echecs:
        lignes.append("Arrêt : %s." % nuit["arret"])
    if echecs_jour:
        lignes.append("Pas traduits de jour (échec de Bazarr ou Lingarr) : %s." % liste_titres(echecs_jour))
    msg = "\n".join(lignes)
    if not appliquer:
        print("SIMULATION, notification non envoyée :\n  " + titre + "\n  " + msg.replace("\n", "\n  "))
        return 0
    envoye = lc.ntfy(titre, msg, categorie="soustitres", regrouper=False)
    log("bilan : notification %s" % ("envoyée" if envoye else "NON envoyée"))
    return 0


# ------------------------------------------------------------------------------------------------------------------ couverture des films (st-films-20261228)
OCR_DONNEES = os.environ.get("ST_TRADUIRE_OCR", RACINE + "/donnees/st-ocr")   # données de st-ocr-pgs.py, LECTURE seule
CODECS_IMAGE = {"hdmv_pgs_subtitle", "pgs", "dvd_subtitle", "vobsub", "dvb_subtitle"}
MKVMERGE_CODECS = {"SubRip/SRT": "subrip", "SubStationAlpha": "ass", "WebVTT": "webvtt", "Timed Text": "mov_text", "HDMV PGS": "pgs",
                   "VobSub": "vobsub"}


def classer_film(subs, codecs):
    """-> « fr-texte » | « fr-image » | « en-seul » | « en-image » | « rien » pour un film (sous-titres Bazarr ; codecs {index: codec},
    None = inconnus). FR et EN non forcés seulement ; un .srt externe est du texte ; une piste intégrée de codec inconnu compte comme texte
    pour FR (on ne promet pas d'OCR) et comme « en-seul » pour EN (la nuit vérifie le codec avant de traduire). Pure (essai hors ligne)."""
    def nature(s):
        if s.get("path"):
            return "texte"
        c = (codecs or {}).get(int(s["embedded_track_id"])) if s.get("embedded_track_id") is not None else None
        return "image" if c in CODECS_IMAGE else "texte"
    fr = [nature(s) for s in subs or [] if (s.get("code2") or "") == "fr" and not s.get("forced")]
    if "texte" in fr:
        return "fr-texte"
    if fr:
        return "fr-image"
    en = [nature(s) for s in subs or [] if (s.get("code2") or "") == "en" and not s.get("forced")]
    if "texte" in en:
        return "en-seul"
    return "en-image" if en else "rien"


def codecs_film(chemin_conteneur, cache):
    """Codecs des pistes de sous-titres : cache-pistes.json de st-ocr-pgs.py (mkvmerge -J, même empreinte), sinon ffprobe dans Bazarr."""
    h = vers_hote(chemin_conteneur)
    try:
        st_ = os.stat(h)
        t = cache.get("%s|%d|%d" % (h, st_.st_size, st_.st_mtime_ns))
    except OSError:
        return None
    if t:
        return {x["id"]: MKVMERGE_CODECS.get(x.get("codec"), x.get("codec") or "") for x in t if x.get("type") == "subtitles"}
    return codecs_integres(chemin_conteneur) or None


def couverture_films():
    """LECTURE seule : couverture française des films en VO (origine non française d'après Radarr, fichier présent)."""
    bz, etat, maintenant = Bazarr(), charger(), time.time()
    rad = {m["id"]: m for m in arr(RADARR, "RADARR_API_KEY", "/movie") or [] if m.get("hasFile")}
    d = bz.get("/api/movies", {"start": 0, "length": -1}) or {}
    films = {m["radarrId"]: m for m in (d.get("data", []) if isinstance(d, dict) else d)}
    cache = lire_json(OCR_DONNEES + "/cache-pistes.json") or {}
    ocr = {k for k, v in ((lire_json(OCR_DONNEES + "/index.json") or {}).get("entrees") or {}).items() if v.get("type") == "movie" and not v.get("forcee")}
    liste, _ = candidats(bz, etat, maintenant)
    entendues = LE.charger()
    file_ = {c["id"]: c for c in liste if c["type"] == "movie"}
    cases, ex = {}, {}
    for rid, f in rad.items():
        if origine(f) == "french":
            continue
        m = films.get(rid) or {}
        if not m.get("path"):
            k = "absent de Bazarr"
        else:
            emb = any(s.get("embedded_track_id") is not None for s in m.get("subtitles") or [])
            k = classer_film(m.get("subtitles"), codecs_film(m["path"], cache) if emb else {})
        if k == "fr-image":
            k += " (OCR fait)" if "movie:%d" % rid in ocr else " (OCR à faire)"
        if k == "en-seul":
            c = file_.get(rid)
            fait = (etat["tentatives"].get("m%d" % rid) or {}).get("resultat")
            k += " : " + ("dans la file de nuit, " + PALIERS[c["palier"]] if c else "traduit (en attente de Bazarr)" if fait == "traduit"
                          else "hors file (%s)" % raison_hors_file(f, m, etat, maintenant, entendues))
        cases[k] = cases.get(k, 0) + 1
        ex.setdefault(k, []).append(f.get("title") or "?")
    total = sum(cases.values())
    print("Films en VO (origine non française, fichier présent) : %d" % total)
    for k in sorted(cases, key=lambda x: (x.split(" ")[0], -cases[x])):
        print("  %4d  %5.1f %%  %s (ex. %s)" % (cases[k], 100.0 * cases[k] / max(total, 1), k, ", ".join(sorted(ex[k])[:3])))
    return 0


def raison_hors_file(f, m, etat, maintenant, entendues=None):
    """Pourquoi un film « EN seul » n'est pas dans la file de nuit. Fichier entendu tout en français d'abord : Bazarr ne cherche alors pas
    de français (profil audio), et la préférence est tenue (VF, pas de sous-titre)."""
    if entendues is not None and deja_vf(entendues, m["path"]):
        return "fichier en VF (entendu en français) : pas de sous-titre à traduire"
    if not any((x.get("code2") or "") == "fr" and not x.get("forced") for x in m.get("missing_subtitles") or []):
        return "Bazarr ne cherche pas de français pour ce film (profil ou audio)"
    a = age_h(vers_hote(m["path"]), maintenant)
    if a is None:
        return "fichier absent"
    if a < AGE_MIN_H:
        return "arrivé depuis moins de %d h" % AGE_MIN_H
    ok, r = decision(False, origine(f), f.get("genres"), langues(m.get("audio_language")))
    if not ok:
        return r
    t = etat["tentatives"].get("m%d" % f["id"]) or {}
    if t:
        return "déjà tenté (%s)" % (t.get("resultat") or "?")
    return "autre raison"


# ------------------------------------------------------------------------------------------------------------------ ménage des résidus (st-debit-20261229)
RE_J_SOURCE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) (.+) \([^()]*, source intégré piste (\d+) \((\w+)\)\)$")
RE_J_FIN = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)   (.+?) : (?:TRADUIT|ÉCHEC)\b")


def extractions_du_journal(lignes):
    """Journal de ce script -> [(titre, « intégré piste N (codec) », début, fin)] : une entrée par traduction demandée sur une piste
    intégrée ; début = la ligne « <titre> (…, source intégré piste N (codec)) », fin = sa ligne TRADUIT ou ÉCHEC (sinon début +
    ATTENTE_MAX_S). Bazarr écrit le fichier extrait entre les deux. Pure (essai hors ligne)."""
    def heure(t):
        return time.mktime(time.strptime(t, "%Y-%m-%d %H:%M:%S"))
    out, ouvert = [], None
    for l in lignes:
        l = l.rstrip("\n")
        g = RE_J_SOURCE.match(l)
        if g:
            ouvert = [g.group(2), "intégré piste %s (%s)" % (g.group(3), g.group(4)), heure(g.group(1)), heure(g.group(1)) + ATTENTE_MAX_S]
            out.append(ouvert)
            continue
        g = RE_J_FIN.match(l)
        if g and ouvert and g.group(2) == ouvert[0]:
            ouvert[3], ouvert = heure(g.group(1)), None
    return [tuple(x) for x in out]


def residus(etat, lignes):
    """-> [{chemin, titre, pourquoi, retirer, raison}] : fichiers anglais extraits par Bazarr pour une traduction de ce script et restés
    à côté de la vidéo. Deux preuves possibles, jamais le seul nom : (1) le JOURNAL : une traduction de piste intégrée de ce titre, et
    le fichier « <vidéo>.en.<ext> » de la vidéo notée dans l'état a été écrit pendant cette traduction-là (à 2 s près) ; (2) l'ÉTAT :
    chemin et empreinte notés à l'extraction (passages d'après ce chantier), fichier inchangé. « retirer » seulement si la traduction
    française est en place (marque Lingarr) et contrôlée bonne par le bilan."""
    out, vus = [], set()

    def ajouter(f, p, pourquoi):
        if p in vus:
            return
        vus.add(p)
        bonne = f.get("controle") == "ok" and os.path.exists(f.get("fichier") or "") and marque_lingarr(f["fichier"])
        out.append({"chemin": p, "titre": f.get("titre") or "?", "pourquoi": pourquoi, "retirer": bonne,
                    "raison": "" if bonne else "traduction française absente ou pas encore contrôlée bonne : gardé"})

    faits = [f for f in etat.get("faits") or [] if isinstance(f, dict) and f.get("video")]
    for titre, source, debut, fin in extractions_du_journal(lignes):
        for f in faits:
            if f.get("titre") != titre or f.get("source") != source:
                continue
            for p, e in voisins_anglais(f["video"]).items():
                if debut - 2 <= e[1] / 1e9 <= fin + 2:
                    ajouter(f, p, "journal : traduction du %s, %s, fichier écrit à %s" % (
                        time.strftime("%d/%m %H:%M:%S", time.localtime(debut)), source, time.strftime("%H:%M:%S", time.localtime(e[1] / 1e9))))
    for f in faits:
        x = f.get("extrait")
        if isinstance(x, dict) and not x.get("retire") and x.get("chemin") in voisins_anglais(f["video"]) and empreinte(x["chemin"]) == x.get("empreinte"):
            ajouter(f, x["chemin"], "état : fichier noté à l'extraction, inchangé")
    return out


def corbeille_de(chemin, lot):
    """Destination dans la corbeille existante du même disque (CORBEILLES), chemin relatif conservé ; None si ce disque n'en a pas."""
    for racine, corb in CORBEILLES:
        if chemin.startswith(racine + "/") and not chemin.startswith(corb + "/"):
            return os.path.join(corb, lot, chemin[len(racine) + 1:])
    return None


def menage_residus(appliquer, retour=False):
    if retour:
        faits_ = lire_json(MENAGE) or []
        n = 0
        for d in faits_:
            if not d.get("remis") and os.path.exists(d["vers"]) and not os.path.lexists(d["de"]):
                os.rename(d["vers"], d["de"])
                d["remis"] = int(time.time()); n += 1
                log("ménage des résidus, retour : %s remis à sa place" % os.path.basename(d["de"]))
        if n:
            with open(MENAGE + ".tmp", "w", encoding="utf-8") as fh:
                json.dump(faits_, fh, ensure_ascii=False, indent=1)
            os.replace(MENAGE + ".tmp", MENAGE)
        print("%d fichier(s) remis en place" % n)
        return 0
    SIMULATION[0] = not appliquer
    try:
        with open(JOURNAL, encoding="utf-8", errors="replace") as fh:
            lignes = fh.readlines()
    except OSError:
        lignes = []
    liste = residus(charger(), lignes)
    lot = time.strftime("%Y%m%d-%H%M%S")
    print("%s : %d fichier(s) anglais extrait(s) par Bazarr pour une traduction de ce script et resté(s) à côté de la vidéo" % (
        "APPLICATION" if appliquer else "SIMULATION (rien n'est déplacé)", len(liste)))
    faits_, n = (lire_json(MENAGE) or []) if appliquer else [], 0
    for r in liste:
        dest = corbeille_de(r["chemin"], lot) if r["retirer"] else None
        e = empreinte(r["chemin"]) or [0, 0]
        print("  - %s\n      %s ; %d octets ; %s" % (r["chemin"], r["titre"], e[0], r["pourquoi"]))
        if not r["retirer"]:
            print("      GARDÉ : %s" % r["raison"]); continue
        if not dest:
            print("      GARDÉ : pas de corbeille connue sur ce disque (rien n'est supprimé)"); continue
        print("      -> corbeille : %s" % dest)
        if not appliquer:
            continue
        try:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            if os.path.lexists(dest):
                raise FileExistsError(dest)
            os.rename(r["chemin"], dest)          # même disque : renommage ; jamais de copie ni de suppression
        except OSError as err:
            print("      NON DÉPLACÉ (%s)" % type(err).__name__); continue
        n += 1
        faits_.append({"de": r["chemin"], "vers": dest, "quand": int(time.time()), "titre": r["titre"]})
        log("ménage des résidus : %s déplacé vers la corbeille (%s)" % (os.path.basename(r["chemin"]), os.path.dirname(dest)))
    if appliquer and n:
        os.makedirs(DOSSIER, mode=0o700, exist_ok=True)
        with open(MENAGE + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(faits_, fh, ensure_ascii=False, indent=1)
        os.replace(MENAGE + ".tmp", MENAGE)
    if appliquer:
        print("%d fichier(s) déplacé(s). Retour : python3 -I %s --menage-residus --retour" % (n, os.path.abspath(__file__)))
    else:
        print("Pour déplacer vers la corbeille : --menage-residus --appliquer (retour : --menage-residus --retour)")
    return 0


def main(a):
    if a and a[0] == "--bilan" and len(a) > 1 and a[1] in ("--simuler", "--appliquer"):   # notifs-20261227 (point 3)
        return bilan(a[1] == "--appliquer")
    if a and a[0] == "--menage-residus":             # st-debit-20261229 : --simuler par défaut
        return menage_residus("--appliquer" in a, "--retour" in a)
    if not a or a[0] not in ("--simuler", "--appliquer", "--retour"):
        print(__doc__.split("usage :")[1] if "usage :" in __doc__ else "", file=sys.stderr)
        return 2
    n = None                                      # rythme() décide selon les contrôles du matin ; --n force
    if "--n" in a:
        n = max(1, min(int(a[a.index("--n") + 1]), 20))
    jour = "--jour" in a                          # st-debit-20261229 : passage de jour, plafond borné
    if jour:
        n = min(n or N_JOUR, N_JOUR_MAX)
    if "--jusqua" in a:                           # st-suite-20261228 : heure limite de prise (budget de temps sous le verrou de nuit)
        v = lire_limite(a[a.index("--jusqua") + 1] if a.index("--jusqua") + 1 < len(a) else "")
        if v is None:
            print("--jusqua : heure HH:MM entre %02d:00 et %s attendue" % (HEURE_DEBUT, heure_limite(MARGE_MIN)), file=sys.stderr)
            return 2
        LIMITE[0] = v
    if a[0] == "--simuler" and "--couverture-films" in a:   # st-films-20261228 : lecture seule
        return couverture_films()
    if a[0] == "--simuler":
        return simuler(n, "--tous" in a, True) if jour else simuler(n, "--tous" in a)
    if a[0] == "--retour":
        return retour("--appliquer" in a)
    if jour:
        return passage(n, True, True)
    return passage(n, "--hors-nuit" in a)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
