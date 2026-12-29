#!/usr/bin/env python3
"""contre-lecture-st-20261229 (I1) : un --retour de st-suspects.py ou de st-calage.py n'est plus défait au passage suivant.
Avant : le retour remettait le contenu sans rien noter ; la clé (taille, date) du fichier changeait, il était remesuré puis recorrigé
la nuit suivante. Ici : correction, retour, passage suivant ; le fichier doit rester tel que remis, et le rapport dire « remis à la
main, laissé ». Hors ligne : .srt et vidéos factices dans un dossier temporaire, parole fabriquée, aucun Bazarr, aucun message."""
import contextlib, importlib.util, io, os, sys, tempfile, time
import numpy as np
ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="st-retour-tenu-")
os.environ["ST_SUSPECTS_ETAT"] = TMP + "/suspects"
os.environ["ST_COUVERTURE_ETAT"] = TMP + "/couverture"
os.environ["ST_CALAGE_ETAT"] = TMP + "/calage"
ko = 0


def verif(nom, ok, detail=""):
    global ko
    ko += not ok
    print(("ok    " if ok else "ÉCHEC ") + nom + ("" if ok else "  %s" % (str(detail)[:500],)))


def charge(nom, fic):
    sp = importlib.util.spec_from_file_location(nom, os.path.join(ICI, fic))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


def lu(p):
    with open(p, "rb") as f:
        return f.read()


def dit(f, *a):
    """-> (code, sortie standard) d'un appel."""
    b = io.StringIO()
    with contextlib.redirect_stdout(b):
        r = f(*a)
    return r, b.getvalue()


def cle(p):
    s = os.stat(p)
    return [s.st_size, int(s.st_mtime)]


# ---------------------------------------------------------------- parole fabriquée (40 min), comme st-suspects-test.py
g = np.random.default_rng(3)
D, t, vrai = 2400, 5., []
while t < D - 20:
    d = g.uniform(1, 4); vrai.append((t, t + d)); t += d + g.choice([.2, .8, 2., 6.])
e = g.normal(0, .8, D * 10)
for a, z in vrai:
    e[int(a * 10):int(z * 10)] += 1.6
e = (e - e.mean()) / e.std()

# ================================================================ 1. st-suspects
s = charge("s", "st-suspects.py")
sc = s.sc
lectures = []
sc.energie = lambda v, debut, n: (lectures.append(v), e)[1]
sc.duree = lambda v: float(D)
sc.local = lambda p: os.path.isfile(p) and not os.path.islink(p)
sc.annoncer = lambda r: False
s.st.lecture_en_cours = lambda: (False, "aucune lecture")
BIB = TMP + "/bib"
os.makedirs(BIB)
open(BIB + "/Film decalage.mkv", "wb").close()
P = BIB + "/Film decalage.fr.srt"
with open(P, "wb") as f:
    f.write(b"".join(b"%d\r\n%s --> %s\r\nR\xc3\xa9plique %d\r\n\r\n" % (i + 1, sc.horo(a + 62), sc.horo(z + 62), i + 1) for i, (a, z) in enumerate(vrai)))
os.utime(P, (1700000000, 1700000000))                    # date ancienne : le retour change forcément la clé (taille, date)
avant = lu(P)
s.suspects = lambda rap=None, bz=None: [P]               # liste de la nuit : le fichier est toujours signalé par st-couverture
NUIT = ["--appliquer", "--limite", "8", "--n", "40"]     # la ligne de media-st-suspects.service

r, _ = dit(s.main, NUIT)
corrige = lu(P)
verif("suspects, nuit 1 : le décalage de 62 s est corrigé", r == 0 and corrige != avant and s.sc.charger(s.ETAT, {})[P].get("remplace"))
time.sleep(1.1)                                          # le retour n'a pas lieu dans la seconde de la correction : la date du fichier change
r, _ = dit(s.main, ["--retour"])
verif("suspects, --retour : original remis octet pour octet", r == 0 and lu(P) == avant)
x = sc.charger(s.ETAT, {}).get(P) or {}
verif("suspects, --retour : état noté {remis: true, cle: [taille, date du fichier remis]}", x.get("remis") is True and x.get("cle") == cle(P)
      and not x.get("remplace"), x)
n0 = len(lectures)
r, sortie = dit(s.main, NUIT + ["--rapport", TMP + "/rapport.md"])
verif("suspects, nuit 2 : le fichier remis n'est PAS recorrigé", r == 0 and lu(P) == avant, "recorrigé" if lu(P) == corrige else "autre contenu")
verif("suspects, nuit 2 : pas même remesuré (aucune lecture de la piste audio)", len(lectures) == n0, len(lectures) - n0)
verif("suspects, nuit 2 : le journal dit « remis à la main, laissé »", "remis à la main, laissé" in sortie, sortie)
md = open(TMP + "/rapport.md", encoding="utf-8").read()
verif("suspects : le rapport dit « remis à la main, laissé », et plus « corrigé »", "remis à la main, laissé" in md and "(corrigé)" not in md
      and "| (b) décalage constant : corrigeable | 1 | 0 |" in md, md)
