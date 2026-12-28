#!/usr/bin/env python3
"""Tests hors ligne du chantier bilan-sante-20261227 (scripts/bilan-sante.py) : juges purs sur faits fabriqués, masquage des clés,
anti-répétition des notifications (faux envoi), page HTML (échappement, CSP), serveur en lecture seule (port local libre), --retour.
Aucun service réel, aucun réseau hors boucle locale, rien d'écrit hors d'un dossier temporaire. Code 0 si tout passe, 1 sinon."""
import importlib.util, json, os, sys, tempfile, threading, time, urllib.request, urllib.error

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
sys.path.insert(0, SCRIPTS)
sys.dont_write_bytecode = True
TMP = tempfile.mkdtemp(prefix="bilan-sante-test-")
os.environ["BILAN_SANTE_DOSSIER"] = TMP + "/b"
os.environ["BILAN_SANTE_ECOUTE"] = "127.0.0.1:0"
ECHECS, N = [], [0]


def verifier(nom, cond):
    N[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + nom)
    if not cond:
        ECHECS.append(nom)


spec = importlib.util.spec_from_file_location("bilan_sante", SCRIPTS + "/bilan-sante.py")
bs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bs)
M = 1_800_000_000

# 1. masquage
cle = "A" * 40
verifier("propre masque une clé de 40 caractères", cle not in bs.propre("jeton " + cle))
verifier("propre masque une adresse avec paramètres", "apikey" not in bs.propre("voir https://x.fr/a?apikey=abc"))
verifier("ligne : phrase masquée", cle not in bs.ligne("x", "T", "vert", "ok " + cle, M)["phrase"])

