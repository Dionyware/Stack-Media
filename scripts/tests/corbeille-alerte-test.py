#!/usr/bin/env python3
"""Essai hors ligne (notifications-20261228, audit des notifications) : l'alerte « corbeille Radarr » de bilan-media.sh ne part plus tous les jours.
Corbeille à 7 jours alimentée chaque jour, 21 passages quotidiens simulés : au plus un récapitulatif par semaine ; purge en échec = alerte
à chaque passage ; rien de notable = aucune alerte ; état écrit seulement hors simulation. Aucun réseau, aucune notification (dossier temporaire)."""
import importlib.util, json, os, re, subprocess, sys, tempfile, time
PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")   # racine essayable (arbre de travail), défaut inchangé
ok = ko = 0


def verifier(nom, c, detail=""):
    global ok, ko
    ok, ko = (ok + 1, ko) if c else (ok, ko + 1)
    print(("  ok  " if c else "  KO  ") + nom + ("" if c else "   %s" % (detail,)))


bilan = open(PILE + "/scripts/bilan-media.sh", encoding="utf-8").read()
corps = bilan[bilan.find("check_corbeille_radarr() {"):]
corps = corps[:corps.find("\n}\n")]
verifier("bilan-media.sh : plus d'alerte « reste <= 3 » à chaque passage", "reste <= 3" not in corps, "ancienne règle encore là")
verifier("bilan-media.sh : la décision passe par scripts/corbeille_alerte.py (état corbeille-radarr.json, --simuler transmis)",
         "corbeille_alerte.py" in corps and "corbeille-radarr.json" in corps and "--simuler" in corps)
r = subprocess.run(["bash", "-n", PILE + "/scripts/bilan-media.sh"], capture_output=True)
verifier("bilan-media.sh : bash -n", r.returncode == 0, r.stderr[:200])

chemin = PILE + "/scripts/corbeille_alerte.py"
if not os.path.exists(chemin):
    verifier("scripts/corbeille_alerte.py présent", False)
    print("corbeille-alerte : %d ok, %d KO" % (ok, ko))
    sys.exit(1)
sp = importlib.util.spec_from_file_location("corbeille_alerte", chemin)
C = importlib.util.module_from_spec(sp)
sp.loader.exec_module(C)
J = 86400
T0 = int(time.mktime((2026, 12, 28, 9, 0, 0, 0, 0, -1)))


def simuler(jours_sim, purge_marche=True, arrivees=True, depart_etat=None):
    """Un fichier arrive chaque jour ; Radarr purge (si purge_marche) ce qui a 7 j. -> liste (jour, alertes)."""
    fichiers, etat, res = {}, depart_etat, []
    for k in range(-10, 0):                      # corbeille déjà pleine sur 10 jours (passé)
        fichiers["/c/f%d.mkv" % k] = [T0 + k * J + 3600, 5 * 2 ** 30]
    for jour in range(jours_sim):
        t = T0 + jour * J
        if purge_marche:
            fichiers = {p: v for p, v in fichiers.items() if v[0] + 7 * J > t}
        if arrivees:
            fichiers["/c/n%d.mkv" % jour] = [t - 3 * 3600, 4 * 2 ** 30]
        _, alertes, etat = C.decider(dict(fichiers), etat, 7, t, "/c")
        etat = json.loads(json.dumps(etat))   # comme sur disque
        res.append((jour, alertes))
    return res


# 1. Corbeille à 7 j qui tourne normalement, premier passage sans état : avant, 21 alertes sur 21 jours
r = simuler(21)
envois = [j for j, a in r if a]
verifier("7 j, purge normale, 21 jours : au plus 3 récapitulatifs (un par semaine), jamais deux à moins de 7 jours",
         len(envois) <= 3 and all(b - a >= 7 for a, b in zip(envois, envois[1:])), envois)
verifier("premier passage sans état : pas d'alerte le jour même (l'ancienne vient de partir), récapitulatif au 7e jour",
         envois[:1] == [7], envois)
txt = " ".join(a for _, al in r for a in al)
verifier("le récapitulatif dit le nombre de fichiers purgés (chiffre, taille) et renvoie au plan",
         re.search(r"\d+ fichier\(s\) purge\(s\) depuis le \d\d/\d\d \(\d", txt) is not None and "REMPLACEMENT-VF" in txt, txt[:300])
verifier("aucune alerte « purge en echec » quand Radarr purge à l'heure", "echec" not in txt)

