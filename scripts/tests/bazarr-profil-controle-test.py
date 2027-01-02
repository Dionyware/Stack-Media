#!/usr/bin/env python3
"""bazarr-profil-controle-test.py (controles-episodes-profils-20261229) : bazarr-profil-audio.py --controler, profil Bazarr d'une série
contre la langue réelle de ses épisodes. Hors ligne : faux Bazarr et faux Sonarr (un serveur HTTP local qui note chaque méthode reçue),
faux ffprobe, titres inventés, tout dans un dossier temporaire.
  1. classement d'un fichier et jugement d'une série (tolérance, mélange, inverse) ;
  2. de bout en bout : séries signalées, mélange voulu (profil 6) hors compte, ST incrustés hors contrôle, langue entendue, ffprobe
     « confirmé / contredit / sans étiquette / non relu », liens du débrideur jamais relus ;
  3. lecture seule : GET uniquement, aucun profil changé, aucun journal, rapport écrit seulement avec --ecrire ; Bazarr injoignable -> 1.
  4. exceptions décidées par le propriétaire (config/bazarr-profils-exceptions.json) : listées « décision du propriétaire », hors compte, jamais relues ;
     fichier mal formé : contrôle fait quand même, « alerte » dans le JSON ; les films (et leurs .fr.srt) ne sont jamais lus par ce mode.
usage : python3 -I bazarr-profil-controle-test.py"""
import contextlib, importlib.util, io, json, os, shutil, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="bazarr-profil-controle-test-")
sys.dont_write_bytecode = True
sys.path.insert(0, SCRIPTS)
os.environ["PROFILS_SORTIE"] = TMP + "/sortie"
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    OK, KO = OK + bool(cond), KO + (not cond)
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond else " : %s" % (detail,)))


sp = importlib.util.spec_from_file_location("bpa", os.path.join(SCRIPTS, "bazarr-profil-audio.py"))
p = importlib.util.module_from_spec(sp)
sp.loader.exec_module(p)

# ---------------------------------------------------------------- 1. classement et jugement
verifier("fichier « fre » : français seul", p.classe_fichier("fre", None) == "fr" and p.classe_fichier("fra/fre", None) == "fr")
verifier("fichier « jpn/eng » : sans français", p.classe_fichier("jpn/eng", None) == "vo")
verifier("fichier « fre/jpn » : les deux", p.classe_fichier("fre/jpn", None) == "multi")
verifier("piste sans étiquette non écoutée : inconnu (jamais « VF » ni « VO »)",
         p.classe_fichier("und", None) == "inconnu" and p.classe_fichier("", None) == "inconnu" and p.classe_fichier("eng/und", None) == "inconnu")
verifier("piste sans étiquette écoutée : la langue entendue compte", p.classe_fichier("und", {"fre"}) == "fr" and p.classe_fichier("", {"jpn"}) == "vo")
verifier("profil : un sous-titre complet voulu", p.veut_complet({"items": [{"language": "fr", "forced": "False"}]}))
verifier("profil : forcés seulement ou vide = rien de complet",
         not p.veut_complet({"items": [{"language": "fr", "forced": "True"}]}) and not p.veut_complet({"items": []}))
J = lambda veut, fr=0, vo=0, multi=0, inconnu=0: p.juger_serie(veut, {"fr": fr, "vo": vo, "multi": multi, "inconnu": inconnu})
verifier("VF partout, profil qui cherche : signalé", J(True, fr=40) == "vf-en-profil-vo")
verifier("3 fichiers contraires sur 143 : toujours « VF » (une écoute peut se tromper)", J(True, fr=140, vo=3) == "vf-en-profil-vo")
verifier("2 fichiers contraires sur 12 : pas « tous », mais surtout VF", J(True, fr=10, vo=2) == "surtout-vf")
verifier("137 VF et 82 VO : surtout VF", J(True, fr=137, vo=82) == "surtout-vf")
verifier("VO majoritaire, profil qui cherche : rien", J(True, fr=5, vo=30) is None and J(True, vo=30) is None)
verifier("VF + VO dans chaque fichier, profil qui cherche : rien", J(True, multi=30) is None)
verifier("rien de connu : rien", J(True, inconnu=50) is None and J(False, inconnu=50) is None)
verifier("VO, profil qui ne cherche rien : signalé", J(False, vo=10) == "vo-en-profil-vf")
verifier("VF ou VF + VO, profil qui ne cherche rien : rien", J(False, fr=10) is None and J(False, multi=10) is None)
verifier("1 fichier sans français sur 100, profil qui ne cherche rien : toléré", J(False, fr=99, vo=1) is None)
verifier("8 fichiers sans français sur 20, profil qui ne cherche rien : signalé", J(False, fr=12, vo=8) == "vo-en-profil-vf")

