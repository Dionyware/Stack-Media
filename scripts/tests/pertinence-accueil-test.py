#!/usr/bin/env python3
"""pertinence-accueil-test.py (pertinence-20261228) : ce que proposent « Pour toi » et « Ce soir ». Hors ligne, médiathèque et foyer INVENTÉS.

Mesure sur 120 films fabriqués (sagas, genres, notes) et trois profils : suites proposées avant le film qui précède, volets d'une même saga
côte à côte, rayon d'un seul genre, titre déjà dans « Nouveau chez toi », raison qui dit « tu » à deux personnes, liste figée d'un jour à l'autre.
Chaque mesure est un plafond : l'essai échoue si un défaut revient."""
import collections, datetime, os, re, sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
os.environ["FONCTIONS_RACINE"] = "/nonexistent-essai"
os.environ["FONCTIONS_MAINTENANT"] = "1798434000"
sys.path.insert(0, os.path.join(ICI, "..", "fonctions"))
import ce_soir, pertinence as Q, pour_toi

N = KO = 0


def v(nom, cond, detail=""):
    global N, KO
    N, KO = N + 1, KO + (not cond)
    print(("ok    " if cond else "ÉCHEC ") + nom + ((" : %s" % (detail,))[:300] if detail != "" and not cond else ""))


GENRES = [["Action", "Aventure"], ["Action", "Aventure", "Science-Fiction"], ["Action", "Aventure"], ["Drame"], ["Comédie"], ["Thriller", "Crime"], ["Animation", "Familial"]]
FILMS, SAGAS = {}, []
for i in range(1, 121):
    FILMS[i] = {"tmdb": i, "titre": "Film %d" % i, "annee": 1990 + i % 35, "genres": GENRES[i % 7], "duree_min": 80 + (i * 7) % 70, "note": 6 + (i % 30) / 10, "votes": 900,
                "realisateurs": ["Real %d" % (i % 9)], "acteurs": ["Acteur %d" % (i % 11)], "enfants": i % 7 == 6, "affiche": "", "cert": "TP" if i % 7 == 6 else "12",
                "saga": None, "ajout": None, "possede": True}
for k in range(8):                                                    # huit sagas de quatre films ; les derniers volets sont les mieux classés
    ids = [k * 4 + j for j in range(1, 5)]
    for r, i in enumerate(ids):
        FILMS[i].update(titre="Saga %d, film %d" % (k, r + 1), genres=GENRES[k % 3], saga={"id": "saga-%d" % k}, note=7 + r / 2, duree_min=95)
    SAGAS.append({"id": "saga-%d" % k, "nom": "Saga %d" % k, "univers": False, "ordre_sortie": ids, "volets": {},
                  "profils": {p: {"vus": 0, "prochain": ids[0]} for p in ("ana", "ben", "petits")}})
SAGAS[0]["profils"]["ana"] = {"vus": 1, "prochain": 2, "total": 4}


class Vus:
    par = {"ana": {"movie:1": "vu", "movie:40": "vu"}, "ben": {"movie:50": "vu"}, "petits": {}}
    quand = {}

    def vu(self, p, g, t):
        return self.par[p].get("%s:%s" % (g, t)) == "vu"


class D:
    radarr, col, series_tmdb, sonarr = {i: {} for i in FILMS}, {}, {}, {}
    adultes = [{"id": "ana", "nom": "Ana"}, {"id": "ben", "nom": "Ben"}]
    enfant = {"id": "petits", "nom": "Petits", "enfant": True}
    profils = adultes + [enfant]
    vus, ignores, ma_liste = Vus(), {}, {"ben": [{"type": "movie", "tmdb": 77}]}
    notes = {("ana", "movie", 40): 5}
    scores = {p: {"film-%d" % i: {"score": 60 + (i % 4) * 9, "raison": "Parce que tu as %s « Film %d » (drame)." % ("vu" if i % 3 else "mis dans Ma liste", 40 if i % 5 else 50)}
                  for i in FILMS} for p in ("ana", "ben")}
    gouts, liens, pistes_film, filtres, series_releve, pistes = {"profils": {"ana": {"signaux": 40}, "ben": {"signaux": 30}}}, {}, {}, {}, {}, {}
    auj = datetime.date(2026, 12, 28)

    def film(self, t):
        return FILMS[t]

    def possede_film(self, t):
        return t in FILMS

    def qualite_film(self, t):
        return {"image": 6, "libelle": "4K Dolby Vision"}

    def dans_ma_liste(self, p, g, t):
        return any(x["tmdb"] == t for x in self.ma_liste.get(p) or [])


NOUVEAU = {"sept_jours": {"jours": [{"titres": [{"cle": "film-%d" % i, "quoi": "arrivee"} for i in (45, 52, 59)]}]}, "trente_jours": {"jours": []}}
S, d = {"sagas": SAGAS}, D()
P = pour_toi.calculer(d, S, NOUVEAU)["profils"]


def tardifs(pid, L):
    return [t for t in L for s in SAGAS if t in s["ordre_sortie"][1:] and not d.vus.vu(pid, "movie", s["ordre_sortie"][s["ordre_sortie"].index(t) - 1])]