# 2. Purge en échec : alerte à chaque passage, même si le récapitulatif vient de partir
r = simuler(6, purge_marche=False, depart_etat={"vus": {}, "dernier_recap": T0, "purges_n": 0, "purges_o": 0})
echecs = [j for j, a in r if any("purge en echec" in x for x in a)]
verifier("purge en échec (fichiers au-delà de 7 + 2 j) : alerte à chaque passage", echecs == list(range(6)), echecs)

# 3. Rien de notable : corbeille vide, rien de purgé -> aucune alerte, même au bout de 3 semaines
etat = {"vus": {}, "dernier_recap": T0 - 30 * J, "purges_n": 0, "purges_o": 0}
lignes, alertes, etat2 = C.decider({}, etat, 7, T0, "/c")
verifier("corbeille vide, rien purgé, dernier récapitulatif il y a 30 j : aucune alerte, ligne « vide »", not alertes and "vide" in lignes[0], (lignes, alertes))
# fichiers récents (purge dans plus de 3 j) et rien de purgé : pas notable
lignes, alertes, _ = C.decider({"/c/a.mkv": [T0 - J, 2 ** 31]}, etat, 7, T0, "/c")
verifier("un seul fichier d'hier, rien purgé : aucune alerte", not alertes, alertes)
# un fichier restauré à la main (sorti avant l'heure de purge) n'est pas compté comme purgé
lignes, alertes, e3 = C.decider({}, {"vus": {"/c/r.mkv": [T0 - 2 * J, 2 ** 31]}, "dernier_recap": T0 - 30 * J}, 7, T0, "/c")
verifier("fichier sorti avant l'heure (remis en place) : ni compté purgé, ni alerte", e3["purges_n"] == 0 and not alertes, (e3, alertes))
# fichier purgé à l'heure : compté, récapitulatif si le dernier date de plus de 7 j
lignes, alertes, e4 = C.decider({}, {"vus": {"/c/p.mkv": [T0 - 8 * J, 3 * 2 ** 30]}, "dernier_recap": T0 - 8 * J}, 7, T0, "/c")
verifier("fichier purgé à l'heure, dernier récapitulatif il y a 8 j : un récapitulatif, compteurs remis à zéro",
         len(alertes) == 1 and "1 fichier(s) purge(s)" in alertes[0] and e4["purges_n"] == 0 and e4["dernier_recap"] == T0, (alertes, e4))
lignes, alertes, e5 = C.decider({}, {"vus": {"/c/p.mkv": [T0 - 8 * J, 3 * 2 ** 30]}, "dernier_recap": T0 - 2 * J}, 7, T0, "/c")
verifier("fichier purgé, dernier récapitulatif il y a 2 j : pas d'alerte, purge retenue pour le prochain récapitulatif",
         not alertes and e5["purges_n"] == 1 and any("purge(s)" in l for l in lignes), (alertes, e5, lignes))

# 4. Ligne de commande : sortie LIGNE/ALERTE, --simuler n'écrit pas l'état, sinon état 600
with tempfile.TemporaryDirectory() as d:
    c = os.path.join(d, "radarr"); os.makedirs(c)
    f = os.path.join(c, "vieux.mkv")
    with open(f, "wb") as fh:
        fh.truncate(2 * 2 ** 20)
    os.utime(f, (time.time() - 12 * J, time.time() - 12 * J))
    e = os.path.join(d, "etat.json")
    p = subprocess.run([sys.executable, "-I", chemin, c, "7", e, "--simuler"], capture_output=True, text=True)
    verifier("--simuler : « purge en echec » annoncée, état non écrit", p.returncode == 0 and "ALERTE\tCorbeille Radarr : purge en echec" in p.stdout
             and not os.path.exists(e), (p.returncode, p.stdout, p.stderr))
    p = subprocess.run([sys.executable, "-I", chemin, c, "7", e], capture_output=True, text=True)
    verifier("sans --simuler : état écrit en 600, chemins des fichiers relevés", p.returncode == 0 and os.path.exists(e)
             and oct(os.stat(e).st_mode & 0o777) == "0o600" and f in json.load(open(e))["vus"], (p.returncode, p.stderr))
    p = subprocess.run([sys.executable, "-I", chemin, c, "x", e], capture_output=True, text=True)
    verifier("durée illisible : code 2, rien d'écrit sur la sortie", p.returncode == 2 and not p.stdout, p.returncode)

print("corbeille-alerte : %d ok, %d KO" % (ok, ko))
sys.exit(1 if ko else 0)
