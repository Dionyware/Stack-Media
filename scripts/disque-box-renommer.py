#!/usr/bin/env python3
"""Donner son nom à un disque DÉJÀ dans la bibliothèque de la box (disques-noms-20261230) : « Nouveau nom » -> BOX-01, sans rien perdre dans Kodi.
usage : disque-box-renommer.py [--simuler]                 LECTURE SEULE (défaut) : contrôles, colonnes et fichiers qui changeraient, comptes
        disque-box-renommer.py --appliquer                 l'opération entière, d'un bloc, Kodi arrêté (2 à 5 minutes)
        disque-box-renommer.py --verifier                  code 0 si le disque, la base et les fichiers portent le nouveau nom partout
        disque-box-renommer.py --retour AAAAMMJJ-HHMMSS    même travail à l'envers, sur la base ACTUELLE : ce qui a été vu depuis est gardé
        … --retour TS --copie-exacte                       secours (base abîmée) : base et fichiers tels qu'à la copie, ce qui a été vu depuis est perdu
options : --ancien "Nouveau nom"   --nom BOX-01   --rangement LISTE.json ([["avant", "après"], …], chemins relatifs au disque ; fichiers seulement)
Sur la box : étiquette du volume (démonté, UUID relu), base vidéo (une transaction, répétée d'abord sur une copie), sources.xml et favourites.xml des
profils maître et home, disques.json, etat.json. Copies datées avant toute écriture (box, puis station). Le travail est dans
plan/am6b/kit/usb-bibliotheque/renommer_box.py. Gardes : CoreELEC, kit usb-bibliotheque posé (version qui protège un disque renommé), pas entre 02:30 et 04:45, aucune lecture (Kodi muet = occupé), personne à la télécommande depuis 2 min, KODI-VERROU.
AVANT --appliquer : vérification du disque sous Windows (found.000), et accord du propriétaire. Fiche : plan/am6b/DISQUES-NOMS.md."""
import argparse, importlib.util, io, json, os, re, subprocess, sys, tarfile, time
ICI = os.path.dirname(os.path.abspath(__file__)); sys.dont_write_bytecode = True
_s = importlib.util.spec_from_file_location("bilan_box", ICI + "/bilan-box.py"); B = importlib.util.module_from_spec(_s); _s.loader.exec_module(B)
KIT = os.path.join(os.path.dirname(ICI), "plan", "am6b", "kit", "usb-bibliotheque")
RSSH, BOX, ST = B.RSSH, "/storage/backup-claude-%s-disque-nom", B.PILE + "/sauvegardes/disque-box/%s"
DELAI, REPRISE = 1200, 600


class Coupee(Exception):
    """La liaison avec la box est tombée : l'opération, elle, continue là-bas."""


def rssh(cmd, entree=b"", delai=120):
    """-> (code, sortie) ; Coupee si ssh lui-même a échoué (255) ou n'a pas fini."""
    try:
        r = subprocess.run([RSSH, cmd], input=entree, capture_output=True, timeout=delai)
    except subprocess.TimeoutExpired:
        raise Coupee("pas de réponse en %d s" % delai)
    if r.returncode == 255:
        raise Coupee(r.stderr.decode("utf-8", "replace").strip()[-200:])
    return r.returncode, r.stdout


def heure():
    return time.strftime("%H:%M")


def creneau():
    """Entre 02:30 et 04:45, les travaux de nuit occupent la box et la station."""
    if "02:30" <= heure() <= "04:45":
        raise SystemExit("il est %s : --appliquer et --retour sont refusés entre 02:30 et 04:45 (travaux de nuit), rien fait" % heure())


class Verrou(B.Verrou):
    def __enter__(self):
        super().__enter__()
        with open(B.VERROU, "w") as f:
            f.write("disque-box-renommer pid %d %s\n" % (os.getpid(), time.strftime("%F %T")))


def deposer(d):
    """Pose les deux fichiers du travail dans le dossier de l'opération (sous /storage, jamais sur le disque)."""
    t = io.BytesIO()
    with tarfile.open(fileobj=t, mode="w") as a:
        for f in ("etiquette.py", "renommer_box.py"):
            a.add(KIT + "/" + f, f)
    c, _ = rssh("umask 077 && mkdir -p %s && cd %s && tar xf -" % (d, d), t.getvalue())
    if c:
        raise SystemExit("dépôt impossible sur la box : arrêt, rien n'est fait")