# ---------------------------------------------------------------- 2. de bout en bout : faux Bazarr et faux Sonarr
PROFILS = [{"profileId": 2, "name": "Français + forcés + anglais", "items": [{"language": "fr", "forced": "False"}, {"language": "fr", "forced": "True"}, {"language": "en", "forced": "False"}]},
           {"profileId": 3, "name": "Forcés seulement", "items": [{"language": "fr", "forced": "True"}]},
           {"profileId": 4, "name": "Animé VO", "items": [{"language": "fr", "forced": "False"}, {"language": "en", "forced": "False"}]},
           {"profileId": 5, "name": "Rien à chercher", "items": []},
           {"profileId": 6, "name": "Série VF + VO", "items": [{"language": "fr", "forced": "False"}, {"language": "en", "forced": "False"}]},
           {"profileId": 7, "name": "Série en VF", "items": []}]
#        id : (titre, profil, [(nombre, étiquettes Sonarr)], dossier)
SERIES = {1: ("Animé Fictif", 4, [(40, "fra")], "/data/library/tv"),
          2: ("Animé Mêlé", 4, [(30, "fre"), (20, "jpn/eng")], "/data/library/tv"),
          3: ("Série Mêlée", 6, [(12, "fre"), (8, "eng")], "/data/library/tv"),
          4: ("Série Anglaise", 7, [(10, "eng")], "/mnt/debrid/liens"),
          5: ("Série Juste VO", 2, [(10, "eng")], "/data/library/tv"),
          6: ("Série Juste VF", 7, [(10, "fre")], "/data/library/tv"),
          7: ("Série Deux Langues", 7, [(10, "fre/eng")], "/data/library/tv"),
          8: ("Série Inconnue", 2, [(10, "und")], "/data/library/tv"),
          9: ("Série Contredite", 2, [(10, "fre")], "/data/library/tv"),
          76: ("Animé Incrusté", 5, [(10, "jpn")], "/data/library/tv"),      # identifiant de ST_INCRUSTES : hors contrôle
          10: ("Animé Presque VF", 4, [(100, "fre"), (2, "jpn")], "/data/library/tv"),
          12: ("Série Forcés VO", 3, [(5, "eng")], "/data/library/tv"),
          13: ("Animé Entendu", 4, [(6, "und")], "/data/library/tv"),
          14: ("Série Sans Profil", None, [(4, "fre")], "/data/library/tv"),
          15: ("Série Vide", 2, [], "/data/library/tv")}
METHODES, CHEMINS = [], []


def fichiers(sid):
    titre, _, lots, dossier = SERIES[sid]
    out, n = [], 0
    for combien, langues in lots:
        for _ in range(combien):
            n += 1
            out.append({"id": sid * 1000 + n, "path": "%s/%s/Season 01/%s - S01E%02d.mkv" % (dossier, titre, titre, n), "size": 1000 + n,
                        "mediaInfo": {"audioLanguages": langues}})
    return out