# 2. juges
verifier("conteneurs : rien -> vert", bs.juger_conteneurs("pannes : rien\n", 0, ["a", "b"], False, M)["etat"] == "vert")
verifier("conteneurs : service essentiel -> rouge", bs.juger_conteneurs("pannes : media-radarr:arrete\n", 0, [], False, M)["etat"] == "rouge")
verifier("conteneurs : secondaire -> orange", bs.juger_conteneurs("pannes : media-autre:arrete\n", 0, [], False, M)["etat"] == "orange")
verifier("conteneurs : sortie illisible -> orange", bs.juger_conteneurs("", None, [], False, M)["etat"] == "orange")
verifier("échecs : aucun -> vert, un -> rouge", bs.juger_echecs([], M)["etat"] == "vert" and bs.juger_echecs(["media-x.service"], M)["etat"] == "rouge")
ok = {n: (M - 60, True, "success") for n, _, _ in bs.MINUTERIES}
verifier("minuteries : à l'heure -> vert", bs.juger_minuteries(ok, M, M - 10 * 86400)["etat"] == "vert")
vieux = dict(ok); vieux["integrite"] = (M - 40 * 3600, True, "success")
verifier("minuteries : retard -> orange", bs.juger_minuteries(vieux, M, M - 10 * 86400)["etat"] == "orange")
arret = dict(ok); arret["sauvegarde"] = (0, False, "")
verifier("minuteries : minuterie arrêtée -> orange", bs.juger_minuteries(arret, M, M - 10 * 86400)["etat"] == "orange")
verifier("pool : non monté -> rouge", bs.juger_pool(False, 0, 0, {}, False, {}, M)["etat"] == "rouge")
verifier("pool : large -> vert", bs.juger_pool(True, 3e12, 6e12, {}, False, {}, M)["etat"] == "vert")
verifier("pool : presque plein -> rouge", bs.juger_pool(True, 1e11, 6e12, {}, False, {}, M)["etat"] == "rouge")
verifier("pool : quarantaine -> rouge", bs.juger_pool(True, 3e12, 6e12, {}, True, {}, M)["etat"] == "rouge")
verifier("tests : sans relevé -> orange", bs.juger_tests(None, M)["etat"] == "orange")
verifier("tests : tout vert -> vert", bs.juger_tests({"quand": M - 3600, "total": 5, "vertes": 5, "rouges": []}, M)["etat"] == "vert")
verifier("tests : rouges -> orange", bs.juger_tests({"quand": M - 3600, "total": 5, "vertes": 4, "rouges": ["a"]}, M)["etat"] == "orange")
verifier("tests : trop vieux -> orange", bs.juger_tests({"quand": M - 40 * 3600, "total": 5, "vertes": 5, "rouges": []}, M)["etat"] == "orange")
verifier("contrôle : point grave -> rouge", bs.juger_controle({"quand": M - 60, "controles": [{"nom": "a", "ok": False, "grave": True}]}, M)["etat"] == "rouge")
verifier("contrôle : tout bon -> vert", bs.juger_controle({"quand": M - 60, "controles": [{"nom": "a", "ok": True}]}, M)["etat"] == "vert")
verifier("github : arrêtée -> rouge", bs.juger_github(False, "", 0, "", M)["etat"] == "rouge")
verifier("github : échec -> rouge", bs.juger_github(True, "exit-code", M - 3600, "", M)["etat"] == "rouge")
verifier("github : récente -> vert", bs.juger_github(True, "success", M - 3600, "", M)["etat"] == "vert")
verifier("github : 40 h -> orange", bs.juger_github(True, "success", M - 40 * 3600, "", M)["etat"] == "orange")
verifier("github : 60 h -> rouge", bs.juger_github(True, "success", M - 60 * 3600, "", M)["etat"] == "rouge")
verifier("clé : phrase absente -> rouge", bs.juger_cle(False, False, False, M)["etat"] == "rouge")
verifier("clé : non confirmée -> orange", bs.juger_cle(False, False, True, M)["etat"] == "orange")
verifier("clé : confirmée -> vert", bs.juger_cle(True, True, True, M)["etat"] == "vert")
verifier("clé : le détail ne contient aucune valeur de phrase", "touch" in " ".join(bs.juger_cle(False, False, True, M)["details"]))
verifier("locale : aucune archive -> rouge", bs.juger_locale(None, "", M)["etat"] == "rouge")
verifier("locale : archive trop vieille -> rouge", bs.juger_locale(50 * 3600, "x OK", M)["etat"] == "rouge")
verifier("box : pong -> vert", bs.juger_box(False, "pong", bs.lc.KODI_HOTE_DEFAUT, M)["etat"] == "vert")
verifier("box : silence -> rouge", bs.juger_box(False, "", "h", M)["etat"] == "rouge")
verifier("box : absence -> orange, pas d'interrogation", bs.juger_box(True, None, None, M)["etat"] == "orange")

# 2b. bilan-sante-v2-20261228 : AllDebrid (rafraîchissement / lecture / montage)
import calendar, time as _t


def horo(t, niveau, etiquette, texte):
    return "%s.123456789Z %s | %s | [%s] %s" % (_t.strftime("%Y-%m-%dT%H:%M:%S", _t.gmtime(t)), _t.strftime("%Y-%m-%d %H:%M:%S", _t.localtime(t)),
                                                niveau, etiquette, texte)


CLE_URL = "http://x:5572/vfs/forget?token=" + "B" * 40
rafr = lambda t: [horo(t, "ERROR", "rclone", 'Failed to refresh directory error="POST %s giving up after 4 attempt(s): timeout"' % CLE_URL),
                  horo(t, "ERROR", "manager", 'Mount refresh failed error="failed to refresh directory [__all__]"')]
