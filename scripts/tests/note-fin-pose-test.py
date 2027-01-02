#!/usr/bin/env python3
"""Essais de scripts/note-fin-box.py sur une fausse box (dossier temporaire, vrai shell, faux Kodi). Aucun accès à la vraie box.
usage : python3 -I scripts/tests/note-fin-pose-test.py   (code 0 = tout passe ; demande le dépôt git pour la version d'avant)"""
import contextlib, hashlib, importlib.util, io, os, subprocess, sys, tempfile
R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")); sys.dont_write_bytecode = True
sp = importlib.util.spec_from_file_location("pose", R + "/scripts/note-fin-box.py"); P = importlib.util.module_from_spec(sp); sp.loader.exec_module(P)
P.time.sleep = lambda s: None
n = 0
def ok(c, m):
    global n
    n += 1
    if not c: sys.exit("ÉCHEC : " + m)
with tempfile.TemporaryDirectory(prefix="note-pose-") as T:
    B = T + "/box"; A = B + "/addons"; os.makedirs(A); os.makedirs(T + "/st")
    tar = subprocess.run(["git", "-C", R, "archive", "8624398:plan/am6b/kit", P.SA], capture_output=True, check=True).stdout
    subprocess.run(["tar", "-C", A, "-xf", "-"], input=tar, check=True)
    P.AD, P.BOX, P.ST, P.VERROU = A, B + "/copie-%s", T + "/st/%s", T + "/VERROU"
    S = type("S", (), dict(joueurs=[], repos=True, casse=None, vrai_os=True, bascules=[]))
    def rssh(cmd, entree=None):
        if "os-release" in cmd: return b'NAME="CoreELEC"\nID="coreelec"\n' if S.vrai_os else b'NAME="Ubuntu"\nID=ubuntu\n'
        if cmd.startswith("kodi-send"): return b""
        if S.casse and S.casse in cmd and "claude-new" in cmd: S.casse = None; raise SystemExit("coupure simulée")
        r = subprocess.run(["sh", "-c", cmd], input=entree or b"", capture_output=True); ok(r.returncode == 0, "commande : %s %s" % (cmd, r.stderr)); return r.stdout
    def rpc(m, p=None):
        if m == "Player.GetActivePlayers": return S.joueurs
        if m == "XBMC.GetInfoBooleans": return {"System.IdleTime(120)": S.repos}
        if m == "Addons.SetAddonEnabled": S.bascules.append((p["addonid"], p["enabled"])); return "OK"
        return {"addon": {"version": "x", "enabled": True}}
    P.rssh, P.rpc = rssh, rpc
    def etat(): return {os.path.relpath(os.path.join(d, f), A): hashlib.sha256(open(os.path.join(d, f), "rb").read()).hexdigest() for d, _, fs in os.walk(A) for f in fs}
    def go(*a):
        s = io.StringIO()
        with contextlib.redirect_stdout(s):
            try: c = P.main(list(a))
            except SystemExit as e: c = str(e)
        return c, s.getvalue()
    avant = etat()
    c, s = go("--simuler"); ok(c == 0 and "AILLEURS" not in s and "nouveau" in s and etat() == avant and not os.listdir(T + "/st"), "simulation sans écriture : %s %s" % (c, s))
    ok(go("--verifier")[0] == 1, "vérifier : pas encore posé")
    S.joueurs = [{"playerid": 1}]; ok("lecture en cours" in go("--appliquer")[0] and etat() == avant, "refus pendant une lecture"); S.joueurs = None
    ok("lecture en cours" in go("--appliquer")[0], "lecteur illisible : refus"); S.joueurs = []
    S.repos = False; ok("télécommande" in go("--appliquer")[0] and etat() == avant, "refus si quelqu'un navigue"); S.repos = True
    S.vrai_os = False; ok("CoreELEC" in go("--appliquer")[0], "refus hors CoreELEC"); S.vrai_os = True
    open(P.VERROU, "w").close(); ok("KODI-VERROU" in go("--appliquer")[0] and os.path.exists(P.VERROU) and etat() == avant, "verrou respecté"); os.remove(P.VERROU)
    f = A + "/" + P.SA + "/main.py"; vieux = open(f, "rb").read(); open(f, "ab").write(b"# ailleurs\n"); e = etat()
    ok(go("--appliquer")[0] == 1 and etat() == e, "fichier modifié ailleurs : rien écrit"); open(f, "wb").write(vieux)
    S.casse = "note_fin.py"; c, s = go("--appliquer"); ok(c == 1 and "remise en place" in s and etat() == avant and not os.path.exists(P.VERROU), "coupure en pleine pose : état d'avant remis")
    for d in os.listdir(T + "/st"): subprocess.run(["rm", "-r", T + "/st/" + d])
    S.bascules.clear(); c, s = go("--appliquer"); K = P.kit(); ap = etat()
    ok(c == 0 and all(ap[x] == P.somme(K[x]) for x in K) and all(ap[x] == avant[x] for x in avant if x not in K), "pose : fichiers du kit, le reste intact")
    ok(S.bascules == [(P.SA, False), (P.SA, True)] and not os.path.exists(P.VERROU), "add-on rechargé, verrou levé")
    ok(go("--verifier")[0] == 0 and "déjà posé" in go("--appliquer")[1], "relancer ne refait rien")
    ts = os.listdir(T + "/st")[0]; c, s = go("--retour", ts); ok(c == 0 and etat() == avant, "retour : état d'avant exact")
    ok("introuvable" in go("--retour", "20000101-000000")[0] and go()[0] == 2 and go("--retour")[0] == 2, "arguments contrôlés")
print("note-fin-pose : %d contrôles, tout passe" % n)