class Faux(BaseHTTPRequestHandler):
    def _tout(self):
        METHODES.append(self.command)
        CHEMINS.append(self.path)
        chemin, _, q = self.path.partition("?")
        if self.command != "GET":
            self.send_response(405)
            self.end_headers()
            return
        if chemin == "/api/system/languages/profiles":
            d = PROFILS
        elif chemin == "/api/series":
            d = {"data": [{"sonarrSeriesId": i, "title": t, "profileId": pr, "audio_language": []} for i, (t, pr, _, _) in SERIES.items()]}
        elif chemin == "/api/v3/episodefile":
            d = fichiers(int(q.split("=")[1]))
        else:
            self.send_response(404)
            self.end_headers()
            return
        b = json.dumps(d).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _tout

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", 0), Faux)
threading.Thread(target=srv.serve_forever, daemon=True).start()
p.URL = "http://127.0.0.1:%d" % srv.server_port
p.SONARR = p.URL + "/api/v3"
p.cle = lambda nom="BAZARR_API_KEY": "cle-de-test"
p.JOURNAL_DIR, p.JOURNAL, p.COMPTE = TMP + "/journal", TMP + "/journal/journal.tsv", TMP + "/journal/injoignable.compte"
p.RAPPORT_DIR = TMP + "/sortie"
p.EXCEPTIONS = TMP + "/exceptions.json"   # absent jusqu'à la partie 4 : jamais le vrai fichier
ETAT = {f["path"]: {"taille": f["size"], "pistes": [{"n": 0, "langue": "fre", "confiance": "haute"}]} for f in fichiers(13)}
SONDES = []


def faux_ffprobe(chemin):
    SONDES.append(chemin)
    if "Série Contredite" in chemin:
        return ["fre", "eng"]          # une piste anglaise que Sonarr ne dit pas
    if "Animé Entendu" in chemin:
        return ["und"]
    if "Animé Mêlé" in chemin and chemin.endswith("E01.mkv"):
        return None                    # sonde en échec sur un fichier : le suivant est pris
    return ["fra"] if "Animé" in chemin else ["eng"]


local = lambda chemin: not chemin.startswith("/mnt/debrid/")
res = p.controler_profils("k", "k", ETAT, faux_ffprobe, local)
S = {x["serie"]: x for x in res["signales"]}
verifier("séries signalées : exactement les six attendues",
         sorted(S) == ["Animé Entendu", "Animé Fictif", "Animé Mêlé", "Animé Presque VF", "Série Anglaise", "Série Forcés VO"], sorted(S))
verifier("animé en VF en profil « VO » : signalé, ffprobe confirme", S["Animé Fictif"]["genre"] == "vf-en-profil-vo" and S["Animé Fictif"]["ffprobe"] == "confirmé")
verifier("2 épisodes contraires sur 102 : toujours signalé « VF »", S["Animé Presque VF"]["genre"] == "vf-en-profil-vo" and S["Animé Presque VF"]["comptes"] == {"fr": 100, "vo": 2, "multi": 0, "inconnu": 0})
verifier("animé mêlé (30 VF, 20 VO) : « surtout VF », avec les comptes", S["Animé Mêlé"]["genre"] == "surtout-vf" and S["Animé Mêlé"]["comptes"]["vo"] == 20)
verifier("sonde en échec sur un fichier : le suivant est relu", S["Animé Mêlé"]["ffprobe"] == "confirmé" and len(S["Animé Mêlé"]["echantillon"]) >= 1)
verifier("pistes sans étiquette mais entendues en français : signalé, ffprobe « sans étiquette »",
         S["Animé Entendu"]["genre"] == "vf-en-profil-vo" and S["Animé Entendu"]["ffprobe"] == "sans étiquette")
verifier("inverse : série en VO, profil « rien à chercher » : signalée", S["Série Anglaise"]["genre"] == "vo-en-profil-vf")
verifier("inverse : profil « forcés seulement » compte comme « ne cherche rien de complet »", S["Série Forcés VO"]["genre"] == "vo-en-profil-vf" and S["Série Forcés VO"]["ffprobe"] == "confirmé")
verifier("liens du débrideur : jamais relus par ffprobe, série signalée quand même",
         S["Série Anglaise"]["ffprobe"] == "non relu" and not any(c.startswith("/mnt/debrid") for c in SONDES), SONDES)
