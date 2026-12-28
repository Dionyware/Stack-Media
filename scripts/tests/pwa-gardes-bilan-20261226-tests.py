#!/usr/bin/env python3
"""Vague 3, lot 14 (26/12/2026) : Bilan sans cartes vides, période dans le chiffre, pied derrière (i) ; Gardés en grille d'affiches à un seul
repère, « Le remettre » en gris dans la fiche. Essai HORS LIGNE : fonctions pures exécutées par node, lecture du code. Aucune requête.
Usage : python3 -I pwa-gardes-bilan-20261226-tests.py [DOSSIER_APP]"""
import json, os, re, shutil, subprocess, sys

ICI = os.path.dirname(os.path.abspath(__file__))
APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "config", "demandes", "app"))
NODE = shutil.which("node")
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:300]) if detail and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


def fonction(src, nom):
    m = re.search(r"^\s*function %s\(.*?^\s*}\n" % nom, src, re.S | re.M)
    return m.group(0) if m else ""


def node(prog):
    r = subprocess.run([NODE, "-e", prog], capture_output=True, text=True, timeout=30)
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {"erreur": r.stderr[-300:]}


rj = lire("retro.js")
print("1. Bilan : la période dans le chiffre (quandTxt)")
f = fonction(rj, "quandTxt")
verifier("fonction pure présente", bool(f))
CAS = [(("mois", "2026-12", "décembre 2026", 2026), "en décembre"), (("mois", "2025-03", "mars 2025", 2026), "en mars 2025"),
       (("annee", "2026", "Année 2026", 2026), "cette année"), (("annee", "2025", "Année 2025", 2026), "en 2025"),
       ((None, "2026-11", "novembre 2026", 2026), "en novembre"), (("tout", "tout", "Depuis le début", 2026), ""),
       (("mois", "2026-12", "", 2026), ""), ((None, None, None, 2026), "")]
if f and NODE:
    got = node(f + "process.stdout.write(JSON.stringify(%s.map(a=>quandTxt(...a))))" % json.dumps([c[0] for c in CAS]))
    for (a, att), g in zip(CAS, got if isinstance(got, list) else [None] * len(CAS)):
        verifier("%s %s -> « %s »" % (a[0], a[1], att), g == att, got)
verifier("le grand chiffre porte la période, sur la même ligne", '${mes&&quand()?` <span class="q">${esc(quand())}</span>`:""}' in rj and ".wr-hero .h .q{" in rj)
verifier("la ligne perso dit la période au lieu de « sur la période »", 'esc(quand()||"sur la période")' in rj)
print("2. Bilan : plus de carte vide")
verifier("aucune carte « Rien sur la période » / « Aucune … » écrite par rendreW", "wr-vide\">Rien sur la période" not in (rj.split("function rendreW")[1].split("function rendreSF")[0] if "function rendreSF" in rj else "")
         and "Aucune saga sur la période" not in rj and "Aucune sur la période" not in rj)
verifier("cartes filtrées (contenu vide = carte absente)", "].filter(c=>c[1]);" in rj and "cartes.length?" in rj)
verifier("les 11 cartes d'avant restent possibles", all(t in rj for t in ("Films regardés à la télé", "Séries regardées à la télé", "Marqués vus, sans temps compté",
         "Réalisateurs les plus vus", "Acteurs les plus vus", "Genres dominants", "Image et son (part du temps)", "Plus longue soirée", "Sagas", "Séries terminées", "Séries abandonnées")))
ph = lire("page.html")
verifier("« Ton visionnage » : les totaux disent leur période (« en tout », « au total », « en 12 semaines »)", '"s vus":" vu"} en tout' in ph and "devant la télé au total" in ph and "devant la télé en 12 semaines" in ph)
print("3. Bilan : le pied « Mesuré … » derrière (i)")
verifier("bouton (i) nommé, relié à sa bulle, bulle cachée au départ", 'class="d-aide" data-wr-aide aria-expanded="false" aria-controls="wr-src-b"' in rj and 'id="wr-src-b" hidden' in rj)
verifier("plus de « Mesuré » en gras visible dans le pied", "<b>Mesuré</b>" not in rj)
verifier("la règle des 60 jours passe dans la bulle", "const src=" in rj and "abandonnée après 60 jours sans lecture" in rj.split("const src=")[1].split("\n")[0])
verifier("un seul écouteur de clic ajouté (délégué)", rj.count("[data-wr-aide]") == 1)

