#!/usr/bin/env python3
"""29/12/2026 (session-page) : hauteur du Bilan sur iPhone (garde 4 500 px de pwa-gardes-bilan-20261226-essai.py ; 4 829 px mesurés le 29/12).
« Ton visionnage » replié avec un résumé ; cartes de la rétrospective au-delà de six derrière « Voir les N autres cartes » (titres écrits dessous).
Aucune information retirée. Essai HORS LIGNE : lecture du code et fonctions exécutées par node sur des données inventées. Aucune requête.
Usage : python3 -I pwa-bilan-hauteur-20261229-tests.py [DOSSIER_APP]"""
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


ph, rj, sw = lire("page.html"), lire("retro.js"), lire("sw.js")
print("1. « Ton visionnage » replié, avec son résumé")
m = re.search(r'<section><details class="d-repli bi-repli" id="b-repli"><summary><h2>Ton visionnage</h2><span class="d-res" id="b-res"></span></summary><div class="d-corps">(.*?)</div></details></section>', ph)
verifier("section repliée (details.d-repli.bi-repli, fermée au départ)", bool(m) and "<details class=\"d-repli bi-repli\" id=\"b-repli\" open" not in ph)
verifier("tout le contenu reste dedans (relevé et statistiques)", bool(m) and 'id="b-maj"' in m.group(1) and 'id="b-stats"' in m.group(1))
verifier("totaux et graphiques inchangés", all(t in ph for t in ("devant la télé en 12 semaines", "devant la télé au total", "Heures par semaine", "Genres (12 mois)", "Aucun temps mesuré sur les 12 dernières semaines")))
i = ph.find('{const r=!s.pret?"Premier relevé cette nuit"')
ligne = ph[i:ph.index("\n", i)] if i >= 0 else ""
verifier("résumé calculé dans rendreBilan, réécrit seulement s'il change", bool(ligne) and 'e.textContent!==r' in ligne)
verifier("résumé si la station ne répond pas", 'r.textContent="Indisponible pour l\'instant"' in ph)
if ligne and NODE:
    expr = ligne[ligne.index("const r=") + 8:ligne.index(",e=$(")]
    CAS = [({"pret": False}, "Premier relevé cette nuit"),
           ({"pret": True, "heures_12s": 12.5, "films_vus": 3, "episodes_vus": 1}, "12,5 h en 12 semaines · 3 films · 1 épisode"),
           ({"pret": True, "heures_12s": 0, "films_vus": 1, "episodes_vus": 0}, "1 film · 0 épisode")]
    r = subprocess.run([NODE, "-e", "const C=%s;process.stdout.write(JSON.stringify(C.map(s=>%s)))" % (json.dumps([c[0] for c in CAS]), expr)],
                       capture_output=True, text=True, timeout=30)
    try:
        got = json.loads(r.stdout)
    except ValueError:
        got = [None] * len(CAS)
    for (s, att), g in zip(CAS, got):
        verifier("résumé %s -> « %s »" % (json.dumps(s, ensure_ascii=False), att), g == att, g)
print("2. Rétrospective : six cartes, puis « Voir les N autres cartes »")
verifier("six cartes montrées, jamais une seule cachée", "const W_VIS=6;" in rj and "const nv=cartes.length>W_VIS+1?W_VIS:cartes.length;" in rj)
verifier("les autres cartes sont rendues (cachées, pas retirées)", 'cartes.slice(nv).map(carteW)' in rj and 'id="wr-suite"${W_TOUT?"":" hidden"}' in rj)
verifier("leurs titres restent écrits sous le bouton", 'class="wr-reste"' in rj and 'cartes.slice(nv).map(c=>esc(c[0])).join(" · ")' in rj)
verifier("bouton nommé, relié, état dit (aria-expanded)", 'data-wr-plus aria-expanded="${W_TOUT}" aria-controls="wr-suite"' in rj and "Voir les ${n} autres cartes" in rj)
verifier("bouton touchable (44 px) et masquage forcé malgré display:grid", re.search(r"\.wr-plus\{[^}]*min-height:44px", rj) and ".wr-cartes[hidden],.wr-reste[hidden]{display:none}" in rj)
verifier("un seul écouteur délégué, limité à la rétrospective", rj.count("[data-wr-plus]") == 1 and "if(!b||!s1.contains(b))return;W_TOUT=!W_TOUT" in rj)
verifier("texte gris lisible du thème (var(--t2)), comme le pied de « Vu en entier »", re.search(r"\.wr-reste\{[^}]*color:var\(--t2,var\(--dim\)\)", rj))
verifier("les fonctions d'aide restent hors de hero() / rendreW() (extraits par d'autres essais)", "const W_VIS=6" in rj and "  function hero(){" in rj and rj.index("const W_VIS=6") < rj.index("  function hero(){"))
print("3. Versions servies")
verifier("retro.js monté en v9 dans page.html", 'src="/retro.js?v=9"' in ph)
mc = re.search(r'const CACHE = "demandes-v(\d+)"', sw)
verifier("cache demandes-v99 ou plus, avec sa ligne de commentaire", bool(mc) and int(mc.group(1)) >= 99 and "// 29/12 (session-page) : cache demandes-v99" in sw)
verifier("aucun identifiant de session (8 hex) dans page.html, retro.js, sw.js", not re.findall(r"(?<![#\w])(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{8}(?!\w)", sw + rj + ph), re.findall(r"(?<![#\w])(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{8}(?!\w)", sw + rj + ph))
print("4. syntaxe")
if NODE:
    r = subprocess.run([NODE, "--check", os.path.join(APP, "retro.js")], capture_output=True, text=True, timeout=30)
    verifier("node --check retro.js", r.returncode == 0, r.stderr)
print("bilan-hauteur : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