verifier("ffprobe contredit Sonarr : série « douteuse », hors compte",
         [x["serie"] for x in res["douteux"]] == ["Série Contredite"] and "Série Contredite" not in S)
verifier("série VF + VO en profil 6 : mélange voulu, hors compte, jamais relue",
         [x["serie"] for x in res["voulues"]] == ["Série Mêlée"] and not any("Série Mêlée" in c for c in SONDES))
verifier("ST incrustés, profil juste, pistes inconnues, sans profil, sans fichier : rien",
         not ({"Animé Incrusté", "Série Juste VO", "Série Juste VF", "Série Deux Langues", "Série Inconnue", "Série Sans Profil", "Série Vide"} & set(S)))
verifier("échantillon borné à %d fichiers par série" % p.CONTROLE_ECHANTILLON, all(len(x["echantillon"]) <= p.CONTROLE_ECHANTILLON for x in res["signales"] + res["douteux"]))
ph = p.phrase_profils(res)
verifier("ligne du contrôle de la nuit : comptes des deux sens, rapport dans les 200 premiers caractères (dossier réel)",
         "4 série(s) en VF" in ph and "2 série(s) en VO" in ph and "profils-audio.md" in ph.replace(TMP + "/sortie", "/var/lib/media-controle")[:200], ph)
verifier("sans ffprobe : mêmes séries, « non relu », et la contredite reste signalée (rien ne la dément)",
         sorted(x["serie"] for x in p.controler_profils("k", "k", ETAT, None)["signales"]) == sorted(list(S) + ["Série Contredite"]))
verifier("sans langue entendue : les pistes inconnues ne sont pas signalées", "Animé Entendu" not in [x["serie"] for x in p.controler_profils("k", "k", {}, None)["signales"]])

# sondable() : jamais un lien du débrideur
os.makedirs(TMP + "/hote/tv/S")
os.makedirs(TMP + "/debrid")
open(TMP + "/hote/tv/S/local.mkv", "w").close()
open(TMP + "/debrid/distant.mkv", "w").close()
os.symlink(TMP + "/debrid/distant.mkv", TMP + "/hote/tv/S/lien.mkv")
p.CHEMINS_HOTE, p.DEBRID_HOTE = (("/data/library/", TMP + "/hote/"),), os.path.realpath(TMP + "/debrid") + "/"
verifier("sondable : fichier local oui ; lien vers le débrideur, chemin du débrideur, fichier absent, chemin inconnu : non",
         p.sondable("/data/library/tv/S/local.mkv") and not p.sondable("/data/library/tv/S/lien.mkv") and not p.sondable("/mnt/debrid/x.mkv")
         and not p.sondable("/data/library/tv/S/absent.mkv") and not p.sondable("/ailleurs/x.mkv") and not p.sondable(None))

# ---------------------------------------------------------------- 3. lecture seule, rapport, pannes
p.ffprobe_bazarr = faux_ffprobe
p.sondable = local
p.LE.charger = lambda chemin=None: ETAT   # jamais le vrai fichier des langues entendues


def mode(*options):
    tampon = io.StringIO()
    with contextlib.redirect_stdout(tampon):
        code = p.mode_controler(list(options))
    return code, tampon.getvalue()


code, out = mode("--json")
d = json.loads(out.strip().splitlines()[-1])
verifier("--controler --json : code 0, dernière ligne JSON (6 signalées, 1 douteuse, 1 mélange voulu)", code == 0 and (d["signales"], d["douteux"], d["voulues"]) == (6, 1, 1), d)
verifier("--controler sans --ecrire : rien écrit", not os.path.exists(TMP + "/sortie"))
code, out = mode("--ecrire")
md = open(TMP + "/sortie/profils-audio.md", encoding="utf-8").read() if os.path.exists(TMP + "/sortie/profils-audio.md") else ""
verifier("--ecrire : rapport JSON et Markdown, avec les trois rubriques",
         code == 0 and os.path.exists(TMP + "/sortie/profils-audio.json") and "## Signalées (6)" in md and "Douteuses" in md and "Mélange voulu" in md and "Animé Presque VF" in md, md[:300])
