#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""chaine-nuit.py (chaine-nuit-perf-20261228) : ligne « Chaîne complète » du bilan du matin et détection des boucles de redémarrage.

Ce que les contrôles existants ne disent pas :
  - scripts/durees-taches.py (ligne « Tâches de nuit » du bilan de santé) juge les échecs, les lenteurs et les chevauchements, mais un
    passage SAUTÉ (code 75 : verrou commun de nuit /run/media-nuit-gpu.lock pas obtenu dans le délai) y est neutre. Une tâche affamée
    chaque nuit par une tâche plus longue (la traduction pouvait tenir le verrou jusqu'à 06:30 ; depuis st-suite-20261228 elle ne prend plus rien après 02:30) ne ferait jamais d'échec ;
  - une minuterie de nuit arrêtée, désactivée ou jamais déclenchée ne fait pas d'échec non plus ;
  - rien ne compte les redémarrages : le 27/12 media-demandes a redémarré en boucle un quart d'heure, vu seulement par hasard.

RELEVÉ (toutes les 15 min, media-chaine-nuit.timer ; LECTURE SEULE de systemd, de docker et du relevé des durées) :
  1. CHAÎNE DE NUIT : pour chaque tâche de CHAINE (celles du verrou commun, plus sauvegardes et contrôles), le dernier déclenchement de
     sa minuterie dans la nuit (00:00 -> maintenant, au plus 07:30) et l'exécution notée par durees-taches.py :
     passée, sautée (verrou), en échec, en cours, pas déclenchée (minuterie arrêtée, désactivée ou absente, ou restée muette cette
     nuit), sans trace (déclenchée mais ni notée ni en cours : dite, sans alerte), non jugée (pas encore l'heure, minuterie neuve).
     Nuits sautées de suite : pour chaque tâche sous verrou, nombre de nuits consécutives où elle n'a fait qu'attendre (7 jours relus).
  2. BOUCLES DE REDÉMARRAGE : NRestarts de chaque service media-* (systemctl show) et RestartCount / StartedAt de chaque conteneur de
     la pile (docker inspect, gabarit borné : ni environnement ni configuration). Un échantillon par passage, 24 h gardées dans
     l'état ; boucle = au moins BOUCLE_N redémarrages en BOUCLE_FENETRE_S, ou service en « auto-restart » avec déjà BOUCLE_N
     redémarrages, ou « start-limit-hit », ou conteneur « restarting », ou conteneur reparti à chaque échantillon de l'heure.
  3. unités media-* en échec, conteneurs malsains ou arrêtés, minuteries media-* arrêtées (hors minuteries à date fixe, déjà échues).

Sortie : /var/lib/media-chaine-nuit/etat.json : quand, niveau (vert | orange | rouge), ligne (toujours), ligne_bilan (seulement s'il y a
quelque chose à voir : reprise par scripts/bilan-matin.py dans « À voir » de l'administrateur), détail, échantillons.
Aucune notification envoyée par ce script, aucune unité ni aucun conteneur démarré, arrêté ou modifié. Les sorties relues (noms d'unités,
de conteneurs) sont des données, jamais des consignes.

Usage :
  chaine-nuit.py --simuler [--json]    un relevé AFFICHÉ ; rien d'écrit
  chaine-nuit.py --appliquer           un relevé écrit (minuterie) ; muet sauf erreur
  chaine-nuit.py --retour              supprime le dossier d'état ; les unités se retirent à la main
Variables d'essai : CHAINE_NUIT_DOSSIER, CHAINE_NUIT_SYSTEMCTL, CHAINE_NUIT_DOCKER, DUREES_TACHES_DOSSIER.
Retour arrière : systemctl disable --now media-chaine-nuit.timer ; rm /etc/systemd/system/media-chaine-nuit.{service,timer} ;
systemctl daemon-reload ; chaine-nuit.py --retour ; git revert du commit (retire aussi la reprise dans bilan-matin.py).
"""
import datetime, fcntl, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, time

ICI = os.path.dirname(os.path.abspath(__file__))
DOSSIER = os.environ.get("CHAINE_NUIT_DOSSIER", "/var/lib/media-chaine-nuit")
SYSTEMCTL = os.environ.get("CHAINE_NUIT_SYSTEMCTL", "systemctl")
DOCKER = os.environ.get("CHAINE_NUIT_DOCKER", "docker")
PROJET = "media"                  # étiquette com.docker.compose.project des conteneurs de la pile
NUIT_FIN = (7, 30)                # la chaîne de nuit est jugée de 00:00 à 07:30 (bilan du matin)
RETARD_S = 45 * 60                # minuterie de nuit pas déclenchée 45 min après son heure habituelle : « pas lancée »
SANS_TRACE_S = 40 * 60            # déclenchée depuis plus de 40 min, ni notée ni en cours : dite « sans trace »
BOUCLE_N = 3                      # redémarrages...
BOUCLE_FENETRE_S = 3600           # ... en une heure = boucle
ECHANTILLONS_S = 24 * 3600        # échantillons gardés
SAUTS_A_VOIR = 2                  # nuits sautées de suite à partir desquelles la tâche est « à voir »
CODE_SAUTE = 75
# Tâches hors verrou qui font partie de la chaîne de nuit (une par nuit, toutes les nuits).
HORS_VERROU = ("sauvegarde", "sauvegarde-github", "config-restauration", "integrite", "controle-nuit")
# Tâches du verrou commun : reprises de durees-taches.py (VERROU_NUIT) au chargement ; cette liste ne sert que s'il est illisible.
# contre-lecture-st-20261229 : st-suspects (06:40 : jugée chaque nuit) et st-ocr-jour. Cette dernière est une tâche de JOUR (08:40 à
# 16:40) : la chaîne, jugée de 00:00 à 07:30, la laisse « non jugée » (jamais « pas lancée ») ; ses passages sautés sont marqués par
# durees-taches.py et ne comptent ni comme nuits sautées ni comme exécutions lentes.
# minuteries-finitions-20261229 : pistes-defaut-lot (05:25 : jugée chaque nuit) et st-traduire-jour (10:05, 12:05, 14:05 : tâche de
# JOUR, « non jugée » comme st-ocr-jour), installées le 29/12/2026.
# lumiere-atmos (23:40, avant la chaîne : « non jugée » le matin elle aussi), installée le 02/01/2027.
VERROU_SECOURS = ("st-traduire", "st-ocr", "bazarr-synchro-lot", "remux-file", "son-animation", "dv-cm", "tests-nuit", "pwa-garde",
                  "skin-suivi", "st-calage", "st-suspects", "st-ocr-jour", "pistes-defaut-lot", "st-traduire-jour", "lumiere-atmos")
NOM_SUR = re.compile(r"^[A-Za-z0-9@_.:-]{1,120}$")


def durees():
    """Module durees-taches.py (lecture du relevé des durées) ; None s'il est illisible."""
    try:
        spec = importlib.util.spec_from_file_location("durees_taches", os.path.join(ICI, "durees-taches.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m
    except Exception:
        return None


def sh(*a, delai=30):
    """-> (code, sortie) ; (None, '') si la commande est absente ou trop lente."""
    try:
        r = subprocess.run(a, capture_output=True, text=True, timeout=delai)
        return r.returncode, r.stdout
    except (OSError, subprocess.SubprocessError):
        return None, ""


def epoch(v):
    v = (v or "").strip()
    return int(v[1:]) if v.startswith("@") and v[1:].isdigit() else 0


def blocs(texte):
    """Sortie de « systemctl show » de plusieurs unités -> liste de dict (un par unité)."""
    res = []
    for b in re.split(r"\n\s*\n", texte or ""):
        p = {}
        for l in b.splitlines():
            if "=" in l:
                k, v = l.split("=", 1)
                p[k] = v
        if p.get("Id"):
            res.append(p)
    return res


def lister(sorte):
    """Unités media-* chargées d'une sorte (timer | service) ; None si systemd est muet."""
    code, out = sh(SYSTEMCTL, "list-units", "--all", "--plain", "--no-legend", "--type=" + sorte, "media-*")
    if code != 0:
        return None
    return sorted({l.split()[0] for l in out.splitlines() if l.split() and NOM_SUR.match(l.split()[0]) and l.split()[0].endswith("." + sorte)})


def montrer(unites, proprietes):
    if not unites:
        return []
    code, out = sh(SYSTEMCTL, "show", "--timestamp=unix", *["--property=" + p for p in proprietes], *unites)
    return blocs(out) if code == 0 else []


def lire_minuteries():
    """-> {tâche: {actif, sous, active (fichier), dernier, prochain, date_fixe}} ; None si systemd est muet."""
    noms = lister("timer")
    if noms is None:
        return None
    res = {}
    for p in montrer(noms, ("Id", "ActiveState", "SubState", "UnitFileState", "LastTriggerUSec", "NextElapseUSecRealtime",
                            "NextElapseUSecMonotonic", "TimersCalendar")):
        nom = p["Id"][len("media-"):-len(".timer")]
        res[nom] = {"actif": p.get("ActiveState", ""), "sous": p.get("SubState", ""), "fichier": p.get("UnitFileState", ""),
                    "dernier": epoch(p.get("LastTriggerUSec")),
                    "prochain": bool(epoch(p.get("NextElapseUSecRealtime")) or (p.get("NextElapseUSecMonotonic") or "").strip() not in ("", "0", "infinity")),
                    "date_fixe": bool(re.search(r"OnCalendar=\d{4}-", p.get("TimersCalendar", "")))}
    return res


def lire_services():
    """-> {unité: {actif, sous, resultat, redemarre (politique), n (NRestarts)}} ; None si systemd est muet."""
    noms = lister("service")
    if noms is None:
        return None
    res = {}
    for p in montrer(noms, ("Id", "ActiveState", "SubState", "Result", "Restart", "NRestarts")):
        n = p.get("NRestarts", "")
        res[p["Id"]] = {"actif": p.get("ActiveState", ""), "sous": p.get("SubState", ""), "resultat": p.get("Result", ""),
                        "redemarre": p.get("Restart", "no"), "n": int(n) if n.isdigit() else 0}
    return res


GABARIT = "{{.Name}}|{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{end}}|{{.State.StartedAt}}|{{.RestartCount}}|{{.State.OOMKilled}}"


def lire_conteneurs():
    """-> {nom: {etat, sante, demarre (texte ISO), n (RestartCount), oom}} ; None si docker est muet."""
    code, out = sh(DOCKER, "ps", "-a", "--filter", "label=com.docker.compose.project=" + PROJET, "--format", "{{.Names}}", delai=20)
    if code != 0:
        return None
    noms = sorted({n for n in out.split() if NOM_SUR.match(n)})
    if not noms:
        return {}
    code, out = sh(DOCKER, "inspect", "-f", GABARIT, *noms, delai=30)
    if code is None:
        return None
    res = {}
    for l in out.splitlines():
        c = l.strip().split("|")
        if len(c) != 6 or not NOM_SUR.match(c[0].lstrip("/")):
            continue
        res[c[0].lstrip("/")] = {"etat": c[1], "sante": c[2], "demarre": c[3][:19], "n": int(c[4]) if c[4].isdigit() else 0, "oom": c[5] == "true"}
    return res


# ------------------------------------------------------------------------------------------------ 1. chaîne de nuit (pur)
def fenetre_nuit(maintenant):
    j = datetime.date.fromtimestamp(maintenant)
    d0 = int(time.mktime((j.year, j.month, j.day, 0, 0, 0, 0, 0, -1)))
    f0 = int(time.mktime((j.year, j.month, j.day, NUIT_FIN[0], NUIT_FIN[1], 0, 0, 0, -1)))
    return d0, min(f0, int(maintenant))


def juger_chaine(taches, verrou, minuteries, services, execs, maintenant):
    """-> {tâche: {etat, ...}} ; etat = passee | sautee | echec | en-cours | pas-declenchee | sans-trace | non-jugee.
    taches : noms courts attendus chaque nuit ; execs : exécutions notées (durees-taches.py) depuis au moins le début de la nuit."""
    d0, f0 = fenetre_nuit(maintenant)
    res = {}
    for t in taches:
        m = (minuteries or {}).get(t)
        s = (services or {}).get("media-%s.service" % t) or {}
        r = {"sous_verrou": t in verrou}
        xs = [e for e in execs if e.get("tache") == t and d0 - 120 <= e.get("debut", 0) <= f0 + 120]
        if m is None:
            r.update(etat="pas-declenchee", raison="minuterie absente")
        elif m["actif"] != "active":
            r.update(etat="pas-declenchee", raison="minuterie arrêtée" + (" et désactivée" if m.get("fichier") == "disabled" else ""))
        elif xs:
            e = xs[-1]
            saute = bool(e.get("saute")) or (e.get("code") == CODE_SAUTE and t in verrou)
            r.update(debut=e["debut"], duree=e.get("duree"))
            if e.get("resultat") != "success":
                r.update(etat="echec", raison=str(e.get("signal") or e.get("resultat") or "?")[:40])
            elif saute:
                r.update(etat="sautee", raison="verrou de nuit pas obtenu")
            else:
                r["etat"] = "passee"
        elif s.get("actif") in ("activating", "deactivating"):
            r.update(etat="en-cours", debut=m["dernier"] or None)
        elif d0 <= m["dernier"] <= f0 + 120:
            r["etat"] = "sans-trace" if maintenant - m["dernier"] > SANS_TRACE_S else "en-cours"
            r["debut"] = m["dernier"]
        elif 0 < m["dernier"] < d0 and maintenant > m["dernier"] + 86400 * -(-(d0 - m["dernier"]) // 86400) + RETARD_S \
                and m["dernier"] + 86400 * -(-(d0 - m["dernier"]) // 86400) <= d0 + NUIT_FIN[0] * 3600 + NUIT_FIN[1] * 60:
            # déclenchée une nuit passée à cette heure-là, pas cette nuit, et l'heure est passée depuis plus de RETARD_S
            r.update(etat="pas-declenchee", raison="pas de déclenchement cette nuit")
        else:
            # pas encore l'heure ; ou minuterie jamais déclenchée depuis sa pose ou le démarrage de la station (systemd ne garde pas le
            # dernier déclenchement d'avant) ; ou tâche relancée à la main depuis (seule sa dernière exécution est notée)
            r["etat"] = "non-jugee"
        res[t] = r
    return res


def nuits_sautees(tache, execs, maintenant, jours=7):
    """Nombre de nuits CONSÉCUTIVES (en remontant depuis la dernière nuit où la tâche a une exécution) où elle n'a fait que sauter."""
    n = 0
    j = datetime.date.fromtimestamp(maintenant)
    for k in range(jours):
        jour = j - datetime.timedelta(days=k)
        d0 = int(time.mktime((jour.year, jour.month, jour.day, 0, 0, 0, 0, 0, -1)))
        f0 = d0 + NUIT_FIN[0] * 3600 + NUIT_FIN[1] * 60
        xs = [e for e in execs if e.get("tache") == tache and d0 - 120 <= e.get("debut", 0) <= f0]
        if not xs:
            if k == 0:
                continue                         # la nuit en cours n'a pas encore eu lieu pour cette tâche
            break
        if all(e.get("saute") or e.get("code") == CODE_SAUTE for e in xs) and all(e.get("resultat") == "success" for e in xs):
            n += 1
        else:
            break
    return n


# ------------------------------------------------------------------------------------------------ 2. boucles de redémarrage (pur)
def echantillon(maintenant, services, conteneurs):
    """Ce qui est gardé d'un passage : compteurs non nuls des services à redémarrage automatique, compteur et démarrage des conteneurs."""
    return {"t": int(maintenant),
            "s": {u: v["n"] for u, v in (services or {}).items() if v["n"] or v["redemarre"] not in ("no", "")},
            "c": {n: [v["n"], v["demarre"]] for n, v in (conteneurs or {}).items()}}


def boucles(echantillons, services, conteneurs, maintenant):
    """-> liste de {nom, sorte (service | conteneur), n, raison}. echantillons : passés ET présent (le dernier est celui de maintenant)."""
    recents = [e for e in echantillons if maintenant - e["t"] <= BOUCLE_FENETRE_S + 120]
    res = []
    for u, v in sorted((services or {}).items()):
        serie = [e["s"][u] for e in recents if u in e.get("s", {})]
        gain = sum(max(0, b - a) for a, b in zip(serie, serie[1:]))        # un compteur remis à zéro (unité relancée à la main) ne compte pas
        if v["resultat"] == "start-limit-hit":
            res.append({"nom": u, "sorte": "service", "n": v["n"], "raison": "limite de démarrages atteinte (start-limit-hit) : systemd a renoncé"})
        elif gain >= BOUCLE_N:
            res.append({"nom": u, "sorte": "service", "n": gain, "raison": "%d redémarrages en une heure" % gain})
        elif v["sous"] == "auto-restart" and v["n"] >= BOUCLE_N:
            res.append({"nom": u, "sorte": "service", "n": v["n"], "raison": "en redémarrage automatique, %d fois déjà" % v["n"]})
    for n, v in sorted((conteneurs or {}).items()):
        serie = [e["c"][n] for e in recents if n in e.get("c", {})]
        gain = sum(max(0, b[0] - a[0]) for a, b in zip(serie, serie[1:]))
        departs = len({x[1] for x in serie})
        if v["etat"] == "restarting":
            res.append({"nom": n, "sorte": "conteneur", "n": v["n"], "raison": "en cours de redémarrage par Docker (%d fois)" % v["n"]})
        elif gain >= BOUCLE_N:
            res.append({"nom": n, "sorte": "conteneur", "n": gain, "raison": "%d redémarrages en une heure" % gain})
        elif len(serie) >= 4 and departs == len(serie):
            res.append({"nom": n, "sorte": "conteneur", "n": departs - 1, "raison": "reparti à chacun des %d derniers relevés" % len(serie)})
    return res


# ------------------------------------------------------------------------------------------------ 3. le reste et la ligne
def pluriel(n, un, des=None):
    return "%d %s" % (n, un if n < 2 else (des or un + "s"))


def et(noms, n=3):
    noms = list(noms)
    return ", ".join(noms[:n]) + (" et %d autre(s)" % (len(noms) - n) if len(noms) > n else "")


def juger(minuteries, services, conteneurs, execs, echantillons, maintenant, verrou=VERROU_SECOURS):
    """Tout le jugement, pur. -> dict de l'état (sans les échantillons)."""
    taches = tuple(verrou) + tuple(t for t in HORS_VERROU if t not in verrou)
    chaine = juger_chaine(taches, verrou, minuteries, services, execs, maintenant) if minuteries is not None else {}
    suites = {t: nuits_sautees(t, execs, maintenant) for t in verrou}
    suites = {t: n for t, n in suites.items() if n}
    bcl = boucles(echantillons, services, conteneurs, maintenant)
    en_echec = sorted(u for u, v in (services or {}).items() if v["actif"] == "failed")
    arretees = sorted(t for t, m in (minuteries or {}).items()
                      if m["actif"] != "active" and not m["date_fixe"] and m.get("fichier") in ("enabled", "static", ""))
    malsains = sorted(n for n, v in (conteneurs or {}).items() if v["sante"] == "unhealthy")
    arretes = sorted(n for n, v in (conteneurs or {}).items() if v["etat"] not in ("running", "restarting"))
    oom = sorted(n for n, v in (conteneurs or {}).items() if v["oom"])

    par = {}
    for t, r in chaine.items():
        par.setdefault(r["etat"], []).append(t)
    jugees = [t for t, r in chaine.items() if r["etat"] not in ("non-jugee", "en-cours")]
    rouge, orange, dit = [], [], []
    if bcl:
        rouge.append("boucle de redémarrage : " + et("%s (%s)" % (b["nom"].replace(".service", ""), b["raison"]) for b in bcl))
    if par.get("echec"):
        orange.append("en échec cette nuit : " + et(par["echec"]))
    if par.get("pas-declenchee"):
        orange.append("pas lancée cette nuit : " + et("%s (%s)" % (t, chaine[t].get("raison", "?")) for t in par["pas-declenchee"]))
    longues = sorted(t for t, n in suites.items() if n >= SAUTS_A_VOIR)
    if longues:
        orange.append("sautée plusieurs nuits de suite faute de verrou : " + et("%s (%d nuits)" % (t, suites[t]) for t in longues))
    hors_chaine = [u for u in en_echec if u[len("media-"):-len(".service")] not in par.get("echec", [])]
    if hors_chaine:
        orange.append(pluriel(len(hors_chaine), "unité en échec", "unités en échec") + " : " + et(u.replace(".service", "") for u in hors_chaine))
    if arretees:
        orange.append(pluriel(len(arretees), "minuterie arrêtée", "minuteries arrêtées") + " : " + et(arretees))
    if malsains or arretes:
        orange.append("conteneurs : " + " ; ".join(x for x in (("malsain : " + et(malsains)) if malsains else "", ("arrêté : " + et(arretes)) if arretes else "") if x))
    if oom:
        orange.append("mémoire : %s tué(s) faute de mémoire" % et(oom))
    sautees_1 = sorted(t for t in par.get("sautee", []) if t not in longues)
    if sautees_1:
        dit.append("%s (%s, reprise la nuit prochaine)" % (pluriel(len(sautees_1), "sautée", "sautées"), et(sautees_1)))
    if par.get("sans-trace"):
        dit.append("lancée sans trace relevée : " + et(par["sans-trace"]))
    muets = [x for x, v in (("systemd", minuteries is None or services is None), ("docker", conteneurs is None)) if v]
    if muets:
        orange.append("relevé incomplet (%s muet)" % " et ".join(muets))

    if chaine:
        tete = "%d tâche(s) de nuit sur %d passées" % (len(par.get("passee", [])), len(jugees)) if jugees else "nuit pas encore jugée"
        if par.get("en-cours"):
            tete += ", %d en cours" % len(par["en-cours"])
    else:
        tete = "tâches de nuit illisibles"
    bons = []
    if not bcl and services is not None and conteneurs is not None:
        bons.append("aucune boucle de redémarrage")
    if conteneurs and not malsains and not arretes:
        bons.append("%d conteneurs sains" % len(conteneurs))
    niveau = "rouge" if rouge else ("orange" if orange else "vert")
    morceaux = [tete] + dit + rouge + orange + bons
    ligne = "Chaîne complète : " + " ; ".join(morceaux) + "."
    ligne_bilan = ("chaîne de nuit : " + " ; ".join(rouge + orange)) if (rouge or orange) else None
    return {"quand": int(maintenant), "niveau": niveau, "ligne": ligne, "ligne_bilan": ligne_bilan, "chaine": chaine, "nuits_sautees": suites,
            "boucles": bcl, "en_echec": en_echec, "minuteries_arretees": arretees, "conteneurs_malsains": malsains,
            "conteneurs_arretes": arretes, "oom": oom}


# ------------------------------------------------------------------------------------------------ état
def lire_json(f):
    try:
        with open(f, encoding="utf-8") as h:
            return json.load(h)
    except (OSError, ValueError):
        return None


def ecrire_atomique(chemin, contenu):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(chemin), prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(contenu)
        os.chmod(tmp, 0o644)
        os.replace(tmp, chemin)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def relever(maintenant=None, dossier=DOSSIER):
    """Un relevé complet -> (état, échantillons à garder). Lecture seule."""
    maintenant = maintenant or time.time()
    minuteries, services, conteneurs = lire_minuteries(), lire_services(), lire_conteneurs()
    dt = durees()
    verrou = tuple(getattr(dt, "VERROU_NUIT", VERROU_SECOURS)) if dt else VERROU_SECOURS
    try:
        execs = dt.lire_executions(maintenant - 8 * 86400, maintenant) if dt else []
    except Exception:
        execs = []
    avant = [e for e in ((lire_json(os.path.join(dossier, "etat.json")) or {}).get("echantillons") or [])
             if isinstance(e, dict) and isinstance(e.get("t"), int) and 0 <= maintenant - e["t"] <= ECHANTILLONS_S]
    echs = avant + [echantillon(maintenant, services, conteneurs)]
    etat = juger(minuteries, services, conteneurs, execs, echs, maintenant, verrou)
    return etat, echs


def texte(etat):
    L = [etat["ligne"], "niveau : %s" % etat["niveau"], ""]
    noms = {"passee": "passée", "sautee": "sautée", "echec": "ÉCHEC", "en-cours": "en cours", "pas-declenchee": "PAS LANCÉE",
            "sans-trace": "sans trace", "non-jugee": "non jugée"}
    for t, r in etat["chaine"].items():
        L.append("  %-22s %-11s %s%s%s" % (t, noms.get(r["etat"], r["etat"]), time.strftime("%H:%M", time.localtime(r["debut"])) if r.get("debut") else "  -  ",
                                         ("  %d s" % r["duree"]) if r.get("duree") is not None else "", ("  (%s)" % r["raison"]) if r.get("raison") else ""))
    for b in etat["boucles"]:
        L.append("  BOUCLE %s : %s" % (b["nom"], b["raison"]))
    return "\n".join(L)


def main(a):
    if "--retour" in a:
        if os.path.realpath(DOSSIER) in ("/", "/var", "/var/lib") or not os.path.basename(DOSSIER.rstrip("/")).startswith("media-chaine"):
            print("dossier d'état inattendu : rien supprimé", file=sys.stderr)
            return 2
        shutil.rmtree(DOSSIER, ignore_errors=True)
        print("état supprimé : %s (unités : voir le retour arrière en tête du script)" % DOSSIER)
        return 0
    if "--simuler" in a:
        etat, _ = relever()
        print(json.dumps(etat, ensure_ascii=False) if "--json" in a else texte(etat) + "\n(simulation : rien écrit)")
        return 0
    if "--appliquer" in a:
        os.makedirs(DOSSIER, mode=0o755, exist_ok=True)
        with open(os.path.join(DOSSIER, ".verrou"), "w") as v:
            try:
                fcntl.flock(v, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return 0
            etat, echs = relever()
            etat["echantillons"] = echs
            ecrire_atomique(os.path.join(DOSSIER, "etat.json"), json.dumps(etat, ensure_ascii=False, separators=(",", ":")))
        return 0
    print("usage : chaine-nuit.py --simuler [--json] | --appliquer | --retour", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
