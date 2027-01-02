#!/usr/bin/env python3
"""Essai hors ligne de scripts/chaine-nuit.py (chaine-nuit-perf-20261228) : jugement pur (tâches de nuit, nuits sautées de suite, boucles
de redémarrage), puis un relevé complet avec un faux systemctl et un faux docker (réponses servies depuis un fichier JSON), et la reprise
par bilan-matin.py. Aucun vrai systemd ni vrai docker interrogé, rien d'écrit hors d'un dossier temporaire. Code 0 si tout passe."""
import importlib.util, json, os, shutil, stat, subprocess, sys, tempfile, time

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
for k in list(os.environ):
    if k in ("NOTIFS_POLITIQUE", "NTFY_ESSAI") or k.startswith(("CHAINE_NUIT_", "DUREES_TACHES_")):
        del os.environ[k]
sys.dont_write_bytecode = True
TMP = tempfile.mkdtemp(prefix="chaine-nuit-test-")
DOSSIER, DUREES, DONNEES = TMP + "/etat", TMP + "/durees", TMP + "/faux.json"
os.makedirs(DUREES)
os.environ.update({"CHAINE_NUIT_DOSSIER": DOSSIER, "CHAINE_NUIT_SYSTEMCTL": TMP + "/systemctl", "CHAINE_NUIT_DOCKER": TMP + "/docker",
                   "DUREES_TACHES_DOSSIER": DUREES, "FAUX_DONNEES": DONNEES, "MEDIA_STACK_RACINE": os.path.dirname(SCRIPTS), "NTFY_ESSAI": "1"})
ECHECS, N = [], [0]


def verifier(nom, cond, detail=""):
    N[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond else "   %s" % (str(detail)[:500],)))
    if not cond:
        ECHECS.append(nom)


def charger(nom, fichier):
    spec = importlib.util.spec_from_file_location(nom, os.path.join(SCRIPTS, fichier))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


cn = charger("chaine_nuit", "chaine-nuit.py")
J = (2026, 12, 29)
T = lambda h, m=0, j=0: int(time.mktime((J[0], J[1], J[2] + j, h, m, 0, 0, 0, -1)))
MATIN = T(7, 28)
VERROU = ("st-traduire", "st-ocr", "dv-cm", "pwa-garde")
TACHES = VERROU + ("sauvegarde", "controle-nuit")


def minuterie(dernier, actif="active", fichier="enabled", date_fixe=False):
    return {"actif": actif, "sous": "waiting", "fichier": fichier, "dernier": dernier, "prochain": True, "date_fixe": date_fixe}


def service(actif="inactive", sous="dead", resultat="success", redemarre="no", n=0):
    return {"actif": actif, "sous": sous, "resultat": resultat, "redemarre": redemarre, "n": n}


def execu(tache, debut, duree=60, resultat="success", code=0, saute=False):
    e = {"unite": "media-%s.service" % tache, "tache": tache, "debut": debut, "fin": debut + duree, "duree": duree, "resultat": resultat, "code": code}
    if saute:
        e["saute"] = True
    return e


def conteneur(etat="running", sante="healthy", demarre="2026-12-23T01:31:11", n=0, oom=False):
    return {"etat": etat, "sante": sante, "demarre": demarre, "n": n, "oom": oom}


# ---------------------------------------------------------------- 1. chaîne de nuit
MIN = {"st-traduire": minuterie(T(1, 32)), "st-ocr": minuterie(T(2, 12)), "dv-cm": minuterie(T(4, 36)), "pwa-garde": minuterie(T(5, 46)),
       "sauvegarde": minuterie(T(4, 30)), "controle-nuit": minuterie(T(6, 26))}
EX = [execu("st-traduire", T(1, 32), 5400), execu("st-ocr", T(2, 12), 2400, code=75, saute=True), execu("dv-cm", T(4, 36), 1500),
      execu("pwa-garde", T(5, 46), 2100), execu("sauvegarde", T(4, 30), 180), execu("controle-nuit", T(6, 26), 8)]
