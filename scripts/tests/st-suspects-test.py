#!/usr/bin/env python3
"""srt-suspects-20261228 : diagnostic et correction des sous-titres suspects sur une parole fabriquée. Hors ligne : .srt et vidéos
factices dans un dossier temporaire, mesures de st-calage.py remplacées par une piste d'énergie fabriquée, faux Bazarr (GET seulement)."""
import importlib.util, json, os, re, sys, tempfile
import numpy as np
ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="st-suspects-")
os.environ["ST_SUSPECTS_ETAT"] = TMP + "/etat"
os.environ["ST_COUVERTURE_ETAT"] = TMP + "/couverture"
sp = importlib.util.spec_from_file_location("s", os.path.join(ICI, "st-suspects.py"))
s = importlib.util.module_from_spec(sp); sp.loader.exec_module(s)
sc = s.sc
ko = 0


def verif(nom, ok, detail=""):
    global ko
    ko += not ok
    print(("ok    " if ok else "ÉCHEC ") + nom + ("" if ok else "  %s" % (detail,)))


# ---------------------------------------------------------------- parole fabriquée (40 min), comme st-calage-test.py
g = np.random.default_rng(3)
D, t, vrai = 2400, 5., []
while t < D - 20:
    d = g.uniform(1, 4); vrai.append((t, t + d)); t += d + g.choice([.2, .8, 2., 6.])
e = g.normal(0, .8, D * 10)
for a, z in vrai:
    e[int(a * 10):int(z * 10)] += 1.6
e = (e - e.mean()) / e.std()
lectures = []
sc.energie = lambda v, debut, n: (lectures.append(v), e)[1]
sc.duree = lambda v: float(D)
sc.local = lambda p: os.path.isfile(p) and not os.path.islink(p)
sc.annoncer = lambda r: False                 # aucun message pendant l'essai
s.st.lecture_en_cours = lambda: (False, "aucune lecture")
BIB = TMP + "/bib"
os.makedirs(BIB)


def poser(nom, ts, brut=None):
    """Écrit Film nom.mkv (vide) et Film nom.fr.srt ; -> chemin du .srt."""
    open("%s/Film %s.mkv" % (BIB, nom), "wb").close()
    p = "%s/Film %s.fr.srt" % (BIB, nom)
    with open(p, "wb") as f:
        f.write(brut if brut is not None else b"".join(b"%d\r\n%s --> %s\r\nR\xc3\xa9plique %d\r\n\r\n" % (i + 1, sc.horo(a), sc.horo(z), i + 1)
                                                        for i, (a, z) in enumerate(ts)))
    return p


def lu(p):
    with open(p, "rb") as f:
        return f.read()


cas = {
    "cadence": poser("cadence", [((a - 3) * 25 / 23.976, (z - 3) * 25 / 23.976) for a, z in vrai if a > 5]),      # dépasse de ~100 s
    "decalage": poser("decalage", [(a + 62, z + 62) for a, z in vrai]),                                           # 62 s de retard partout
    "paliers": poser("paliers", [(a + p, z + p) for (a, z), p in zip(vrai, [0 if a < 800 else 5 if a < 1600 else 12 for a, _ in vrai])]
                     + [(D + 40 + 4 * i, D + 43 + 4 * i) for i in range(8)]),                                     # coupes, et la fin dépasse
    "scene": poser("scene", [(a + p, z + p) for (a, z), p in zip(vrai, [0 if a < 1500 else 62 for a, _ in vrai])]),  # juste, puis 62 s de retard
    "tronque": poser("tronque", [x for x in vrai if x[0] < D * .4]),
    "credits": poser("credits", vrai + [(D + 80, D + 85)]),                                                       # bien calé + 1 ligne de crédits
    "plus-court": poser("plus-court", vrai + [(D + 40 + 4 * i, D + 43 + 4 * i) for i in range(30)]),              # 30 répliques après la fin
    "vide": poser("vide", None, b"1\n00:00:00,000 --> 00:00:00,001\n \n"),                                        # vidé exprès (35 octets)
    "court": poser("court", vrai[:20] + [(D + 80, D + 85)]),
}
avant = {k: lu(p) for k, p in cas.items()}
verif("le faux .srt vidé exprès est sous le seuil de st-couverture (64 octets)", len(avant["vide"]) <= s.cv.VIDE_OCTETS, len(avant["vide"]))