verifier("le faux Bazarr et le faux Sonarr n'ont reçu que des GET", METHODES and set(METHODES) == {"GET"}, set(METHODES))
verifier("aucun profil changé, aucun journal écrit, aucun compteur", not os.path.exists(TMP + "/journal"))
verifier("seules les trois lectures prévues sont demandées",
         {c.partition("?")[0] for c in CHEMINS} == {"/api/system/languages/profiles", "/api/series", "/api/v3/episodefile"}, {c.partition("?")[0] for c in CHEMINS})
verifier("la clé n'apparaît dans aucune sortie ni rapport", "cle-de-test" not in out + md)
try:
    sys.argv = ["bazarr-profil-audio.py", "--controler", "--appliquer"]
    with contextlib.redirect_stdout(io.StringIO()):
        p.main()
    refus = False
except SystemExit as e:
    refus = isinstance(e.code, str) and "usage" in e.code
verifier("--controler ne se combine avec aucun mode d'écriture (usage refusé)", refus and set(METHODES) == {"GET"})

# ---------------------------------------------------------------- 4. exceptions décidées par le propriétaire
EXC = [{"type": "serie", "id": 1, "titre": "Animé Fictif", "profil": None, "raison": "VF gardée en profil VO exprès", "decide_le": "2026-12-29", "par": "le propriétaire"},
       {"type": "serie", "id": 9, "titre": "Série Contredite", "profil": 2, "raison": "pistes vérifiées à la main", "decide_le": "2026-12-29", "par": "le propriétaire"},
       {"type": "serie", "id": 5, "titre": "Série Juste VO", "profil": 2, "raison": "rien à signaler de toute façon", "decide_le": "2026-12-29", "par": "le propriétaire"},
       {"type": "serie", "id": 12, "titre": "Série Forcés VO", "profil": 7, "raison": "forcés | inutiles", "decide_le": "2026-12-29", "par": "le propriétaire"},
       {"type": "serie", "id": 500, "titre": "Série Partie", "profil": None, "raison": "identifiant inconnu", "decide_le": "2026-12-29", "par": "le propriétaire"},
       {"type": "film", "id": 7, "titre": "Film Inventé", "profil": 3, "raison": "sous-titre repris à la main", "decide_le": "2026-12-29", "par": "le propriétaire"}]
with open(p.EXCEPTIONS, "w", encoding="utf-8") as f:
    json.dump({"_lisezmoi": "essai", "exceptions": EXC}, f, ensure_ascii=False)
del SONDES[:]
rex = p.controler_profils("k", "k", ETAT, faux_ffprobe, local, exceptions=p.charger_exceptions())
D = {(x["type"], x["id"]): x for x in rex["decisions"]}
verifier("exceptions : les séries en exception sortent du compte (4 signalées au lieu de 6, plus de douteuse)",
         sorted(x["serie"] for x in rex["signales"]) == ["Animé Entendu", "Animé Mêlé", "Animé Presque VF", "Série Anglaise"] and not rex["douteux"],
         ([x["serie"] for x in rex["signales"]], rex["douteux"]))
verifier("exceptions : les six sont listées « décision du propriétaire », film et identifiant absent compris", sorted(D) == sorted((e["type"], e["id"]) for e in EXC), sorted(D))
verifier("exceptions : le constat reste dit pour information, avec la raison",
         D[("serie", 1)]["genre"] == "vf-en-profil-vo" and D[("serie", 1)]["raison"] == EXC[0]["raison"] and D[("serie", 5)]["genre"] is None)
verifier("exceptions : profil décidé pas encore posé = « à poser » ; identifiant absent de Bazarr dit ; film listé d'après le fichier",
         D[("serie", 12)]["a_poser"] and not D[("serie", 9)]["a_poser"] and D[("serie", 500)]["absent"] and D[("film", 7)]["titre"] == "Film Inventé" and not D[("film", 7)]["a_poser"])