c = cn.juger_chaine(TACHES, VERROU, MIN, {}, EX, MATIN)
verifier("chaîne : tâches passées reconnues", all(c[t]["etat"] == "passee" for t in ("st-traduire", "dv-cm", "pwa-garde", "sauvegarde", "controle-nuit")), c)
verifier("chaîne : st-ocr sautée (code 75 sous le verrou)", c["st-ocr"]["etat"] == "sautee" and "verrou" in c["st-ocr"]["raison"], c["st-ocr"])
c = cn.juger_chaine(TACHES, VERROU, MIN, {}, [execu("sauvegarde", T(4, 30), 180, code=75)], MATIN)
verifier("chaîne : code 75 d'une tâche HORS verrou n'est pas un passage sauté", c["sauvegarde"]["etat"] == "passee", c["sauvegarde"])
c = cn.juger_chaine(TACHES, VERROU, MIN, {}, [execu("dv-cm", T(4, 36), 4500, resultat="timeout", code=15)], MATIN)
verifier("chaîne : échec dit avec son résultat", c["dv-cm"]["etat"] == "echec" and c["dv-cm"]["raison"] == "timeout", c["dv-cm"])
m2 = dict(MIN, **{"sauvegarde": minuterie(T(4, 30, -1)), "pwa-garde": minuterie(T(5, 46, -1), actif="inactive", fichier="disabled")})
del m2["dv-cm"]
c = cn.juger_chaine(TACHES, VERROU, m2, {}, [], MATIN)
verifier("chaîne : minuterie restée muette cette nuit -> pas lancée", c["sauvegarde"]["etat"] == "pas-declenchee" and "cette nuit" in c["sauvegarde"]["raison"], c["sauvegarde"])
verifier("chaîne : minuterie arrêtée et désactivée -> pas lancée", c["pwa-garde"]["etat"] == "pas-declenchee" and "désactivée" in c["pwa-garde"]["raison"], c["pwa-garde"])
verifier("chaîne : minuterie absente -> pas lancée", c["dv-cm"]["etat"] == "pas-declenchee" and "absente" in c["dv-cm"]["raison"], c["dv-cm"])
c = cn.juger_chaine(TACHES, VERROU, dict(MIN, **{"st-ocr": minuterie(0)}), {}, [], MATIN)
verifier("chaîne : minuterie jamais déclenchée (neuve, ou station redémarrée) -> non jugée, pas d'alerte", c["st-ocr"]["etat"] == "non-jugee", c["st-ocr"])
c = cn.juger_chaine(TACHES, VERROU, MIN, {"media-pwa-garde.service": service("activating", "start")}, [], T(6, 0))
verifier("chaîne : tâche en cours", c["pwa-garde"]["etat"] == "en-cours", c["pwa-garde"])
verifier("chaîne : avant son heure -> non jugée (06:00, contrôle de 06:26 d'hier)",
         cn.juger_chaine(TACHES, VERROU, dict(MIN, **{"controle-nuit": minuterie(T(6, 26, -1))}), {}, [], T(6, 0))["controle-nuit"]["etat"] == "non-jugee")
c = cn.juger_chaine(TACHES, VERROU, MIN, {}, [], MATIN)
verifier("chaîne : déclenchée il y a plus de 40 min, rien de noté -> sans trace ; il y a 2 min -> en cours",
         c["st-traduire"]["etat"] == "sans-trace" and cn.juger_chaine(TACHES, VERROU, MIN, {}, [], T(6, 28))["controle-nuit"]["etat"] == "en-cours", c)

# ---------------------------------------------------------------- 2. nuits sautées de suite
H = [execu("st-ocr", T(2, 12, -j), 2400, code=75, saute=True) for j in range(3)] + [execu("st-ocr", T(2, 12, -3), 900)]
verifier("sautées : 3 nuits de suite comptées, arrêt à la nuit passée normalement", cn.nuits_sautees("st-ocr", H, MATIN) == 3, cn.nuits_sautees("st-ocr", H, MATIN))
verifier("sautées : une nuit passée entre deux sautées remet le compte à zéro",
         cn.nuits_sautees("st-ocr", [H[0], execu("st-ocr", T(2, 12, -1), 900), H[2]], MATIN) == 1)
verifier("sautées : rien cette nuit encore (01:00) -> compte des nuits d'avant", cn.nuits_sautees("st-ocr", H[1:], T(1, 0)) == 2)
verifier("sautées : jamais sautée -> 0 ; nuit sans exécution (hier) -> arrêt", cn.nuits_sautees("dv-cm", EX, MATIN) == 0
         and cn.nuits_sautees("st-ocr", [H[0], H[2]], MATIN) == 1)

