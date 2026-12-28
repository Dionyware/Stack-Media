#!/usr/bin/env python3
"""notifs-20261227-test.py : points 3 et 4 du chantier notifs-20261227, HORS LIGNE.
Point 3 : contrôle de qualité des traductions (répliques, horodatages, vides, anglais, parasites, longueur), bilan du matin (retrait par un
faux Bazarr, nouvel essai, 2 essais au plus, UNE notification). Point 4 : « Prêt à regarder » (VF immédiat, VO avec sous-titre, attente de 6 h,
regroupement, première passe muette, doublon avec la page), politique et dédoublonnage de lib_commun.
Aucun réseau : faux Bazarr / Sonarr / ntfy en mémoire, dossiers temporaires, faux jeton. Lancer : python3 -I scripts/tests/notifs-20261227-test.py"""
import datetime, importlib.util, os, sys, tempfile, time

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
TMP = tempfile.mkdtemp(prefix="notifs-20261227-")
# essai indépendant de l'environnement de la suite (isolée, nuit, NTFY_ESSAI…) : même départ que notifs-politique-tests
for _v in ("NOTIFS_POLITIQUE", "NTFY_ESSAI", "NTFY_SIMULER"):
    os.environ.pop(_v, None)
os.environ["ST_TRADUIRE_ETAT"] = TMP + "/st"
os.environ["PRET_ETAT"] = TMP + "/pret"
sys.path.insert(0, SCRIPTS)
import lib_commun as lc   # noqa: E402
if os.path.realpath(SCRIPTS) != "/srv/media-stack/scripts":
    lc.RACINE, lc.SCRIPTS_REELS = "/srv/media-stack", os.path.realpath(SCRIPTS) + "/"
sys.argv = [os.path.join(SCRIPTS, "controle-nuit.py")]


def charge(nom, fic):
    sp = importlib.util.spec_from_file_location(nom, os.path.join(SCRIPTS, fic))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


st = charge("st_traduire_nuit", "st-traduire-nuit.py")
pr = charge("pret_a_regarder", "pret-a-regarder.py")
N, KO = [0], []


def verifier(nom, ok):
    N[0] += 1
    print(("ok    " if ok else "ÉCHEC ") + nom)
    if not ok:
        KO.append(nom)


def srt(cues, marque=False):
    L = []
    if marque:
        L.append("1\n00:00:00,000 --> 00:00:01,000\n# Subtitles translated with Lingarr #\n")
    for i, (d, f, t) in enumerate(cues):
        L.append("%d\n%s --> %s\n%s\n" % (i + 1 + marque, d, f, t))
    return "\n".join(L)


SRC = [("00:00:01,000", "00:00:03,000", "I don't know what you want from me."), ("00:00:04,000", "00:00:06,000", "We should go now, before they come back."),
       ("00:00:07,000", "00:00:09,000", "Please, let me explain everything to you."), ("00:00:10,000", "00:00:12,000", "<i>It was a long night.</i>")]
BON = [(a, b, t) for (a, b, _), t in zip(SRC, ["Je ne sais pas ce que tu veux de moi.", "On devrait y aller, avant qu'ils reviennent.",
                                               "Je t'en prie, laisse-moi tout t'expliquer.", "<i>Ce fut une longue nuit.</i>"])]
S = st.lire_srt(srt(SRC))


def defauts(cues, src=S, marque=True):
    return st.controle_qualite(src, st.lire_srt(srt(cues, marque)))


# ---------------------------------------------------------------- point 3 : contrôle de qualité
verifier("bonne traduction (avec réplique de marque) : aucun défaut", defauts(BON) == [])
verifier("marque de Lingarr écartée de la lecture", len(st.lire_srt(srt(BON, True))) == 4)
verifier("une réplique en moins : détecté", any("répliques : 3 au lieu de 4" in d for d in defauts(BON[:3])))
decale = [(a, "00:00:05,000" if i == 1 else b, t) for i, (a, b, t) in enumerate(BON)]
verifier("horodatage différent : détecté", any("horodatages" in d for d in defauts(decale)))
vide = [(a, b, "" if i == 2 else t) for i, (a, b, t) in enumerate(BON)]
verifier("réplique vide : détecté", any("vide" in d for d in defauts(vide)))
verifier("réplique vide aussi dans la source : tolérée", defauts(vide, st.lire_srt(srt([x if i != 2 else (x[0], x[1], "") for i, x in enumerate(SRC)]))) == [])
anglais = [(a, b, s[2]) for (a, b, _), s in zip(BON, SRC)]
verifier("traduction restée en anglais : détecté", any("anglais" in d for d in defauts(anglais * 1)))
un_anglais = list(BON)
un_anglais[0] = SRC[0]
verifier("une seule réplique en anglais (nom propre, chanson) : tolérée", defauts(un_anglais) == [])
for txt, nom in (("Voici la traduction : on devrait y aller.", "« Voici la traduction »"), ("<think>je traduis</think> On y va.", "balise think"),
                 ("<translation>On y va.</translation>", "balise translation"), ("Here is the translation: on y va", "« here is the translation »"),
                 ("```On y va```", "bloc de code")):
    p = list(BON)
    p[1] = (p[1][0], p[1][1], txt)
    verifier("texte parasite : %s" % nom, any("parasite" in d or "balises" in d for d in defauts(p)))