# ---------------------------------------------------------------- 1. simulation : classement, rien d'écrit dans les .srt
verif("sans option : mode simulation, code 0", s.main(["--fichier", cas["cadence"]]) == 0 and lu(cas["cadence"]) == avant["cadence"])
r = s.main(["--simuler"] + [x for p in cas.values() for x in ("--fichier", p)] + ["--rapport", TMP + "/rapport.md"])
etat = json.load(open(TMP + "/etat/etat.json"))
cat = {k: (etat.get(p) or {}).get("categorie") for k, p in cas.items()}
verif("simulation : code 0, aucun .srt modifié", r == 0 and all(lu(p) == avant[k] for k, p in cas.items()))
verif("(a) cadence 25 / 23,976 reconnue", cat["cadence"] == "cadence" and abs(etat[cas["cadence"]]["cadence"][0] - 23.976 / 25) < 1e-3, etat.get(cas["cadence"]))
verif("(b) décalage constant de 62 s reconnu (au-delà de la fenêtre de st-calage)", cat["decalage"] == "decalage"
      and abs(etat[cas["decalage"]]["correction"]["decalage"] + 62) <= .3, etat.get(cas["decalage"]))
verif("(c) paliers = autre montage : signalé « recalable », pas « sûr »", cat["paliers"] == "autre-version"
      and "recalable" in etat[cas["paliers"]]["detail"] and etat[cas["paliers"]]["correction"]["paliers"] >= 3, etat.get(cas["paliers"]))
verif("(c) scène ajoutée (62 s de retard sur le dernier tiers) : jamais « sûr »", cat["scene"] not in s.SURES, etat.get(cas["scene"]))
B = [(0., True)] * 4
verif("bouts : la fin doit être vérifiée, pas seulement le début", s.bouts(B * 3) and not s.bouts(B * 2 + [(0., False)] * 4) and not s.bouts([(3., True)] * 4 + B * 2))
sans = sc.cadence_probable
sc.cadence_probable = lambda e_, ts_: None        # cadence que la détection de st-calage ne voit pas : retrouvée par le rapport des durées
r2 = s.examiner(cas["cadence"])
sc.cadence_probable = sans
verif("cadence non détectée mais confirmée par accepte() : retrouvée d'après les durées", s.classer(r2[0])[0] == "cadence" and r2[1] is not None
      and abs(r2[0]["correction"]["x"] - 23.976 / 25) < 1e-3, r2[0])
verif("(c) bien calé mais 30 répliques après la fin : autre version", cat["plus-court"] == "autre-version", etat.get(cas["plus-court"]))
verif("(d) tronqué à 40 % : signalé", cat["tronque"] == "tronque", etat.get(cas["tronque"]))
verif("(e) bien calé, une ligne de crédits après la fin : faux positif", cat["credits"] == "faux-positif", etat.get(cas["credits"]))
verif("moins de 60 répliques : non mesurable", cat["court"] == "non-mesurable", etat.get(cas["court"]))
verif("vidé exprès : ni mesuré, ni dans l'état, ni dans le rapport", cas["vide"] not in etat and "Film vide" not in open(TMP + "/rapport.md").read()
      and not any("vide" in v for v in lectures))
md = open(TMP + "/rapport.md").read()
verif("rapport : compteurs et une ligne par fichier", "| (a) cadence d'image erronée : corrigeable | 1 | 0 |" in md and md.count("`Film ") == 8, md[:600])
n0 = len(lectures)
s.main(["--simuler"] + [x for p in cas.values() for x in ("--fichier", p)])
verif("fichier déjà mesuré et inchangé : pas relu", len(lectures) == n0, (n0, len(lectures)))

