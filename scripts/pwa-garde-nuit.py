#!/usr/bin/env python3
"""pwa-garde-nuit.py (pwa-qualite-20261223) : garde-fou permanent de la page « Mes demandes », lancé chaque nuit par media-pwa-garde.timer.
Lance `pwa-qualite.py garde` (Chromium et WebKit, thèmes sombre et clair, 390 et 1440 px : « tout est touchable » par elementFromPoint sur les
vues principales, puis « retour » : chaque vue s'ouvre et se ferme par le retour, sans historique désynchronisé). Service worker bloqué, toute
écriture simulée, box et TV bloquées (scripts/pwa_essai_commun.py) ; preuve serveur vérifiée par l'essai lui-même.
Alerte ntfy par la fonction commune (lib_commun.ntfy) SEULEMENT en cas d'échec (ou de retour au vert), sur le sujet des heures calmes
(nuit_calme.sujet : repris par le bilan de 07:30). Résultats : /var/lib/media-pwa-garde/<date>/ (14 derniers gardés) et etat.json.
vague3-20261226 (lot 1) : puis `pwa-regressions.py --verifier` (LECTURE SEULE : repères disparus des fiches, écran jamais au repos, erreur
JavaScript), Chromium 390 seul (PWA_RAPIDE=1) les nuits de matrice réduite, 3 navigateurs les nuits de matrice complète ; journal
<date>/regressions.log. Un défaut d'usage et une régression la même nuit = UNE seule notification, qui nomme l'écran et le repère disparu.
usage : python3 -I scripts/pwa-garde-nuit.py --simuler | --appliquer"""
import json, os, re, shutil, subprocess, sys, time

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import lib_commun as lc     # noqa: E402
import nuit_calme           # noqa: E402

PILE = "/srv/media-stack"
PY = PILE + "/outils/venv-playwright/bin/python"
ETAT = os.environ.get("STATE_DIRECTORY", "/var/lib/media-pwa-garde")


APP = PILE + "/config/demandes/app"
REGRESSIONS = ICI + "/pwa-regressions.py"
REGRESSIONS_DELAI = 1800          # 3 navigateurs : environ 10 min mesurées ; Chromium 390 seul : environ 4 min


def empreinte_page(racine=APP):
    """environnement-20261225 : empreinte de la page (chemin, taille, date de chaque fichier servi) : change dès qu'un fichier de la page change."""
    import hashlib
    h = hashlib.sha256()
    for d, sous, fichiers in os.walk(racine):
        sous[:] = sorted(x for x in sous if x not in ("__pycache__", "node_modules", ".git"))
        for f in sorted(fichiers):
            try:
                st = os.stat(os.path.join(d, f))
            except OSError:
                continue
            h.update(("%s %d %d\n" % (os.path.relpath(os.path.join(d, f), racine), st.st_size, int(st.st_mtime))).encode())
    return h.hexdigest()[:16]


def matrice(avant, empreinte, maintenant=None):
    """environnement-20261225 (audit L5 : 25 min et 1 693 s de processeur chaque matin) : matrice complète (2 moteurs, 2 thèmes) le dimanche,
    quand la page a changé depuis la dernière matrice complète, après un défaut, ou si la dernière complète a plus de 7 jours ;
    sinon Chromium, thème sombre (390 et 1440 px, mêmes vues). -> (complete, arguments en plus)."""
    t = maintenant or time.time()
    complete = (time.localtime(t).tm_wday == 6 or not avant or not avant.get("ok_qualite", avant.get("ok")) or avant.get("empreinte_complete") != empreinte
                or t - (avant.get("maj_complete") or 0) > 7 * 86400)
    return complete, ([] if complete else ["--moteur", "chromium", "--themes", "sombre"])


def ecran_lisible(nom):
    """« film », « série en cours « X » », « écran calendrier »… -> libellé pour jmorin (« Fiche film », « Écran Sorties »…)."""
    if nom.startswith("écran "):
        v = nom[6:]
        return "Écran " + {"calendrier": "Sorties (calendrier)", "mediatheque": "Médiathèque", "ma-liste": "Ma liste"}.get(v, v.capitalize())
    if nom.startswith("Enfants"):
        return "Profil " + nom
    return "Fiche " + nom


def lire_regressions(texte):
    """Lignes « RÉGRESSION <écran> · <moteur> <largeur> : <quoi> » de pwa-regressions.py -> phrases lisibles, une par écran et par défaut,
    les navigateurs concernés entre parenthèses (le même repère disparu dans 3 navigateurs = une ligne)."""
    vus = {}
    for l in texte.splitlines():
        l = l.strip()
        if not l.startswith("RÉGRESSION "):
            continue
        s = l[len("RÉGRESSION "):]
        m = re.match(r"^(.*?) · ((?:chromium|webkit) \d+) : (.*)$", s)
        if not m:
            vus.setdefault(s[:200], [])
            continue
        quoi = re.sub(r"^(manque|disparu) : ", "absent : ", m.group(3))
        vus.setdefault("%s : %s" % (ecran_lisible(m.group(1)), quoi[:200]), []).append(m.group(2))
    return ["%s (%s)" % (p, ", ".join(v)) if v else p for p, v in vus.items()]


