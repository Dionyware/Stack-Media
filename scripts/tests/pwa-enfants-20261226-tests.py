#!/usr/bin/env python3
"""Vague 3, lot 13 (26/12/2026) : profil Enfants. Essai HORS LIGNE : décision du profil d'ouverture de l'appareil (fonction pure de profils.js,
exécutée par node), règles « rien de technique pour Enfants » (CSS de profils.js, serie.js, options.js, sorties.js), aucun code ni mot de passe.
Aucune requête, aucune écriture. Usage : python3 -I pwa-enfants-20261226-tests.py [DOSSIER_APP]"""
import json, os, re, shutil, subprocess, sys

ICI = os.path.dirname(os.path.abspath(__file__))
APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:300]) if detail and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


def avant(a, b, texte):
    """vrai si a et b sont présents et a vient avant b"""
    return a in texte and b in texte and texte.index(a) < texte.index(b)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


pj = lire("profils.js")
print("1. décision d'ouverture (profils.js, decideOuverture)")
m = re.search(r"^function decideOuverture\(.*?^}\n", pj, re.S | re.M)
verifier("fonction pure présente", bool(m))
NODE = shutil.which("node")
CAS = [  # (préférence, profil actuel, déjà ouvert dans cet onglet, attendu)
    ("", "parent", False, {"action": "rien"}),
    ("", None, False, {"action": "rien"}),
    ("enfants", "parent", False, {"action": "poser", "id": "enfants", "enfant": True}),
    ("enfants", "parent", True, {"action": "rien"}),
    ("enfants", "enfants", False, {"action": "rien"}),
    ("enfants", None, False, {"action": "poser", "id": "enfants", "enfant": True}),
    ("parent", "enfants", False, {"action": "recharger", "id": "parent"}),
    ("parent", "enfants", True, {"action": "rien"}),
    ("parent", None, False, {"action": "poser", "id": "parent", "enfant": False}),
    ("camille", "parent", False, {"action": "poser", "id": "camille", "enfant": False}),
    ("parent", "camille", False, {"action": "poser", "id": "parent", "enfant": False}),
    ("lea", "camille", False, {"action": "poser", "id": "lea", "enfant": True}),
    ("camille", "lea", False, {"action": "recharger", "id": "camille"}),
    ("demander", "parent", False, {"action": "demander"}),
    ("demander", "parent", True, {"action": "rien"}),
    ("archive", "parent", False, {"action": "rien"}),
    ("<b>", "parent", False, {"action": "rien"}),
    ("PARENT", "enfants", False, {"action": "rien"}),
]
if m and NODE:
    prog = m.group(0) + """
const P=[{id:"parent",enfant:false},{id:"enfants",enfant:true},{id:"camille",enfant:false},{id:"lea",enfant:true}];
const t=id=>P.find(p=>p.id===id);
const C=%s;process.stdout.write(JSON.stringify(C.map(c=>decideOuverture(c[0],c[1],c[2],t))));""" % json.dumps([c[:3] for c in CAS])
    r = subprocess.run([NODE, "-e", prog], capture_output=True, text=True, timeout=30)
    try:
        res = json.loads(r.stdout)
    except ValueError:
        res = []
        verifier("node a répondu", False, r.stderr)
    for c, got in zip(CAS, res):
        verifier("préférence %r, profil %r, %s -> %s" % (c[0], c[1], "déjà ouvert" if c[2] else "ouverture", c[3]["action"]), got == c[3], got)
else:
    verifier("node disponible", bool(NODE))

print("2. branchement : sessionStorage, rechargement unique, rien vers le serveur hors du chemin habituel")
verifier("marque de session posée à chaque chargement", avant('SS.set("qui-session","1")', "window.QUI=QUI", pj))
verifier("le profil posé l'est AVANT le filtre de la page (« profil » du stockage local)", avant('if(OUV.action==="poser"){QUI=OUV.id', 'if(QUI){const p=trouve(QUI);LS.set("profil"', pj))
verifier("quitter Enfants passe par choisir() (cookie retiré par le serveur, puis rechargement)", 'if(OUV.action==="recharger")choisir(OUV.id)' in pj)
verifier("entrer dans Enfants pose le filtre par la route habituelle", 'if(OUV.action==="poser"&&OUV.enfant)poster("/w/profil",{profil:OUV.id})' in pj)
verifier("« demander » ouvre « Qui regarde ? »", 'OUV.action==="demander")ouvrirQui()' in pj)
verifier("sans sessionStorage : comportement d'avant (déjà ouvert)", 'catch(e){return "1"}' in pj)
verifier("même profil choisi dans « Qui regarde ? » : fermeture sans rechargement", "b.dataset.pf===window.QUI&&trouve(window.QUI)){fermerQui();return}" in pj)
verifier("réglage dans Réglages › Profils, gardé sur l'appareil seulement", "À l'ouverture de cet appareil" in pj and 'LS.set("qui-ouverture",v)' in pj
         and not re.search(r'poster\([^)]*qui-ouverture', pj))