c = bs.classer_decypharr("\n".join(rafr(M - 600)), M)
verifier("decypharr : vfs/forget classé rafraîchissement, pas lecture", len(c["rafraichi"]) == 2 and c["lecture"] == 0)
verifier("decypharr : 2 lignes d'un même échec = 1 échec de suite", bs.echecs_de_suite(c["rafraichi"], M)[0] == 1)
deux = "\n".join(rafr(M - 2400) + rafr(M - 1200))
trois = "\n".join(rafr(M - 3600) + rafr(M - 2400) + rafr(M - 1200))
verifier("alldebrid : 2 rafraîchissements ratés de suite -> vert", bs.juger_alldebrid(True, 3, deux, M)["etat"] == "vert")
verifier("alldebrid : 3 rafraîchissements ratés de suite -> orange", bs.juger_alldebrid(True, 3, trois, M)["etat"] == "orange")
coupe = "\n".join(rafr(M - 9000) + rafr(M - 7800) + rafr(M - 1200))   # trou de plus de 30 min : la série repart de 1
verifier("alldebrid : série coupée par un trou -> vert", bs.juger_alldebrid(True, 3, coupe, M)["etat"] == "vert")
verifier("alldebrid : 3 échecs mais le dernier il y a 40 min -> vert (rafraîchi depuis)",
         bs.juger_alldebrid(True, 3, "\n".join(rafr(M - 6000) + rafr(M - 4800) + rafr(M - 3600 + 1200)), M + 1200)["etat"] == "vert")
lect = horo(M - 300, "ERROR", "webdav", "read failed: link expired http://x/dl?apikey=" + "C" * 40)
verifier("alldebrid : une erreur de lecture -> orange", bs.juger_alldebrid(True, 3, lect, M)["etat"] == "orange")
verifier("alldebrid : erreur de lecture de plus d'1 h ignorée", bs.juger_alldebrid(True, 3, horo(M - 5000, "ERROR", "webdav", "read failed"), M)["etat"] == "vert")
mont = horo(M - 300, "ERROR", "rclone", 'Force unmount failed error="all force unmount attempts failed"')
verifier("alldebrid : démontage raté (relance) -> vert, en détail", bs.juger_alldebrid(True, 3, mont, M)["etat"] == "vert"
         and any("démontage" in d for d in bs.juger_alldebrid(True, 3, mont, M)["details"]))
verifier("alldebrid : montage illisible -> rouge", bs.juger_alldebrid(False, 0, "", M)["etat"] == "rouge")
tout = bs.juger_alldebrid(True, 3, trois + "\n" + lect, M)
verifier("alldebrid : aucun message, aucune clé, aucune adresse recopiés", "B" * 32 not in json.dumps(tout) and "C" * 32 not in json.dumps(tout) and "vfs/forget?" not in json.dumps(tout)
         and "expired" not in json.dumps(tout))
verifier("alldebrid : ligne sans horodatage comptée comme récente", bs.classer_decypharr("x | ERROR | [webdav] read failed", M)["lecture"] == 1)

# 2c. sous-titres convertis pour le téléphone (OCR)
iso = lambda t: _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(t))
ent = lambda k, statut, t: {"cle": k, "serie": "Série", "saison": 1, "episode": int(k.split(":")[1]), "date": iso(t), "qualite": {"statut": statut}}
INDEX = {"mis_a_jour": iso(M - 3600), "entrees": {"episode:%d" % i: ent("episode:%d" % i, "a-revoir" if i == 3 else "ok", M - 3600) for i in range(1, 6)}}
INV = {"date": iso(M - 7200), "a_traiter": [{"cle": "episode:%d" % i} for i in range(1, 31)]}
NUIT = {"date": _t.strftime("%Y-%m-%d", _t.localtime(M)), "faits": 5}
o = bs.juger_ocr(INDEX, INV, NUIT, (True, M - 3000, "success"), 10, M)
verifier("ocr : faits / restants / à revoir / nuits -> vert", o["etat"] == "vert" and "5 épisode" in o["phrase"] and "25 restant" in o["phrase"]
         and "3 nuit" in o["phrase"] and "1 à revoir" in o["phrase"] and "Dernier passage, le " in o["phrase"] and ": 5 fait" in o["phrase"])