def lancer_regressions(dossier, complete, env=None):
    """pwa-regressions.py --verifier (lecture seule). -> (ok, phrases). Interrompu ou illisible = pas ok, avec une phrase qui le dit."""
    env = dict(os.environ if env is None else env)
    if complete:
        env.pop("PWA_RAPIDE", None)
    else:
        env["PWA_RAPIDE"] = "1"
    journal_ = dossier + "/regressions.log"
    try:
        with open(journal_, "w") as j:
            code = subprocess.run([PY, REGRESSIONS, "--verifier"], stdout=j, stderr=subprocess.STDOUT, env=env, timeout=REGRESSIONS_DELAI).returncode
    except subprocess.TimeoutExpired:
        code = "délai dépassé"
    except OSError as e:
        code = type(e).__name__
    try:
        phrases = lire_regressions(open(journal_, encoding="utf-8", errors="replace").read())
    except OSError:
        phrases = []
    if code != 0 and not phrases:
        phrases = ["contrôle des régressions interrompu (%s) : voir regressions.log" % code]
    return code == 0 and not phrases, phrases


def message(graves, exemples, regressions, dossier):
    """-> (titre, texte) de l'UNIQUE notification de la nuit (défauts d'usage, régressions d'affichage, ou les deux)."""
    parties = []
    if graves:
        resume = "\n".join("• " + x for x in dict.fromkeys(exemples)) or "voir le journal"
        parties.append("Le contrôle de la nuit a trouvé %d défaut(s) grave(s) (bouton recouvert, retour cassé…).\n%s" % (graves, resume))
    if regressions:
        plus = "\n… et %d autre(s)" % (len(regressions) - 6) if len(regressions) > 6 else ""
        parties.append("Par rapport à la référence, %s (repère disparu, écran jamais au repos, erreur JavaScript) :\n%s%s"
                       % ("un écart" if len(regressions) == 1 else "%d écarts" % len(regressions), "\n".join("• " + x for x in regressions[:6]), plus))
    titre = ("Page Mes demandes : défauts d'usage et d'affichage" if graves and regressions else
             "Page Mes demandes : défaut d'usage détecté" if graves else "Page Mes demandes : régression d'affichage")
    return titre, "\n".join(parties) + "\nDétail : %s" % dossier


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("--simuler", "--appliquer"):
        print(__doc__)
        return 2
    dossier = "%s/%s" % (ETAT, time.strftime("%Y%m%d-%H%M"))
    try:
        avant = json.load(open(ETAT + "/etat.json"))
    except (OSError, ValueError):
        avant = {}
    emp = empreinte_page()
    complete, plus = matrice(avant, emp)
    cmd = [PY, ICI + "/pwa-qualite.py", "garde", dossier] + plus
    if sys.argv[1] == "--simuler":
        print("lancerait (%s) :" % ("matrice complète" if complete else "Chromium, thème sombre"), " ".join(cmd))
        print("puis (%s) :" % ("3 navigateurs" if complete else "Chromium 390 seul"), ("" if complete else "PWA_RAPIDE=1 ") + PY + " " + REGRESSIONS + " --verifier",
              "> %s/regressions.log" % dossier)
        return 0
    os.makedirs(dossier, exist_ok=True)
    t0 = time.time()
    with open(dossier + "/garde.log", "w") as journal:
        r = subprocess.run(cmd, stdout=journal, stderr=subprocess.STDOUT, timeout=3 * 3600)
    try:
        rapport = json.load(open(dossier + "/garde-rapport.json", encoding="utf-8"))
    except (OSError, ValueError):
        rapport = {"defauts": [{"gravite": "grave", "vue": "essai", "quoi": "rapport absent (essai interrompu)"}]}
    graves = [d for d in rapport.get("defauts", []) if d.get("gravite") == "grave"]
    ok_qualite = r.returncode == 0 and not graves
    t1 = time.time()
    ok_reg, regressions = lancer_regressions(dossier, complete)
    ok = ok_qualite and ok_reg
    etat = {"maj": int(time.time()), "ok": ok, "ok_qualite": ok_qualite, "complete": complete,
            "empreinte_complete": emp if complete and ok_qualite else avant.get("empreinte_complete"),
            "maj_complete": int(time.time()) if complete and ok_qualite else avant.get("maj_complete"), "graves": len(graves), "defauts": len(rapport.get("defauts", [])), "duree_s": int(time.time() - t0),
            "dossier": dossier, "exemples": ["%s : %s" % (d.get("vue"), d.get("quoi")) for d in graves[:5]],
            "regressions_ok": ok_reg, "regressions": len(regressions), "regressions_exemples": regressions[:8], "regressions_duree_s": int(time.time() - t1)}
    json.dump(etat, open(ETAT + "/etat.json", "w"), ensure_ascii=False)
    sujet = nuit_calme.sujet(urgent=False)
    if not ok:
        if not ok_qualite and not graves:      # essai interrompu sans rapport lisible : dit comme avant
            graves = [{"vue": "essai", "quoi": "code %s" % r.returncode}]
            etat["exemples"] = etat["exemples"] or ["essai : interrompu (code %s), voir garde.log" % r.returncode]
        titre, texte = message(len(graves), etat["exemples"], regressions, dossier)
        lc.ntfy(titre, texte, categorie="probleme", topic=sujet)
    elif avant and not avant.get("ok"):
        lc.ntfy("Page Mes demandes : de nouveau sans défaut", "Le contrôle de la nuit ne trouve plus de défaut grave.", categorie="repare", topic=sujet)
    dates = sorted(d for d in os.listdir(ETAT) if d[:8].isdigit())
    for d in dates[:-14]:
        shutil.rmtree(os.path.join(ETAT, d), ignore_errors=True)
    print(json.dumps(etat, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