# ---------------------------------------------------------------- 2. classer() : cas limites (pur)
base = {"duree": 2400., "fin": 2500., "repliques": 700, "apres_fin": 20, "verdict": "DECALE"}
ok1 = {"accepte": True, "paliers": 1, "decalage": -47., "fin": 2390., "reste": 0, "texte": "0:00 -47.0"}
verif("classer : correction nette d'un seul tenant = sûr", s.classer(dict(base, correction=ok1))[0] == "decalage")
verif("classer : même correction mais 9 répliques restent après la fin = autre version", s.classer(dict(base, correction=dict(ok1, reste=9)))[0] == "autre-version")
verif("classer : correction refusée par la mesure = jamais sûr", s.classer(dict(base, correction=dict(ok1, accepte=False)))[0] == "autre-version")
verif("classer : décalage constant de moins de 1 s = faux positif, rien à corriger", s.classer(dict(base, correction=dict(ok1, decalage=-.6, fin=2500.)))[0] == "faux-positif")
verif("classer : 2 paliers acceptés = autre version", s.classer(dict(base, correction=dict(ok1, paliers=2)))[0] == "autre-version")
verif("classer : parole pas nette = indéterminé", s.classer(dict(base, verdict="INDECIS", correction=dict(ok1, accepte=False)))[0] == "indetermine")
verif("classer : la vraie durée ne confirme pas le dépassement = faux positif", s.classer(dict(base, fin=2420.))[0] == "faux-positif")
verif("classer : cadence + correction nette = cadence", s.classer(dict(base, correction=dict(ok1, x=.959)))[0] == "cadence")
verif("classer : cadence vue mais aucun calage net = autre version", s.classer(dict(base, verdict="INDECIS", cadence=[.959, 3.], correction={"accepte": False}))[0] == "autre-version")
verif("classer : indéterminé, rapport des durées de 1,0427 dit dans le détail", "compatible avec une cadence" in s.classer(dict(base, verdict="INDECIS", fin=2502.))[1])

# ---------------------------------------------------------------- 3. --appliquer : --limite obligatoire, sauvegarde, retour
verif("--appliquer sans --limite : refusé (code 2), rien d'écrit", s.main(["--appliquer"] + [x for p in cas.values() for x in ("--fichier", p)]) == 2
      and all(lu(p) == avant[k] for k, p in cas.items()) and not os.path.exists(TMP + "/etat/journal.json"))
verif("--appliquer --limite 0 ou sans nombre : refusé, rien d'écrit", s.main(["--appliquer", "--limite", "0", "--fichier", cas["cadence"]]) == 2
      and s.main(["--appliquer", "--fichier", cas["cadence"], "--limite"]) == 2 and lu(cas["cadence"]) == avant["cadence"])
verif("deux modes à la fois : refusé", s.main(["--simuler", "--appliquer", "--limite", "1"]) == 2)
r = s.main(["--appliquer", "--limite", "1"] + [x for p in cas.values() for x in ("--fichier", p)])
change = [k for k, p in cas.items() if lu(p) != avant[k]]
verif("--appliquer --limite 1 : un seul fichier corrigé, le premier cas sûr", r == 0 and change == ["cadence"], change)
j = json.load(open(TMP + "/etat/journal.json"))
verif("original copié avant l'écriture, octet pour octet", len(j) == 1 and lu(j[0]["copie"]) == avant["cadence"], j)
_b, ts = sc.lire(cas["cadence"])
ecart = max(abs(a - va) for (a, _), (va, _) in zip(ts, [x for x in vrai if x[0] > 5]))
verif("cadence corrigée : chaque réplique à 0,3 s près de la parole", len(ts) == len([x for x in vrai if x[0] > 5]) and ecart <= .3, ecart)
texte = lambda b: re.sub(rb"\d\d:\d\d:\d\d,\d\d\d", b"", b)
verif("seuls les horodatages changent (texte, numéros, fins de ligne identiques)", texte(lu(cas["cadence"])) == texte(avant["cadence"]))
r = s.main(["--appliquer", "--limite", "5"] + [x for p in cas.values() for x in ("--fichier", p)])
change = sorted(k for k, p in cas.items() if lu(p) != avant[k])
verif("--appliquer --limite 5 : seuls cadence et décalage sont corrigés, jamais (c) (d) (e) ni le vidé", r == 0 and change == ["cadence", "decalage"], change)
_b, ts = sc.lire(cas["decalage"])
verif("décalage corrigé : chaque réplique à 0,3 s près de la parole", max(abs(a - va) for (a, _), (va, _) in zip(ts, vrai)) <= .3)
etat = json.load(open(TMP + "/etat/etat.json"))
verif("état : corrigés notés", all(etat[cas[k]].get("remplace") for k in ("cadence", "decalage")) and not etat[cas["paliers"]].get("remplace"))
verif("--retour : originaux remis octet pour octet", s.main(["--retour"]) == 0 and all(lu(p) == avant[k] for k, p in cas.items()))