verifier("ocr : minuterie arrêtée -> orange", bs.juger_ocr(INDEX, INV, NUIT, (False, 0, ""), 10, M)["etat"] == "orange")
verifier("ocr : dernier passage en échec -> orange", bs.juger_ocr(INDEX, INV, NUIT, (True, M - 3000, "exit-code"), 10, M)["etat"] == "orange")
verifier("ocr : rien de converti depuis 4 nuits -> orange", bs.juger_ocr(INDEX, INV, NUIT, (True, M - 3600 + 4 * 86400, "success"), 10, M + 4 * 86400)["etat"] == "orange")
verifier("ocr : aucun fichier -> orange", bs.juger_ocr(None, None, None, (True, 0, ""), 10, M)["etat"] == "orange")
fini = {"date": iso(M), "a_traiter": [{"cle": "episode:%d" % i} for i in range(1, 6)]}
verifier("ocr : tout fait -> 0 restant, vert même sans passage récent", bs.juger_ocr(INDEX, fini, NUIT, (True, M + 9 * 86400, "success"), 10, M + 9 * 86400)["etat"] == "vert"
         and "0 restant" in bs.juger_ocr(INDEX, fini, NUIT, (True, M, "success"), 10, M)["phrase"])
verifier("ocr : sans inventaire, restants inconnus mais pas d'erreur", "inconnus" in " ".join(bs.juger_ocr(INDEX, None, None, (True, M, ""), 10, M)["details"]))

# 2d. notifications
msg = lambda tags: {"tags": tags, "title": "t"}
TEL = [msg(["problème"]), msg(["problème", "regroupé"]), msg(["ajout"]), msg(["white_check_mark"])]
PRET = {"actif": True, "envoyes": 2, "notifs": 1, "ratees": 0, "passage": M - 600}
n_ = bs.juger_notifications(TEL, [msg(["rapport"])], PRET, [], M)
verifier("notifications : comptées par catégorie -> vert", n_["etat"] == "vert" and "4 notification" in n_["phrase"]
         and any("problème 2" in d and "ajout 1" in d and "autres 1" in d for d in n_["details"]) and "2 épisode" in n_["phrase"])
verifier("notifications : catégorie par étiquette lisible ou clé interne", bs.categorie_message(msg(["avoir"])) == "à voir" and bs.categorie_message(msg([])) == "autres")
verifier("notifications : message urgent raté -> orange", bs.juger_notifications(TEL, [], PRET, ["disques, 03:10"], M)["etat"] == "orange")
verifier("notifications : ntfy illisible -> orange", bs.juger_notifications(None, None, PRET, [], M)["etat"] == "orange")
verifier("notifications : Prêt à regarder arrêté -> orange", bs.juger_notifications(TEL, [], dict(PRET, actif=False), [], M)["etat"] == "orange")
verifier("notifications : envoi raté de Prêt à regarder (non urgent) -> vert, en détail",
         bs.juger_notifications(TEL, [], dict(PRET, ratees=1), [], M)["etat"] == "vert"
         and any("raté" in d for d in bs.juger_notifications(TEL, [], dict(PRET, ratees=1), [], M)["details"]))
verifier("lignes_24h : garde les dernières 24 h", [l for _, l in bs.lignes_24h("%s a\n%s b\nsans date" % (
    _t.strftime("%Y-%m-%d %H:%M:%S", _t.localtime(M - 90000)), _t.strftime("%Y-%m-%d %H:%M:%S", _t.localtime(M - 60))), M)] == ["b"])

