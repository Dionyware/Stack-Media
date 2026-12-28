#!/usr/bin/env python3
"""Essais HERMÉTIQUES de l'option « fond noir pur » d'AF3 (lumiere-20261227) : jamais la vraie box, jamais le vrai verrou, aucun réseau.
1. patch-fond-noir.py sur un extrait à la façon d'AF3 3.7 (rien à faire) et 3.8 (condition ajoutée, retour à l'octet près, ancres douteuses refusées),
   avec évaluation de la condition obtenue. AF3_ESSAIS (dossiers de skins séparés par « : ») : mêmes essais sur de vrais fichiers.
2. reglages-fond-noir.py contre une fausse pile (faux lib_commun, faux SSH, faux écran au repos).
usage : python3 -I fond-noir-test.py"""
import json, os, shutil, subprocess, sys, tempfile
ICI = os.path.dirname(os.path.abspath(__file__)); PILE = os.path.abspath(ICI + "/../..")
KIT = PILE + "/plan/am6b/kit"; PATCH = KIT + "/af3-patchs/patch-fond-noir.py"
OK = KO = 0


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:500] if detail and not cond else ""))


T = tempfile.mkdtemp(prefix="fond-noir-essai-")
F = T + "/Includes_Background.xml"


def lire(p=F): return open(p, "rb").read()
def patch(mode, f=F):
    r = subprocess.run([sys.executable, "-I", PATCH, mode, f], capture_output=True, text=True); return r.returncode, r.stdout + r.stderr


print("1. patch-fond-noir.py")
BASE = '<?xml version="1.0"?>\r\n<includes>\n  <include content="Background_Image" condition="!$EXP[Flou]"/>\n%s</includes>\n'
APPEL = '  <include content="Background_Colour" condition="!$EXP[Flou]">\n    <param name="fadetime">0</param>\n  </include>\n'
DEF = '  <include name="Background_Colour"><visible>true</visible></include>\n'
open(F, "w", newline="").write(BASE % ""); a = lire()
rc, s = patch("verifier"); verif("3.7 : « present » (sans objet), donc aucun écart pour af3-patchs.sh", rc == 0 and "present" in s and "absent" not in s, s)
rc, s = patch("appliquer"); verif("3.7 : fichier inchangé", rc == 0 and lire() == a, s)


def cond(texte):   # évalue la condition posée : flou (oui/non), fond Onyx (oui/non)
    import re
    c = re.search(r'content="Background_Colour"[^>]*condition="([^"]*)"', texte).group(1)
    c = re.sub(r"Skin\.String\(Background\.Image,[^)]*onyx_blur\.jpg\)", "ONYX", c)
    c = re.sub(r"\$EXP\[\w+\]", "FLOU", c).replace("!", " not ").replace("+", " and ").replace("|", " or ").replace("[", "(").replace("]", ")")
    return {(f, o): bool(eval(c, {"__builtins__": {}}, {"FLOU": f, "ONYX": o})) for f in (0, 1) for o in (0, 1)}


for nom, appel in (("3.8", APPEL), ("condition à « ou », attributs inversés", APPEL.replace('content="Background_Colour" condition="!$EXP[Flou]"', 'condition="!$EXP[Flou] | !$EXP[Flou]" content="Background_Colour"'))):
    open(F, "w", newline="").write(BASE % (appel + DEF)); a = lire()
    verif(nom + " : « absent » avant", patch("verifier")[1].strip() == "absent")
    rc, s = patch("appliquer"); p = lire(); verif(nom + " : posé", rc == 0 and p != a and patch("verifier")[1].strip() == "present", s)
    patch("appliquer"); verif(nom + " : deux poses = une", lire() == p)
    if nom == "3.8":
        verif("3.8 : couleur retirée seulement si flou coupé ET fond Onyx ; sinon comme avant", cond(p.decode()) == {(0, 0): True, (0, 1): False, (1, 0): False, (1, 1): False}, cond(p.decode()))
    rc, s = patch("retour"); verif(nom + " : retour à l'octet près", rc == 0 and lire() == a, s)
for nom, corps in (("deux appels", APPEL * 2), ("appel sans condition", APPEL.replace(' condition="!$EXP[Flou]"', "")), ("définition seule", DEF)):
    open(F, "w", newline="").write(BASE % corps); a = lire(); rc, s = patch("appliquer")
    verif("ancre douteuse (%s) : refus code 2, rien écrit" % nom, rc == 2 and lire() == a, s)
for d in filter(None, os.environ.get("AF3_ESSAIS", "").split(":")):
    shutil.copyfile(d + "/1080i/Includes_Background.xml", F); a = lire(); objet = b"Background_Colour" in a
    r1 = patch("appliquer"); p = lire(); r2 = patch("retour")
    verif("vrai skin %s : %s, retour exact" % (d, "posé" if objet else "sans objet"), r1[0] == r2[0] == 0 and (p != a) == objet and lire() == a, (r1, r2))

