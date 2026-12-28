#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""nfo-episodes-fr.py (fiches-completes-20261228) : titres français dans les .nfo d'épisode restés en anglais, pour toutes les séries présentes.

La télé lit ces .nfo : l'épisode y garde le titre anglais de Sonarr alors que la page connaît le titre français (relevé de nuit episodes_fr.py).
Seule la balise <title> change, et seulement si TOUT est sûr : un seul bloc d'épisode, identifiant TheTVDB de l'épisode connu de Sonarr, titre
actuel égal au titre anglais de Sonarr, titre français connu et différent, série hors de la liste DOUTEUSES. Résumé, numéros, date, images : jamais touchés. Un lien n'est jamais suivi.
Rien n'est envoyé à la télé : une fiche déjà créée garde son titre jusqu'à une actualisation (écriture sur la télé, accord de jmorin).
Sources, lues seules : config/sonarr/sonarr.db, /var/lib/media-fonctions/episodes-fr.json. Aucun réseau.

usage : nfo-episodes-fr.py --simuler [--detail]     dit ce qui changerait, n'écrit rien
        nfo-episodes-fr.py --appliquer              écrit, avec journal (contenu d'avant) sous sauvegardes/nfo-episodes-fr/
        nfo-episodes-fr.py --retour JOURNAL.jsonl   remet le contenu d'avant ; un .nfo modifié depuis est laissé
Variables d'essai : NFO_FR_RACINES (« : » entre dossiers), NFO_FR_SONARR, NFO_FR_CACHE, NFO_FR_SAUVEGARDES."""
import collections, json, os, re, sqlite3, sys, time, unicodedata
from xml.sax.saxutils import escape, unescape

E = os.environ
RACINES = E.get("NFO_FR_RACINES", "/srv/media/library/tv:/srv/media/trident/Séries").split(":")
SONARR = E.get("NFO_FR_SONARR", "/srv/media-stack/config/sonarr/sonarr.db")
CACHE = E.get("NFO_FR_CACHE", "/var/lib/media-fonctions/episodes-fr.json")
SAUVEGARDES = E.get("NFO_FR_SAUVEGARDES", "/srv/media-stack/sauvegardes/nfo-episodes-fr")
TITRE = re.compile(r"(<title>)(.*?)(</title>)", re.S)
TVDB = re.compile(r'<uniqueid\b[^>]*type="tvdb"[^>]*>\s*(\d+)\s*</uniqueid>')
# numérotation douteuse dans la base en ligne : « The Haunted House » (n° 46) y reçoit « Un cheval blanc », « La maison hantée » est au n° 49
DOUTEUSES = {43513: "Les Aventures de Tom Sawyer"}
# saisons dont aucun nom propre commun ne prouve l'alignement des titres (contrôle du 28/12) : seule la saison 1 concorde
SAISONS_SURES = {25707: {1}}     # Captain Tsubasa
ENT = {"&quot;": '"', "&apos;": "'"}


def norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def episodes():
    """{identifiant TheTVDB: (série, tmdb, saison, épisode, titre anglais)}"""
    c = sqlite3.connect("file:%s?mode=ro" % SONARR, uri=True, timeout=10)
    try:
        return {int(r[0]): r[1:] for r in c.execute("select e.TvdbId, s.Title, s.TmdbId, e.SeasonNumber, e.EpisodeNumber, e.Title from Episodes e "
                                                    "join Series s on s.Id = e.SeriesId where e.TvdbId > 0")}
    finally:
        c.close()


def francais():
    with open(CACHE, encoding="utf-8") as f:
        d = json.load(f)
    return {t: {k: x["titre_fr"] for k, x in (s.get("eps") or {}).items() if x.get("titre_fr")} for t, s in (d.get("series") or {}).items()}


def examiner(texte, eps, fr):
    """-> (nouveau texte | None, raison, série)"""
    if texte.count("<episodedetails") != 1:
        return None, "pas une fiche d'un seul épisode", None
    m, t = TVDB.search(texte), TITRE.findall(texte)
    if not m or len(t) != 1:
        return None, "sans identifiant TheTVDB ou sans titre unique", None
    e = eps.get(int(m.group(1)))
    if not e:
        return None, "épisode inconnu de Sonarr", None
    if e[1] in DOUTEUSES or e[1] in SAISONS_SURES and e[2] not in SAISONS_SURES[e[1]]:
        return None, "série à la numérotation douteuse : laissée", e[0]
    actuel, titre = unescape(t[0][1], ENT).strip(), (fr.get(str(e[1])) or {}).get("%d-%d" % (e[2], e[3]))
    if not titre:
        return None, "aucun titre français connu", e[0]
    if actuel == titre or norm(actuel) == norm(titre) and norm(titre):
        return None, "déjà en français (ou titre identique)", e[0]
    if norm(actuel) != norm(e[4]):
        return None, "titre différent de celui de Sonarr : laissé", e[0]
    return TITRE.sub(lambda x: x[1] + escape(titre) + x[3], texte), "à changer", e[0]


def plan():
    eps, fr = episodes(), francais()
    fait, raisons, series = [], collections.Counter(), collections.Counter()
    for r in RACINES:
        for d, _, noms in os.walk(r):
            for n in sorted(noms):
                p = os.path.join(d, n)
                if not n.endswith(".nfo") or n == "tvshow.nfo" or os.path.islink(p):
                    continue
                try:
                    with open(p, encoding="utf-8", newline="") as f:
                        avant = f.read(400000)
                except (OSError, UnicodeDecodeError):
                    raisons["illisible"] += 1
                    continue
                if len(avant) >= 400000:
                    raisons["trop gros"] += 1
                    continue
                apres, raison, serie = examiner(avant, eps, fr)
                raisons[raison] += 1
                if apres:
                    fait.append((p, avant, apres))
                    series[serie] += 1
    return fait, raisons, series


def ecrire(p, texte):
    st, tmp = os.stat(p), p + ".tmp-nfo-fr"
    try:
        with open(tmp, "x", encoding="utf-8", newline="") as f:
            f.write(texte)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.chown(tmp, st.st_uid, st.st_gid)
            os.chmod(tmp, st.st_mode & 0o777)
        except PermissionError:
            pass
        os.replace(tmp, p)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def retour(journal):
    n = laisses = 0
    with open(journal, encoding="utf-8") as f:
        for l in f:
            x = json.loads(l)
            try:
                with open(x["chemin"], encoding="utf-8", newline="") as g:
                    pareil = g.read() == x["apres"]
            except OSError:
                pareil = False
            if pareil:
                ecrire(x["chemin"], x["avant"])
                n += 1
            else:
                laisses += 1
    print("%d fiches remises, %d laissées (absentes ou modifiées depuis)" % (n, laisses))
    return 0


def main(a):
    if not a or a[0] not in ("--simuler", "--appliquer", "--retour") or (a[0] == "--retour" and len(a) != 2):
        print(__doc__, file=sys.stderr)
        return 2
    if a[0] == "--retour":
        return retour(a[1])
    fait, raisons, series = plan()
    for k, n in raisons.most_common():
        print("%6d  %s" % (n, k))
    print("séries touchées : %d ; %s" % (len(series), ", ".join("%s %d" % x for x in series.most_common())))
    if "--detail" in a:
        for p, av, ap in fait:
            print("%s\n    %s -> %s" % (os.path.basename(p), TITRE.search(av)[2], TITRE.search(ap)[2]))
    if a[0] == "--simuler":
        print("simulation : %d fiches changeraient, rien n'est écrit" % len(fait))
        return 0
    os.makedirs(SAUVEGARDES, exist_ok=True)
    journal = os.path.join(SAUVEGARDES, "titres-%s.jsonl" % time.strftime("%Y%m%d-%H%M%S"))
    n = echecs = 0
    with open(journal, "x", encoding="utf-8") as j:
        for p, av, ap in fait:
            j.write(json.dumps({"chemin": p, "avant": av, "apres": ap}, ensure_ascii=False) + "\n")     # journal d'abord : un arrêt net reste réversible
            j.flush()
            try:
                ecrire(p, ap)
                n += 1
            except OSError as e:
                echecs += 1
                print("non écrit (%s) : %s" % (e.strerror, p), file=sys.stderr)
    print("%d fiches écrites, %d en échec ; retour : python3 -I %s --retour %s" % (n, echecs, os.path.abspath(__file__), journal))
    return 1 if echecs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
