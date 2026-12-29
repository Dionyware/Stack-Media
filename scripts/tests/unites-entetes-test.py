#!/usr/bin/env python3
"""contre-lecture-st-20261229 (I2) : les en-têtes des unités installées le 28/12 avec l'accord du propriétaire ne disent plus « non installée ».
media-st-suspects, media-bazarr-arrivees et media-st-ocr-jour (.service et .timer) : l'en-tête dit l'installation, l'accord et le retour ;
installation/serveur/kit.py ne dit plus « préparée et non posée ». Lit les fichiers du DÉPÔT seulement (jamais /etc), ne lance rien."""
import os, re, sys
SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RACINE = os.path.dirname(SCRIPTS)
ko = 0


def verif(nom, ok, detail=""):
    global ko
    ko += not ok
    print(("ok    " if ok else "ÉCHEC ") + nom + ("" if ok else "  %s" % (str(detail)[:400],)))


PERIME = re.compile(r"NON INSTALL|PAS (ENCORE )?INSTALL|PROPOS|PRÉPARÉ|attend l'accord|à copier dans|après la fusion|non posée", re.I)
for u in ("media-st-suspects", "media-bazarr-arrivees", "media-st-ocr-jour"):
    for sorte in ("service", "timer"):
        lignes = open("%s/%s.%s" % (SCRIPTS, u, sorte), encoding="utf-8").read().splitlines()
        tete = "\n".join(l for l in lignes[:next(i for i, l in enumerate(lignes) if l.startswith("["))])
        verif("%s.%s : l'en-tête ne dit plus « non installée », « proposé » ni « à copier »" % (u, sorte), not PERIME.search(tete), PERIME.findall(tete))
        verif("%s.%s : installée le 28/12/2026, accord du propriétaire" % (u, sorte), re.search(r"install\w+ le 28/12/2026", tete, re.I) is not None
              and "accord du propriétaire" in tete, tete)
        if sorte == "service":
            verif("%s.service : commande de retour dans l'en-tête" % u, re.search(r"Retour : (systemctl disable --now %s\.timer|python3 -I \S+ --retour)" % u, tete) is not None, tete)
kit = open(RACINE + "/installation/serveur/kit.py", encoding="utf-8").read()
for u in ("media-st-suspects.timer", "media-bazarr-arrivees.timer", "media-st-ocr-jour.timer"):
    g = re.search(r'^\s*"%s": "(.*)",$' % re.escape(u), kit, re.M)
    verif("kit.py : %s listée, sans « non posée » ni « pas encore installée »" % u, g is not None and not PERIME.search(g.group(1)), g and g.group(1))
g = re.search(r'"media-st-suspects\.timer": "(.*)",$', kit, re.M)
verif("kit.py : media-st-suspects dite installée le 28/12/2026 (accord du propriétaire)", g is not None and "installée le 28/12/2026" in g.group(1) and "accord du propriétaire" in g.group(1))
print("unites-entetes : %s" % ("tout est vert" if not ko else "%d ÉCHEC(S)" % ko))
sys.exit(1 if ko else 0)