verifier("exceptions : une série en exception n'est jamais relue par ffprobe",
         not any(n in c for c in SONDES for n in ("Animé Fictif", "Série Contredite", "Série Juste VO", "Série Forcés VO")), SONDES)
verifier("sans exception passée : même résultat qu'avant, liste des décisions vide",
         res["decisions"] == [] and len(p.controler_profils("k", "k", ETAT, None, exceptions={})["signales"]) == 7)
del METHODES[:], CHEMINS[:]
code, out = mode("--json", "--ecrire")
d = json.loads(out.strip().splitlines()[-1])
md = open(TMP + "/sortie/profils-audio.md", encoding="utf-8").read()
verifier("--controler avec exceptions : 4 signalées, 0 douteuse, 6 décisions, pas d'alerte",
         code == 0 and (d["signales"], d["douteux"], d["decisions"]) == (4, 0, 6) and "alerte" not in d and "6 décision(s) du propriétaire hors compte" in d["phrase"], d)
verifier("rapport : rubrique « Décision du propriétaire », raison, « ne jamais toucher », « à poser », tableau non cassé par un « | »",
         "## Décision du propriétaire : exceptions (6, hors compte)" in md and "VF gardée en profil VO exprès" in md and "ne jamais toucher" in md
         and "7 (à poser au prochain passage)" in md and "forcés / inutiles" in md and "## Signalées (4)" in md, md[-1500:])
verifier("sortie : les titres en exception sont dits « décision du propriétaire »", out.count("décision du propriétaire    ") == 6, out)
verifier("avec exceptions : toujours des GET seulement, et jamais la liste des films (un .fr.srt complet à côté d'un profil 3 n'est pas vu ici)",
         set(METHODES) == {"GET"} and not any("movies" in c or "/movie" in c for c in CHEMINS)
         and {c.partition("?")[0] for c in CHEMINS} == {"/api/system/languages/profiles", "/api/series", "/api/v3/episodefile"}, set(CHEMINS))
for nom, contenu in (("JSON tronqué", '[{"type": "serie", "id": 1'), ("entrée incomplète", json.dumps([{"type": "serie", "id": 1}])),
                     ("doublon", json.dumps([EXC[0], EXC[0]]))):
    with open(p.EXCEPTIONS, "w", encoding="utf-8") as f:
        f.write(contenu)
    del METHODES[:]
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        code, out = mode("--json")
    d = json.loads(out.strip().splitlines()[-1])
    verifier("fichier d'exceptions mal formé (%s) : contrôle fait quand même, « alerte », aucun titre retiré du compte, GET seulement" % nom,
             code == 0 and d.get("alerte") and (d["signales"], d["douteux"], d["decisions"]) == (6, 1, 0) and d["phrase"].startswith("fichier d'exceptions illisible")
             and "ne change plus aucun profil" in d["phrase"] and "illisible" in err.getvalue() and set(METHODES) == {"GET"}, (d, err.getvalue()))
for contenu in ("", "[]", '{"_lisezmoi": "x", "exceptions": []}'):
    with open(p.EXCEPTIONS, "w", encoding="utf-8") as f:
        f.write(contenu)
    code, out = mode("--json")
    d = json.loads(out.strip().splitlines()[-1])
    verifier("fichier d'exceptions vide (%r) : comme sans fichier" % contenu, code == 0 and (d["signales"], d["douteux"], d["voulues"], d["decisions"]) == (6, 1, 1, 0)
             and "alerte" not in d and "décision" not in d["phrase"], d)
os.remove(p.EXCEPTIONS)
verifier("partie 4 : aucun profil changé, aucun journal écrit", not os.path.exists(TMP + "/journal"))

srv.shutdown()
srv.server_close()
code, out = mode("--json")
verifier("Bazarr injoignable : code 1 et « erreur » en JSON, rien d'écrit de plus", code == 1 and "erreur" in json.loads(out.strip().splitlines()[-1]) and not os.path.exists(TMP + "/journal"), out)

shutil.rmtree(TMP, ignore_errors=True)
print("%d vérifications, %d échec(s)" % (OK + KO, KO))
sys.exit(1 if KO else 0)