# ---------------------------------------------------------------- 3. boucles de redémarrage
S0 = {"media-assistant.service": service("active", "running", redemarre="on-failure", n=0), "media-vus.service": service()}
C0 = {"media-demandes": conteneur(), "media-radarr": conteneur()}
e0 = cn.echantillon(MATIN - 1800, S0, C0)
verifier("échantillon : services à redémarrage automatique et conteneurs seulement",
         list(e0["s"]) == ["media-assistant.service"] and sorted(e0["c"]) == ["media-demandes", "media-radarr"], e0)
S1 = dict(S0, **{"media-assistant.service": service("active", "running", redemarre="on-failure", n=4)})
verifier("boucle : service, 4 redémarrages en une demi-heure", [b["nom"] for b in cn.boucles([e0, cn.echantillon(MATIN, S1, C0)], S1, C0, MATIN)] == ["media-assistant.service"])
verifier("boucle : 2 redémarrages en une heure -> pas une boucle",
         cn.boucles([e0, cn.echantillon(MATIN, dict(S0, **{"media-assistant.service": service("active", "running", "success", "on-failure", 2)}), C0)], S0, C0, MATIN) == [])
vieux = cn.echantillon(MATIN - 5 * 3600, S0, C0)
verifier("boucle : 4 redémarrages étalés sur 5 heures -> pas une boucle", cn.boucles([vieux, cn.echantillon(MATIN, S1, C0)], S1, C0, MATIN) == [])
haut = cn.echantillon(MATIN - 1800, {"media-assistant.service": service("active", "running", redemarre="on-failure", n=9)}, C0)
verifier("boucle : compteur remis à zéro (unité relancée à la main) -> pas une boucle", cn.boucles([haut, cn.echantillon(MATIN, S0, C0)], S0, C0, MATIN) == [])
SL = {"media-rapatriement.service": service("failed", "failed", "start-limit-hit")}
b = cn.boucles([cn.echantillon(MATIN, SL, {})], SL, {}, MATIN)
verifier("boucle : start-limit-hit dit tout de suite, sans historique", len(b) == 1 and "start-limit-hit" in b[0]["raison"], b)
SA = {"media-assistant.service": service("activating", "auto-restart", "exit-code", "on-failure", 7)}
verifier("boucle : auto-restart avec 7 redémarrages, premier relevé", len(cn.boucles([cn.echantillon(MATIN, SA, {})], SA, {}, MATIN)) == 1)
C1 = dict(C0, **{"media-demandes": conteneur(n=5)})
b = cn.boucles([e0, cn.echantillon(MATIN, S0, C1)], S0, C1, MATIN)
verifier("boucle : conteneur, RestartCount +5 en une demi-heure", [x["nom"] for x in b] == ["media-demandes"] and b[0]["sorte"] == "conteneur", b)
CR = dict(C0, **{"media-demandes": conteneur(etat="restarting", sante="", n=12)})
verifier("boucle : conteneur « restarting »", [x["nom"] for x in cn.boucles([cn.echantillon(MATIN, S0, CR)], S0, CR, MATIN)] == ["media-demandes"])
serie = [cn.echantillon(MATIN - 2700 + 900 * i, S0, dict(C0, **{"media-demandes": conteneur(demarre="2026-12-29T06:%02d:00" % (i * 15))})) for i in range(4)]
verifier("boucle : conteneur reparti à chacun des 4 relevés de l'heure (docker restart extérieur)",
         [x["nom"] for x in cn.boucles(serie, S0, C0, MATIN)] == ["media-demandes"], cn.boucles(serie, S0, C0, MATIN))
verifier("boucle : une seule recréation dans l'heure (pose normale) -> pas une boucle",
         cn.boucles([serie[0], serie[0], serie[0], serie[3]], S0, C0, MATIN) == [] and cn.boucles(serie[:3], S0, C0, MATIN) == [])