# 2e. unités hors dépôt
CL = {"media-a.service", "media-a.timer", "media-b.service"}
verifier("unités : tout suivi et classé -> vert", bs.juger_unites(["media-a.service", "media-a.timer"], {"media-a.service", "media-a.timer", "media-z.timer"}, CL, M)["etat"] == "vert")
u = bs.juger_unites(["media-a.service", "media-x.service", "media-x.timer"], {"media-a.service", "media-b.service"}, CL, M)
verifier("unités : installées hors dépôt -> orange avec la liste", u["etat"] == "orange" and "media-x.service" in u["phrase"] and "media-x.timer" in u["phrase"])
u = bs.juger_unites(["media-c.service"], {"media-c.service"}, CL, M)
verifier("unités : suivie mais non classée dans kit.py -> orange", u["etat"] == "orange" and any("kit.py" in d for d in u["details"]))
verifier("unités : dépôt ou kit illisible -> orange", bs.juger_unites([], None, CL, M)["etat"] == "orange" and bs.juger_unites([], set(), None, M)["etat"] == "orange")
KIT = TMP + "/kit.py"
open(KIT, "w").write('import os\nos.system("false")\nESSENTIEL = ["media-e@.service", "media-s.timer"]\nCOMPLET = {"media-c.path": "toujours"}\n'
                     'PROPRES_STATION = {"media-p.timer": "raison"}\n')
k = bs.unites_classees_kit(KIT)
verifier("kit.py lu sans être exécuté ; services des minuteries et chemins ajoutés",
         k >= {"media-e@.service", "media-s.timer", "media-s.service", "media-c.path", "media-c.service", "media-p.service", "media-stack.service"})
verifier("kit.py absent -> None", bs.unites_classees_kit(TMP + "/absent.py") is None)
v = bs.unites_versionnees(os.path.dirname(SCRIPTS))
verifier("unités suivies par git, sous-dossiers compris, sans archives ni tests", v is None or ("media-bilan-sante.timer" in v and all(x.startswith("media") for x in v)))

# 2f. place à venir (place-disques-20261228)
J = 86400
serie = lambda libre_go, conso_go, jours: [(M - (jours - i) * J, (libre_go + conso_go * (jours - i)) * 1e9) for i in range(jours + 1)]
verifier("rythme : 10 Go/j sur 7 j", abs(bs.rythme(serie(1000, 10, 10), 7)[0] - 10) < 0.01 and abs(bs.rythme(serie(1000, 10, 10), 7)[1] - 7) < 0.01)
verifier("rythme : 30 j sur un historique de 10 j -> 10 j couverts", abs(bs.rythme(serie(1000, 10, 10), 30)[1] - 10) < 0.01)
verifier("rythme : moins de 1,5 jour -> None", bs.rythme([(M - J, 5e11), (M, 4e11)], 7) is None and bs.rythme([(M, 4e11)], 7) is None)
verifier("rythme : la place qui augmente donne un rythme négatif", bs.rythme(serie(1000, -20, 5), 7)[0] < 0)
mi = [(M - 30 * J, 2000e9), (M - 7 * J, 1930e9), (M, 1860e9)]        # 30 j : 4,7 Go/j ; 7 j : 10 Go/j
verifier("rythme : moyennes 7 j et 30 j distinctes", abs(bs.rythme(mi, 7)[0] - 10) < 0.01 and abs(bs.rythme(mi, 30)[0] - 140 / 30) < 0.01)
vol = lambda libre_go, pts, seuil=300, palier=None: {"id": "pool", "nom": "le pool", "libre": libre_go * 1e9, "total": 6000e9, "seuil_go": seuil,
                                                     "points": pts, "palier": palier}
p = bs.prevoir(vol(2300, serie(2300, 10, 10)), M)          # (2300 - 300) / 10 = 200 j
verifier("prévision : plein dans plus de 90 j -> vert", p["etat"] == "vert" and round(p["jours"]) == 200)
p = bs.prevoir(vol(1300, serie(1300, 20, 10)), M)          # 50 j
verifier("prévision : plein dans 50 j -> orange, phrase simple avec la date",
         p["etat"] == "orange" and "le pool sera plein vers le %s au rythme actuel" % _t.strftime("%d/%m", _t.localtime(M + 50 * J)) in p["phrase"])