verifier("balises i / b / font : permises", defauts([(a, b, "<b>%s</b>" % t if i == 0 else t) for i, (a, b, t) in enumerate(BON)]) == [])
trop_long = [(a, b, t * 6) for a, b, t in BON]
verifier("traduction trop longue : détecté", any("longueur" in d for d in defauts(trop_long)))
trop_court = [(a, b, "Oui.") for a, b, t in BON]
verifier("traduction trop courte : détecté", any("longueur" in d for d in defauts(trop_court)))
verifier("source introuvable : contrôles sans source (bonne -> aucun défaut)", defauts(BON, None) == [])
verifier("source introuvable : parasite quand même détecté", any("parasite" in d for d in defauts([(BON[0][0], BON[0][1], "Voici la traduction")] + BON[1:], None)))
verifier("traduction vide", st.controle_qualite(S, []) == ["traduction vide"])

# ---------------------------------------------------------------- point 3 : bilan (faux Bazarr, faux ntfy)
VID = TMP + "/Serie.S01E01.mkv"


class FauxBazarr:
    def __init__(self):
        self.supprimes = []

    def get(self, chemin, params=None):
        return {"data": [{"sonarrSeriesId": 7}]}

    def delete(self, chemin, champs):
        self.supprimes.append((chemin, champs))
        if os.path.exists(self.dernier):
            os.remove(self.dernier)
        return 204


def poser(nom, cues, marque=True, cle=None, essais=1):
    src, dst = "%s/%s.en.srt" % (TMP, nom), "%s/%s.fr.srt" % (TMP, nom)
    open(src, "w", encoding="utf-8").write(srt(SRC))
    open(dst, "w", encoding="utf-8").write(srt(cues, marque))
    etat["faits"].append({"cle": cle or nom, "titre": nom, "fichier": dst, "quand": int(time.time()) - 3600, "type": "episode", "id": hash(nom) % 1000,
                          "duree_s": 60, "video": VID, "source": "externe", "source_hote": src})
    etat["tentatives"][cle or nom] = {"essais": essais, "dernier": int(time.time()) - 3600, "resultat": "traduit"}
    return dst


etat = {"tentatives": {}, "faits": []}
poser("Bonne S01E01", BON)
mauvaise1 = poser("Ratee S01E02", BON[:2])
mauvaise2 = poser("Ratee-deux-fois S01E03", [(a, b, "Voici la traduction") for a, b, _ in BON], essais=2)
etat["derniere_nuit"] = {"quand": int(time.time()) - 3600, "echecs": ["Echec S01E04"], "arret": "deux échecs"}
st.sauver(etat)
ENVOIS = []
st.lc.ntfy = lambda titre, msg, **k: ENVOIS.append((titre, msg, k)) or True
faux = FauxBazarr()
st.Bazarr = lambda: faux
_del = faux.delete
faux.delete = lambda chemin, champs: (setattr(faux, "dernier", champs["path"].replace("/data/trident/series", "/srv/media/trident/Séries")) or _del(chemin, champs))
# les fichiers de l'essai sont hors des dossiers de la bibliothèque : Bazarr voit le même chemin
st.HOTE_VERS_CONTENEUR = ((TMP, "/conteneur"),)
faux.delete = lambda chemin, champs: (setattr(faux, "dernier", champs["path"].replace("/conteneur", TMP)) or _del(chemin, champs))

st.bilan(False)
verifier("simulation : rien supprimé, rien envoyé, état intact", not faux.supprimes and not ENVOIS and os.path.exists(mauvaise1) and
         all(f.get("controle") is None for f in st.charger()["faits"]))
st.bilan(True)
e2 = st.charger()
verifier("ratée : supprimée par Bazarr (DELETE, langue fr)", len(faux.supprimes) == 2 and all(c[0] == "/api/episodes/subtitles" and c[1]["language"] == "fr" for c in faux.supprimes)
         and not os.path.exists(mauvaise1))
