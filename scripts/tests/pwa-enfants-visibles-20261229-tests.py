#!/usr/bin/env python3
"""enfants-visibles-20261229 : « Reprendre », « Nouveau chez toi » et « Collections » sont visibles dans le profil Enfants (accueil.py), avec tous les filtres d'âge :
marque « enfants » de la fiche, règle de collec.py (une collection vide pour eux est absente), filtre commun (filtre_enfants.py) ; Parent garde ses rayons.
Essai HORS LIGNE : dossier temporaire, fausses règles ; aucune requête. Usage : python3 -I pwa-enfants-visibles-20261229-tests.py [DOSSIER_APP]"""
import json, os, re, shutil, sys, tempfile, time, types
APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
D = tempfile.mkdtemp(prefix="pwa-enf-visibles-")
os.makedirs(D + "/fonctions/fiches")
os.makedirs(D + "/collections")
os.environ.update(DEMANDES_ETAT=D + "/etat.db", FONCTIONS_DOSSIER=D + "/fonctions")
sys.path.insert(0, APP)
sys.dont_write_bytecode = True
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:300]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


def ecrire(chemin, obj):
    with open(D + "/" + chemin, "w", encoding="utf-8") as f:
        json.dump(obj, f)


# Films : 1, 2, 3 permis aux enfants ; 4 marqué « enfants » mais REFUSÉ par la fiche (règle) ; 5 adulte (sans la marque)
FILMS = {1: "Petit film un", 2: "Petit film deux", 3: "Petit film trois", 4: "Film refuse par la fiche", 5: "Film adulte"}
REFUSES_FICHE = {4}
now = time.time()
ecrire("fonctions/fiches/index.json", {"titres": [{"cle": "film-%d" % i, "titre": n, "annee": 2020, "enfants": i != 5} for i, n in FILMS.items()]})
ecrire("fonctions/reprises.json", {"maj": now, "profils": {"enfants": [
    {"cle": "film-%d" % i, "genre": "movie", "tmdb": i, "titre": n, "annee": 2020, "type": "reprendre", "episode": None, "pct": 40, "reste_min": 30,
     "quand": time.strftime("%Y-%m-%d"), "enfants": i != 5} for i, n in FILMS.items()]}})
ecrire("fonctions/nouveau.json", {"sept_jours": {"jours": [{"date": now - 3600, "titres": [
    {"cle": "film-%d" % i, "genre": "movie", "tmdb": i, "titre": n, "annee": 2020, "quand": now - 3600, "quoi": "arrivee", "phrase": "« %s » est arrivé en 4K." % n,
     "enfants": i != 5} for i, n in FILMS.items()]}]}})
SAGAS = [{"id": "saga-douce", "nom": "Saga douce", "possedes": 3, "enfants": True},
         {"id": "saga-refusee", "nom": "Saga refusee", "possedes": 2, "enfants": True},      # marquée, mais ses films sont refusés par la règle : vide pour les enfants
         {"id": "saga-adulte", "nom": "Saga adulte", "possedes": 2, "enfants": False}]
ecrire("fonctions/sagas.json", {"sagas": SAGAS})
F = {str(i): {"t": n, "a": 2020, "g": ["Animation"], "cert": "G", "l": "fr", "d": 90, "vu": False} for i, n in FILMS.items()}
ecrire("collections/collections.json", {"maj": now, "films": F, "collections": [
    {"id": "saga-douce", "groupe": "sagas", "titre": "Saga douce", "sous": "s", "n": 3, "items": [1, 2, 3]},
    {"id": "saga-refusee", "groupe": "sagas", "titre": "Saga refusee", "sous": "s", "n": 2, "items": [4, 5]},
    {"id": "saga-adulte", "groupe": "sagas", "titre": "Saga adulte", "sous": "s", "n": 2, "items": [5, 4]}]})

portail = types.SimpleNamespace(exclu=lambda g, t, *n: False, ok_enfants=lambda g, t: t not in REFUSES_FICHE and t != 5,
                                pour_enfants=lambda g, c, l: True, exclusions=lambda: {"mtime": 1})