# ---------------------------------------------------------------- 4. arrêt pendant une lecture sur la box
s.st.lecture_en_cours = lambda: (True, "lecture en cours")
n0 = len(lectures)
s.main(["--simuler", "--refaire"] + [x for p in cas.values() for x in ("--fichier", p)])
verif("lecture en cours sur la box : aucune mesure", len(lectures) == n0)
s.st.lecture_en_cours = lambda: (False, "aucune lecture")

# ---------------------------------------------------------------- 5. liste de départ : couverture.json + faux Bazarr (GET seulement)
class FauxBazarr:
    appels = []

    def get(self, chemin, params=None):
        self.appels.append((chemin, params))
        if chemin == "/api/movies":
            return {"data": [{"radarrId": 7, "subtitles": [{"path": cas["cadence"], "code2": "fr"}, {"path": cas["vide"], "code2": "fr"}]}]}
        return {"data": [{"sonarrEpisodeId": 9, "subtitles": [{"path": cas["tronque"], "code2": "fr"}, {"path": BIB + "/absent.fr.srt"}]}]}

    def __getattr__(self, nom):
        raise AssertionError("appel Bazarr interdit : %s" % nom)


rap = {"lignes": [{"cle": "m7", "defauts": [[os.path.basename(cas["cadence"]), "dépasse"], [os.path.basename(cas["vide"]), "dépasse"]]},
                  {"cle": "e9", "defauts": [[os.path.basename(cas["tronque"]), "tronqué"], ["absent.fr.srt", "tronqué"]]},
                  {"cle": "m8", "defauts": []}]}
fb = FauxBazarr()
verif("suspects : chemins retrouvés par Bazarr en GET, vidé exprès et fichier disparu écartés", s.suspects(rap, fb) == [cas["cadence"], cas["tronque"]],
      s.suspects(rap, fb))
verif("suspects : seuls /api/movies et /api/episodes sont lus, par identifiant", {c for c, _ in fb.appels} == {"/api/movies", "/api/episodes"}
      and all(list(p.values()) in ([[7]], [[9]]) for _, p in fb.appels), fb.appels)
verif("suspects : rapport sans défaut = liste vide, Bazarr non appelé", s.suspects({"lignes": [{"cle": "m1", "defauts": []}]}, None) == [])

verif("st-couverture.fin_srt : la réplique la plus tardive, pas un crédit écrit en dernier avec un horodatage de début",
      s.cv.fin_srt(b"8\n00:41:02,000 --> 00:41:05,500\nFin\n\n9\n00:00:01,000 --> 00:00:04,000\nSous-titres : X\n") == 2465
      and s.cv.defaut_srt(s.cv.fin_srt(b"9\n00:00:01,000 --> 00:00:04,000\nX\n8\n00:41:02,000 --> 00:41:05,500\nFin\n"), 2500) is None)

# ---------------------------------------------------------------- 6. le code : rien de recopié, aucune écriture vers Bazarr, unité de nuit
src = open(os.path.join(ICI, "st-suspects.py"), encoding="utf-8").read()
verif("fonctions de st-calage.py réutilisées, pas recopiées",
      not re.search(r"^def (caler|mesurer|energie|cadence_probable|accepte|verdict|reecrire|decaler|remplacer|retour|paliers_confirmes)\(", src, re.M)
      and all("sc.%s(" % f in src for f in ("caler", "mesurer", "energie", "cadence_probable", "accepte", "verdict", "reecrire", "remplacer", "retour")))
verif("aucune écriture vers Bazarr, aucune recherche", not re.search(r"\.(patch|delete|post)\(|action=|/providers|urllib", src))
verif("l'état de st-calage n'est jamais utilisé (dossier propre à st-suspects)", sc.DOSSIER == TMP + "/etat" and sc.JOURNAL.startswith(TMP + "/etat/"))
u = open(os.path.join(ICI, "media-st-suspects.service"), encoding="utf-8").read()
ex = [l for l in u.splitlines() if l.startswith("ExecStart=")]
verif("unité de nuit : un seul ExecStart, verrou commun, --appliquer avec --limite",
      len(ex) == 1 and re.search(r"flock -o --verbose -w \d+ -E 75 /run/media-nuit-gpu\.lock .*st-suspects\.py --appliquer --limite \d+", ex[0]) is not None, ex)
verif("unité de nuit : code 75 = passage sauté", "SuccessExitStatus=75" in u)

print("st-suspects : %s" % ("tout est vert" if not ko else "%d ÉCHEC(S)" % ko))
sys.exit(1 if ko else 0)