# ---------------------------------------------------------------- 3 bis. contre-lecture-st-20261229 (M1) : st-suspects et st-ocr-jour sous le verrou
dtm = cn.durees()
VN = tuple(getattr(dtm, "VERROU_NUIT", ()))
verifier("verrou : durees-taches.py connaît st-suspects et st-ocr-jour (leurs sauts, code 75, sont vus)", "st-suspects" in VN and "st-ocr-jour" in VN, VN)
verifier("verrou : la liste de secours de chaine-nuit.py est celle de durees-taches.py", set(cn.VERROU_SECOURS) == set(VN), set(cn.VERROU_SECOURS) ^ set(VN))
MS = dict(MIN, **{"st-suspects": minuterie(T(6, 42)), "st-ocr-jour": minuterie(T(16, 42, -1)), "lumiere-atmos": minuterie(T(23, 42, -1))})
TS = tuple(VN) + ("sauvegarde", "controle-nuit")
c = cn.juger_chaine(TS, VN, MS, {}, EX + [execu("st-suspects", T(6, 42), 1800, code=75)], MATIN)
verifier("chaîne : st-suspects JUGÉE, et sautée quand elle sort en code 75 (verrou pas obtenu)", c.get("st-suspects", {}).get("etat") == "sautee"
         and c["st-suspects"].get("sous_verrou") is True, c.get("st-suspects"))
c = cn.juger_chaine(TS, VN, MS, {}, EX + [execu("st-suspects", T(6, 42), 300)], MATIN)
verifier("chaîne : st-suspects passée", c.get("st-suspects", {}).get("etat") == "passee", c.get("st-suspects"))
c = cn.juger_chaine(TS, VN, {k: v for k, v in MS.items() if k != "st-suspects"}, {}, EX, MATIN)
verifier("chaîne : minuterie de st-suspects absente -> pas lancée", c.get("st-suspects", {}).get("etat") == "pas-declenchee", c.get("st-suspects"))
c = cn.juger_chaine(TS, VN, dict(MS, **{"st-suspects": minuterie(T(6, 42, -1))}), {}, EX, T(7, 29))
verifier("chaîne : st-suspects déclenchée hier à 06:42 et pas cette nuit, 47 min après l'heure -> pas lancée", c.get("st-suspects", {}).get("etat") == "pas-declenchee",
         c.get("st-suspects"))
SAUTS_JOUR = [execu("st-ocr-jour", T(h, 42, j), 60, code=75, saute=True) for j in (-2, -1) for h in (8, 10, 12, 14, 16)]
c = cn.juger_chaine(TS, VN, MS, {}, EX + SAUTS_JOUR, MATIN)
verifier("chaîne : st-ocr-jour (tâche de jour) non jugée le matin, jamais « pas lancée »", c.get("st-ocr-jour", {}).get("etat") == "non-jugee", c.get("st-ocr-jour"))
c = cn.juger_chaine(TS, VN, dict(MS, **{"st-ocr-jour": minuterie(T(16, 42))}), {}, EX + SAUTS_JOUR, T(18, 0))
verifier("chaîne : st-ocr-jour non jugée le soir non plus", c.get("st-ocr-jour", {}).get("etat") == "non-jugee", c.get("st-ocr-jour"))
verifier("nuits sautées : les sauts de JOUR de st-ocr-jour ne comptent pas comme des nuits", cn.nuits_sautees("st-ocr-jour", SAUTS_JOUR, MATIN) == 0)
c = cn.juger_chaine(TS, VN, MS, {}, EX, MATIN)
verifier("chaîne : lumiere-atmos (23:40, la veille au soir) non jugée le matin, jamais « pas lancée »", "lumiere-atmos" in VN and c.get("lumiere-atmos", {}).get("etat") == "non-jugee", c.get("lumiere-atmos"))
# minuteries-finitions-20261229 : pistes-defaut-lot (05:25) et st-traduire-jour (de jour), installées le 29/12/2026, sous le même verrou
verifier("verrou : durees-taches.py connaît pistes-defaut-lot et st-traduire-jour", "pistes-defaut-lot" in VN and "st-traduire-jour" in VN, VN)
MP = dict(MS, **{"pistes-defaut-lot": minuterie(T(5, 27)), "st-traduire-jour": minuterie(T(14, 6, -1))})
c = cn.juger_chaine(TS, VN, MP, {}, EX + [execu("pistes-defaut-lot", T(5, 27), 420)], MATIN)
verifier("chaîne : pistes-defaut-lot passée (lot fait)", c.get("pistes-defaut-lot", {}).get("etat") == "passee" and c["pistes-defaut-lot"].get("sous_verrou") is True,
         c.get("pistes-defaut-lot"))
