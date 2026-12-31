#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Essai hors ligne de scripts/corbeille_delai.py (corbeille-delai-lu-20261229) : délai de purge de la corbeille LU dans Radarr et dans
Sonarr, séparément ; cache court ; repli quand l'API est muette (dernière valeur connue du fichier d'état, sinon 7 jours « valeur
supposée ») ; échéancier des purges par jour ; aucune clé dans le fichier d'état. Aucun réseau (lecture simulée), rien d'écrit hors
d'un dossier temporaire. Code 0 si tout passe, 1 sinon.

usage : python3 -I scripts/tests/corbeille-delai-test.py
"""
import datetime, json, os, shutil, socket, sys, tempfile, time

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
sys.dont_write_bytecode = True
TMP = tempfile.mkdtemp(prefix="corbeille-delai-test-")
ETAT = os.path.join(TMP, "etat", "corbeille-delai.json")
os.environ["CORBEILLE_DELAI_ETAT"] = ETAT
os.environ.pop("CORBEILLE_DELAI_SANS_API", None)


def _pas_de_reseau(*a, **k):
    raise OSError("réseau interdit pendant les essais")


socket.socket.connect = _pas_de_reseau
socket.create_connection = _pas_de_reseau
import corbeille_delai as CD  # noqa: E402

ok = ko = 0


def verifier(nom, c, detail=""):
    global ok, ko
    ok, ko = (ok + 1, ko) if c else (ok, ko + 1)
    print(("  ok  " if c else "  KO  ") + nom + ("" if c else "   %s" % (detail,)))


def lt(j, h, m=0, mois=12, an=2026):
    return int(time.mktime((an, mois, j, h, m, 0, 0, 0, -1)))


def utc_iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


T = lt(29, 10)
APPELS = []


def faux_get(jours, prochain=None, panne=()):
    def get(app, chemin):
        APPELS.append((app, chemin))
        if app in panne:
            raise OSError("application arrêtée")
        if chemin == "/config/mediamanagement":
            return {"recycleBin": "/data/library/.corbeille/" + app, "recycleBinCleanupDays": jours[app]}
        if chemin == "/system/task":
            if prochain is None:
                raise OSError("tâches illisibles")
            return [{"taskName": "Autre", "interval": 60, "nextExecution": utc_iso(T + 60)},
                    {"taskName": "CleanUpRecycleBin", "interval": 1440, "nextExecution": utc_iso(prochain[app])}]
        raise AssertionError(chemin)
    return get


def lire(jours, prochain=None, panne=()):
    g = faux_get(jours, prochain, panne)
    return lambda app: CD.lire_api(app, get=g)


# ---------------------------------------------------------------- 1. API muette, aucun état : 7 jours, valeur supposée
d = CD.delais(maintenant=T)                      # réseau coupé (et secrets absents ou non) : jamais d'exception
verifier("API muette, pas d'état : 7 jours pour les deux, source « defaut », supposée",
         all(d[a]["jours"] == 7 == CD.DEFAUT_JOURS and d[a]["source"] == "defaut" and d[a]["supposee"] for a in ("radarr", "sonarr")), d)
verifier("mention « valeur supposée »", CD.mention(d["radarr"]) == "valeur supposée" == CD.mention_texte(d))
verifier("rien d'écrit sans ecrire=True", not os.path.exists(ETAT))
d = CD.delais(maintenant=T, ecrire=True)
verifier("une valeur supposée n'est jamais gardée dans l'état", not os.path.exists(ETAT))
os.environ["CORBEILLE_DELAI_SANS_API"] = "1"
verifier("CORBEILLE_DELAI_SANS_API : même repli", CD.delais(maintenant=T)["sonarr"]["source"] == "defaut")
del os.environ["CORBEILLE_DELAI_SANS_API"]

# ---------------------------------------------------------------- 2. API lue : séparément, écrite seulement sur demande
P = {"radarr": lt(29, 17, 38), "sonarr": lt(29, 17, 37)}
d = CD.delais(maintenant=T, lire=lire({"radarr": 14, "sonarr": 10}, P))
verifier("Radarr 14 et Sonarr 10 lus séparément", (d["radarr"]["jours"], d["sonarr"]["jours"]) == (14, 10) and d["radarr"]["source"] == "api"
         and not d["radarr"]["supposee"], d)
verifier("prochain passage de la purge lu (tâche CleanUpRecycleBin, pas une autre)", d["radarr"]["prochain"] == P["radarr"] and d["sonarr"]["intervalle_s"] == 86400)
verifier("lecture sans ecrire=True : aucun fichier d'état", not os.path.exists(ETAT))
verifier("GET seulement sur les deux chemins attendus", {c for _, c in APPELS} == {"/config/mediamanagement", "/system/task"})
verifier("mention vide quand tout vient d'être lu", CD.mention_texte(d) == "" and CD.mention(d["sonarr"]) == "")
verifier("durée affichable sans nom d'application", CD.duree_texte(d) == "14 jours pour les films, 10 jours pour les séries")
verifier("délai prudent : le plus long des deux", CD.jours_prudents(d) == 14)
d = CD.delais(maintenant=T, lire=lire({"radarr": 14, "sonarr": 14}, P), ecrire=True)
brut = open(ETAT, encoding="utf-8").read()
verifier("ecrire=True : état gardé (jours, date de lecture), lisible par tous", json.loads(brut)["apps"]["radarr"]["jours"] == 14
         and json.loads(brut)["apps"]["sonarr"]["lu"] == T and oct(os.stat(ETAT).st_mode & 0o777) == "0o644")
verifier("aucune clé dans le fichier d'état", "key" not in brut.lower() and "cle" not in json.dumps(json.loads(brut)["apps"]).lower())
verifier("même délai : « 14 jours »", CD.duree_texte(d) == "14 jours")
verifier("dernier_connu lit l'état sans API", CD.dernier_connu("radarr") == 14 and CD.dernier_connu("sonarr", etat=TMP + "/absent.json") is None)

# ---------------------------------------------------------------- 3. cache court puis repli sur la dernière valeur connue
APPELS.clear()
d = CD.delais(maintenant=T + 120)                # 2 minutes après : état repris, aucun appel (le réseau est coupé : il aurait échoué)
verifier("cache court : valeur de moins de 10 min reprise comme lue", d["radarr"]["jours"] == 14 and d["radarr"]["source"] == "api" and d["radarr"].get("cache"))
d = CD.delais(maintenant=T + 3 * 3600)           # 3 heures après, API muette
verifier("API muette après le cache : dernière valeur connue, pas supposée", d["sonarr"]["jours"] == 14 and d["sonarr"]["source"] == "etat"
         and not d["sonarr"]["supposee"], d)
verifier("mention « dernière valeur connue, lue le 29/12 à 10:00 »", CD.mention(d["sonarr"]) == "dernière valeur connue, lue le 29/12 à 10:00", CD.mention(d["sonarr"]))
d = CD.delais(maintenant=T + 3 * 3600, lire=lire({"radarr": 14, "sonarr": 7}, P, panne=("radarr",)), ecrire=True)
verifier("une application muette, l'autre lue : chacune sa source", (d["radarr"]["source"], d["radarr"]["jours"], d["sonarr"]["source"], d["sonarr"]["jours"])
         == ("etat", 14, "api", 7), d)
verifier("mention par application (noms pour les sorties techniques, sortes pour la page)",
         CD.mention_texte(d, noms=True).startswith("Radarr : dernière valeur connue") and CD.mention_texte(d).startswith("films : dernière valeur connue")
         and "adarr" not in CD.mention_texte(d))
e = json.load(open(ETAT))["apps"]
verifier("état : la valeur connue de l'application muette est gardée, la date du changement de l'autre est notée",
         e["radarr"]["jours"] == 14 and e["radarr"]["lu"] == T and e["sonarr"]["jours"] == 7 and e["sonarr"]["depuis"] == T + 3 * 3600, e)
d = CD.delais(maintenant=T + 4 * 3600, lire=lire({"radarr": 14, "sonarr": 7}, P))
verifier("délai inchangé : la date du changement reste", d["sonarr"]["depuis"] == T + 3 * 3600 and d["radarr"]["depuis"] is None)

# ---------------------------------------------------------------- 4. valeurs illisibles, purge coupée, état abîmé
for nom, v in (("texte", "14"), ("absent", None), ("négatif", -1), ("booléen", True)):
    d = CD.delais(maintenant=T + 5 * 3600, lire=lire({"radarr": v, "sonarr": 14}, P))
    verifier("délai illisible (%s) : repli sur la dernière valeur connue" % nom, d["radarr"]["source"] == "etat" and d["radarr"]["jours"] == 14, d["radarr"])
d = CD.delais(maintenant=T, lire=lire({"radarr": 0, "sonarr": 14}, P), etat=TMP + "/autre.json")
verifier("0 jour = purge coupée : lu tel quel, pas de délai prudent", d["radarr"]["jours"] == 0 and d["radarr"]["source"] == "api" and CD.jours_prudents(d) is None)
verifier("0 jour : « jamais vidée »", CD.duree_texte(d) == "jamais vidée pour les films, 14 jours pour les séries")
d = CD.delais(maintenant=T, lire=lire({"radarr": 14, "sonarr": 14}), etat=TMP + "/autre.json")
verifier("tâches illisibles : le délai reste lu, passage inconnu", d["radarr"]["jours"] == 14 and d["radarr"]["prochain"] is None and CD.passage_texte(d) == "")
for contenu in ("pas du json", "[]", '{"apps": {"radarr": {"jours": "14", "lu": 1}, "sonarr": {"jours": 14}}}', '{"apps": {"radarr": {"jours": true, "lu": 1}}}'):
    open(TMP + "/abime.json", "w").write(contenu)
    d = CD.delais(maintenant=T, etat=TMP + "/abime.json")
    verifier("état abîmé (%s…) : valeur supposée, pas d'exception" % contenu[:12], all(d[a]["source"] == "defaut" for a in d), d)
os.makedirs(TMP + "/lecture-seule")
os.chmod(TMP + "/lecture-seule", 0o555)
if os.geteuid() != 0:
    d = CD.delais(maintenant=T, lire=lire({"radarr": 14, "sonarr": 14}, P), ecrire=True, etat=TMP + "/lecture-seule/x/etat.json")
    verifier("état non inscriptible : lecture rendue quand même", d["radarr"]["source"] == "api")
verifier("écriture d'état impossible : faux, sans exception", CD._ecrire_etat("/proc/pas-possible/etat.json", {}) is False)

# ---------------------------------------------------------------- 5. échéance d'un fichier et échéancier
D14 = {"jours": 14, "prochain": lt(29, 17, 37), "intervalle_s": 86400}
J = datetime.date
verifier("entré le 25/12 à 03:00, 14 jours, passage 17:37 : purgé le 08/01", CD.echeance(lt(25, 3), D14, T) == J(2027, 1, 8))
verifier("entré le 25/12 à 17:36 : encore le 08/01", CD.echeance(lt(25, 17, 36), D14, T) == J(2027, 1, 8))
verifier("entré le 25/12 à 21:00 (après le passage) : le 09/01", CD.echeance(lt(25, 21), D14, T) == J(2027, 1, 9))
verifier("7 jours : le même fichier partait le 01/01", CD.echeance(lt(25, 3), dict(D14, jours=7), T) == J(2027, 1, 1))
verifier("déjà dû (entré le 10/12) : au prochain passage, aujourd'hui", CD.echeance(lt(10, 3), D14, T) == J(2026, 12, 29))
verifier("déjà dû et passage du jour déjà fait : demain", CD.echeance(lt(10, 3), D14, lt(29, 18)) == J(2026, 12, 30))
verifier("prochain passage connu dépassé (état ancien) : ramené après maintenant", CD.echeance(lt(25, 3), dict(D14, prochain=lt(20, 17, 37)), T) == J(2027, 1, 8))
verifier("passage inconnu : jour d'entrée + délai", CD.echeance(lt(25, 21), {"jours": 14, "prochain": None}, T) == J(2027, 1, 8))
verifier("passage inconnu et déjà dû : jamais avant aujourd'hui", CD.echeance(lt(1, 3), {"jours": 14}, T) == J(2026, 12, 29))
verifier("0 jour : jamais purgé", CD.echeance(lt(25, 3), {"jours": 0, "prochain": lt(29, 17, 37)}, T) is None)
dl = {"radarr": D14, "sonarr": dict(D14, jours=7)}
ech, jamais = CD.echeancier([("radarr", lt(25, 3), 402.0), ("radarr", lt(25, 4), 1.5), ("sonarr", lt(25, 3), 20.0), ("radarr", lt(22, 9), 35.0),
                             ("menage-pool", lt(28, 14), 3.0)], dl, T)
verifier("échéancier : le lot du 25/12 part le 08/01 (films), les séries à 7 jours le 01/01",
         ech[J(2027, 1, 8)] == {"radarr": 403.5} and ech[J(2027, 1, 1)] == {"sonarr": 20.0} and ech[J(2027, 1, 5)] == {"radarr": 35.0}, ech)
verifier("échéancier : un dossier qui n'est ni Radarr ni Sonarr n'est jamais rendu", jamais == {"menage-pool": 3.0} and len(ech) == 3)
ech, jamais = CD.echeancier([("radarr", lt(25, 3), 5.0)], {"radarr": {"jours": 0}, "sonarr": D14}, T)
verifier("échéancier : purge coupée -> jamais rendu", ech == {} and jamais == {"radarr": 5.0})
verifier("heure du passage : une seule si identique, par sorte sinon",
         CD.passage_texte({"radarr": D14, "sonarr": D14}) == "17:37" and CD.passage_texte({"radarr": dict(D14, prochain=lt(29, 17, 38)), "sonarr": D14}) == "17:38 (films), 17:37 (séries)")

# ---------------------------------------------------------------- 6. plus de délai écrit en dur dans les scripts de prévision
PILE = os.path.dirname(os.path.dirname(ICI))
import re  # noqa: E402
reste = []
for rel in ("scripts/fonctions/espace.py", "scripts/intelligence/anticiper.py", "scripts/bilan-sante.py"):
    src = open(os.path.join(PILE, rel), encoding="utf-8").read()
    if re.search(r"^\s*(JOURS_CORBEILLE|jours_corb|CORBEILLE_JOURS)\s*=\s*\d+", src, re.M) or "corbeille_delai" not in src:
        reste.append(rel)
verifier("espace.py, anticiper.py et bilan-sante.py : plus de nombre de jours en dur, module commun importé", not reste, reste)

os.chmod(TMP + "/lecture-seule", 0o755)
shutil.rmtree(TMP, ignore_errors=True)
print("corbeille-delai : %d ok, %d KO" % (ok, ko))
sys.exit(1 if ko else 0)
