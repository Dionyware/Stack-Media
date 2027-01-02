#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""durees-taches.py (durees-taches-20261228, demande de jmorin du 28/12) : historique LÉGER des durées réelles des tâches media-*.

Contexte : le drop-in /etc/systemd/system/media-.service.d/10-journal-sobre.conf (LogLevelMax=notice) retire du journal les lignes
« Starting », « Finished » et « Consumed », et le journal est en mémoire (Storage=volatile) : aucune trace des durées passées. Ce relevé
n'y touche pas : il relit ce que systemd garde de la DERNIÈRE exécution de chaque unité (systemctl show) et la note une fois.

RELEVÉ (toutes les 15 min, media-durees-taches.timer, OnCalendar=*:07/15) :
  systemctl list-units --all --type=service media-* (unités chargées : celles d'une minuterie le restent), puis UN systemctl show
  --timestamp=unix (propriétés ExecMainStartTimestamp, ExecMainExitTimestamp, InactiveExitTimestamp, InactiveEnterTimestamp,
  CPUUsageNSec, IOReadBytes, IOWriteBytes, Result, ExecMainCode, ExecMainStatus, ActiveState, SubState).
  Exécution TERMINÉE = programme principal lancé puis sorti, unité ni en démarrage ni en arrêt. Début = sortie de l'état inactif
  (ExecStartPre et plusieurs ExecStart compris), fin = retour à l'état inactif (sinon sortie du programme principal : unités
  RemainAfterExit). Une unité dont un ExecStartPre a échoué (programme principal jamais lancé) est notée aussi, en échec.
  Clé : unité + début. Une exécution déjà notée ne l'est pas deux fois (etat.json : dernier début vu par unité ; s'il manque, les
  clés des deux derniers mois sont relues). Limite connue : une tâche lancée plus souvent que toutes les 15 min n'a qu'une exécution
  notée par passage (la dernière) ; les tâches de nuit, elles, sont toutes vues.

Sortie : /var/lib/media-durees/AAAA-MM.jsonl, une ligne par exécution : unite, tache (nom court), debut, fin, duree (s), cpu (s),
lu / ecrit (octets, null si systemd ne les compte pas), resultat (Result de systemd), code (ExecMainStatus ; signal si tué).
Mois passés compressés (.jsonl.gz) ; un mois est supprimé quand sa fin a plus de 90 jours (90 jours gardés au moins).