verifier("première ratée : marquée pour un nouvel essai la nuit suivante", e2["tentatives"]["Ratee S01E02"].get("relancer") is True)
verifier("ratée au 2e essai : pas de nouvel essai", not e2["tentatives"]["Ratee-deux-fois S01E03"].get("relancer"))
verifier("bonne : gardée et marquée ok", os.path.exists(TMP + "/Bonne S01E01.fr.srt") and [f for f in e2["faits"] if f["titre"] == "Bonne S01E01"][0]["controle"] == "ok")
verifier("UNE seule notification", len(ENVOIS) == 1)
t, m, k = ENVOIS[0]
verifier("titre : 3 traduits, 1 réussi, 2 retirés", t == "Sous-titres de la nuit : 3 traduits, 1 réussi, 2 retirés")
verifier("texte : réussis, retirées avec raison, échec de la nuit, sans chemin", "Réussis : Bonne S01E01" in m and "Retirée : Ratee S01E02" in m and "nouvel essai la nuit suivante" in m
         and "abandon après 2 essais" in m and "Echec S01E04" in m and "/" not in m.replace("S01E0", ""))
verifier("deuxième bilan : rien à dire, aucune notification", (st.bilan(True), len(ENVOIS))[1] == 1)
# nouvel essai : le candidat n'est plus écarté par RELANCE_J
verifier("règle de la notification : discrète, jamais sonnerie", lc.decider("Sous-titres de la nuit : 3 traduits, 1 réussi, 2 retirés", m)["mode"] == "discret")

# ---------------------------------------------------------------- point 4 : « Prêt à regarder »
def ep(i, s, e, arrive, **x):
    d = {"airDateUtc": pr.iso(arrive - 7200), "id": i, "seasonNumber": s, "episodeNumber": e, "hasFile": True, "monitored": True,
         "episodeFile": {"dateAdded": pr.iso(arrive), "mediaInfo": {"audioLanguages": x.get("audio", "eng")}, "languages": []}}
    return d


MAINT = time.time()
SERIES = [{"id": 1, "title": "Serie VO", "monitored": True, "originalLanguage": {"name": "English"}, "tmdbId": 11, "previousAiring": pr.iso(MAINT - 86400), "images": []},
          {"id": 2, "title": "Serie VF", "monitored": True, "originalLanguage": {"name": "English"}, "tmdbId": 22, "previousAiring": pr.iso(MAINT - 86400), "images": []},
          {"id": 3, "title": "Serie FR", "monitored": True, "originalLanguage": {"name": "French"}, "tmdbId": 33, "nextAiring": pr.iso(MAINT + 86400), "images": []},
          {"id": 4, "title": "Vieille serie", "monitored": True, "originalLanguage": {"name": "English"}, "previousAiring": pr.iso(MAINT - 90 * 86400), "images": []},
          {"id": 5, "title": "Pas suivie", "monitored": False, "originalLanguage": {"name": "English"}, "previousAiring": pr.iso(MAINT - 86400), "images": []}]
EPS = {1: [ep(101, 1, 2, MAINT - 3600), ep(102, 1, 3, MAINT - 3600)], 2: [ep(201, 3, 4, MAINT - 3600, audio="eng / fre")], 3: [ep(301, 2, 5, MAINT - 3600, audio="fre")],
       4: [ep(401, 1, 1, MAINT - 3600)], 5: [ep(501, 1, 1, MAINT - 3600)]}
SOUS_TITRES = {}   # id d'épisode -> (prêt, détail)
pr.st.arr = lambda base, cle, chemin: SERIES if chemin == "/series" else EPS[int(chemin.split("seriesId=")[1].split("&")[0])]
pr.st.rangs = lambda: {}
pr.st.Bazarr = lambda: object()
pr.sous_titre_fr = lambda bz, i, es: SOUS_TITRES.get(i, (False, "aucun sous-titre français"))
pr.lc.ntfy = lambda titre, msg, *a, **k: ENVOIS.append((titre, msg, k)) or True
ENVOIS.clear()

pr.passage(True, MAINT)
verifier("première passe : l'existant est noté, aucune notification", not ENVOIS and all(v["notifie"] == "initial" for v in pr.charger()["episodes"].values()))
EPS[1].append(dict(ep(109, 1, 1, MAINT - 600), airDateUtc=pr.iso(MAINT - 400 * 86400)))   # ancien épisode importé : jamais annoncé
verifier("seules les séries suivies sont lues (pas la vieille série, ni la non monitorée)", {v["serie"] for v in pr.charger()["episodes"].values()} == {"Serie VO", "Serie VF", "Serie FR"})