for pid, x in P.items():
    R = {r["id"]: [c["tmdb"] for c in r["titres"]] for r in x["rayons"]}
    tous = [t for L in R.values() for t in L]
    v("%s : des rayons (trois au moins pour un adulte), aucun titre en double" % pid, len(R) >= (1 if pid == "petits" else 3) and len(tous) == len(set(tous)), {k: len(L) for k, L in R.items()})
    v("%s : jamais la suite d'un film pas encore vu" % pid, not tardifs(pid, tous), tardifs(pid, tous))
    v("%s : un seul volet par saga dans un rayon" % pid, all(max(collections.Counter(FILMS[t]["saga"]["id"] for t in L if FILMS[t]["saga"]).values(), default=1) == 1 for L in R.values()))
    v("%s : ce qui est dans « Nouveau chez toi » n'est pas répété, sauf rayon trop court" % pid, not {t for L in R.values() if len(L) == 12 for t in L} & {45, 52, 59})
    v("%s : chaque titre a sa raison" % pid, all(c["raison"].endswith(".") for r in x["rayons"] for c in r["titres"]))
    if pid != "petits":
        gros = {k: max(collections.Counter(g for t in L for g in FILMS[t]["genres"]).values()) for k, L in R.items() if k in ("jamais-lances-4k-dv", "moins-1h45", "mieux-notes")}
        v("%s : rayons ouverts, 7 titres au plus d'un même genre" % pid, gros and max(gros.values()) <= 7, gros)
    else:
        v("Enfants : seulement des titres pour enfants", all(FILMS[t]["enfants"] for t in tous))
v("« Jamais lancés, en 4K Dolby Vision » : jamais commencés", all(not d.vus.vu("ana", "movie", c["tmdb"]) for r in P["ana"]["rayons"] for c in r["titres"]))

# ---- Ce soir
REP = {"profils": {"ana": [{"type": "reprendre", "genre": "movie", "tmdb": 60, "titre": "Film 60", "affiche": "", "reste_min": 25, "quand_txt": "hier", "enfants": False}]}}
C = ce_soir.calculer(d, S, REP, None)[0]["propositions"]
duo = [c for L in C["ana+ben"]["creneaux"].values() for c in L]
v("à deux : jamais « tu »", not [c["raison"] for c in duo if re.search(r"\b(?:tu|ta|te)\b|Tu l'as", c["raison"])], [c["raison"] for c in duo if re.search(r"\b(?:tu|ta|te)\b", c["raison"])][:2])
v("à deux : commencé par un seul, dit avec son nom et pas en tête", any(c["raison"].startswith("Ana l'a commencé hier") for c in duo) and not C["ana+ben"]["creneaux"]["court"][:1] == [c for c in duo if c["tmdb"] == 60][:1])
v("seul : « Tu l'as commencé », en tête", C["ana"]["creneaux"]["episode"][0]["raison"] == "Tu l'as commencé hier : il te reste 25 min.", C["ana"]["creneaux"]["episode"][:1])
v("25 minutes à finir ne sont pas « Toute la soirée »", not any(c["tmdb"] == 60 for c in C["ana"]["creneaux"]["soiree"] + C["ana"]["creneaux"]["deux_heures"]))
for gid, pids in (("ana", ["ana"]), ("ben", ["ben"]), ("ana+ben", ["ana", "ben"])):
    L = C[gid]["creneaux"]["deux_heures"]
    n = collections.Counter(re.findall("«[^»]*»", c["raison"])[0] for c in L if "«" in c["raison"] and c["source"] == "gouts")
    t = [c["tmdb"] for c in L if c["source"] == "gouts" and all(tardifs(p, [c["tmdb"]]) for p in pids)]
    v("%s : 10 titres, aucune suite trop avancée" % gid, len(L) == 10 and not t, (len(L), t))
v("nommer()", [ce_soir.nommer(x, "Ben") for x in ("Parce que tu as vu « X ».", "parce que tu as mis dans Ma liste « Y ».", "Tu l'as commencé hier : il te reste 5 min.")]
  == ["Ben a vu « X ».", "Ben a mis dans sa liste « Y ».", "Ben l'a commencé hier : il reste 5 min."])

# ---- renouvellement
cles = lambda P: [c["cle"] for r in P["ana"]["rayons"] for c in r["titres"]]
v("même jour : même accueil", cles(pour_toi.calculer(d, S, NOUVEAU)["profils"]) == cles(P))
d.auj = datetime.date(2026, 12, 29)
P2 = pour_toi.calculer(d, S, NOUVEAU)["profils"]
v("le lendemain : l'accueil se renouvelle en partie", 0.3 < len(set(cles(P)) & set(cles(P2))) / len(cles(P)) < 1, len(set(cles(P)) & set(cles(P2))) / len(cles(P)))

# ---- règles pures
V = Q.Volets({"sagas": [{"id": "a", "ordre_sortie": [1, 2, 3]}, {"id": "longue", "ordre_sortie": list(range(10, 22))}, {"id": "u", "univers": True, "ordre_sortie": [30, 31]}]})
v("suite remplacée par le premier volet pas vu", V.sans_tardifs([3, 40], lambda i: False, {1, 3, 40}) == [1, 40])
v("premier volet pas disponible : la suite n'est pas proposée", V.sans_tardifs([3, 40], lambda i: False, {3, 40}) == [40])
v("volet précédent vu : la suite reste", V.sans_tardifs([3], lambda i: i < 3, {3}) == [3])
v("longue série de films (James Bond) et univers : libres", not V.tardif(15, lambda i: False) and not V.tardif(31, lambda i: False))
v("variété : quota puis complément", Q.varier(["a1", "a2", "a3", "b1"], lambda x: [x[0]], 2, 4) == ["a1", "a2", "b1", "a3"])
print("%d vérification(s), %d échec(s)" % (N, KO))
sys.exit(1 if KO else 0)
