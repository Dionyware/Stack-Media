#!/usr/bin/env python3
"""tele-complete-20261227 : titres français dans les NFO d'épisode que la STATION a écrits elle-même (kodi-biblio-file.py), pour une série.

Seuls les NFO notés « nfo-cree » dans sauvegardes/kodi-biblio-file/nfo-crees.journal sont touchés, et seule la balise <title>. Le titre vient
de TMDb en français (Ombi, service local), par les règles de kodi-biblio-file.py (titre_fr, meme_numerotation). Rien n'est envoyé à la télé :
une fiche déjà créée garde son titre jusqu'à une actualisation, qui est une écriture sur la télé (accord de jmorin).
usage : nfo-titres-fr.py --simuler | --appliquer TVDB    |   --retour JOURNAL.jsonl
Journal (contenu d'avant) : sauvegardes/kodi-biblio-file/titres-fr-<tvdb>-<date>.jsonl. Le retour laisse un NFO modifié depuis."""
import importlib.util, json, os, re, sys, time
from xml.sax.saxutils import escape
ICI = os.path.dirname(os.path.abspath(__file__))
_sp = importlib.util.spec_from_file_location("kodi_biblio_file", ICI + "/kodi-biblio-file.py")
KB = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(KB)
TITRE = re.compile(r"(<title>)(.*?)(</title>)", re.S)


def ecrire(p, texte):
    st, tmp = os.stat(p), p + ".tmp-titres-fr"
    with open(tmp, "x", encoding="utf-8") as f:
        f.write(texte)
    os.chown(tmp, st.st_uid, st.st_gid)
    os.chmod(tmp, st.st_mode & 0o777)
    os.replace(tmp, p)


def retour(journal):
    n = 0
    for l in open(journal, encoding="utf-8"):
        x = json.loads(l)
        if os.path.isfile(x["chemin"]) and open(x["chemin"], encoding="utf-8").read() == x["apres"]:
            ecrire(x["chemin"], x["avant"])
            n += 1
        else:
            print("laissé (absent ou modifié depuis) : " + x["chemin"])
    print("%d NFO remis" % n)
    return 0


def plan(tvdb):
    """-> [(chemin, avant, après)]"""
    serie = next((s for s in KB.sonarr("/series") if s.get("tvdbId") == tvdb), None)
    if serie is None:
        raise SystemExit("série inconnue de Sonarr")
    notes = set()
    for l in open(KB.JOURNAL + "/nfo-crees.journal", encoding="utf-8"):
        x = json.loads(l)
        if x.get("type") == "nfo-cree":
            notes.add(x["chemin"])
    tous, fr = KB.sonarr("/episode?seriesId=%d" % serie["id"]), KB.episodes_fr(serie.get("tmdbId"))
    if KB.meme_numerotation(fr, tous):
        fr = {(x["s"], x["e"]): x["titre"] for x in fr}
    fait = []
    for f in KB.sonarr("/episodefile?seriesId=%d" % serie["id"]):
        nfo = os.path.splitext(KB.kodi_vers_local(KB.arr_vers_kodi(f["path"])))[0] + ".nfo"
        eps = [x for x in tous if x.get("episodeFileId") == f["id"]]
        if nfo not in notes or len(eps) != 1 or os.path.islink(nfo) or not os.path.isfile(nfo):
            continue
        t, avant = KB.titre_fr(fr, eps[0]), open(nfo, encoding="utf-8").read()
        if t and len(TITRE.findall(avant)) == 1:
            apres = TITRE.sub(lambda m: m[1] + escape(t) + m[3], avant)
            if apres != avant:
                fait.append((nfo, avant, apres))
    return sorted(fait)


def main(a):
    if len(a) != 2 or a[0] not in ("--simuler", "--appliquer", "--retour") or (a[0] != "--retour" and not a[1].isdigit()):
        print(__doc__, file=sys.stderr)
        return 2
    if a[0] == "--retour":
        return retour(a[1])
    p = plan(int(a[1]))
    for nfo, av, ap in p:
        print("%s\n    %s -> %s" % (os.path.basename(nfo), TITRE.search(av)[2], TITRE.search(ap)[2]))
    print("%d titre(s) à mettre en français" % len(p))
    if a[0] == "--appliquer" and p:
        j = "%s/titres-fr-%s-%s.jsonl" % (KB.JOURNAL, a[1], time.strftime("%Y%m%d-%H%M%S"))
        with open(j, "x", encoding="utf-8") as f:
            for nfo, av, ap in p:
                f.write(json.dumps({"chemin": nfo, "avant": av, "apres": ap}, ensure_ascii=False) + "\n")
        for nfo, av, ap in p:
            ecrire(nfo, ap)
        print("retour : %s --retour %s" % (os.path.abspath(__file__), j))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
