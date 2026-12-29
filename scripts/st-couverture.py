#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""st-couverture.py (chaine-langues-20261228) : rapport « couverture des sous-titres français », film par film et série par série,
avec la RAISON de chaque manque, et la liste des sous-titres français externes tronqués ou qui dépassent la vidéo.

Préférences de la maison et ce que le rapport en fait :
  - film ou série d'origine française : VF, aucun sous-titre attendu (hors rapport, compté) ;
  - prise de vues réelles en VO : sous-titres français ; sinon sous-titres anglais ; sinon VF ;
  - animé japonais : japonais avec sous-titres français ;
  - dessin animé occidental : MULTi (VO et VF), sous-titres français.
Pour chaque fichier : « conforme » (sous-titre français utilisable : fichier à côté, piste texte, piste image pour la box, ou français
gravé dans l'image : .fr.srt vidé exprès le 28/12), « repli » (sous-titres anglais seulement, ou VF seule : la préférence descend d'un
cran) ou « manque » (VO sans aucun sous-titre). La raison dit où en est la chaîne : dans la file de traduction de nuit, écarté de cette
file et pourquoi, déjà cherché N fois par Bazarr, anglais en image seulement (pas de traduction possible), Bazarr ne cherche pas…

LECTURE SEULE : Sonarr, Radarr, Bazarr en GET ; états des autres scripts (traduction de nuit, files Bazarr, OCR, calage) ; pour les
sous-titres externes, les 4 derniers Ko du .srt seulement (dernière réplique), jamais la vidéo (durée lue dans Radarr / Sonarr).
Aucun ffprobe : le codec d'une piste intégrée vient du cache de st-ocr-pgs.py (cache-pistes.json) ; inconnu : compté comme texte.

usage : python3 -I st-couverture.py --simuler [--tout]     affiche le résumé (et tous les titres avec --tout) ; n'écrit rien
        python3 -I st-couverture.py --appliquer            écrit couverture.json et couverture.md dans /var/lib/media-st-couverture
        python3 -I st-couverture.py --retour               arrête la minuterie (les rapports restent)
Minuterie media-st-couverture.timer (07:15 : après le bilan des traductions de 07:05, avant le bilan du matin de 07:30, qui le lit). ST_COUVERTURE_ETAT pour les essais."""
import importlib.util, json, os, re, subprocess, sys, time

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import lib_commun as lc   # noqa: E402
import langues_entendues as LE   # noqa: E402


def _charge(nom, fic):
    sp = importlib.util.spec_from_file_location(nom, os.path.join(ICI, fic))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


st = _charge("st_traduire_nuit", "st-traduire-nuit.py")
BSV = _charge("bsv", "bazarr-series-vo.py")
BFV = BSV.BFV

DOSSIER = os.environ.get("ST_COUVERTURE_ETAT", "/var/lib/media-st-couverture")
ETATS = {"films_vo": os.environ.get("BAZARR_VO_ETAT", "/var/lib/media-bazarr-vo") + "/etat.json",
         "series_vo": os.environ.get("BAZARR_SERIES_VO_ETAT", "/var/lib/media-bazarr-series-vo") + "/etat.json",
         "prio": st.PRIO_SERIES, "calage": os.environ.get("ST_CALAGE_ETAT", "/var/lib/media-st-calage") + "/etat.json"}
VIDE_OCTETS = 64            # .fr.srt vidé exprès (français gravé dans l'image) : 35 octets ; jamais « tronqué », jamais « manque »
TRONQUE, DEPASSE_S = 0.5, 30    # mêmes seuils que st-traduire-nuit.autre_version : dernière réplique avant la moitié, ou 30 s après la fin
INCONNUES = {"", "und", "unk", "unknown", "mul", "mis", "zxx"}
NIVEAUX = ("conforme", "repli", "manque")


# ------------------------------------------------------------------------------------------------ règles (pures)
def categorie(origine, anime, genres):
    """-> « francais » | « anime » | « dessin-anime » | « vo ». origine : nom de langue Sonarr/Radarr en minuscules."""
    if origine == "french":
        return "francais"
    if anime or origine == "japanese":
        return "anime"
    if "animation" in {g.lower() for g in genres or []}:
        return "dessin-anime"
    return "vo"


def audio(etiquettes, entendues):
    """-> « vf-seule » | « vo » | « multi » | « inconnu ». etiquettes : « eng/fre » de Radarr/Sonarr ; entendues : ensemble de langues
    entendues (toutes les pistes, confiance haute) ou None. La langue entendue l'emporte sur l'étiquette."""
    if entendues:
        return "vf-seule" if entendues == {"fre"} else "multi" if "fre" in entendues else "vo"
    ls = {LE.code3(x) for x in (etiquettes or "").split("/") if x.strip()} - INCONNUES
    if not ls:
        return "inconnu"
    return "vf-seule" if ls == {"fre"} else "multi" if "fre" in ls else "vo"


def nature(s, codecs):
    """Sous-titre Bazarr -> « vide » (externe vidé exprès) | « texte » | « image »."""
    if s.get("path"):
        return "vide" if s.get("file_size") is not None and int(s["file_size"]) <= VIDE_OCTETS else "texte"
    c = (codecs or {}).get(int(s["embedded_track_id"])) if s.get("embedded_track_id") is not None else None
    return "image" if c in st.CODECS_IMAGE else "texte"


def juger(cat, son, subs, codecs=None):
    """-> (niveau, état court). Ne dit pas encore la raison d'un manque (raison())."""
    fr = {nature(s, codecs) for s in subs or [] if (s.get("code2") or "") == "fr" and not s.get("forced")}
    en = {nature(s, codecs) for s in subs or [] if (s.get("code2") or "") == "en" and not s.get("forced")}
    if "texte" in fr:
        return "conforme", "sous-titres français (texte)"
    if "vide" in fr:
        return "conforme", "français gravé dans l'image (.fr.srt vidé exprès)"
    if "image" in fr:
        return "conforme", "sous-titres français en image (box ; téléphone par OCR)"
    if son == "vf-seule":
        if cat == "vo":
            return "repli", "VF seule (pas de VO dans le fichier)"
        return "repli", "VF seule : %s attendu" % ("japonais et sous-titres français" if cat == "anime" else "MULTi")
    if son == "multi" and cat == "dessin-anime" and not en:
        return "repli", "MULTi sans sous-titres français"
    if "texte" in en:
        return "repli", "sous-titres anglais seulement (texte)"
    if "image" in en:
        return "repli", "sous-titres anglais seulement (image)"
    return "manque", "aucun sous-titre français ni anglais"