r, _ = dit(s.main, NUIT + ["--fichier", P])
verif("suspects : même nommé par --fichier, laissé", lu(P) == avant and len(lectures) == n0)
r, _ = dit(s.main, ["--simuler"])
verif("suspects : la simulation ne le remesure pas non plus et garde la marque", len(lectures) == n0 and sc.charger(s.ETAT, {})[P].get("remis") is True)
j = sc.charger(sc.JOURNAL, [])
verif("suspects : une seule correction au journal, marquée remise", len(j) == 1 and j[0].get("remis") is True, j)
r, _ = dit(s.main, NUIT + ["--refaire"])
x = sc.charger(s.ETAT, {}).get(P) or {}
verif("suspects, --refaire : la protection est levée, le fichier est recorrigé et la marque retirée", lu(P) == corrige and x.get("remplace") and not x.get("remis"), x)
dit(s.main, ["--retour"])
verif("suspects : second retour, de nouveau l'original et la marque", lu(P) == avant and sc.charger(s.ETAT, {})[P].get("remis") is True)
with open(P, "ab") as f:
    f.write(b"\r\n")                                     # le fichier change (Bazarr le remplace, l'utilisateur l'édite) : la marque ne vaut plus
n0 = len(lectures)
dit(s.main, ["--simuler"])
x = sc.charger(s.ETAT, {}).get(P) or {}
verif("suspects : fichier changé depuis le retour (taille, date) : remesuré, marque retirée", len(lectures) > n0 and not x.get("remis"), x)
verif("remis_a_la_main : pure, clé comparée", sc.remis_a_la_main({"remis": True, "cle": [3, 9]}, [3, 9]) and not sc.remis_a_la_main({"remis": True, "cle": [3, 9]}, [3, 10])
      and not sc.remis_a_la_main({"cle": [3, 9]}, [3, 9]) and not sc.remis_a_la_main(None, [3, 9]))

# ================================================================ 2. st-calage (module séparé, son propre état)
c = charge("c", "st-calage.py")
verif("calage : état propre, distinct de celui de st-suspects", c.DOSSIER == TMP + "/calage" and sc.DOSSIER == TMP + "/suspects")
Q = TMP + "/Serie - S01E02 - Titre.fr.srt"
src = b"1\r\n00:00:01,000 --> 00:00:02,500\r\nUn\r\n\r\n2\r\n00:10:00,100 --> 00:10:01,200\r\nDeux\r\n"
with open(Q, "wb") as f:
    f.write(src)
os.utime(Q, (1700000000, 1700000000))
b, ts = c.lire(Q)
cale = c.reecrire(b, c.decaler(ts, [2, 2]))
appels = []
c.recents = lambda jours: [Q]                            # toujours dans la fenêtre des arrivées récentes de Bazarr
c.lecture_en_cours = lambda: (lambda: (False, ""))
c.annoncer = lambda r: False
c.examiner = lambda f: appels.append(f) or {"etat": "DECALE", "accepte": True, "paliers": "0:00 +2.0", "contenu": cale}
r, _ = dit(c.main, ["--appliquer"])
verif("calage, nuit 1 : le décalé accepté est remplacé", r == 0 and lu(Q) == cale and len(appels) == 1)
time.sleep(1.1)
r, _ = dit(c.main, ["--retour"])
x = c.charger(c.ETAT, {}).get(Q) or {}
verif("calage, --retour : original remis, état noté {remis: true, cle: [taille, date du fichier remis]}", r == 0 and lu(Q) == src and x.get("remis") is True
      and x.get("cle") == cle(Q) and not x.get("remplace"), x)
r, sortie = dit(c.main, ["--appliquer"])
verif("calage, nuit 2 : le fichier remis n'est PAS recalé, ni remesuré", r == 0 and lu(Q) == src and len(appels) == 1, (len(appels), lu(Q) == cale))
verif("calage, nuit 2 : le journal dit « remis à la main, laissé »", "remis à la main, laissé" in sortie, sortie)
r, _ = dit(c.main, ["--appliquer", "--fichier", Q])
verif("calage : même nommé par --fichier, laissé", lu(Q) == src and len(appels) == 1)
c.examiner = lambda f: appels.append(f) or {"etat": "BON"}
c.recents = lambda jours: [Q, TMP + "/autre.fr.srt"]
with open(TMP + "/autre.fr.srt", "wb") as f:
    f.write(src)
r, _ = dit(c.passage, True, 3, 1, [])                    # plafond atteint par l'autre fichier : le remis ne passe pas « en attente »
verif("calage : au-delà du plafond, un fichier remis n'est pas mis en attente de mesure", c.charger(c.ETAT, {})[Q].get("remis") is True
      and c.charger(c.ETAT, {})[Q].get("etat") != "ATTENTE")
c.recents = lambda jours: [Q]
c.examiner = lambda f: appels.append(f) or {"etat": "DECALE", "accepte": True, "paliers": "0:00 +2.0", "contenu": cale}
n0 = len(appels)
r, _ = dit(c.main, ["--appliquer", "--refaire"])
x = c.charger(c.ETAT, {}).get(Q) or {}
verif("calage, --refaire : la protection est levée, le fichier est recalé et la marque retirée", lu(Q) == cale and len(appels) == n0 + 1 and not x.get("remis"), x)
dit(c.main, ["--retour"])
os.utime(Q, (1700000500, 1700000500))                    # fichier changé depuis le retour
n0 = len(appels)
dit(c.main, ["--appliquer"])
verif("calage : fichier changé depuis le retour : remesuré", len(appels) == n0 + 1)

print("st-retour-tenu : %s" % ("tout est vert" if not ko else "%d ÉCHEC(S)" % ko))
sys.exit(1 if ko else 0)
