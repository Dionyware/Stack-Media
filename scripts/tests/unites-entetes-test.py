#!/usr/bin/env python3
"""contre-lecture-st-20261229 (I2) : les en-têtes des unités installées le 28/12 avec l'accord du propriétaire ne disent plus « non installée ».
media-st-suspects, media-bazarr-arrivees et media-st-ocr-jour (.service et .timer) : l'en-tête dit l'installation, l'accord et le retour ;
installation/serveur/kit.py ne dit plus « préparée et non posée ». Lit les fichiers du DÉPÔT seulement (jamais /etc), ne lance rien.
minuteries-finitions-20261229 : même contrôle pour media-kodi-coherence (installée le 28/12/2026), media-pistes-defaut-lot et
media-st-traduire-jour (installées le 29/12/2026), et pour le guide d'exploitation."""
import os, re, sys
SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RACINE = os.path.dirname(SCRIPTS)
ko = 0


def verif(nom, ok, detail=""):
    global ko
    ko += not ok
    print(("ok    " if ok else "ÉCHEC ") + nom + ("" if ok else "  %s" % (str(detail)[:400],)))


PERIME = re.compile(r"NON INSTALL|PAS (ENCORE )?INSTALL|PROPOS|PRÉPARÉ|attend l'accord|à copier dans|après la fusion|non posée", re.I)
INSTALLEES = {"media-st-suspects": "28/12/2026", "media-bazarr-arrivees": "28/12/2026", "media-st-ocr-jour": "28/12/2026",
              "media-kodi-coherence": "28/12/2026", "media-pistes-defaut-lot": "29/12/2026", "media-st-traduire-jour": "29/12/2026"}
for u, date in INSTALLEES.items():
    for sorte in ("service", "timer"):
        lignes = open("%s/%s.%s" % (SCRIPTS, u, sorte), encoding="utf-8").read().splitlines()
        tete = "\n".join(l for l in lignes[:next(i for i, l in enumerate(lignes) if l.startswith("["))])
        verif("%s.%s : l'en-tête ne dit plus « non installée », « proposé » ni « à copier »" % (u, sorte), not PERIME.search(tete), PERIME.findall(tete))
        verif("%s.%s : installée le %s, accord du propriétaire" % (u, sorte, date), re.search(r"install\w+ le %s" % date, tete, re.I) is not None
              and "accord du propriétaire" in tete, tete)
        if sorte == "service":
            verif("%s.service : commande de retour dans l'en-tête" % u, re.search(r"Retour : (systemctl disable --now %s\.timer|python3 -I \S+ --retour)" % u, tete) is not None, tete)
kit = open(RACINE + "/installation/serveur/kit.py", encoding="utf-8").read()
for u in ["%s.timer" % u for u in INSTALLEES]:
    g = re.search(r'^\s*"%s": "(.*)",$' % re.escape(u), kit, re.M)
    verif("kit.py : %s listée, sans « non posée » ni « pas encore installée »" % u, g is not None and not PERIME.search(g.group(1)), g and g.group(1))
g = re.search(r'"media-st-suspects\.timer": "(.*)",$', kit, re.M)
verif("kit.py : media-st-suspects dite installée le 28/12/2026 (accord du propriétaire)", g is not None and "installée le 28/12/2026" in g.group(1) and "accord du propriétaire" in g.group(1))
# minuteries-finitions-20261229 : installeur maison cité par les deux unités du 29/12, guide d'exploitation à jour
for u in ("media-pistes-defaut-lot", "media-st-traduire-jour"):
    s = open("%s/%s.service" % (SCRIPTS, u), encoding="utf-8").read()
    verif("%s.service : l'en-tête renvoie à l'installeur du dépôt, qui existe" % u, "/srv/media-stack/scripts/minuteries-20261229-installer.sh --appliquer" in s
          and os.path.isfile(SCRIPTS + "/minuteries-20261229-installer.sh"))
    g = re.search(r'"%s\.timer": "(.*)",$' % u, kit, re.M)
    verif("kit.py : %s dite installée le 29/12/2026" % u, g is not None and "installée le 29/12/2026" in g.group(1))
guide = open(RACINE + "/plan/GUIDE-EXPLOITATION.md", encoding="utf-8").read()
for l in guide.splitlines():
    if ("media-pistes-defaut-lot" in l or "media-st-traduire-jour" in l) and re.search(r"préparée?s?, NON install|sous le même verrou, non installées|doit répondre `not-found` trois fois|après la fusion sur main\) : `cd", l):
        verif("guide : plus aucune ligne ne dit ces deux minuteries « non installées »", False, l[:300])
        break
else:
    verif("guide : plus aucune ligne ne dit ces deux minuteries « non installées »", True)
verif("guide : installeur, date d'installation et retour des deux minuteries", "minuteries-20261229-installer.sh --retour" in guide
      and "minuteries-20261229-installer.sh --appliquer" in guide and len(re.findall(r"install\w+ le 29/12/2026 à 09:15", guide, re.I)) >= 3)
verif("guide : comportement réel de la traduction de jour (lecture qui démarre : l'élément en cours finit)",
      "n'interrompt pas l'élément en cours" in guide and "4 traductions" in guide and "1 film au plus" in guide)
print("unites-entetes : %s" % ("tout est vert" if not ko else "%d ÉCHEC(S)" % ko))
sys.exit(1 if ko else 0)
