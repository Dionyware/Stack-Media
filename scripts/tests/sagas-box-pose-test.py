#!/usr/bin/env python3
"""Essais de scripts/sagas-box.py sur une fausse box (dossier temporaire, vrai shell, faux Kodi). Aucun accès à la vraie box ni au service.
usage : python3 -I scripts/tests/sagas-box-pose-test.py"""
import contextlib, hashlib, importlib.util, io, os, subprocess, sys, tempfile
R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")); sys.dont_write_bytecode = True
sp = importlib.util.spec_from_file_location("pose", R + "/scripts/sagas-box.py"); P = importlib.util.module_from_spec(sp); sp.loader.exec_module(P)
P.time.sleep = lambda s: None
n = 0


def ok(c, m):
    global n
    n += 1
    if not c:
        sys.exit("ÉCHEC : " + m)


with tempfile.TemporaryDirectory(prefix="sagas-pose-") as T:
    A, U = T + "/box/addons", T + "/box/userdata"
    os.makedirs(A + "/" + P.DE); open(A + "/" + P.DE + "/service.py", "w").write("x"); os.makedirs(T + "/st")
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
    git = {}
    for f in P.ANCIENS:          # la 1.7.4 : contenus inventés, sommes déclarées connues
        git[f] = ("# ancien %s\n" % f).encode(); open(A + "/" + f, "wb").write(git[f])
    P.ANCIENS = {f: (P.somme(c),) for f, c in git.items()}
    P.rssh, P.rpc, P.route_prete = rssh, rpc, lambda: S.route

    def etat(): return {os.path.relpath(os.path.join(d, f), T + "/box"): hashlib.sha256(open(os.path.join(d, f), "rb").read()).hexdigest() for d, _, fs in os.walk(T + "/box") for f in fs if "copie-" not in d}

    def go(*a):
        S.h += 1; P.time.strftime = lambda *x: "20261228-%06d" % S.h
        s = io.StringIO()
        with contextlib.redirect_stdout(s):
            try: c = P.main(list(a))
            except SystemExit as e: c = str(e)
        return c, s.getvalue()
    avant, f = etat(), A + "/" + P.DE + "/main.py"
    c, s = go("--simuler"); ok(c == 0 and s.count("nouveau ") == 1 and s.count("modifié ") == 4 and "répond" in s and etat() == avant and not os.listdir(T + "/st"), "simulation sans écriture : %s %s" % (c, s))
    ok(go("--verifier")[0] == 1, "vérifier : pas encore posé")
    S.route = "route absente"; ok("route absente" in go("--simuler")[1] and "route" in go("--appliquer")[0] and etat() == avant, "route absente : refus"); S.route = ""
    S.joueurs = [{"playerid": 1}]; ok("lecture en cours" in go("--appliquer")[0] and etat() == avant, "refus pendant une lecture"); S.joueurs = []
    S.repos = False; ok("télécommande" in go("--appliquer")[0] and etat() == avant, "refus si quelqu'un navigue"); S.repos = True
    S.vrai_os = False; ok("CoreELEC" in go("--appliquer")[0], "refus hors CoreELEC"); S.vrai_os = True
    open(P.VERROU, "w").close(); ok("KODI-VERROU" in go("--appliquer")[0] and os.path.exists(P.VERROU) and etat() == avant, "verrou respecté"); os.remove(P.VERROU)
    v = open(f, "rb").read(); open(f, "wb").write(b"autre session"); e = etat(); c, s = go("--appliquer")
    ok(c == 1 and "AILLEURS" in s and etat() == e, "fichier modifié ailleurs : rien écrit"); open(f, "wb").write(v)
    S.casse = "vitrine.py"; c, s = go("--appliquer"); ok(c == 1 and "remise en place" in s and etat() == avant and not os.path.exists(P.VERROU), "coupure : tout revient : %s" % s)
    S.bascules.clear(); c, s = go("--appliquer"); ts = s.split("--retour ")[1].strip(); K = P.kit(); ap = etat()
    ok(c == 0 and set(ap) - set(avant) == {"addons/" + P.DE + "/mes_sagas.py"} and all(ap["addons/" + x] == P.somme(K[x]) for x in K) and ap["addons/" + P.DE + "/service.py"] == avant["addons/" + P.DE + "/service.py"]
       and S.bascules == [False, True] and not os.path.exists(P.VERROU), "pose")
    ok(go("--verifier")[0] == 0 and "déjà posé" in go("--appliquer")[1], "relancer ne refait rien")
    for d in (U + "/addon_data/", U + "/profiles/home/addon_data/"):
        os.makedirs(d + P.DE + "/collections")
        for x in ("collections/sagas-tv.json", "collections/bib-tmdb2.json", "settings.xml"): open(d + P.DE + "/" + x, "w").write("{}")
    ok(go("--retour", ts)[0] == 0, "retour"); e = etat()
    ok({k: v for k, v in e.items() if k.startswith("addons/")} == avant and not any("sagas-" in k for k in e) and sum(k.startswith("userdata/") for k in e) == 4 and S.bascules[-1] is True, "retour à l'octet, réponses gardées retirées, réglages intacts")
    ok("introuvable" in go("--retour", "20000101-000000")[0] and go()[0] == 2 and go("--retour")[0] == 2, "arguments contrôlés")
print("sagas-box-pose : %d contrôles, tout passe" % n)
