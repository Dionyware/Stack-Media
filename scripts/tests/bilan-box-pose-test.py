#!/usr/bin/env python3
"""Essais de scripts/bilan-box.py sur une fausse box (dossier temporaire, vrai shell, faux Kodi). Aucun accès à la vraie box ni au service.
usage : python3 -I scripts/tests/bilan-box-pose-test.py"""
import contextlib, hashlib, importlib.util, io, os, subprocess, sys, tempfile
R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")); sys.dont_write_bytecode = True
sp = importlib.util.spec_from_file_location("pose", R + "/scripts/bilan-box.py"); P = importlib.util.module_from_spec(sp); sp.loader.exec_module(P)
P.time.sleep = lambda s: None
n = 0


def ok(c, m):
    global n
    n += 1
    if not c:
        sys.exit("ÉCHEC : " + m)


with tempfile.TemporaryDirectory(prefix="bilan-pose-") as T:
    A, U = T + "/box/addons", T + "/box/userdata"
    os.makedirs(A + "/autre"); open(A + "/autre/x.py", "w").write("x"); os.makedirs(T + "/st")
    P.AD, P.UD, P.BOX, P.ST, P.VERROU = A, U, T + "/box/copie-%s", T + "/st/%s", T + "/VERROU"
    S = type("S", (), dict(joueurs=[], repos=True, casse=None, vrai_os=True, bascules=[], route="", actif=True, h=0))

    def rssh(cmd, entree=None):
        if "os-release" in cmd:
            return b'NAME="CoreELEC"\nID="coreelec"\n' if S.vrai_os else b'NAME="Ubuntu"\nID=ubuntu\n'
        if cmd.startswith("kodi-send"):
            return b""
        if S.casse and S.casse in cmd and "claude-new" in cmd:
            S.casse = None; raise SystemExit("coupure simulée")
        r = subprocess.run(["sh", "-c", cmd], input=entree or b"", capture_output=True); ok(r.returncode == 0, "commande : %s %s" % (cmd, r.stderr)); return r.stdout

    def rpc(m, p=None):
        if m == "Player.GetActivePlayers": return S.joueurs
        if m == "XBMC.GetInfoBooleans": return {"System.IdleTime(120)": S.repos}
        if m == "Addons.SetAddonEnabled": S.bascules.append(p["enabled"]); return "OK"
        return {"addon": {"version": "x", "enabled": S.actif}}
    P.rssh, P.rpc, P.route_prete = rssh, rpc, lambda: S.route

    def etat(): return {os.path.relpath(os.path.join(d, f), T + "/box"): hashlib.sha256(open(os.path.join(d, f), "rb").read()).hexdigest() for d, _, fs in os.walk(T + "/box") for f in fs if "copie-" not in d}

    def go(*a):
        S.h += 1; P.time.strftime = lambda *x: "20261228-%06d" % S.h
        s = io.StringIO()
        with contextlib.redirect_stdout(s):
            try: c = P.main(list(a))
            except SystemExit as e: c = str(e)
        return c, s.getvalue()
    avant, D = etat(), A + "/" + P.MB
    c, s = go("--simuler"); ok(c == 0 and s.count("nouveau") == 4 and "répond" in s and etat() == avant and not os.listdir(T + "/st"), "simulation sans écriture : %s %s" % (c, s))
    ok(go("--verifier")[0] == 1, "vérifier : pas encore posé")
    S.route = "route absente"; ok("route absente" in go("--simuler")[1] and "route" in go("--appliquer")[0] and etat() == avant, "route absente : refus"); S.route = ""
    S.joueurs = [{"playerid": 1}]; ok("lecture en cours" in go("--appliquer")[0] and etat() == avant, "refus pendant une lecture"); S.joueurs = []
    S.repos = False; ok("télécommande" in go("--appliquer")[0] and etat() == avant, "refus si quelqu'un navigue"); S.repos = True
    S.vrai_os = False; ok("CoreELEC" in go("--appliquer")[0], "refus hors CoreELEC"); S.vrai_os = True
    open(P.VERROU, "w").close(); ok("KODI-VERROU" in go("--appliquer")[0] and os.path.exists(P.VERROU) and etat() == avant, "verrou respecté"); os.remove(P.VERROU)
    S.casse = "main.py"; c, s = go("--appliquer"); ok(c == 1 and "remise en place" in s and etat() == avant and not os.path.exists(D) and not os.path.exists(P.VERROU), "coupure : plus rien")
    S.actif = False; ok(go("--appliquer")[0] == 1 and etat() == avant, "add-on resté désactivé : remise en place"); S.actif = True
    S.bascules.clear(); c, s = go("--appliquer"); ts = s.split("--retour ")[1].strip(); K = P.kit(); ap = etat()
    ok(c == 0 and set(ap) - set(avant) == {"addons/" + x for x in K} and all(ap["addons/" + x] == P.somme(K[x]) for x in K) and S.bascules[-1] is True and not os.path.exists(P.VERROU), "pose")
    ok(go("--verifier")[0] == 0 and "déjà posé" in go("--appliquer")[1], "relancer ne refait rien")
    # version suivante par-dessus : un fichier connu changé, un fichier nouveau
    f = P.MB + "/main.py"; vieux = b"# ancienne version\n"; open(A + "/" + f, "wb").write(vieux); e = etat()
    ok(go("--appliquer")[0] == 1 and etat() == e, "fichier modifié ailleurs : rien écrit")
    P.ANCIENS = {f: (P.somme(vieux),)}; os.remove(D + "/icon.png"); e = etat()
    c, s = go("--appliquer"); ts2 = s.split("--retour ")[1].strip(); ok(c == 0 and etat() == ap, "mise à jour")
    ok(go("--retour", ts2)[0] == 0 and etat() == e, "retour à la version d'avant")
    open(A + "/" + f, "wb").write(K[f]); e = etat(); c, s = go("--appliquer"); ts3 = s.split("--retour ")[1].strip()
    ok(c == 0 and go("--retour", ts3)[0] == 0 and etat() == e, "seul un fichier manquait : le retour ne retire que lui")
    for d in (U + "/addon_data/", U + "/profiles/home/addon_data/"):
        os.makedirs(d + P.MB); open(d + P.MB + "/profil-parent.json", "w").write("{}"); os.makedirs(d + "autre"); open(d + "autre/a", "w").write("a")
    ok(go("--retour", ts)[0] == 0 and not os.path.exists(D) and set(etat()) - set(avant) == {"userdata/addon_data/autre/a", "userdata/profiles/home/addon_data/autre/a"} and S.bascules[-1] is False,
       "retour de la première pose : add-on et données gardées retirés, rien d'autre")
    ok("introuvable" in go("--retour", "20000101-000000")[0] and go()[0] == 2 and go("--retour")[0] == 2, "arguments contrôlés")
print("bilan-box-pose : %d contrôles, tout passe" % n)