# nouveaux épisodes arrivés depuis la première passe
ARR = MAINT + 4 * 3600
EPS[1] = [ep(101, 1, 2, MAINT - 3600), ep(102, 1, 3, MAINT - 3600), ep(103, 1, 4, ARR - 3000), ep(104, 1, 5, ARR - 3000)]
EPS[2].append(ep(202, 3, 5, ARR - 3000, audio="eng / fre"))
EPS[3].append(ep(302, 2, 6, ARR - 100, audio="fre"))
pr.passage(True, ARR)
verifier("VO sans sous-titre : attente ; VF : prêt dès l'arrivée ; série française arrivée il y a 1 min : attend le regroupement (10 min)", len(ENVOIS) == 1)
t, m, k = ENVOIS[0]
verifier("un seul épisode prêt : titre de la série", t == "Serie VF : prêt à regarder" and m.startswith("Saison 3, épisode 5."))
verifier("la notification n'a ni mention de sous-titre ni chemin", "sous-titres" not in m.lower() and "/" not in m)
verifier("fiche de la page jointe", k.get("fiche") == ("tv", 22))
verifier("règle de politique : pret-a-regarder, sonne le jour", lc.decider(t, m, maintenant=datetime.datetime(2026, 12, 27, 14, 0))["regle"] == "pret-a-regarder")
verifier("famille : catégorie « ajout »", lc.famille(t, m)[1] == "ajout")
verifier("objets : l'épisode est reconnu (dédoublonnage avec la page et « Nouvel épisode »)", lc.objets(t, m) == {"e:serie vf:3:5"})
ENVOIS.clear()
pr.passage(True, ARR + 60)
verifier("deuxième passage : pas de doublon", not ENVOIS)

SOUS_TITRES[103] = (True, "fichier x.fr.srt")
pr.passage(True, ARR + 900)
verifier("VO avec sous-titre (S01E04) + série française, prêtes au même passage : UNE notification groupée, la VO sans sous-titre attend",
         len(ENVOIS) == 1 and ENVOIS[0][0] == "Prêt à regarder : 2 épisodes" and "• Serie VO : saison 1, épisode 4" in ENVOIS[0][1]
         and "• Serie FR : saison 2, épisode 6" in ENVOIS[0][1] and "pas encore là" not in ENVOIS[0][1])
ENVOIS.clear()
pr.passage(True, ARR + 18000)
verifier("avant 6 h : l'autre épisode VO attend toujours", not ENVOIS)
pr.passage(True, ARR + 19000)
verifier("après 6 h : on prévient quand même, avec « sous-titres pas encore là »", len(ENVOIS) == 1 and ENVOIS[0][0] == "Serie VO : prêt à regarder"
         and "pas encore là" in ENVOIS[0][1])
ENVOIS.clear()
pr.passage(True, ARR + 20000)
verifier("et rien de plus ensuite (une seule notification par épisode)", not ENVOIS)

# regroupement de plusieurs épisodes et de plusieurs séries
pr.charger = lambda: {"initialise": "x", "episodes": {}}
ENVOIS.clear()
prets = [{"serie": "A", "s": 1, "e": 2, "sans_st": False, "options": {}}, {"serie": "A", "s": 1, "e": 3, "sans_st": False, "options": {}},
         {"serie": "B", "s": 2, "e": 1, "sans_st": True, "options": {}}]
t, m, _ = pr.composer(prets)
verifier("plusieurs séries : un titre, une ligne par série, mention des sous-titres manquants", t == "Prêt à regarder : 3 épisodes" and
         "• A : saison 1, épisodes 2 et 3" in m and "• B : saison 2, épisode 1 (sous-titres pas encore là)" in m)
verifier("objets de la liste groupée reconnus", lc.objets(t, m) == {"e:a:1:2", "e:a:1:3", "e:b:2:1"})
t1, m1, _ = pr.composer(prets[:2])
verifier("une série, deux épisodes : titre au pluriel", t1 == "A : 2 épisodes prêts à regarder" and lc.objets(t1, m1) == {"e:a:1:2", "e:a:1:3"})
verifier("règle de politique pour les titres groupés", all(lc.decider(x, "", maintenant=datetime.datetime(2026, 12, 27, 14, 0))["regle"] == "pret-a-regarder" for x in (t, t1)))
verifier("doublon page : un épisode déjà annoncé n'est pas rejoué (même objet)", lc.objets("Disponible", "A est disponible (S01E02).") & lc.objets(t1, m1) == {"e:a:1:2"})

print("\nRésultat : %d vérifications, %d en échec" % (N[0], len(KO)))
sys.exit(1 if KO else 0)
