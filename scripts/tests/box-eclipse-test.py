#!/usr/bin/env python3
"""box-eclipse-test.py : les outils reconnaissent la box sous Eclipse (Skolven : p3i T5a, noyau corrigé), sur données factices, aucun accès à la box.
Eclipse écrit NAME="Eclipse" et VERSION="1.0.1_<date de la base>" dans /etc/os-release, mais garde ID="coreelec" : les contrôles d'identité lisent ID.
Chaque commande grep des scripts est extraite et exécutée telle quelle sur un os-release R10, p3i T5a, Eclipse (acceptés), Debian et vide (refusés)."""
import importlib.util, os, re, subprocess, sys, tempfile
ICI = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATE = "20261226013659"
BONS = {"R10": 'NAME="CoreELEC"\nVERSION="21.3-Omega_avdvplus_R10_20260905215525"\nID="coreelec"\nVERSION_ID="21.3"\n',
        "T5a": 'NAME="CoreELEC"\nVERSION="21.3-Omega_p3i_T5a_%s"\nID="coreelec"\nVERSION_ID="21.3"\n' % DATE,
        "Eclipse": 'NAME="Eclipse"\nVERSION="1.0.1_%s"\nID="coreelec"\nVERSION_ID="21.3"\nPRETTY_NAME="Eclipse 1.0.1 par Skolven"\n' % DATE}
MAUVAIS = {"Debian": 'PRETTY_NAME="Debian GNU/Linux 13"\nNAME="Debian GNU/Linux"\nVERSION_ID="13"\nID=debian\n', "vide": ""}
echecs = 0


def verif(nom, ok, detail=""):
    global echecs
    echecs += not ok
    print("%s %s%s" % ("ok   " if ok else "ÉCHEC", nom, "" if ok else " : %s" % (detail,)))


def module(chemin, nom):
    s = importlib.util.spec_from_file_location(nom, os.path.join(ICI, chemin)); m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
    return m


fichiers = [f for d in ("scripts", "installation/box", "plan/am6b/kit") for r, sous, fs in os.walk(os.path.join(ICI, d))
            if not any(x in r.split(os.sep) for x in ("tests", "archives", "__pycache__")) for f in (os.path.join(r, x) for x in fs) if f.endswith((".sh", ".py"))]
textes = {os.path.relpath(f, ICI): open(f, encoding="utf-8", errors="replace").read() for f in fichiers}
ANCIEN = (r'\^NAME=\\?"?CoreELEC|\^NAME=\.\*CoreELEC|\'NAME="CoreELEC"\' in'
           # recherche de « CoreELEC » dans tout le fichier : ne tiendrait sous Eclipse qu'à l'adresse web BUG_REPORT_URL
           r'|b?["\']CoreELEC["\'] (not )?in \w+\(["\'][^"\']*os-release|grep -q "?CoreELEC"? \S*os-release|os-release\S*\) == \*CoreELEC')
anciens = [f for f, t in textes.items() if re.search(ANCIEN, t)]
verif("plus aucun contrôle sur NAME ni sur « CoreELEC » dans tout le fichier", not anciens, anciens)

# (options, motif) de chaque grep qui lit ID="coreelec", tel que le shell le reçoit
controles = {(o, m.replace('\\"', '"')) for t in textes.values() for o, q, m in re.findall(r'''grep (-q\w*|-c) (["'])(\^ID=.{0,3}coreelec.{0,4}?)(?<!\\)\2''', t)}
verif("contrôles extraits des scripts", len(controles) >= 4, controles)
verif("kodi-reglages-uiux-20261219.py lu lui aussi", any(o == "-c" for o, m in controles), controles)
with tempfile.TemporaryDirectory() as d:
    for nom, texte, attendu in [(n, t, True) for n, t in BONS.items()] + [(n, t, False) for n, t in MAUVAIS.items()]:
        p = os.path.join(d, nom); open(p, "w").write(texte)
        faux = [c for c in controles if (subprocess.run(["grep", *c, p], capture_output=True).returncode == 0) != attendu]
        verif("%s %s par les %d contrôles" % (nom, "accepté" if attendu else "refusé", len(controles)), not faux, faux)
for f in ("scripts/kodi-etiquettes-qualite.py", "scripts/kodi-series-fr.py"):
    m = re.search(r"'(\\n)?ID=\"coreelec\"' in r\.stdout and '21\.3' in r\.stdout", textes[f])
    verif("%s : contrôle en Python" % f, bool(m) and all('\nID="coreelec"' in "CoreELEC\n" + t for t in BONS.values()) and '\nID="coreelec"' not in MAUVAIS["Debian"])

formes = ["if b\"CoreELEC\" not in rssh(\"cat /etc/os-release\"):", "assert b'CoreELEC' in ssh('grep -i coreelec /etc/os-release')", "grep -q CoreELEC /etc/os-release && hostname",
          "[[ $(\"$R\" 'cat /etc/os-release') == *CoreELEC* ]]", "grep -q '^NAME=\"CoreELEC\"' f"]
verif("les anciennes formes sont bien reconnues par cet essai", all(re.search(ANCIEN, f) for f in formes), [f for f in formes if not re.search(ANCIEN, f)])
python = [f for f, t in textes.items() if re.search(r"b'(\\n)?ID=\"coreelec\"' (not )?in r?ssh\(", t)]
verif("contrôles Python des outils de pose et de design", len(python) == 11, python)
temoin = re.search(r"== (\*\$'.*?'\*) \]\]", textes["scripts/temoin-station-box.sh"])
for nom, texte, attendu in [(n, t, 0) for n, t in BONS.items()] + [(n, t, 1) for n, t in MAUVAIS.items()]:
    verif("temoin-station-box : %s" % nom, bool(temoin) and subprocess.run(["bash", "-c", '[[ "$1" == %s ]]' % temoin.group(1), "x", texte]).returncode == attendu)

recette = module("plan/passage-t5a/recette-box.py", "recette_box")
version = {n: re.search(r'^VERSION="(.*)"', t, re.M).group(1) for n, t in BONS.items()}
verif("recette-box : T5a et Eclipse sont du p3i, R10 et l'officiel non",
      recette.est_p3i(version["T5a"]) and recette.est_p3i(version["Eclipse"]) and not recette.est_p3i(version["R10"]) and not recette.est_p3i("21.3-Omega") and not recette.est_p3i(""))
dv = module("scripts/reglages-dv-box.py", "reglages_dv")
verif("reglages-dv-box : noms", [dv.nom_build(version[n]) for n in ("R10", "T5a", "Eclipse")] == ["avdvplus R10", "p3i (pannal)", "Eclipse 1.0.1"])
verif("reglages-dv-box : conseil propre à Eclipse", any("noyau corrigé par Skolven" in x for x in dv.conseils_build("Eclipse 1.0.1")))
print("%d échec(s)" % echecs)
sys.exit(1 if echecs else 0)