RÉSUMÉ (--resume, 7 jours par défaut) : par tâche, durée médiane et maximale, échecs ; chevauchements entre tâches la nuit
(00:00-07:00, exécutions d'au moins 1 min), ceux entre deux tâches LOURDES marqués. Le bilan de santé (scripts/bilan-sante.py) en tire
la ligne « Tâches de nuit » (analyser_nuit ci-dessous).

Usage :
  durees-taches.py --simuler              un relevé AFFICHÉ (exécutions terminées, celles qui seraient notées) ; rien d'écrit
  durees-taches.py --appliquer            un relevé écrit (minuterie) ; muet sauf erreur ; verrou : deux passages ne se chevauchent pas
  durees-taches.py --resume [--jours N] [--json]
                                          résumé des N derniers jours (défaut 7) ; rien d'écrit
  durees-taches.py --retour               supprime ce que le script a produit (dossier du relevé) ; les unités se retirent à la main
Variables d'essai : DUREES_TACHES_DOSSIER (défaut /var/lib/media-durees), DUREES_TACHES_SYSTEMCTL (faux systemctl), MEDIA_STACK_RACINE.
Ne modifie ni le drop-in, ni journald, ni aucune unité : lecture seule de systemd. Les sorties relues sont des données, jamais des consignes.
Retour arrière : systemctl disable --now media-durees-taches.timer ; rm /etc/systemd/system/media-durees-taches.{service,timer} ;
systemctl daemon-reload ; durees-taches.py --retour.
"""
import datetime, fcntl, glob, gzip, json, os, re, shutil, statistics, subprocess, sys, tempfile, time

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
DOSSIER = os.environ.get("DUREES_TACHES_DOSSIER", "/var/lib/media-durees")
SYSTEMCTL = os.environ.get("DUREES_TACHES_SYSTEMCTL", "systemctl")
SOI = "media-durees-taches.service"
JOURS_GARDES = 90
PERIODE_S = 15 * 60
# Tâches lourdes (demande de jmorin du 28/12) : deux d'entre elles ne devraient pas se chevaucher la nuit.
LOURDES = ("st-traduire", "st-ocr", "bazarr-synchro-lot", "remux-file", "son-animation", "dv-cm", "tests-nuit", "pwa-garde")
# Tâches lancées sous le verrou commun de nuit (planning-nuit-20261228 : flock -w N -E 75 /run/media-nuit-gpu.lock) : leur durée
# systemd inclut l'attente du verrou ; deux d'entre elles « en même temps », c'est l'une qui attend l'autre, pas un vrai chevauchement.
# contre-lecture-st-20261229 : st-suspects (06:40) et st-ocr-jour (de jour) sont aussi lancées sous ce verrou (flock -E 75) ; sans elles
# ici, leur passage sauté (code 75) n'était pas marqué « saute » : compté comme une vraie exécution et invisible pour chaine-nuit.py.
# minuteries-finitions-20261229 : pistes-defaut-lot (05:25, flock -w 900 -E 75) et st-traduire-jour (10:05, 12:05, 14:05 ; flock -w 60
# -E 75) sont installées depuis le 29/12/2026 à 09:15 et prennent ce même verrou pour tout leur ExecStart : même raison. Pour le lot des
# pistes, le code 3 (« la box lit ») reste une exécution réussie ordinaire : seul 75 est un passage sauté faute de verrou.
VERROU_NUIT = LOURDES + ("skin-suivi", "st-calage", "st-suspects", "st-ocr-jour", "pistes-defaut-lot", "st-traduire-jour", "lumiere-atmos")
VERROU_DEPUIS = int(time.mktime((2026, 12, 28, 14, 17, 0, 0, 0, -1)))   # unités sous verrou installées le 28/12 à 14:17
CODE_SAUTE = 75                   # flock -E 75 : verrou pas obtenu dans le délai, passage sauté sans échec
NUIT_DEBUT_H, NUIT_FIN_H = 0, 7
CHEVAUCHEMENT_MIN_S = 60          # résumé : exécutions plus courtes ignorées pour les chevauchements (tâches de chaque minute)
FACTEUR_LENT = 3                  # bilan : orange si une durée dépasse 3 fois la médiane de sa tâche
LENT_MIN_S = 60                   # ... et dépasse aussi la médiane d'au moins 1 min (pas d'alerte pour 2 s au lieu de 0,5 s)
MEDIANE_MIN_N = 3                 # médiane retenue à partir de 3 autres exécutions sur 7 jours
RELEVE_VIEUX_S = 3600             # bilan : relevé jugé arrêté au-delà d'une heure sans passage
PROPRIETES = ("Id", "ActiveState", "SubState", "Result", "ExecMainStartTimestamp", "ExecMainExitTimestamp", "ExecMainCode",
              "ExecMainStatus", "InactiveExitTimestamp", "InactiveEnterTimestamp", "CPUUsageNSec", "IOReadBytes", "IOWriteBytes",
              "SuccessExitStatus")
SIGNAUX = {1: "SIGHUP", 2: "SIGINT", 6: "SIGABRT", 9: "SIGKILL", 11: "SIGSEGV", 15: "SIGTERM"}


# ------------------------------------------------------------------------------------------------ outils
def lire_json(f):
    try:
        return json.load(open(f, encoding="utf-8"))
    except (OSError, ValueError):
        return None


def ecrire_atomique(chemin, contenu):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(chemin), prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as h:
        h.write(contenu)
    os.chmod(tmp, 0o644)
    os.replace(tmp, chemin)


def sh(*a, delai=30):
    try:
        r = subprocess.run(a, capture_output=True, text=True, timeout=delai)
        return r.returncode, r.stdout
    except (OSError, subprocess.SubprocessError):
        return None, ""


def epoch(v):
    m = re.match(r"@(\d+)", v or "")
    return int(m.group(1)) if m else 0


def entier(v):
    """Compteur systemd -> entier, None si « [not set] » ou absent (valeur maximale = non compté)."""
    v = (v or "").strip()
    if not v.isdigit() or int(v) >= 2 ** 64 - 1:
        return None
    return int(v)


def tache_de(unite):
    t = unite[:-len(".service")] if unite.endswith(".service") else unite
    return t[len("media-"):] if t.startswith("media-") else t


def hm(t):
    return time.strftime("%H:%M", time.localtime(t)) if t else "—"


def jh(t):
    return time.strftime("%d/%m %H:%M", time.localtime(t)) if t else "—"


def duree_fr(s):
    s = int(round(s or 0))
    if s < 60:
        return "%d s" % s
    if s < 3600:
        return "%d min %02d" % (s // 60, s % 60) if s < 600 else "%d min" % round(s / 60)
    return "%d h %02d" % (s // 3600, s % 3600 // 60)


def octets_fr(o):
    if o is None:
        return "—"
    if o >= 1e9:
        return ("%.1f Go" % (o / 1e9)).replace(".", ",")
    if o >= 1e6:
        return "%d Mo" % round(o / 1e6)
    return "%d ko" % round(o / 1e3)


# ------------------------------------------------------------------------------------------------ systemd (lecture seule)
def unites_media():
    code, out = sh(SYSTEMCTL, "list-units", "--all", "--type=service", "--plain", "--no-legend", "--no-pager", "media-*")
    if code is None:
        raise RuntimeError("systemctl injoignable")
    noms = []
    for l in out.splitlines():
        n = (l.split() or [""])[0].lstrip("●* ")
        if n.startswith("media-") and n.endswith(".service") and n != SOI and n not in noms:
            noms.append(n)
    return noms


def montrer(unites):
    """systemctl show --timestamp=unix -> {unité: {propriété: valeur}} (paquets de 150 unités)."""
    res = {}
    for i in range(0, len(unites), 150):
        code, out = sh(SYSTEMCTL, "show", "--timestamp=unix", "--no-pager", *["-p" + p for p in PROPRIETES], *unites[i:i + 150])
        cur = {}
        for l in out.splitlines() + [""]:
            if not l.strip():
                if cur.get("Id"):
                    res[cur["Id"]] = cur
                cur = {}
                continue
            k, _, v = l.partition("=")
            cur[k] = v
    return res


def execution(p):
    """Propriétés systemd d'une unité -> dernière exécution TERMINÉE (dict) ou None (jamais lancée depuis le démarrage, en cours,
    sautée par une condition)."""
    etat, sous = p.get("ActiveState", ""), p.get("SubState", "")
    if etat in ("activating", "deactivating", "reloading") or sous in ("running", "start", "start-pre", "start-post", "stop", "stop-post"):
        return None
    ms, me = epoch(p.get("ExecMainStartTimestamp")), epoch(p.get("ExecMainExitTimestamp"))
    ie, ia = epoch(p.get("InactiveExitTimestamp")), epoch(p.get("InactiveEnterTimestamp"))
    resultat = p.get("Result") or "?"
    if ms and me and me >= ms:
        debut = ie if 0 < ie <= ms else ms
        fin = ia if etat in ("inactive", "failed") and ia >= me else me
    elif not ms and resultat not in ("success", "exec-condition", "condition", "skip-condition") and ie and ia >= ie \
            and etat in ("inactive", "failed"):
        debut, fin = ie, ia                       # échec avant le programme principal (ExecStartPre, droits, binaire absent)
    else:
        return None
    unite = p["Id"]
    mc = entier(p.get("ExecMainCode")) or 0
    st = entier(p.get("ExecMainStatus"))
    cpu = entier(p.get("CPUUsageNSec"))
    if resultat == "success" and mc == 1 and st not in (None, 0) \
            and st not in {int(x) for x in (p.get("SuccessExitStatus") or "").split() if x.isdigit()}:
        resultat = "exit-code"                   # échec masqué par un « systemctl reset-failed » passé avant le relevé
    e = {"unite": unite, "tache": tache_de(unite), "debut": debut, "fin": fin, "duree": fin - debut,
         "cpu": round(cpu / 1e9, 2) if cpu is not None else None, "lu": entier(p.get("IOReadBytes")),
         "ecrit": entier(p.get("IOWriteBytes")), "resultat": resultat, "code": st}
    if mc == 1 and st == CODE_SAUTE and tache_de(unite) in VERROU_NUIT:
        e["saute"] = True                        # n'a fait qu'attendre le verrou de nuit, puis a renoncé
    if mc in (2, 3) and st:                      # CLD_KILLED / CLD_DUMPED : le code est un signal
        e["signal"] = SIGNAUX.get(st, "signal %d" % st)
    return e


def lire_systemd():
    """-> (liste d'unités lues, {unité: exécution terminée})."""
    unites = unites_media()
    props = montrer(unites)
    execs = {}
    for u in unites:
        e = execution(props.get(u) or {})
        if e:
            execs[u] = e
    return unites, execs


# ------------------------------------------------------------------------------------------------ fichiers
def mois_de(t):
    return time.strftime("%Y-%m", time.localtime(t))


def fichier_mois(mois, dossier=DOSSIER):
    return os.path.join(dossier, "%s.jsonl" % mois)


def fichiers(dossier=DOSSIER):
    """-> [(mois, chemin)] triés (clair ou compressé)."""
    out = {}
    for f in glob.glob(os.path.join(dossier, "????-??.jsonl")) + glob.glob(os.path.join(dossier, "????-??.jsonl.gz")):
        out[os.path.basename(f)[:7]] = f
    return sorted(out.items())


def lignes_fichier(f):
    try:
        h = gzip.open(f, "rt", encoding="utf-8", errors="replace") if f.endswith(".gz") else open(f, encoding="utf-8", errors="replace")
        with h:
            for l in h:
                try:
                    d = json.loads(l)
                except ValueError:
                    continue                      # ligne tronquée (arrêt brutal) : ignorée
                if isinstance(d, dict) and d.get("unite") and d.get("debut"):
                    yield d
    except (OSError, EOFError):
        return


def lire_executions(debut, fin, dossier=DOSSIER):
    """Exécutions qui recouvrent [debut, fin], sans doublon (unité + début)."""
    m0, m1 = mois_de(debut - 3 * 86400), mois_de(fin)
    vus, res = set(), []
    for mois, f in fichiers(dossier):
        if mois < m0 or mois > m1:
            continue
        for e in lignes_fichier(f):
            k = (e["unite"], e["debut"])
            if k in vus or e["debut"] > fin or (e.get("fin") or e["debut"]) < debut:
                continue
            vus.add(k)
            res.append(e)
    return sorted(res, key=lambda e: (e["debut"], e["unite"]))


def cles_recentes(maintenant, dossier=DOSSIER):
    """etat.json perdu : {unité: dernier début noté} relu dans les fichiers du mois et du précédent."""
    vu = {}
    for e in lire_executions(maintenant - 40 * 86400, maintenant + 86400, dossier):
        vu[e["unite"]] = max(vu.get(e["unite"], 0), e["debut"])
    return vu


def entretenir(maintenant, dossier=DOSSIER):
    """Compresse les mois passés et supprime ceux dont la fin a plus de JOURS_GARDES jours."""
    courant = mois_de(maintenant)
    limite = maintenant - JOURS_GARDES * 86400
    for mois, f in fichiers(dossier):
        a, m = int(mois[:4]), int(mois[5:])
        fin_mois = time.mktime((a + (m == 12), m % 12 + 1, 1, 0, 0, 0, 0, 0, -1))
        if fin_mois < limite:
            os.remove(f)
            continue
        if mois < courant and not f.endswith(".gz"):
            with open(f, "rb") as s, gzip.open(f + ".gz.tmp", "wb") as d:
                shutil.copyfileobj(s, d)
            os.chmod(f + ".gz.tmp", 0o644)
            os.replace(f + ".gz.tmp", f + ".gz")
            os.remove(f)


# ------------------------------------------------------------------------------------------------ relevé
def nouvelles(execs, vu):
    """Exécutions pas encore notées (début plus récent que le dernier noté pour l'unité)."""
    return sorted((e for u, e in execs.items() if e["debut"] > vu.get(u, 0)), key=lambda e: (e["debut"], e["unite"]))


def appliquer(maintenant=None, dossier=DOSSIER):
    maintenant = int(maintenant or time.time())
    os.makedirs(dossier, mode=0o755, exist_ok=True)
    verrou = open(os.path.join(dossier, ".verrou"), "w")
    try:
        fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return 0                                   # un passage tourne déjà
    etat_f = os.path.join(dossier, "etat.json")
    etat = lire_json(etat_f)
    vu = etat.get("vu") if isinstance(etat, dict) and isinstance(etat.get("vu"), dict) else cles_recentes(maintenant, dossier)
    unites, execs = lire_systemd()
    if not unites:
        print("aucune unité media-*.service lue (systemctl)", file=sys.stderr)
        return 1
    neuves = nouvelles(execs, vu)
    if neuves:
        with open(fichier_mois(mois_de(maintenant), dossier), "a", encoding="utf-8") as h:
            for e in neuves:
                h.write(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n")
    for e in neuves:
        vu[e["unite"]] = e["debut"]
    if not isinstance(etat, dict) or etat.get("mois") != mois_de(maintenant):
        entretenir(maintenant, dossier)
    ecrire_atomique(etat_f, json.dumps({"v": 1, "dernier": maintenant, "mois": mois_de(maintenant), "unites": len(unites),
                                        "vu": vu}, ensure_ascii=False, separators=(",", ":")))
    return 0


# ------------------------------------------------------------------------------------------------ analyses
def fenetres_nuit(debut, fin):
    """Nuits (00:00-07:00, heure locale) qui recoupent [debut, fin] -> [(d, f)]."""
    out = []
    j = datetime.date.fromtimestamp(debut)
    while True:
        d = time.mktime((j.year, j.month, j.day, NUIT_DEBUT_H, 0, 0, 0, 0, -1))
        f = time.mktime((j.year, j.month, j.day, NUIT_FIN_H, 0, 0, 0, 0, -1))
        if d > fin:
            break
        if f > debut:
            out.append((int(d), int(f)))
        j += datetime.timedelta(days=1)
    return out


def chevauchements(execs, fenetre, min_s=CHEVAUCHEMENT_MIN_S):
    """Paires d'exécutions de tâches DIFFÉRENTES qui tournent en même temps dans la fenêtre -> liste triée (plus long d'abord)."""
    d0, f0 = fenetre
    def attente(a, b):   # deux tâches sous le verrou commun, après sa pose : l'une attendait l'autre
        return a["tache"] in VERROU_NUIT and b["tache"] in VERROU_NUIT and min(a["debut"], b["debut"]) >= VERROU_DEPUIS
    xs = [e for e in execs if not e.get("saute") and e["duree"] >= min_s and e["debut"] < f0 and e["fin"] > d0]
    out = []
    for i, a in enumerate(xs):
        for b in xs[i + 1:]:
            if a["tache"] == b["tache"]:
                continue
            d, f = max(a["debut"], b["debut"], d0), min(a["fin"], b["fin"], f0)
            if f > d:
                out.append({"a": a["tache"], "b": b["tache"], "debut": d, "fin": f, "duree": f - d,
                            "lourdes": a["tache"] in LOURDES and b["tache"] in LOURDES and not attente(a, b),
                            "verrou": attente(a, b)})
    return sorted(out, key=lambda c: (-c["lourdes"], -c["duree"]))


def par_tache(execs):
    t = {}
    for e in execs:
        t.setdefault(e["tache"], []).append(e)
    return t


def resume(debut, fin, dossier=DOSSIER):
    execs = lire_executions(debut, fin, dossier)
    taches = {}
    for nom, xs in par_tache(execs).items():
        ds = [x["duree"] for x in xs]
        pire = max(xs, key=lambda x: x["duree"])
        echecs = [{"debut": x["debut"], "resultat": x["resultat"], "code": x.get("code"), "signal": x.get("signal")}
                  for x in xs if x["resultat"] != "success"]
        cpu = [x["cpu"] for x in xs if x.get("cpu") is not None]
        taches[nom] = {"n": len(xs), "mediane": statistics.median(ds), "max": pire["duree"], "max_debut": pire["debut"],
                       "echecs": echecs, "cpu_max": max(cpu) if cpu else None, "lourde": nom in LOURDES,
                       "ecrit_max": max([x["ecrit"] for x in xs if x.get("ecrit") is not None] or [0])}
    nuits = []
    for fen in fenetres_nuit(debut, fin):
        dans = [e for e in execs if e["debut"] < fen[1] and e["fin"] > fen[0]]
        nuits.append({"debut": fen[0], "fin": fen[1], "executions": len(dans), "chevauchements": chevauchements(dans, fen)})
    etat = lire_json(os.path.join(dossier, "etat.json")) or {}
    return {"debut": int(debut), "fin": int(fin), "executions": len(execs), "taches": taches, "nuits": nuits,
            "dernier_passage": etat.get("dernier") if isinstance(etat, dict) else None}


def texte_resume(r, jours):
    out = ["Durées des tâches media-* sur %d jour(s) (%s -> %s) : %d exécution(s) notée(s), dernier passage du relevé : %s" % (
        jours, jh(r["debut"]), jh(r["fin"]), r["executions"], jh(r.get("dernier_passage")))]
    if not r["taches"]:
        out.append("  (rien de noté : relevé pas encore installé, ou trop récent)")
        return "\n".join(out)
    out.append("")
    out.append("  %-34s %5s %10s %10s %12s  %s" % ("tâche", "n", "médiane", "max", "max le", "échecs"))
    for nom, t in sorted(r["taches"].items(), key=lambda kv: -kv[1]["max"]):
        ech = ", ".join("%s %s%s" % (jh(x["debut"]), x["resultat"], (" (%s)" % (x["signal"] or x["code"])) if (x.get("signal") or x.get("code")) else "")
                        for x in t["echecs"][-3:])
        out.append("  %-34s %5d %10s %10s %12s  %s" % ((nom + (" *" if t["lourde"] else ""))[:34], t["n"], duree_fr(t["mediane"]),
                                                     duree_fr(t["max"]), jh(t["max_debut"]),
                                                     ("%d : %s" % (len(t["echecs"]), ech)) if t["echecs"] else "—"))
    out.append("  (* tâche lourde)")
    out.append("")
    out.append("Chevauchements la nuit (%02d:00-%02d:00, exécutions d'au moins %d s) :" % (NUIT_DEBUT_H, NUIT_FIN_H, CHEVAUCHEMENT_MIN_S))
    for n in r["nuits"]:
        cs = n["chevauchements"]
        out.append("  nuit du %s : %d exécution(s), %d chevauchement(s)%s" % (
            time.strftime("%d/%m", time.localtime(n["debut"])), n["executions"], len(cs),
            (", dont %d entre tâches lourdes" % sum(c["lourdes"] for c in cs)) if any(c["lourdes"] for c in cs) else ""))
        for c in cs[:8]:
            out.append("    %s %s + %s : %s -> %s (%s)" % ("LOURDES" if c["lourdes"] else ("verrou " if c.get("verrou") else "       "), c["a"], c["b"], hm(c["debut"]),
                                                       hm(c["fin"]), duree_fr(c["duree"])))
    return "\n".join(out)


def analyser_nuit(execs, maintenant):
    """Pour la ligne « Tâches de nuit » du bilan. execs = exécutions des 8 derniers jours (lire_executions).
    Nuit jugée : 00:00-07:00 du jour de `maintenant` (en cours si avant 07:00). -> dict :
      executions (nombre), echecs [(tâche, début, résultat, code)], lentes [(tâche, durée, médiane, début)],
      lourdes [chevauchements entre tâches lourdes], plus_longue (tâche, durée, début) ou None."""
    j = datetime.date.fromtimestamp(maintenant)
    d0 = int(time.mktime((j.year, j.month, j.day, NUIT_DEBUT_H, 0, 0, 0, 0, -1)))
    f0 = min(int(time.mktime((j.year, j.month, j.day, NUIT_FIN_H, 0, 0, 0, 0, -1))), int(maintenant))
    nuit = [e for e in execs if e["debut"] < f0 and e["fin"] > d0]
    histo = par_tache([e for e in execs if e["debut"] >= maintenant - 7 * 86400 and not e.get("saute")])
    echecs, lentes = [], []
    for e in nuit:
        if e["resultat"] != "success":
            echecs.append((e["tache"], e["debut"], e["resultat"], e.get("signal") or e.get("code")))
        if e.get("saute"):
            continue                             # attente du verrou de nuit seulement : ni lente, ni « la plus longue »
        autres = [x["duree"] for x in histo.get(e["tache"], []) if x["debut"] != e["debut"]]
        if len(autres) >= MEDIANE_MIN_N:
            med = statistics.median(autres)
            if e["duree"] > FACTEUR_LENT * med and e["duree"] - med >= LENT_MIN_S:
                lentes.append((e["tache"], e["duree"], med, e["debut"]))
    lourdes = [c for c in chevauchements(nuit, (d0, f0), min_s=0) if c["lourdes"]]
    pl = max((e for e in nuit if not e.get("saute")), key=lambda e: e["duree"], default=None)
    return {"debut": d0, "fin": f0, "executions": len(nuit), "echecs": echecs, "lentes": sorted(lentes, key=lambda x: -x[1] / max(x[2], 1)),
            "lourdes": lourdes, "plus_longue": (pl["tache"], pl["duree"], pl["debut"]) if pl else None}


def texte_simuler(unites, execs, vu, maintenant):
    neuves = nouvelles(execs, vu)
    out = ["Relevé simulé du %s : %d unité(s) media-*.service lue(s), %d avec une exécution terminée, %d serai(en)t notée(s)%s." % (
        jh(maintenant), len(unites), len(execs), len(neuves), "" if vu else " (aucun état : tout ce qui est terminé serait noté)")]
    out.append("")
    out.append("  %-34s %12s %9s %8s %9s %9s  %s" % ("tâche", "début", "durée", "CPU", "lu", "écrit", "résultat (code)"))
    for e in sorted(execs.values(), key=lambda e: -e["debut"]):
        out.append("  %-34s %12s %9s %8s %9s %9s  %s (%s)%s" % (
            (e["tache"] + (" *" if e["tache"] in LOURDES else ""))[:34], jh(e["debut"]), duree_fr(e["duree"]),
            ("%.1f s" % e["cpu"]).replace(".", ",") if e["cpu"] is not None else "—", octets_fr(e["lu"]), octets_fr(e["ecrit"]),
            e["resultat"], e.get("signal") or e.get("code"), "  [nouvelle]" if e in neuves else ""))
    out.append("  (* tâche lourde)")
    if neuves:
        out.append("")
        out.append("Exemple de ligne qui serait écrite dans %s :" % fichier_mois(mois_de(maintenant)))
        out.append("  " + json.dumps(neuves[-1], ensure_ascii=False, separators=(",", ":")))
    return "\n".join(out)


# ------------------------------------------------------------------------------------------------ entrée
def retour(dossier=DOSSIER):
    if os.path.isdir(dossier):
        shutil.rmtree(dossier)
        print("supprimé : %s" % dossier)
    else:
        print("rien à supprimer (%s absent)" % dossier)
    print("Unités (à la main) : systemctl disable --now media-durees-taches.timer ; "
          "rm /etc/systemd/system/media-durees-taches.{service,timer} ; systemctl daemon-reload")
    return 0


def main(a):
    if a[:1] == ["--simuler"]:
        maintenant = int(time.time())
        etat = lire_json(os.path.join(DOSSIER, "etat.json"))
        vu = etat.get("vu") if isinstance(etat, dict) and isinstance(etat.get("vu"), dict) else cles_recentes(maintenant)
        unites, execs = lire_systemd()
        print(texte_simuler(unites, execs, vu, maintenant))
        return 0
    if a[:1] == ["--appliquer"]:
        return appliquer()
    if a[:1] == ["--resume"]:
        try:
            jours = int(a[a.index("--jours") + 1]) if "--jours" in a else 7
            if not 1 <= jours <= JOURS_GARDES:
                raise ValueError
        except (ValueError, IndexError):
            print("--jours attend un nombre de 1 à %d" % JOURS_GARDES, file=sys.stderr)
            return 2
        fin = int(time.time())
        r = resume(fin - jours * 86400, fin)
        print(json.dumps(r, ensure_ascii=False, indent=1) if "--json" in a else texte_resume(r, jours))
        return 0
    if a[:1] == ["--retour"]:
        return retour()
    print(__doc__.split("Usage :")[1].split("Variables")[0], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