p = bs.prevoir(vol(500, serie(500, 20, 10)), M)            # 10 j
verifier("prévision : plein dans 10 j -> rouge", p["etat"] == "rouge" and round(p["jours"]) == 10)
verifier("prévision : déjà sous la marge -> rouge", bs.prevoir(vol(200, serie(200, 1, 5)), M)["etat"] == "rouge")
p = bs.prevoir(vol(1860, mi), M)
verifier("prévision : le rythme le plus rapide (7 j) est retenu", abs(p["jours"] - (1860 - 300) / 10) < 0.5)
p = bs.prevoir(vol(1000, serie(1000, -30, 6)), M)
verifier("prévision : volume qui se libère -> vert, sans date", p["etat"] == "vert" and p["jours"] is None and "ne se remplit pas" in p["phrase"])
p = bs.prevoir(vol(1000, [(M, 1e12)]), M)
verifier("prévision : sans historique -> vert, en attente de relevés", p["etat"] == "vert" and p["sans_releves"] and "2 jours de relevés" in p["phrase"])
p = bs.prevoir(vol(1300, serie(1300, 20, 10), palier=(800, "premiers arrêts")), M)
verifier("prévision : palier des premiers arrêts en détail", "premiers arrêts sous 800 Go : vers le %s" % _t.strftime("%d/%m", _t.localtime(M + 25 * J)) in p["detail"])
verifier("prévision : date lointaine avec l'année", bs.date_fr(M + 400 * J, M).count("/") == 2 and bs.date_fr(M + 4000 * J, M).startswith("pas avant"))
V = [vol(2300, serie(2300, 10, 10)), dict(vol(3000, serie(3000, -5, 10)), id="trident", nom="le Trident"),
     dict(vol(150, serie(150, 1, 10), seuil=50), id="systeme", nom="le NVMe système")]
l = bs.juger_place(V, [], M)
verifier("place : tout au-delà de 90 j -> vert, phrase « aucun disque »", l["id"] == "place" and l["titre"] == "Place à venir" and l["etat"] == "vert"
         and l["phrase"].startswith("Aucun disque ne sera plein avant 90 jours") and "le NVMe système" not in l["phrase"].split("proche")[0]
         and len(l["details"]) == 4)
l = bs.juger_place(V[:2] + [dict(V[2], points=serie(150, 4, 10))], [], M)          # (150 - 50) / 4 = 25 j
verifier("place : un volume sous 90 j -> orange, phrase de ce volume", l["etat"] == "orange" and l["phrase"].startswith("Le NVMe système sera plein vers le"))
l = bs.juger_place([vol(500, serie(500, 20, 10))] + V[1:], [], M)
verifier("place : sous 14 j -> rouge (notifié comme toute ligne rouge)", l["etat"] == "rouge" and bs.a_notifier([l], {}, M)[0])
l = bs.juger_place([vol(1000, [(M, 1e12)])], [], M)
verifier("place : aucun historique -> vert « en préparation »", l["etat"] == "vert" and "2 jours de relevés" in l["phrase"])
verifier("place : aucun volume relevé -> orange", bs.juger_place([], ["le pool : non monté"], M)["etat"] == "orange")
# séries : disques-veille prioritaire pour une même date, déplacement pool -> Trident neutralisé, relevé de l'instant en dernier
RD = [{"quand": M - 3 * J, "date": "d1", "pool": {"libre": 4000e9}, "trident": {"libre": 1000e9}},
      {"quand": M - 2 * J, "date": "d2", "pool": {"libre": 1990e9}, "trident": {"libre": 3000e9}},     # 2 000 Go déplacés + 10 Go consommés
      {"quand": M - J, "date": "d3", "pool": {"libre": 1980e9}, "trident": {"libre": 3000e9}}]
RP = [{"quand": M - 3 * J + 60, "date": "d1", "volumes": {"pool": {"libre": 1}, "systeme": {"libre": 200e9}}},
      {"quand": M - J + 60, "date": "d3", "volumes": {"systeme": {"libre": 190e9}}}]
ACT = {"quand": M, "date": "d4", "volumes": {"pool": {"libre": 1970e9, "total": 6e12}, "trident": {"libre": 3000e9, "total": 22e12},
                                            "systeme": {"libre": 185e9, "total": 1e12}}}