def fin_srt(octets):
    """Fin (s) de la réplique la plus tardive lue dans la queue d'un .srt, ou None. srt-suspects-20261228 : la plus tardive, pas la
    dernière écrite : un crédit ajouté en fin de fichier avec un horodatage de début (House 8x05, Stargate Atlantis 3x16) faisait dire
    « tronqué, dernière réplique à 0 min »."""
    f = re.findall(rb"-->\s*(\d+):(\d+):(\d+)", octets or b"")
    return max(int(h) * 3600 + int(m) * 60 + int(x) for h, m, x in f) if f else None


def duree_s(texte):
    """« 1:52:03 » ou « 23:50 » (mediaInfo.runTime) -> secondes ; 0 si inconnue."""
    try:
        p = [float(x) for x in str(texte or "").split(":")]
    except ValueError:
        return 0
    return int(sum(v * 60 ** i for i, v in enumerate(reversed(p)))) if p else 0


def defaut_srt(fin, duree):
    """-> « tronqué » | « dépasse la vidéo » | None. Durée ou fin inconnue : None (on ne signale pas sans mesure)."""
    if not fin or not duree or duree < 300:
        return None
    if fin < duree * TRONQUE:
        return "tronqué (dernière réplique à %d min sur %d)" % (fin // 60, duree // 60)
    if fin > duree + DEPASSE_S:
        return "dépasse la vidéo de %d s (autre version ou décalé)" % (fin - duree)
    return None


def raison(niveau, etat, cle, ctx):
    """Où en est la chaîne pour un fichier en « repli » ou « manque ». ctx : file de nuit, écartés, tentatives, files Bazarr. Pure."""
    if niveau == "conforme" or etat.startswith("VF seule"):
        return ""
    r = []
    t = ctx["tentatives"].get(cle) or {}
    if cle in ctx["file"] and "anglais seulement (texte)" not in etat:
        r.append("rien à traduire la nuit (pas de sous-titre anglais en texte)")
    elif cle in ctx["file"]:
        r.append("dans la file de traduction de nuit (%s)" % st.PALIERS.get(ctx["file"][cle], "?"))
    elif t.get("resultat") == "traduit":
        r.append("traduit par la nuit, en attente de son contrôle ou de Bazarr")
    elif cle in ctx["ecartes"]:
        r.append("hors traduction de nuit : %s" % ctx["ecartes"][cle])
    elif "anglais seulement (image)" in etat:
        r.append("anglais en image : pas de traduction possible")
    elif not ctx["voulu"].get(cle):
        r.append("Bazarr ne cherche pas le français pour ce fichier (profil ou piste audio)")
    if t.get("resultat") not in (None, "traduit"):
        r.append("traduction tentée %d fois (%s)" % (t.get("essais", 1), t["resultat"]))
    b = ctx["bazarr"].get(cle)
    if b:
        r.append("cherché %d fois par Bazarr sans résultat (dernier : %s)" % (max(1, b.get("essais") or b.get("n") or 1), (b.get("date") or "?")[:10]))
    elif ctx["voulu"].get(cle):
        r.append("Bazarr le cherche (recherche de fond toutes les 6 h)")
    return " ; ".join(r) or "aucune file ne le prend"


# ------------------------------------------------------------------------------------------------ lecture
def lire_json(p, defaut=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return defaut


def queue(chemin_hote):
    try:
        with open(chemin_hote, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 4096))
            return f.read()
    except OSError:
        return None


def codecs_cache(chemin, cache):
    """Codecs des pistes de sous-titres d'après cache-pistes.json de st-ocr-pgs.py (jamais de ffprobe ici). None si inconnus."""
    h = st.vers_hote(chemin)
    try:
        s = os.stat(h)
    except OSError:
        return None
    t = cache.get("%s|%d|%d" % (h, s.st_size, s.st_mtime_ns))
    return {x["id"]: st.MKVMERGE_CODECS.get(x.get("codec"), x.get("codec") or "") for x in t if x.get("type") == "subtitles"} if t else None


def controle_srt(subs, duree):
    """Défauts des sous-titres français externes non forcés d'un fichier : [(nom du .srt, défaut)]. Vidés exprès : jamais signalés."""
    out = []
    for s in subs or []:
        if (s.get("code2") or "") != "fr" or s.get("forced") or not s.get("path") or not s["path"].lower().endswith(".srt"):
            continue
        if s.get("file_size") is not None and int(s["file_size"]) <= VIDE_OCTETS:
            continue
        d = defaut_srt(fin_srt(queue(st.vers_hote(s["path"]))), duree)
        if d:
            out.append((os.path.basename(s["path"]), d))
    return out


def contexte(bz, maintenant):
    """File de nuit, écartés et raisons, tentatives, recherches Bazarr des autres files. Lecture seule."""
    etat = st.charger()
    liste, ecartes = st.candidats(bz, etat, maintenant, garder_ecartes=True)
    voulu, titres = {}, {}
    for g, chemin, ident, nom in (("e", "/api/episodes/wanted", "sonarrEpisodeId", lambda w: "%s %s" % (w.get("seriesTitle"), w.get("episode_number"))),
                                  ("m", "/api/movies/wanted", "radarrId", lambda w: "%s (film)" % w.get("title"))):
        for w in (bz.get(chemin, {"start": 0, "length": -1}) or {}).get("data") or []:
            if any(m.get("code2") == "fr" and not m.get("forced") for m in w.get("missing_subtitles") or []):
                voulu["%s%d" % (g, w[ident])] = True
                titres[nom(w)] = "%s%d" % (g, w[ident])
    bazarr = {}
    for k, v in ((lire_json(ETATS["films_vo"], {}) or {}).get("films") or {}).items():
        if v.get("res") != "trouve":
            bazarr["m" + k] = v
    for src in ("series_vo", "prio"):
        d = lire_json(ETATS[src], {}) or {}
        for k, v in (d.get("episodes") or d.get("ep") or {}).items():
            if v.get("res") != "trouve":
                bazarr["e" + k] = v
    return {"file": {c["cle"]: c.get("palier", 2) for c in liste}, "ecartes": {titres[t]: r for t, r in ecartes if t in titres},
            "tentatives": etat.get("tentatives") or {}, "voulu": voulu, "bazarr": bazarr}


def collecter(maintenant=None):
    """-> rapport (dict). Lecture seule de Sonarr, Radarr, Bazarr et des états locaux."""
    maintenant = maintenant or time.time()
    bz = st.Bazarr()
    ctx = contexte(bz, maintenant)
    ent = LE.charger()
    cache = lire_json(st.OCR_DONNEES + "/cache-pistes.json", {}) or {}
    ocr = set(((lire_json(st.OCR_DONNEES + "/index.json", {}) or {}).get("entrees") or {}).keys())
    # st-suite-20261228 : fichiers que st-ocr-pgs.py a abandonnés après plusieurs échecs (donnees/st-ocr/echecs.json) : dits tels quels
    ocr_abandon = {c: x.get("echecs") for c, x in ((lire_json(st.OCR_DONNEES + "/echecs.json", {}) or {}).get("entrees") or {}).items()
                   if isinstance(x, dict) and x.get("abandonne")}
    lignes = []

    def ajouter(genre, groupe, titre, cle, cat, etiquettes, chemin, taille, subs, duree, cle_ocr, profil_vide=False):
        son = audio(etiquettes, LE.langues_fichier(ent, chemin, taille))
        emb = any(s.get("embedded_track_id") is not None for s in subs or [])
        niveau, etat = juger(cat, son, subs, codecs_cache(chemin, cache) if emb else {})
        if profil_vide and niveau != "conforme" and son != "vf-seule":
            niveau, etat = "conforme", "français incrusté dans l'image (profil Bazarr « rien à chercher »)"
        if "en image" in etat and niveau == "conforme":
            etat += " : OCR fait" if cle_ocr in ocr else (" : OCR abandonné après %s échecs" % ocr_abandon[cle_ocr]) if cle_ocr in ocr_abandon else " : OCR à faire"
        lignes.append({"genre": genre, "groupe": groupe, "titre": titre, "cle": cle, "categorie": cat, "audio": son, "niveau": niveau,
                       "etat": etat, "raison": raison(niveau, etat, cle, ctx), "defauts": controle_srt(subs, duree)})

    francais = {"film": 0, "episode": 0}
    films_b = {m.get("radarrId"): m for m in (bz.get("/api/movies", {"start": 0, "length": -1}) or {}).get("data") or []}
    for f in st.arr(st.RADARR, "RADARR_API_KEY", "/movie") or []:
        mf = f.get("movieFile") or {}
        if not f.get("hasFile") or not mf.get("path"):
            continue
        cat = categorie(st.origine(f), False, f.get("genres"))
        if cat == "francais":
            francais["film"] += 1; continue
        b = films_b.get(f["id"]) or {}
        titre = "%s (%s)" % (f.get("title"), f.get("year"))
        ajouter("film", titre, titre, "m%d" % f["id"], cat, (mf.get("mediaInfo") or {}).get("audioLanguages"), mf["path"], mf.get("size"),
                b.get("subtitles"), duree_s((mf.get("mediaInfo") or {}).get("runTime")), "movie:%d" % f["id"])
    series, eps, bze, _ent, kb = BSV.collecter()
    sans_fr = BSV.series_sans_fr(kb)
    for s in series:
        cat = categorie(st.origine(s), s.get("seriesType") == "anime", s.get("genres"))
        if cat == "francais":
            francais["episode"] += (s.get("statistics") or {}).get("episodeFileCount") or 0; continue
        for e, f in eps.get(s["id"]) or []:
            if not f or not f.get("path"):
                continue
            b = bze.get(e["id"]) or {}
            ajouter("episode", s.get("title") or "?", "%s %dx%02d" % (s.get("title"), e["seasonNumber"], e["episodeNumber"]), "e%d" % e["id"], cat,
                    (f.get("mediaInfo") or {}).get("audioLanguages"), f["path"], f.get("size"), b.get("subtitles"),
                    duree_s((f.get("mediaInfo") or {}).get("runTime")), "episode:%d" % e["id"], s["id"] in sans_fr)
    return {"date": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(maintenant)), "francais_hors_rapport": francais, "lignes": lignes,
            "calage": calage()}


