#!/usr/bin/env python3
"""Essais de scripts/mes-disques-box.py sur une fausse box (dossier temporaire, vrai shell, faux Kodi). Aucun accès à la vraie box.
usage : python3 -I scripts/tests/mes-disques-pose-test.py"""
import contextlib, importlib.util, io, json, os, subprocess, sys, tempfile
R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")); sys.dont_write_bytecode = True
sp = importlib.util.spec_from_file_location("pose", R + "/scripts/mes-disques-box.py"); P = importlib.util.module_from_spec(sp); sp.loader.exec_module(P)
B = P.B; B.time.sleep = lambda s: None
n = 0


def ok(c, m):
    global n
    n += 1
    if not c:
        sys.exit("ÉCHEC : " + str(m))


with tempfile.TemporaryDirectory(prefix="disques-pose-") as T:
    B.AD, B.UD, B.BOX, B.ST, B.VERROU = T + "/box/addons", T + "/box/userdata", T + "/box/copie-%s", T + "/st/%s", T + "/VERROU"
    os.makedirs(B.AD + "/autre"); open(B.AD + "/autre/x.py", "w").write("x"); os.makedirs(T + "/st")
    MENU = [{"label": "Favoris", "path": "ActivateWindow(1160)"}, {"label": "Redémarrer l'interface", "path": "RunPlugin(plugin://plugin.video.mes.demandes/?action=redemarrer)"}]
    F = {p: P.NOEUD % (B.UD, p) for p in ("home", "enfants")}
    for f in F.values():
        os.makedirs(os.path.dirname(f)); open(f, "w").write(json.dumps(MENU, indent=4) + "\n")
    S = type("S", (), dict(joueurs=[], repos=True, ecran=True, casse=None, h=0, rpc=[], skin=0, sourd=False, gen=0))
    P.GENERES = T + "/genere-*.xml"                # menu affiché, hors de box/ : SkinVariables le refait à partir du nœud

    def generer():
        S.gen += 1; g = T + "/genere-home.xml"; open(g, "w").write("\n".join(x["path"] for x in json.load(open(F["home"])))); os.utime(g, (S.gen, S.gen))
    generer()

    def rssh(cmd, entree=None):
        if "os-release" in cmd: return b'NAME="CoreELEC"\nID="coreelec"\n'
        if cmd.startswith("kodi-send"):
            S.skin += "ReloadSkin" in cmd
            if "action=buildtemplate" in cmd and not S.sourd: generer()
            return b""
        if S.casse and S.casse in cmd and "claude-new" in cmd: S.casse = None; raise SystemExit("coupure simulée")
        r = subprocess.run(["sh", "-c", cmd], input=entree or b"", capture_output=True); ok(r.returncode == 0, "%s %s" % (cmd, r.stderr)); return r.stdout

    def rpc(m, p=None):
        S.rpc.append((m, p))
        if m == "Player.GetActivePlayers": return S.joueurs
        if m == "XBMC.GetInfoBooleans": return {"System.IdleTime(120)": S.repos}
        return {"addon": {"version": "x", "enabled": True}} if m.endswith("Details") else "OK"
    B.rssh, B.rpc, P.au_repos = rssh, rpc, lambda: S.ecran

    def etat(): return {os.path.relpath(os.path.join(d, f), T + "/box"): open(os.path.join(d, f), "rb").read() for d, _, fs in os.walk(T + "/box") for f in fs if "copie-" not in d}

    def go(*a):
        S.h += 1; B.time.strftime = lambda *x: "20261228-%06d" % S.h; s = io.StringIO()
        with contextlib.redirect_stdout(s):
            try: c = P.main(list(a))
            except SystemExit as e: c = str(e)
        return c, s.getvalue()
    def menu(p): return [x["path"] for x in json.load(open(F[p]))]
    avant = etat(); EJ = P.ENTREE["path"]
    ok(go("--simuler")[0] == 0 and etat() == avant and go("--verifier")[0] == 1, "simulation sans écriture")
    for a in ((), ("--retour",), ("--simuler", "--sans-menu"), ("--appliquer", "x")): ok(go(*a)[0] == 2, "arguments %s" % (a,))
    S.joueurs = [1]; ok("lecture" in go("--appliquer")[0] and etat() == avant, "lecture : refus"); S.joueurs = []
    S.repos = False; ok("télécommande" in go("--appliquer")[0] and etat() == avant, "quelqu'un navigue : refus"); S.repos = True
    open(B.VERROU, "w").write("autre"); ok("KODI-VERROU" in go("--appliquer")[0] and open(B.VERROU).read() == "autre" and etat() == avant, "verrou d'un autre : respecté"); os.remove(B.VERROU)
    ok("--appliquer d'abord" in go("--menu")[0] and etat() == avant, "jamais l'entrée sans l'add-on")
    S.casse = "main.py"; ok(go("--appliquer")[0] == 1 and etat() == avant and not os.path.exists(B.VERROU), "coupure : tout est remis")
    c, s = go("--appliquer", "--sans-menu"); ts = s.split("--retour ")[1].split()[0]; ok(c == 0 and menu("home") == [x["path"] for x in MENU], "add-on seul"); go("--retour", ts); ok(etat() == avant, "retour de l'add-on seul")
    S.skin = 0; c, s = go("--appliquer"); ts = s.split("--retour ")[1].split()[0]
    ok(c == 0 and menu("home") == [MENU[0]["path"], EJ, MENU[1]["path"]] and S.skin == 1 and go("--verifier")[0] == 0, "pose : entrée avant Redémarrer, skin rechargé")
    ok(EJ in open(T + "/genere-home.xml").read(), "pose : entrée dans le menu affiché")
    ok(EJ not in menu("enfants") and etat()["userdata" + F["enfants"].split("userdata")[1]] == avant["userdata" + F["enfants"].split("userdata")[1]], "profil enfants : menu intact")
    e = etat(); go("--appliquer"); go("--menu"); ok(etat() == e and menu("home").count(EJ) == 1, "rejouer ne double rien")
    ok(go("--retour", ts)[0] == 0 and etat() == avant and not os.path.exists(B.VERROU), "retour à l'octet près")
    ok(EJ not in open(T + "/genere-home.xml").read(), "retour : entrée partie du menu affiché")
    # 28/12 : nœud écrit, menu jamais reconstruit, et le contrôle disait « conforme »
    S.skin, S.sourd = 0, True; c, s = go("--appliquer"); ts = s.split("--retour ")[1].split()[0]
    ok(c == 0 and S.skin == 0 and "NON reconstruit" in s and "skin rechargé" not in s, "SkinVariables muet : dit, pas de faux succès")
    c, s = go("--verifier"); ok(c == 1 and "absente du menu affiché" in s, "contrôle : entrée écrite mais pas affichée = écart")
    S.sourd = False; go("--menu"); ok(S.skin == 1 and go("--verifier")[0] == 0, "--menu rattrape")
    go("--retour", ts); ok(etat() == avant, "retour après rattrapage")
    S.skin, S.ecran = 0, False; c, s = go("--appliquer"); ts = s.split("--retour ")[1].split()[0]; ok(c == 0 and S.skin == 0 and "--menu" in s, "écran utilisé : skin non rechargé, commande donnée"); S.ecran = True
    m = json.load(open(F["home"])); m.append({"label": "Ajout", "path": "Autre()"}); json.dump(m, open(F["home"], "w")); go("--retour", ts)
    ok(menu("home") == [x["path"] for x in MENU] + ["Autre()"], "menu changé depuis : seule notre entrée part")
    open(F["home"], "w").write('{"a": 1}'); e = etat(); ok("inattendue" in go("--appliquer")[0] and etat() == e, "menu d'une forme inconnue : rien écrit")
    open(F["home"], "w").write(json.dumps(MENU)); json.dump([P.ENTREE] + MENU, open(F["enfants"], "w")); ok("profil enfants" in go("--verifier")[1], "entrée dans le profil enfants : signalée")
print("mes-disques-pose : %d contrôles, tout passe" % n)