S = bs.series_place(RD, RP, ACT, bs._sans_transferts())
verifier("séries : relevés de disques-veille prioritaires pour une même date", S["pool"][0][1] != 1)
verifier("séries : déplacement entre disques neutralisé (le jour du déplacement compte pour 0 : 20 Go sur 3 j)",
         bs._sans_transferts() is None or abs(bs.rythme(S["pool"], 7)[0] - 20 / 3) < 0.1)
verifier("séries : NVMe lu dans les relevés du bilan + l'instant", [f for _, f in S["systeme"]] == [200e9, 190e9, 185e9])
verifier("relevé quotidien : une seule fois par jour", bs.releve_du_jour(RP, dict(ACT, date="d3")) is None and len(bs.releve_du_jour(RP, ACT)) == 3
         and bs.releve_du_jour(RP, None) is None)
verifier("relevé quotidien : historique borné", len(bs.releve_du_jour([{"date": str(i)} for i in range(bs.PLACE_GARDE)], ACT)) == bs.PLACE_GARDE)
verifier("tailles : part de /srv/media-stack avec sa croissance", any("media-stack : 22 Go (+1,0 Go/j" in d for d in bs.details_tailles(
    [{"quand": M - 2 * J, "tailles": {"media-stack": 20e9}}, {"quand": M, "tailles": {"media-stack": 22e9, "docker": None}}])))
# sonde réelle en lecture seule (aucune écriture : garder=None)
avant = sorted(os.listdir(bs.DOSSIER)) if os.path.isdir(bs.DOSSIER) else []
l = bs.sonde_place(M, None)
verifier("sonde place : ligne produite sans rien écrire", l["id"] == "place" and l["etat"] in bs.ORDRE
         and (sorted(os.listdir(bs.DOSSIER)) if os.path.isdir(bs.DOSSIER) else []) == avant)

# 3. résumé et ordre
L = [bs.ligne("a", "A", "vert", "x", M), bs.ligne("b", "B", "rouge", "y", M), bs.ligne("c", "C", "orange", "z", M)]
verifier("résumé : rouge l'emporte", bs.resume(L)[0] == "rouge" and bs.resume(L[:1])[0] == "vert" and bs.resume([L[0], L[2]])[0] == "orange")
verifier("résumé : phrases simples", bs.resume(L[:1])[1] == "Tout va bien" and bs.resume([L[0], L[2], L[2]])[1] == "2 points à regarder"
         and bs.resume([L[2]])[1] == "1 point à regarder" and bs.resume(L)[1] == "1 problème et 1 point à regarder")
verifier("texte : une ligne par sujet", bs.texte(L, M).count("[") >= 3)

# 4. notification : une fois par passage au rouge, anti-répétition
rouge = [bs.ligne("b", "B", "rouge", "panne", M)]
n1, e1 = bs.a_notifier(rouge, {}, M)
verifier("1er passage au rouge : notifié", [l["id"] for l in n1] == ["b"])
envois = []
faux = lambda titre, corps, **kw: envois.append((titre, corps, kw)) or True
bs.notifier(n1, e1, M, envoyer=faux)
verifier("un seul envoi, texte sans secret", len(envois) == 1 and "panne" in envois[0][1])
n2, e2 = bs.a_notifier(rouge, e1, M + 900)
verifier("toujours rouge : pas de répétition", n2 == [])
n3, e3 = bs.a_notifier([bs.ligne("b", "B", "vert", "ok", M)], e2, M + 1800)
verifier("retour au vert : état oublié", n3 == [] and "b" not in e3["rouges"])
n4, e4 = bs.a_notifier(rouge, e3, M + 3600)
verifier("clignote avant 6 h : pas de nouvel envoi", n4 == [])
n5, e5 = bs.a_notifier(rouge, e3, M + 7 * 3600)
verifier("nouveau passage après 6 h : notifié", [l["id"] for l in n5] == ["b"])
n6, e6 = bs.a_notifier([bs.ligne("o", "O", "orange", "x", M)], {}, M)
verifier("orange : jamais de notification", n6 == [])
verifier("envoi raté : retenté", bs.notifier(n5, e5, M, envoyer=lambda *a, **k: False) is False and e5["rouges"]["b"]["notifie"] is None)