def lancer(d, mode, P):
    """-> bilan de renommer_box.py. Liaison coupée pendant l'opération : attend sa fin, écrite dans bilan.json."""
    try:
        _, s = rssh("python3 -I %s/renommer_box.py %s" % (d, mode), json.dumps(P).encode(), DELAI)
    except Coupee as e:
        if mode in ("simuler", "verifier"):
            raise SystemExit("box injoignable : %s" % e)
        print("liaison coupée (%s) : l'opération continue sur la box, attente de son bilan" % e, flush=True)
        fin = time.monotonic() + REPRISE
        while time.monotonic() < fin:
            try:
                c, s = rssh("cat %s/bilan.json" % d, delai=30)
                if not c:
                    return json.loads(s)
            except (Coupee, ValueError):
                pass
            time.sleep(5)
        raise SystemExit("AUCUN BILAN de la box. Box rallumée et Kodi à l'accueil, disque laissé branché : %s --retour %s (journal : %s/sortie.log)" % (os.path.abspath(__file__), re.search(r"\d{8}-\d{6}", d).group(), d))
    l = s.decode("utf-8", "replace").splitlines()
    for x in l:
        if not x.startswith("BILAN "):
            print("  " + x)
    b = [x for x in l if x.startswith("BILAN ")]
    if not b:
        raise SystemExit("réponse de la box illisible ; journal : %s/sortie.log" % d)
    return json.loads(b[-1][6:])


def montrer(r):
    for k in ("erreur", "point", "peripherique", "systeme", "occupe_par", "colonnes", "fichiers", "deplaces", "compagnons_non_cites", "ecarts", "autres_fichiers_non_modifies"):
        if r.get(k):
            print("%-29s %s" % (k.replace("_", " "), ", ".join("%s (%d)" % x for x in r[k].items()) if isinstance(r[k], dict) else ", ".join(r[k]) if isinstance(r[k], list) else r[k]))
    for k in ("comptes", "avant", "apres"):
        if r.get(k):
            print("%-29s %s" % (k, ", ".join("%s %d" % (a.replace("_", " "), b) for a, b in r[k].items())))


def rapatrier(d, ts):
    s = ST % ts
    c, t = rssh("cd %s && tar cf - avant journal.json sortie.log" % d, delai=600)
    if c or not t:
        print("ATTENTION : copies restées sur la box seulement (%s)" % d); return
    os.makedirs(s, mode=0o700, exist_ok=True)
    with open(s + "/copies.tar", "wb") as f:
        f.write(t)
    print("copies : %s (box) et %s/copies.tar (station)" % (d, s))


def main(argv):
    p = argparse.ArgumentParser(usage=__doc__.split("usage : ")[1])
    g = p.add_mutually_exclusive_group()
    g.add_argument("--simuler", action="store_true"); g.add_argument("--appliquer", action="store_true"); g.add_argument("--verifier", action="store_true"); g.add_argument("--retour", metavar="TS")
    p.add_argument("--copie-exacte", action="store_true"); p.add_argument("--ancien", default="Nouveau nom"); p.add_argument("--nom", default="BOX-01"); p.add_argument("--rangement")
    a = p.parse_args(argv)
    if a.copie_exacte and not a.retour or a.rangement and (a.retour or a.verifier):
        p.error("--copie-exacte va avec --retour ; --rangement avec --simuler ou --appliquer")
    if a.retour and not re.fullmatch(r"\d{8}-\d{6}", a.retour):
        p.error("horodatage attendu : AAAAMMJJ-HHMMSS")
    if a.appliquer or a.retour:
        creneau()
    P = {"ancien": a.ancien, "neuf": a.nom, "moves": []}
    if a.rangement:
        with open(a.rangement, encoding="utf-8") as f:
            P["moves"] = json.load(f)
    try:
        if b'\nID="coreelec"' not in b"\n" + rssh("cat /etc/os-release")[1]:     # NAME change selon la version (Eclipse), pas ID
            raise SystemExit("la cible n'est pas la box CoreELEC : arrêt")
        ts = time.strftime("%Y%m%d-%H%M%S")
        d = BOX % ts
        if not (a.appliquer or a.retour):
            tmp = "/tmp/disque-nom-%s" % ts            # simulation et contrôle : rien sur /storage ni sur le disque
            deposer(tmp)
            try:
                r = lancer(tmp, "verifier" if a.verifier else "simuler", P)
            finally:
                rssh("rm -rf " + tmp)
            montrer(r)
            print("conforme" if a.verifier and r["ok"] else "simulation : rien n'est écrit" if r["ok"] else "NON conforme" if a.verifier else "REFUS : rien n'est écrit")
            return 0 if r["ok"] else 1
        if a.retour:
            P = {"dossier_copie": BOX % a.retour}
            if rssh("test -f %s/journal.json" % P["dossier_copie"])[0]:
                raise SystemExit("copie introuvable sur la box : " + P["dossier_copie"])
        try:
            B.libre()
        except SystemExit:
            raise
        except Exception as e:
            raise SystemExit("Kodi ne répond pas (%s) : traité comme occupé, rien fait" % type(e).__name__)
        with Verrou():
            deposer(d)
            r = lancer(d, "copie" if a.copie_exacte else "retour" if a.retour else "appliquer", P)
            montrer(r)
            if not a.copie_exacte and r.get("sauvegarde"):
                rapatrier(d, ts)
    except Coupee as e:
        raise SystemExit("box injoignable : %s" % e)
    if not r["ok"]:
        print("ÉCHEC : voir « erreur » ci-dessus ; détail sur la box : %s/sortie.log" % d); return 1
    print("retour fait" if a.retour else "fait. Retour : %s --retour %s" % (os.path.abspath(__file__), ts))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