c = cn.juger_chaine(TS, VN, MP, {}, EX + [execu("pistes-defaut-lot", T(5, 27), 3, code=3)], MATIN)
verifier("chaîne : pistes-defaut-lot sortie en code 3 (la box lit) -> passée, pas « sautée faute de verrou »", c.get("pistes-defaut-lot", {}).get("etat") == "passee",
         c.get("pistes-defaut-lot"))
c = cn.juger_chaine(TS, VN, MP, {}, EX + [execu("pistes-defaut-lot", T(5, 27), 900, code=75)], MATIN)
verifier("chaîne : pistes-defaut-lot sautée quand elle sort en code 75 (verrou pas obtenu en 15 min)", c.get("pistes-defaut-lot", {}).get("etat") == "sautee",
         c.get("pistes-defaut-lot"))
c = cn.juger_chaine(TS, VN, dict(MP, **{"pistes-defaut-lot": minuterie(0)}), {}, EX, T(6, 30))
verifier("chaîne : pistes-defaut-lot jamais déclenchée depuis sa pose (installée dans la journée) -> non jugée, jamais « pas lancée »",
         c.get("pistes-defaut-lot", {}).get("etat") == "non-jugee", c.get("pistes-defaut-lot"))
c = cn.juger_chaine(TS, VN, {k: v for k, v in MP.items() if k != "pistes-defaut-lot"}, {}, EX, MATIN)
verifier("chaîne : minuterie de pistes-defaut-lot retirée (--retour de l'installeur) -> pas lancée, dite", c.get("pistes-defaut-lot", {}).get("etat") == "pas-declenchee",
         c.get("pistes-defaut-lot"))
SAUTS_TJ = [execu("st-traduire-jour", T(h, 6, j), 60, code=75, saute=True) for j in (-2, -1) for h in (10, 12, 14)]
c = cn.juger_chaine(TS, VN, MP, {}, EX + SAUTS_TJ, MATIN)
verifier("chaîne : st-traduire-jour (tâche de jour) non jugée le matin, jamais « pas lancée »", c.get("st-traduire-jour", {}).get("etat") == "non-jugee", c.get("st-traduire-jour"))
c = cn.juger_chaine(TS, VN, dict(MP, **{"st-traduire-jour": minuterie(T(14, 6))}), {}, EX + SAUTS_TJ, T(18, 0))
verifier("chaîne : st-traduire-jour non jugée le soir non plus", c.get("st-traduire-jour", {}).get("etat") == "non-jugee", c.get("st-traduire-jour"))
verifier("nuits sautées : les sauts de JOUR de st-traduire-jour ne comptent pas comme des nuits", cn.nuits_sautees("st-traduire-jour", SAUTS_TJ, MATIN) == 0)
H2 = [execu("st-suspects", T(6, 42, -1), 1800, code=75), execu("st-suspects", T(6, 42), 1800, code=75)]
verifier("nuits sautées : st-suspects sautée deux nuits de suite = 2", cn.nuits_sautees("st-suspects", H2, MATIN) == 2)
MS2 = dict(MS, **{"integrite": minuterie(T(1, 15)), "sauvegarde-github": minuterie(T(5, 10)), "config-restauration": minuterie(T(4, 50)),
                  "bazarr-synchro-lot": minuterie(T(3, 5)), "remux-file": minuterie(T(3, 10)), "son-animation": minuterie(T(3, 21)),
                  "tests-nuit": minuterie(T(0, 6)), "skin-suivi": minuterie(T(5, 30)), "st-calage": minuterie(T(6, 20)),
                  # minuteries-finitions-20261229 : lot des pistes (05:25, jugé chaque nuit) et traduction de jour (dernier passage la veille à 14:05)
                  "pistes-defaut-lot": minuterie(T(5, 27)), "st-traduire-jour": minuterie(T(14, 6, -1)), "lumiere-atmos": minuterie(T(23, 42, -1))})
EX2 = EX + [execu(t, T(3, 0), 60) for t in ("integrite", "sauvegarde-github", "config-restauration", "bazarr-synchro-lot", "remux-file", "son-animation",
                                             "tests-nuit", "skin-suivi", "st-calage")] + [execu("pistes-defaut-lot", T(5, 27), 420)]
