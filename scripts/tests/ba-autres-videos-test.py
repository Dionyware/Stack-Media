#!/usr/bin/env python3
"""Essais HORS LIGNE (ba-autres-videos-20261227) : réécritures de TMDb Helper (reecritures.py) sur une copie factice : contrôle, pose par motif,
idempotence, refus propre si le motif manque (version inconnue), retour arrière à l'octet près ; add-on 1.0.7 ; service media-trailers sans tmdb.
Aucune box, aucun réseau. usage : python3 -I ba-autres-videos-test.py"""
import importlib.util, os, shutil, subprocess, sys, tempfile
RACINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
KIT = RACINE + "/plan/am6b/kit/plugin.video.bandes.annonces/"
sys.dont_write_bytecode = True
OK = KO = 0


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:300] if detail and not cond else ""))


sp = importlib.util.spec_from_file_location("reecritures", KIT + "reecritures.py")
R = importlib.util.module_from_spec(sp); sp.loader.exec_module(R)
tmp = tempfile.mkdtemp()
try:
    orig = {}
    for nom, rel, o, n in R.REECRITURES:
        p = os.path.join(tmp, rel); os.makedirs(os.path.dirname(p), exist_ok=True)
        orig[rel] = "# début\nclass X:\n" + o + "    autre = 1\n"
        open(p, "w", encoding="utf-8").write(orig[rel])
    verif("trois réécritures déclarées (2 principales + autres)", [n for n, *_ in R.REECRITURES] == ["principale-fiches", "principale-memorisees", "autres-videos"])
    verif("contrôle : tout absent", all(e == "absent" for _, e in R.controler(tmp)), R.controler(tmp))
    poses, refus = R.appliquer(tmp, log=lambda m: None)
    verif("repose : trois posées, aucun refus", len(poses) == 3 and not refus, (poses, refus))
    verif("contrôle : tout posé", all(e == "pose" for _, e in R.controler(tmp)))
    verif("deuxième passage : rien (idempotent)", R.appliquer(tmp, log=lambda m: None) == ([], []))
    for _, rel, o, n in R.REECRITURES:
        t = open(os.path.join(tmp, rel), encoding="utf-8").read()
        verif("motif remplacé, reste du fichier intact : " + os.path.basename(rel), t == orig[rel].replace(o, n, 1) and "autre = 1" in t)
        verif("copie « avant » conservée : " + os.path.basename(rel), open(os.path.join(tmp, rel + R.COPIE), encoding="utf-8").read() == orig[rel])
    v = os.path.join(tmp, R.REECRITURES[2][1])
    verif("« autres vidéos » : yt= sans tmdb", "bandes.annonces/?yt=%s" in open(v, encoding="utf-8").read())
    R.retour_autres(tmp, log=lambda m: None)
    verif("retour-autres : fichier d'origine à l'octet près", open(v, encoding="utf-8").read() == orig[R.REECRITURES[2][1]])
    verif("retour-autres : les deux principales restent", [e for _, e in R.controler(tmp)] == ["pose", "pose", "absent"])
    # version inconnue : motif absent -> refus, fichier intact
    open(v, "w", encoding="utf-8").write("class Y:\n    pass\n")
    verif("contrôle : version inconnue", R.controler(tmp)[2] == ("autres-videos", "version inconnue"))
    verif("repose : refus, fichier intact", R.appliquer(tmp, log=lambda m: None) == ([], ["autres-videos"]) and open(v, encoding="utf-8").read() == "class Y:\n    pass\n")
    sortie = subprocess.run([sys.executable, "-I", KIT + "reecritures.py", "appliquer", tmp], capture_output=True, text=True)
    verif("ligne de commande : code 3 et ligne « version inconnue »", sortie.returncode == 3 and "autres-videos : version inconnue" in sortie.stdout, sortie.stdout + sortie.stderr)
    verif("contrôle en ligne de commande : lecture seule, code 0", subprocess.run([sys.executable, "-I", KIT + "reecritures.py", "controler", tmp], capture_output=True).returncode == 0)
    # fichier TMDb Helper absent
    os.remove(v); verif("fichier absent : version inconnue", R.controler(tmp)[2][1] == "version inconnue")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

for f in ("main.py", "service.py", "reecritures.py"):
    try:
        compile(open(KIT + f, encoding="utf-8").read(), f, "exec"); verif("compile : " + f, True)
    except Exception as e:
        verif("compile : " + f, False, e)
verif("addon.xml en 1.0.7", 'version="1.0.7"' in open(KIT + "addon.xml", encoding="utf-8").read())
m = open(KIT + "main.py", encoding="utf-8").read()
verif("add-on : service ancien sans yt= -> message clair", "service de la station à mettre à jour" in m and "video_servie" in m)
s = open(RACINE + "/config/trailers/app/serveur.py", encoding="utf-8").read()
verif("service : yt seul sans passer par map.json", "if not tmdb:" in s and "return yt or None" in s)
print("=> %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