def calage():
    """Sous-titres mesurés décalés par st-calage.py et laissés (calage pas assez net) ou indécis : à relire à la main."""
    e = lire_json(ETATS["calage"], {}) or {}
    return {"decales_laisses": sorted(os.path.basename(p) for p, x in e.items() if x.get("etat") == "DECALE" and not x.get("remplace")),
            "indecis": sum(1 for x in e.values() if x.get("etat") == "INDECIS"), "en_attente": sum(1 for x in e.values() if x.get("etat") == "ATTENTE")}


# ------------------------------------------------------------------------------------------------ rendu
def resumer(rap):
    """-> {genre: {niveau: n}}, raisons comptées, groupes (séries / films) triés par manque. Pure."""
    comptes, raisons, groupes = {}, {}, {}
    for l in rap["lignes"]:
        c = comptes.setdefault(l["genre"], dict.fromkeys(NIVEAUX, 0)); c[l["niveau"]] += 1
        if l["niveau"] != "conforme":
            k = (l["genre"], l["niveau"], l["etat"] + ((" ; " + l["raison"]) if l["raison"] else ""))
            k = (k[0], k[1], re.sub(r"\(dernier : [^)]*\)", "", re.sub(r"\d+ fois", "N fois", k[2])).strip())
            raisons.setdefault(k, []).append(l["titre"])
        g = groupes.setdefault((l["genre"], l["groupe"]), dict.fromkeys(NIVEAUX, 0)); g[l["niveau"]] += 1
    return comptes, raisons, groupes