# 5. page
piege = [bs.ligne("p", "<b>T</b>", "rouge", "<script>alert(1)</script>", M, ["<i>d</i>"])]
h = bs.page_html(piege, M)
verifier("page : balises échappées", "<script>alert(1)" not in h and "&lt;script&gt;" in h and "<i>d</i>" not in h)
verifier("page : sombre, mobile, CSP sans source externe", "color-scheme:dark" in h and "viewport" in h and "default-src 'none'" in h and "http://" not in h.replace("http://www", ""))
h2 = bs.page_html(L, M)
verifier("page : résumé en haut et heure du relevé visible", h2.index('class="resume"') < h2.index('class="carte')
         and "Dernier relevé : <b>%s</b>" % _t.strftime("%H:%M", _t.localtime(M)) in h2 and "1 problème et 1 point à regarder" in h2)
verifier("page : JavaScript léger (un seul petit script, aucune source externe)", h2.count("<script") == 1 and "src=" not in h2
         and len(h2.split("<script>")[1].split("</script>")[0]) < 300)

# 6. fichiers, serveur lecture seule, --retour
www = os.path.join(bs.DOSSIER, "www")
bs.produire(www, L, M)
verifier("produire : JSON et HTML écrits", json.load(open(www + "/bilan.json"))["etat"] == "rouge" and os.path.exists(www + "/index.html"))
open(www + "/secret.txt", "w").write("non")
serveurs = []
import http.server, socketserver
vrai_forever = http.server.HTTPServer.serve_forever
http.server.HTTPServer.serve_forever = lambda self, *a, **k: (serveurs.append(self), time.sleep(0.2) and None, vrai_forever(self, *a, **k))[-1]
t = threading.Thread(target=bs.servir, daemon=True)
t.start()
for _ in range(50):
    if serveurs:
        break
    time.sleep(0.1)
port = serveurs[0].server_address[1] if serveurs else 0
base = "http://127.0.0.1:%d" % port


def appel(chemin, methode="GET"):
    try:
        r = urllib.request.urlopen(urllib.request.Request(base + chemin, method=methode, data=b"x" if methode == "POST" else None), timeout=5)
        return r.status, r.read(), r.headers
    except urllib.error.HTTPError as e:
        return e.code, b"", e.headers


s, corps, ent = appel("/")
verifier("serveur : GET / -> la page", s == 200 and b"<html" in corps and ent["Cache-Control"] == "no-store")
verifier("serveur : GET /bilan.json", appel("/bilan.json")[0] == 200)
verifier("serveur : HEAD sans corps", appel("/", "HEAD")[0] == 200 and appel("/", "HEAD")[1] == b"")
verifier("serveur : autre fichier du dossier -> 404", appel("/secret.txt")[0] == 404)
verifier("serveur : remontée de dossier -> 404", appel("/../etat.json")[0] == 404 and appel("/%2e%2e/etat.json")[0] == 404)
verifier("serveur : liste de dossier refusée", appel("/www/")[0] == 404)
verifier("serveur : POST -> 405", appel("/", "POST")[0] == 405)
for s_ in serveurs:
    s_.shutdown()

open(bs.DOSSIER + "/etat.json", "w").write("{}")
os.remove(www + "/secret.txt")
sortie = os.popen("%s -I %s/bilan-sante.py --retour" % (sys.executable, SCRIPTS)).read()
verifier("--retour : tout enlevé", not os.path.exists(bs.DOSSIER) and "supprimé" in sortie)

import shutil
shutil.rmtree(TMP, ignore_errors=True)
print("\n%d vérifications, %d échec(s)" % (N[0], len(ECHECS)))
sys.exit(1 if ECHECS else 0)