e = cn.juger(MS2, {}, {}, EX2 + H2[1:], [], MATIN, VN)
verifier("jugement : st-suspects sautée une nuit -> dite dans la ligne (« sautée », reprise la nuit prochaine), vert", e["niveau"] == "vert"
         and e["chaine"].get("st-suspects", {}).get("etat") == "sautee" and "st-suspects" in e["ligne"] and "reprise la nuit prochaine" in e["ligne"], e["ligne"])
e = cn.juger(MS2, {}, {}, EX2 + H2, [], MATIN, VN)
verifier("jugement : st-suspects sautée deux nuits de suite -> orange, au bilan", e["niveau"] == "orange" and "st-suspects (2 nuits)" in (e["ligne_bilan"] or ""), e["ligne"])

# ---------------------------------------------------------------- 4. jugement et ligne
MINS = dict(MIN, **{"integrite": minuterie(T(1, 15)), "sauvegarde-github": minuterie(T(5, 10)), "config-restauration": minuterie(T(4, 50)),
                    "sonarr-memoire": minuterie(0, actif="inactive", fichier="disabled", date_fixe=True)})
EXS = EX + [execu("integrite", T(1, 15), 270), execu("sauvegarde-github", T(5, 10), 60), execu("config-restauration", T(4, 50), 12)]
e = cn.juger(MINS, S0, C0, EXS, [cn.echantillon(MATIN, S0, C0)], MATIN, VERROU)
verifier("jugement : nuit normale avec UNE tâche sautée -> vert, dite, pas de ligne au bilan",
         e["niveau"] == "vert" and e["ligne_bilan"] is None and "1 sautée (st-ocr, reprise la nuit prochaine)" in e["ligne"], e["ligne"])
verifier("jugement : ligne complète (compte, boucles, conteneurs)", e["ligne"].startswith("Chaîne complète : 8 tâche(s) de nuit sur 9 passées")
         and "aucune boucle de redémarrage" in e["ligne"] and "2 conteneurs sains" in e["ligne"], e["ligne"])
verifier("jugement : minuterie à date fixe échue ou désactivée -> jamais « arrêtée »", e["minuteries_arretees"] == [], e["minuteries_arretees"])
e = cn.juger(MINS, S0, C0, EXS + H, [cn.echantillon(MATIN, S0, C0)], MATIN, VERROU)
verifier("jugement : st-ocr sautée 3 nuits de suite -> orange, ligne au bilan",
         e["niveau"] == "orange" and "st-ocr (3 nuits)" in (e["ligne_bilan"] or "") and e["nuits_sautees"] == {"st-ocr": 3}, e)
e = cn.juger(MINS, S1, C1, EXS, [e0, cn.echantillon(MATIN, S1, C1)], MATIN, VERROU)
verifier("jugement : boucles -> rouge, service et conteneur nommés",
         e["niveau"] == "rouge" and "media-assistant" in e["ligne_bilan"] and "media-demandes" in e["ligne_bilan"] and "aucune boucle" not in e["ligne"], e["ligne"])
CM = dict(C0, **{"media-radarr": conteneur(sante="unhealthy"), "media-samba": conteneur(etat="exited", sante="")})
SF = dict(S0, **{"media-kodi-fonds.service": service("failed", "failed", "exit-code")})
e = cn.juger(dict(MINS, **{"vus": minuterie(0, actif="failed")}), SF, CM, EXS, [cn.echantillon(MATIN, SF, CM)], MATIN, VERROU)
verifier("jugement : conteneur malsain, conteneur arrêté, unité en échec, minuterie arrêtée -> orange, tout est dit",
         e["niveau"] == "orange" and all(x in e["ligne_bilan"] for x in ("malsain : media-radarr", "arrêté : media-samba", "media-kodi-fonds", "minuterie arrêtée : vus")), e["ligne_bilan"])
e = cn.juger(None, None, None, [], [cn.echantillon(MATIN, None, None)], MATIN, VERROU)
verifier("jugement : systemd et docker muets -> orange « relevé incomplet », sans erreur", e["niveau"] == "orange" and "relevé incomplet" in e["ligne"], e["ligne"])