nj = lire("notes.js")
print("4. Gardés : grille, un seul repère")
f = fonction(nj, "repereGarde")
verifier("fonction pure présente", bool(f))
CAS = [(({"jour": "24/12"}, "supprime"), "Supprimé"), (({"jour": "26/12"}, "garde"), "Sur le disque"),
       (({"en_cours": True}, "garde"), "En cours de copie"), (({"libelle": "J'adore"}, "note"), "J'adore"), (({}, "note"), "")]
if f and NODE:
    got = node(f + "process.stdout.write(JSON.stringify(%s.map(a=>repereGarde(...a))))" % json.dumps([c[0] for c in CAS]))
    for (a, att), g in zip(CAS, got if isinstance(got, list) else [None] * len(CAS)):
        verifier("%s -> « %s »" % (a[1], att), g == att, got)
blocg = nj[nj.index("function tuile("):nj.index("window.chargerGardes")] if "function tuile(" in nj else ""
verifier("grille d'affiches (ul.g-grille), un toucher ouvre la fiche", 'class="g-grille"' in blocg and 'data-a="fiche"' in blocg)
verifier("un seul repère par affiche", blocg.count('class="g-r"') == 1)
verifier("titre supprimé : la date ouvre la ligne sous le titre", '["le "+(o.jour||""),o.raison].filter(Boolean).join(" · ")' in blocg)
verifier("aucun bouton doré dans la page Gardés (pas de .prim, pas de laiton)", not re.search(r'class="[^"]*\bprim\b', blocg) and "laiton" not in blocg and "--accent" not in blocg)
verifier("explications derrière (i) : règle, et une par rubrique", 'aideG("g-regle"' in blocg and 'aideG("g-b-"+id' in blocg and 'class="d-bulle" id="g-b-${id}" hidden' in blocg)
verifier("rubrique vide = absente ; tout vide = une seule phrase", "items.length?`<section" in blocg and "Rien de gardé, de supprimé ni de noté" in blocg)
verifier("la règle n'est réécrite que si elle change", "rg.textContent!==(d.regle||\"\")" in blocg)
css = nj[nj.index("const css=`"):nj.index("`;", nj.index("const css=`"))]
m = re.search(r"\.g-t\{[^}]*min-height:(\d+)px", css)
verifier("affiche touchable d'au moins 44 px", bool(m) and int(m.group(1)) >= 44)
verifier("repère neutre (fond sombre, texte clair), pas de couleur d'état", ".g-t .g-r{" in css and "rgba(0,0,0,.72)" in css and "var(--ok)" not in css.split(".g-t .g-r{")[1].split("}")[0])
print("5. « Le remettre »")
verifier("dans la fiche : bouton gris (sans .prim)", '`<button type="button" data-nt="remettre">${ic("rotate-ccw")} Le remettre</button>`' in nj and 'class="prim" data-nt="remettre"' not in nj)
verifier("toujours réservé aux adultes", 's.remettre&&profil!=="enfants"' in nj)
verifier("un bouton qui porte son titre ne prend jamais la dernière fiche ouverte", 'const o=t.dataset.m?{type:t.dataset.t,tmdb:t.dataset.m,titre:t.dataset.titre}:(FICHE&&FICHE.o);if(!o)return;' in nj)
verifier("confirmation avant de redemander, inchangée", "Remettre « ${o.titre||\"ce titre\"} » dans la médiathèque ?" in nj)
print("6. syntaxe")
for n in ("retro.js", "notes.js"):
    if NODE:
        r = subprocess.run([NODE, "--check", os.path.join(APP, n)], capture_output=True, text=True, timeout=30)
        verifier("node --check " + n, r.returncode == 0, r.stderr)
print("gardes-bilan : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