print("2. reglages-fond-noir.py (fausse pile)")
P = T + "/pile"; ETAT = P + "/etat.json"; SC = P + "/regl.py"; J = P + "/ssh.log"
for d in ("scripts", "outils/box"): os.makedirs(P + "/" + d)
def ecrire(p, t): open(p, "w", encoding="utf-8").write(t); os.chmod(p, 0o755)
ecrire(SC, open(KIT + "/fond-noir/reglages-fond-noir.py", encoding="utf-8").read().replace("/srv/media-stack", P).replace("time.sleep(0.5)", "None"))
shutil.copy(PILE + "/scripts/kodi_verrou.py", P + "/scripts/"); s = open(P + "/scripts/kodi_verrou.py").read(); ecrire(P + "/scripts/kodi_verrou.py", s.replace("/srv/media-stack", P))
ecrire(P + "/scripts/lib_commun.py", '''import json, re
class KodiErreur(RuntimeError): pass
def kodi_rpc(m, p=None, **k):
    e = json.load(open(%r))
    if e.get("muet"): raise OSError("muet")
    if m == "Settings.GetSettingValue": return {"value": e["skin"]}
    if m == "XBMC.GetInfoBooleans": return {b: bool(e["r"].get(b[16:-1], False)) for b in p["booleans"]}
    f = {"System.ProfileName": e["profil"], "System.AddonVersion(skin.arctic.fuse.3)": e["version"]}
    return {l: f[l] if l in f else e["r"].get(l[12:-1]) or "" for l in p["labels"]}
''' % ETAT)
ecrire(P + "/scripts/kodi-ecran-repos.py", 'import json, sys\nsys.exit(1 if json.load(open(%r)).get("occupe") else 0)\n' % ETAT)
ecrire(P + "/outils/box/kodi-rssh.sh", '''#!/usr/bin/python3 -I
import json, os, re, sys
c = sys.argv[1]; open(%r, "a").write(c + ("" if os.path.exists(%r) or "grep" in c else " SANS VERROU") + "\\n"); e = json.load(open(%r))
if "grep" in c: print("NAME=CoreELEC"); sys.exit()
m = re.search(r'--action="Skin\\.(\\w+)\\(([^,)]*),?(.*?)\\)"', c)
if m and not (e.get("panne") and m[2] == "TMDbHelper.EnableBlur" and m[1] == "Reset"):
    e["r"][m[2]] = {"SetBool": True, "Reset": False}.get(m[1], m[3]); json.dump(e, open(%r, "w"))
''' % (J, P + "/KODI-VERROU", ETAT, ETAT))
DEPART = {"Background.Image": "special://skin/extras/backgrounds/blur/onyx_blur.jpg", "Background.DialogImage": "Adaptive", "TMDbHelper.EnableBlur": True, "TMDbHelper.EnableCrop": True}
COPIE = P + "/sauvegardes/fond-noir/avant-Parent.json"


def poser(**k): json.dump(dict({"skin": "skin.arctic.fuse.3", "version": "3.7.5", "profil": "Parent", "r": dict(DEPART)}, **k), open(ETAT, "w"))
def regl(m):
    open(J, "w").close(); r = subprocess.run([sys.executable, "-I", SC, m], capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr, open(J).read()
def reglages(): return {k: v or False for k, v in json.load(open(ETAT))["r"].items()}


poser(); rc, s, j = regl("--simuler"); verif("--simuler : rien envoyé, rien écrit", rc == 0 and j == "" and reglages() == DEPART and not os.path.exists(COPIE), s + j)
verif("3.7.5 : pas d'avertissement 3.8", "ATTENTION" not in s)
rc, s, j = regl("--appliquer"); r = reglages()
verif("--appliquer : Onyx partout, flou coupé, logos recadrés gardés", rc == 0 and r == {"Background.Image": DEPART["Background.Image"], "Background.DialogImage": "Onyx", "TMDbHelper.EnableBlur": False, "TMDbHelper.EnableCrop": True}, (s, r))
verif("commandes envoyées sous KODI-VERROU, ReloadSkin en dernier, verrou rendu", "SANS VERROU" not in j and j.strip().endswith('ReloadSkin()"') and not os.path.exists(P + "/KODI-VERROU"), j)
rc, s, j = regl("--appliquer"); verif("deuxième --appliquer : rien envoyé", rc == 0 and j == "", s + j)
rc, s, j = regl("--retour"); verif("--retour : état de départ exact, copie renommée", rc == 0 and reglages() == DEPART and not os.path.exists(COPIE), (s, reglages()))
rc, s, j = regl("--retour"); verif("--retour sans copie : rien envoyé", rc == 0 and j == "", s + j)
for nom, k in (("box occupée", {"occupe": 1}), ("Kodi muet", {"muet": 1}), ("autre skin", {"skin": "skin.estuary"})):
    poser(**k); rc, s, j = regl("--appliquer"); verif(nom + " : refus code 75, rien envoyé", rc == 75 and j == "" and reglages() == DEPART, (rc, s, j))
poser(); open(P + "/KODI-VERROU", "w").write("autre\n"); rc, s, j = regl("--appliquer")
verif("KODI-VERROU d'un autre : refus, verrou intact", rc == 75 and reglages() == DEPART and open(P + "/KODI-VERROU").read() == "autre\n", (rc, s)); os.unlink(P + "/KODI-VERROU")
poser(panne=1); rc, s, j = regl("--appliquer"); verif("réglage non pris par Kodi : code 1, état de départ remis", rc == 1 and reglages() == DEPART and "ReloadSkin" not in j, (rc, s, reglages()))
poser(r=dict(DEPART, **{"Background.Image": 'x");y'})); a = reglages(); rc, s, j = regl("--appliquer"); verif("valeur dangereuse : refus avant toute écriture", rc == 75 and j == "" and reglages() == a, (rc, s, j))
poser(version="3.8.8"); rc, s, j = regl("--simuler"); verif("3.8.8 : rappel du correctif", "patch-fond-noir.py" in s, s)
shutil.rmtree(T)
print("%d réussis, %d échecs" % (OK, KO)); sys.exit(1 if KO else 0)