bloc = pj[pj.index("function choisirOuverture"):pj.index("window.profilsOuverture")] if avant("function choisirOuverture", "window.profilsOuverture", pj) else ""
verifier("trois sortes de choix : le dernier utilisé (défaut), demander, un profil", "Le dernier profil utilisé" in bloc and "Demander « Qui regarde ? »" in bloc and "liste().map" in bloc)
verifier("aucun code ni mot de passe proposé (décision du 19/12)", bool(bloc) and not re.search(r"mot de passe|code secret|code PIN|\bPIN\b|verrouill", bloc, re.I))
verifier("une seule action en couleur : la feuille n'ajoute aucun bouton laiton", bool(bloc) and "var(--laiton)" not in bloc and "pf-ok-bt" not in bloc)

print("3. Enfants : rien de technique ni de gestion du disque")
css = pj[pj.index("const CSS=`"):pj.index("`;", pj.index("const CSS=`"))] if "const CSS=`" in pj else ""
for sel, quoi in (("#nt-statut", "statut « Gardé » et disque"), ("#vi-une", "« Une seule version chez toi »"), ("#vi-bloc", "versions chez toi"),
                  ("#f-options .d-fichier", "résumé « détail dans Version et pistes »"), ("#f-corps .rg-entree", "entrée « Versions et qualité »"),
                  ("#f-options .bloc.eps>p.n.detail", "phrase « gardée sur le disque »"), ("#f-options .ep .tt>.ok", "qualité et taille des épisodes"),
                  ("#se-bloc .se-l2", "qualité d'une saison"), ("#se-bloc .se-ft", "fiche technique d'une saison"), ("#se-bloc .se-bande", "bande de qualité")):
    verifier("CSS Enfants masque : " + quoi, sel in css)
_m = [l for l in css.split("\n") if "display:none!important" in l and "#menu-plus" not in l]
verifier("règles limitées à body.enfants", "html body.enfants :is(" in css and len(_m) == 1 and all("body.enfants" in x or "#se-bloc" in x for x in _m), _m)
verifier("« Choisir la version » non touché par ce lot (aucun sélecteur vx-)", "vx-" not in css and "data-vx" not in css)
sj = lire("serie.js")
verifier("serie.js : pas de repère « Mélangée » / « En dessous du reste » pour Enfants", 'if(enf()&&(s.repere==="Mélangée"||s.repere==="En dessous du reste"))return "";' in sj)
NS = {}
mexc = re.search(r'const exc=!enf\(\)\?s\.phrase:\(s\.repere==="Incomplète"\|\|s\.repere==="En cours"\)\?\(String\(s\.phrase\|\|""\)\.match\((/.*?/)\)', sj)
verifier("serie.js : phrase d'une saison pour Enfants = première phrase (manque / à venir)", bool(mexc))
if mexc and NODE:
    rx = mexc.group(1)
    prog = "const r=%s;const f=p=>(String(p||'').match(r)||[''])[0];process.stdout.write(JSON.stringify([f('Manquent les épisodes 3 à 5. Épisodes 1 à 2 en 720p.'),f('Saison en cours de diffusion : 2 épisodes pas encore diffusés.'),f(''),f(null)]))" % rx
    r = subprocess.run([NODE, "-e", prog], capture_output=True, text=True, timeout=30)
    verifier("première phrase seulement (la qualité ajoutée ensuite disparaît)", json.loads(r.stdout or "[]") == ["Manquent les épisodes 3 à 5.", "Saison en cours de diffusion : 2 épisodes pas encore diffusés.", "", ""], r.stdout)
verifier("serie.js : épisode suivant sans qualité pour Enfants", '(!enf()&&esc(sv.qualite||""))||"Chez toi"' in sj)
oj = lire("options.js")
verifier("options.js : taille totale de la série cachée pour Enfants", 'd.taille_totale&&!document.body.classList.contains("enfants")' in oj)
so = lire("sorties.js")
verifier("sorties.js : Enfants = arrivées sans phrase de qualité, aucune montée", "M=E?[]:" in so and 'E?Object.assign({},x,{phrase:""}):x' in so)
verifier("sorties.js : l'index du toucher reste celui des arrivées (même longueur)", ".filter(genreOk).map(" in so)

print("4. syntaxe des fichiers touchés")
for n in ("profils.js", "serie.js", "options.js", "sorties.js"):
    if NODE:
        r = subprocess.run([NODE, "--check", os.path.join(APP, n)], capture_output=True, text=True, timeout=30)
        verifier("node --check " + n, r.returncode == 0, r.stderr)

print("enfants : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