# ---------------------------------------------------------------- 5. relevé complet : faux systemctl, faux docker
FAUX = r'''#!/usr/bin/python3 -I
import json, os, sys
d = json.load(open(os.environ["FAUX_DONNEES"]))
a = sys.argv[1:]
open(os.environ["FAUX_DONNEES"] + ".appels", "a").write(os.path.basename(sys.argv[0]) + " " + " ".join(a) + "\n")
if os.path.basename(sys.argv[0]) == "systemctl":
    if a[0] == "list-units":
        sorte = [x for x in a if x.startswith("--type=")][0][7:]
        print("\n".join("%s loaded active waiting x" % u for u in d["unites"] if u.endswith("." + sorte)))
    elif a[0] == "show":
        print("\n\n".join("\n".join("%s=%s" % kv for kv in d["unites"][u].items()) for u in a if u in d["unites"]))
    else:
        sys.exit(9)
else:
    if a[0] == "ps":
        print("\n".join(d["conteneurs"]))
    elif a[0] == "inspect":
        print("\n".join(d["conteneurs"][n] for n in a if n in d["conteneurs"]))
    else:
        sys.exit(9)
'''
for nom in ("systemctl", "docker"):
    with open(os.path.join(TMP, nom), "w") as h:
        h.write(FAUX)
    os.chmod(os.path.join(TMP, nom), 0o755)
maintenant = int(time.time())
jour = time.localtime(maintenant)
minuit = int(time.mktime((jour.tm_year, jour.tm_mon, jour.tm_mday, 0, 0, 0, 0, 0, -1)))


def unite_t(nom, dernier, actif="active", cal="*-*-* 02:10:00"):
    return {"Id": "media-%s.timer" % nom, "ActiveState": actif, "SubState": "waiting", "UnitFileState": "enabled",
            "LastTriggerUSec": "@%d" % dernier if dernier else "", "NextElapseUSecRealtime": "@%d" % (maintenant + 3600),
            "TimersCalendar": "{ OnCalendar=%s ; next_elapse=@1 }" % cal}


def unite_s(nom, n=0, redemarre="no", actif="inactive", sous="dead", resultat="success"):
    return {"Id": "media-%s.service" % nom, "ActiveState": actif, "SubState": sous, "Result": resultat, "Restart": redemarre, "NRestarts": str(n)}


def donnees(n_assistant=0):
    u = {}
    for t in cn.VERROU_SECOURS + cn.HORS_VERROU:
        u["media-%s.timer" % t] = unite_t(t, minuit + 60)
        u["media-%s.service" % t] = unite_s(t)
    u["media-assistant.service"] = unite_s("assistant", n_assistant, "on-failure", "active", "running")
    u["media-sonarr-memoire.timer"] = dict(unite_t("sonarr-memoire", 0, "inactive", "2026-12-26 02:00:00"), UnitFileState="disabled")
    c = {"media-demandes": "/media-demandes|running|healthy|2026-12-28T11:21:46.123Z|0|false",
         "media-radarr": "/media-radarr|running|healthy|2026-12-27T16:13:54.5Z|0|false",
         "$(reboot)": "/$(reboot)|running|healthy|x|0|false"}
    json.dump({"unites": u, "conteneurs": c}, open(DONNEES, "w"))


donnees()
mois = time.strftime("%Y-%m", time.localtime(minuit))
with open(os.path.join(DUREES, mois + ".jsonl"), "w") as h:
    for t in cn.VERROU_SECOURS + cn.HORS_VERROU:
        h.write(json.dumps(execu(t, minuit + 60, 30)) + "\n")
ENV = dict(os.environ, PATH="/usr/bin:/bin")
r = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "chaine-nuit.py"), "--simuler", "--json"], capture_output=True, text=True, env=ENV, timeout=60)
try:
    e = json.loads(r.stdout)
except ValueError:
    e = {}
verifier("relevé : --simuler --json lisible, rien d'écrit", r.returncode == 0 and e.get("niveau") and not os.path.exists(DOSSIER), (r.returncode, r.stdout[:300], r.stderr[-300:]))
verifier("relevé : les %d tâches de la chaîne passées, 2 conteneurs, vert" % len(cn.VERROU_SECOURS + cn.HORS_VERROU),
         e.get("niveau") == "vert" and all(v["etat"] == "passee" for v in e.get("chaine", {}).values()) and len(e.get("chaine", {})) == len(cn.VERROU_SECOURS + cn.HORS_VERROU) == 20
         and "2 conteneurs sains" in e.get("ligne", ""), e.get("ligne"))
appels = open(DONNEES + ".appels").read()
verifier("relevé : lecture seule (list-units, show, ps, inspect ; rien d'autre)",
         all(l.split()[1] in ("list-units", "show", "ps", "inspect") for l in appels.splitlines()) and "$(reboot)" not in appels, appels[-400:])