def markdown(rap, tout=False):
    comptes, raisons, groupes = resumer(rap)
    L = ["# Couverture des sous-titres français (%s)" % rap["date"], "",
         "Hors rapport (origine française, VF attendue) : %d films, %d épisodes." % (rap["francais_hors_rapport"]["film"], rap["francais_hors_rapport"]["episode"]), "",
         "| | conforme | repli | manque |", "|---|---|---|---|"]
    for g in ("film", "episode"):
        c = comptes.get(g) or dict.fromkeys(NIVEAUX, 0)
        L.append("| %ss | %d | %d | %d |" % (g, c["conforme"], c["repli"], c["manque"]))
    L += ["", "## Pourquoi (repli et manque)", ""]
    for (g, niv, r), ts in sorted(raisons.items(), key=lambda kv: (kv[0][0], NIVEAUX.index(kv[0][1]) * -1, -len(kv[1]))):
        L.append("- **%s, %s** : %d : %s (ex. %s)" % (g, niv, len(ts), r, ", ".join(ts[:3])))
    L += ["", "## Séries (épisodes en manque ou en repli)", "", "| série | conforme | repli | manque |", "|---|---|---|---|"]
    for (g, nom), c in sorted(groupes.items(), key=lambda kv: (-kv[1]["manque"], -kv[1]["repli"], kv[0][1])):
        if g == "episode" and (c["manque"] or c["repli"] or tout):
            L.append("| %s | %d | %d | %d |" % (nom, c["conforme"], c["repli"], c["manque"]))
    L += ["", "## Films en manque ou en repli", ""]
    for l in sorted((l for l in rap["lignes"] if l["genre"] == "film" and l["niveau"] != "conforme"), key=lambda l: (NIVEAUX.index(l["niveau"]) * -1, l["titre"])):
        L.append("- %s : %s : %s%s" % (l["titre"], l["niveau"], l["etat"], (" ; " + l["raison"]) if l["raison"] else ""))
    d = [(l["titre"], n, x) for l in rap["lignes"] for n, x in l["defauts"]]
    L += ["", "## Sous-titres français tronqués ou qui dépassent la vidéo : %d" % len(d), "",
          "Mesure sur la dernière réplique et la durée connue de Radarr / Sonarr. À vérifier : `st-calage.py --simuler --fichier X.srt`. "
          "Les .fr.srt vidés exprès (français gravé dans l'image) ne sont jamais listés.", ""]
    L += ["- %s : %s (%s)" % x for x in sorted(d)[:None if tout else 60]]
    if len(d) > 60 and not tout:
        L.append("- … et %d autre(s) (couverture.json)" % (len(d) - 60))
    c = rap.get("calage") or {}
    L += ["", "## Calage sur la parole (st-calage.py)", "",
          "Décalés laissés (calage pas assez net) : %d ; indécis : %d ; en attente de mesure : %d." % (len(c.get("decales_laisses") or []), c.get("indecis", 0), c.get("en_attente", 0))]
    L += ["- %s" % x for x in (c.get("decales_laisses") or [])[:30]]
    return "\n".join(L) + "\n"


def ecrire(p, texte):
    os.makedirs(DOSSIER, exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        f.write(texte)
    os.replace(p + ".tmp", p)


def main(a):
    if not a or a[0] not in ("--simuler", "--appliquer", "--retour"):
        print(__doc__.split("usage :")[1], file=sys.stderr)
        return 2
    if a[0] == "--retour":
        subprocess.run(["systemctl", "disable", "--now", "media-st-couverture.timer"], check=False)
        print("minuterie arrêtée ; les rapports restent dans %s" % DOSSIER)
        return 0
    st.SIMULATION[0] = True                       # rien dans le journal de la traduction de nuit
    rap = collecter()
    md = markdown(rap, "--tout" in a)
    if a[0] == "--simuler":
        print(md)
        return 0
    ecrire(DOSSIER + "/couverture.json", json.dumps(rap, ensure_ascii=False, indent=1))
    ecrire(DOSSIER + "/couverture.md", md)
    comptes, _r, _g = resumer(rap)
    lc.journal("couverture : " + " ; ".join("%ss %d conformes, %d en repli, %d en manque" % (g, c["conforme"], c["repli"], c["manque"])
                                            for g, c in sorted(comptes.items())) + " ; rapport %s/couverture.md" % DOSSIER)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
