#!/usr/bin/env python3
"""rien-au-repos-20261229 : règle maison « rien au repos » côté page (revue de code du 29/12/2026, constats 7, 8, 9 et 22).
Télécommande, Salon, TV LG, pastille TV et quota, Mes disques, heures du profil Enfants, « Choisir ensemble », bande-annonce d'« À la une » :
aucune requête, aucune écriture et aucun réveil de minuteur quand la page est masquée ; aucune requête de fond quand elle est visible sans geste ;
le suivi reprend au retour et au geste ; un bloc n'est réécrit que si son contenu change.
Les scripts de la page sont exécutés par node dans une fausse page à horloge simulée (pwa-rien-au-repos-20261229/) : hors ligne, aucun navigateur.
Usage : python3 -I pwa-rien-au-repos-20261229-tests.py [DOSSIER_APP]"""
import glob, os, shutil, subprocess, sys

ICI = os.path.dirname(os.path.abspath(__file__))
APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "config", "demandes", "app"))
node = shutil.which("node") or next(iter(glob.glob(os.path.join(ICI, "../../outils/venv-playwright/lib/python3*/site-packages/playwright/driver/node"))), "")
if not node:
    print("  ÉCHEC  node introuvable")
    sys.exit(1)
r = subprocess.run([node, os.path.join(ICI, "pwa-rien-au-repos-20261229", "essais.js"), APP], timeout=240)
sys.exit(r.returncode)
