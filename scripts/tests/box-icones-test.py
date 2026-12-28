#!/usr/bin/env python3
"""Essais HORS LIGNE (box-erreurs-20261226) : aucune rangée maison ne donne à Kodi une icône par défaut emballée (« image://DefaultFolder.png/ »),
cause des « DoWork - Direct texture file loading failed for DefaultFolder.png » ; et le contrôle de l'interface ne signale plus « Mes demandes »
vide, mais signale toujours une autre rangée vide. Faux modules xbmc, faux JSON-RPC : ni la box, ni ntfy.
usage : python3 -I box-icones-test.py    (BOX_ICONES_RACINE=dossier : essayer une autre copie du dépôt)"""
import contextlib, importlib.util, io, json, os, shutil, sys, tempfile, types
RACINE = os.environ.get("BOX_ICONES_RACINE") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
KIT = RACINE + "/plan/am6b/kit/"
OK = KO = 0
sys.dont_write_bytecode = True


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:400] if detail and not cond else ""))


class Li:
    def __init__(s, *a, **k): s.art = {}
    def setArt(s, a): s.art = dict(a)
    def __getattr__(s, n): return lambda *a, **k: Li()


SORTIES, REPONSES = [], {}
x = types.ModuleType("xbmc"); x.LOGERROR = x.LOGWARNING = x.LOGINFO = 0; JOURNAL = []; x.log = lambda m, *a: JOURNAL.append(m)
x.executeJSONRPC = lambda q: json.dumps({"result": REPONSES.get(json.loads(q)["method"], {})})
g = types.ModuleType("xbmcgui"); g.ListItem = Li; g.Window = lambda *a: types.SimpleNamespace(getProperty=lambda k: "")
p = types.ModuleType("xbmcplugin"); p.addDirectoryItem = lambda h, u, li, d=False: SORTIES.append(li); p.setContent = p.endOfDirectory = lambda *a, **k: None
lib = types.ModuleType("lib"); lib.Erreur = type("Erreur", (Exception,), {}); lib.CACHE_MAX = 10 ** 9
lib.cache_lire = lambda k: ({"bib2:/f": [{"title": "Hanna", "tmdb_type": "tv", "filetype": "directory", "art": ART}, "videodb://1/", True]}, 1); lib.cache_ecrire = lambda *a: None
sys.modules.update(xbmc=x, xbmcgui=g, xbmcplugin=p, lib=lib)
ART = {"icon": "image://DefaultFolder.png/", "tvshow.icon": "image://DefaultFolder.png/", "poster": "image://smb%3a%2f%2fs%2fp.jpg/", "fanart": "", "clearlogo": "image://https%3a%2f%2fx%2fl.png/"}


def charger(nom, chemin):
    sp = importlib.util.spec_from_file_location(nom, chemin); m = importlib.util.module_from_spec(sp); sys.modules[nom] = m; sp.loader.exec_module(m); return m


def rangee(nom, f, attendus):
    SORTIES.clear(); JOURNAL.clear(); f()
    verif("%s : %d élément(s), aucune erreur" % (nom, attendus), len(SORTIES) == attendus and not JOURNAL, (len(SORTIES), JOURNAL))
    mauvais = [v for li in SORTIES for v in li.art.values() if v.startswith("image://Default")]
    verif("%s : aucune icône par défaut emballée" % nom, not mauvais, mauvais)
    verif("%s : affiche et logo gardés" % nom, all(li.art.get("poster") == ART["poster"] and li.art.get("clearlogo") == ART["clearlogo"] for li in SORTIES))


V = charger("vitrine", KIT + "plugin.video.mes.demandes/vitrine.py")
R = charger("reprendre", KIT + "plugin.video.mes.demandes/reprendre.py")
E = charger("enveloppe", KIT + "plugin.video.mes.suggestions/enveloppe.py")
serie = {"title": "Hanna", "tvshowid": 7, "id": 7, "type": "tvshow", "art": ART}
film = {"title": "Robots", "movieid": 8, "id": 8, "type": "movie", "file": "smb://s/r.mkv", "art": dict(ART, icon="image://DefaultVideo.png/")}
REPONSES.update({"Files.GetDirectory": {"files": [serie, film]}, "VideoLibrary.GetTVShows": {"tvshows": [serie]},
                 "VideoLibrary.GetEpisodes": {"episodes": [{"tvshowid": 7, "season": 1, "episode": 2, "showtitle": "Hanna"}]}})
rangee("bib (Animés)", lambda: V.bib(1, "x.xsp"), 2)
verif("bib : icône de la série = son affiche", SORTIES[0].art.get("icon") == ART["poster"], SORTIES[0].art)
rangee("nouveaux épisodes", lambda: R.nouveaux(1), 1)
rangee("reprendre (épisode)", lambda: R.element("episode", {"episodeid": 3, "title": "E", "showtitle": "Hanna", "art": ART, "file": "f"}, 1), 1)
E._favoris = lambda: [{"title": "Hanna", "type": "media", "path": "/f"}]
rangee("Ma liste (favori de la bibliothèque, cache d'avant)", lambda: E.maliste(1), 1)
verif("Ma liste : icône = affiche", SORTIES[0].art.get("icon") == ART["poster"], SORTIES[0].art)
main_ = open(KIT + "plugin.video.mes.demandes/main.py", encoding="utf-8").read()
verif("Mes demandes « Prêt ! » passe par art_propre", 'vitrine.art_propre(det.get("art"))' in main_)

# ---- contrôle de l'interface : faux Kodi, faux ssh, faux af3-patchs, sans ntfy
T = tempfile.mkdtemp(prefix="box-icones-essai-")
try:
    os.environ.update(CONTROLE_SORTIE=T, CONTROLE_JOURNAL=T, CONTROLE_HOTE="127.0.0.1")
    src = open(RACINE + "/scripts/controle-interface.py", encoding="utf-8").read()
    src = src.replace("A, M = env('apps.env'), env('media.env')", "A, M = {'KODI_WEB_USER': 'x', 'KODI_WEB_PASSWORD': 'x'}, {}")      # aucun secret réel lu
    C = types.ModuleType("ci"); C.__file__ = RACINE + "/scripts/controle-interface.py"; exec(compile(src, "controle-interface.py", "exec"), C.__dict__)
    C.PILE = RACINE
    C.ssh = lambda c: ""
    C.subprocess = types.SimpleNamespace(run=lambda *a, **k: types.SimpleNamespace(stdout="bilan : 0 écart", returncode=0))
    def controle(vides):
        def rpc(m, q=None, delai=20):
            if m == "Player.GetActivePlayers": return []
            if m == "XBMC.GetInfoBooleans": return {"System.IdleTime(120)": True}
            return {"files": [] if any(v in q["directory"] for v in vides) else [{"title": "a"}]}
        C.rpc = rpc
        r = {"date": "essai"}
        with contextlib.redirect_stdout(io.StringIO()): code = C.controle(["--sans-ntfy"], r)
        return code, r["anomalies"]
    c, a = controle(["?action=widget"])
    verif("« Mes demandes » vide : rien à signaler", c == 0 and not a, (c, a))
    c, a = controle(["?action=nouveaux"])
    verif("« Nouveaux épisodes » vide : toujours signalé", c == 3 and "Nouveaux épisodes" in " ".join(a), (c, a))
finally:
    shutil.rmtree(T, ignore_errors=True)
print("box-icones : %d vérifications, %d échec(s)" % (OK + KO, KO))
sys.exit(1 if KO else 0)