verifier("relevé : docker inspect par gabarit borné (ni environnement ni configuration)", "inspect -f {{.Name}}|{{.State.Status}}" in appels and "Env" not in appels and "Config" not in appels)
r = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "chaine-nuit.py"), "--appliquer"], capture_output=True, text=True, env=ENV, timeout=60)
etat = json.load(open(DOSSIER + "/etat.json")) if os.path.exists(DOSSIER + "/etat.json") else {}
verifier("relevé : --appliquer muet, état écrit (0644), un échantillon", r.returncode == 0 and r.stdout == "" and len(etat.get("echantillons", [])) == 1
         and stat.S_IMODE(os.stat(DOSSIER + "/etat.json").st_mode) == 0o644, (r.returncode, r.stdout, r.stderr[-300:]))
donnees(n_assistant=5)
r = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "chaine-nuit.py"), "--appliquer"], capture_output=True, text=True, env=ENV, timeout=60)
etat = json.load(open(DOSSIER + "/etat.json"))
verifier("relevé : au passage suivant, 5 redémarrages de media-assistant -> rouge, boucle nommée, 2 échantillons",
         etat["niveau"] == "rouge" and [b["nom"] for b in etat["boucles"]] == ["media-assistant.service"] and len(etat["echantillons"]) == 2, etat.get("ligne"))
vieux = dict(etat["echantillons"][0], t=maintenant - 2 * 86400)
etat["echantillons"].insert(0, vieux)
json.dump(etat, open(DOSSIER + "/etat.json", "w"))
subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "chaine-nuit.py"), "--appliquer"], capture_output=True, text=True, env=ENV, timeout=60)
verifier("relevé : échantillons de plus de 24 h retirés", all(maintenant - x["t"] <= 86400 for x in json.load(open(DOSSIER + "/etat.json"))["echantillons"]))

# ---------------------------------------------------------------- 6. reprise par le bilan du matin
bm = charger("bilan_matin_chaine", "bilan-matin.py")
f = TMP + "/pour-bilan.json"
json.dump({"quand": maintenant, "niveau": "rouge", "ligne": "Chaîne complète : x.", "ligne_bilan": "chaîne de nuit : boucle de redémarrage : media-assistant"}, open(f, "w"))
verifier("bilan : relevé rouge récent -> ligne reprise", bm.chaine_nuit(maintenant, f) == "chaîne de nuit : boucle de redémarrage : media-assistant")
verifier("bilan : relevé de plus d'une heure -> rien", bm.chaine_nuit(maintenant + 3700, f) is None)
json.dump({"quand": maintenant, "niveau": "vert", "ligne": "Chaîne complète : tout va bien.", "ligne_bilan": None}, open(f, "w"))
verifier("bilan : relevé vert -> rien ; relevé absent ou illisible -> rien", bm.chaine_nuit(maintenant, f) is None and bm.chaine_nuit(maintenant, TMP + "/absent.json") is None)
src = open(os.path.join(SCRIPTS, "bilan-matin.py"), encoding="utf-8").read()
verifier("bilan : la ligne va dans « À voir » de l'administrateur", 'avoir.append(d["sante"]["chaine_nuit"])' in src and 's["chaine_nuit"] = chaine_nuit(maintenant)' in src)

# ---------------------------------------------------------------- 7. unités du dépôt
svc = open(os.path.join(SCRIPTS, "media-chaine-nuit.service"), encoding="utf-8").read()
tim = open(os.path.join(SCRIPTS, "media-chaine-nuit.timer"), encoding="utf-8").read()
verifier("unité : --appliquer, bac à sable, état déclaré, pas d'OnFailure",
         "chaine-nuit.py --appliquer" in svc and "ProtectSystem=strict" in svc and "StateDirectory=media-chaine-nuit" in svc and "\nOnFailure=" not in svc)
verifier("minuterie : toutes les 15 min, dernier passage (07:28) avant le bilan de 07:30", "OnCalendar=*:13/15" in tim and "WantedBy=timers.target" in tim)

shutil.rmtree(TMP, ignore_errors=True)
print("%d vérifications, %d échec(s)" % (N[0], len(ECHECS)))
sys.exit(1 if ECHECS else 0)