portail.exclu = lambda g, t, *n: False
sys.modules["portail"] = portail
import accueil, collec, filtre_enfants as FE
collec.init({"dispo": types.SimpleNamespace(lire=lambda *a: 0)})
for n, m in (("accueil", accueil), ("collec", collec)):
    sys.modules[n] = m
collec.P = lambda: types.SimpleNamespace(exclu=lambda *a: False, pour_enfants=lambda g, c, l: True, exclusions=lambda: {"mtime": 1})
_ok = collec._ok_enfants
collec._ok_enfants = lambda tmdb, f: int(tmdb) not in REFUSES_FICHE and _ok(tmdb, f)


class H:
    def __init__(self, enf=True):
        self.enf = enf
        self.path = "/w/accueil?profil=enfants" if enf else "/w/accueil?profil=parent"

    def profil_impose(self):
        return "enfants" if self.enf else None


def sortie(enf):
    h = H(enf)
    r = accueil.rayons("enfants", enf)      # mêmes fichiers ; enf=False : rayons d'un adulte
    return FE.filtrer(h, json.loads(json.dumps(r)))


try:
    for x in range(40):          # laisse le fil des verdicts finir
        FE.refuse("movie", 1)
        if not FE._FIL["vivant"]:
            break
        time.sleep(0.05)
    r = sortie(True)
    titres = lambda L: {x["titre"] for x in L}
    verifier("Reprendre est visible chez les enfants (titres permis)", titres(r["reprendre"]) >= {FILMS[1], FILMS[2], FILMS[3]}, titres(r["reprendre"]))
    verifier("Nouveau chez toi est visible chez les enfants", isinstance(r["nouveau"], dict) and titres(r["nouveau"]["items"]) >= {FILMS[1], FILMS[2], FILMS[3]}, r["nouveau"])
    verifier("Collections est visible chez les enfants", [c["id"] for c in r["collections"]] == ["saga-douce"], r["collections"])
    verifier("collection vide pour les enfants (films refusés) : absente", "saga-refusee" not in json.dumps(r["collections"]))
    verifier("collection sans la marque « enfants » : absente", "saga-adulte" not in json.dumps(r["collections"]))
    dump = json.dumps(r, ensure_ascii=False)
    verifier("un titre refusé par la fiche n'apparaît nulle part (Reprendre, Nouveau, Collections)", FILMS[4] not in dump, FILMS[4] in dump)
    verifier("un titre sans la marque « enfants » n'apparaît nulle part", FILMS[5] not in dump)
    # sans le calcul des collections ou sur erreur : aucune collection montrée aux enfants
    sauve = collec.donnees
    collec.donnees = lambda: None
    verifier("collections pas encore calculées : rien pour les enfants, pas d'erreur", sortie(True)["collections"] == [])
    collec.donnees = sauve
    # Parent : inchangé (ses rayons ne passent pas par la règle des enfants)
    j = sortie(False)
    verifier("Parent : Reprendre et Nouveau gardent tout", FILMS[5] in json.dumps(j["reprendre"], ensure_ascii=False) and j["nouveau"] is not None, [x["titre"] for x in j["reprendre"]])
    verifier("Parent : Collections garde la saga adulte", {"saga-adulte", "saga-douce"} <= {c["id"] for c in j["collections"]}, j["collections"])
    # côté page : rien ne cache ces trois rayons aux enfants (accueil.js, CSS du profil Enfants)
    js = open(APP + "/accueil.js", encoding="utf-8").read()
    m = re.search(r"body\.enfants\.ac-ok #vue-accueil>:is\(([^)]*)\)\{display:none", js)
    cache = set(m.group(1).split(",")) if m else set()
    verifier("accueil.js : la règle qui masque des rayons aux enfants existe", bool(cache))
    verifier("accueil.js : #s-reprendre, #s-nouveau et #s-coll ne sont pas masqués chez les enfants", not cache & {"#s-reprendre", "#s-nouveau", "#s-coll", "#ac-rayons"}, cache)
finally:
    shutil.rmtree(D, ignore_errors=True)
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
