#!/usr/bin/env python3
"""idees-20261226 (correctif 1) : « Sagas à compléter » en français.
Avant : sorties.sagas() passait à carte_meta le titre ANGLAIS de Radarr, qui l'emportait sur le titre français de la fiche déjà en cache
(22 titres sur 30 en anglais le 26/12 : « Despicable Me 4 », « Serial (Bad) Weddings » pour « Qu'est-ce qu'on a fait au Bon Dieu ? ») ;
le nom de la saga venait lui aussi de Radarr (« Saga Despicable Me : tu en as 3 sur 4 »).
Après : titre = portail._titre_fr (fiche en cache, repli Radarr ; un titre sans lettre latine garde Radarr) ; nom de saga = collections.json
(rayon « saga-<id TMDb> » de collec.py), repli Radarr.
Essai HORS LIGNE : faux portail, faux Radarr, faux collec ; aucune requête, aucune écriture.
Usage : python3 -I pwa-idees-sagas-20261226-tests.py [DOSSIER_APP]"""
import os, re, sys, types

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ("" if cond else "  -> %r" % (detail,)))
    OK, KO = OK + bool(cond), KO + (not cond)


os.environ["SORTIES_FOND"] = "0"
sys.path.insert(0, APP)
sys.dont_write_bytecode = True
import sorties as S

META = {101: {"titre": "Moi, moche et méchant 4"}, 102: {"titre": "Qu'est-ce qu'on a fait au Bon Dieu ?"}, 103: {"titre": "宗师叶问2"}}


class Portail:
    def __init__(self, avec_tfr=True):
        self.cartes = []
        if not avec_tfr:
            self._titre_fr = None

    def _titre_fr(self, genre, tmdb, defaut):          # même règle que portail._titre_fr
        t = (META.get(tmdb) or {}).get("titre") or defaut
        return t if re.search(r"[A-Za-zÀ-ÿ]", t or "") else defaut

    def carte_meta(self, genre, tmdb, extra=None, profil="parent"):   # comme portail.carte_meta : le titre passé l'emporte
        x = dict(extra or {})
        self.cartes.append(x)
        return {"type": genre, "tmdb": tmdb, "titre": x.get("titre") or (META.get(tmdb) or {}).get("titre") or "?", "raison": x.get("raison")}

    def pour_enfants(self, genres, cert):
        return "Animation" in genres

    def exclu(self, *a):
        return False

    def memo(self, cle, ttl, f):
        return f()


def film(tmdb, titre, present, annee=2020, genres=("Comédie",)):
    return {"tmdbId": tmdb, "title": titre, "isExisting": present, "isExcluded": False, "status": "released", "year": annee, "genres": list(genres), "images": []}


COLS = [{"tmdbId": 86066, "title": "Despicable Me Collection", "movies": [film(1, "Despicable Me", True, 2010, ["Animation"]), film(101, "Despicable Me 4", False, 2024, ["Animation"])]},
        {"tmdbId": 262393, "title": "Serial (Bad) Weddings Collection", "movies": [film(2, "Serial (Bad) Weddings 2", True), film(102, "Serial (Bad) Weddings", False, 2014)]},
        {"tmdbId": 70068, "title": "Ip Man Collection", "movies": [film(3, "Ip Man", True), film(103, "Ip Man: Kung Fu Legend", False, 2025)]},
        {"tmdbId": 999, "title": "Inconnue Saga", "movies": [film(4, "Known", True), film(104, "Unknown Sequel", False, 2019)]}]
COLLEC = {"collections": [{"id": "saga-86066", "titre": "Moi, moche et méchant"}, {"id": "finir-saga-262393", "titre": "Pas ce rayon"},
                          {"id": "saga-262393", "titre": "Qu'est-ce qu'on a fait au Bon Dieu ?"}, {"id": "saga-70068", "titre": "  "}, "texte", {"id": 5}]}


def lancer(portail, collec=COLLEC, profil="parent"):
    S.CTX.clear()
    S.CTX.update(portail=portail, arr=lambda *a: COLS, log=lambda m: None)
    m = types.ModuleType("collec")
    m.donnees = (lambda: collec) if not isinstance(collec, Exception) else (lambda: (_ for _ in ()).throw(collec))
    sys.modules["collec"] = m
    return {x["tmdb"]: x for x in S.sagas(profil)["items"]}


r = lancer(Portail())
verifier("titre français de la fiche en cache (Despicable Me 4 -> Moi, moche et méchant 4)", r[101]["titre"] == "Moi, moche et méchant 4", r[101])
verifier("film français titré en anglais par Radarr : titre d'origine rendu", r[102]["titre"] == "Qu'est-ce qu'on a fait au Bon Dieu ?", r[102])
verifier("titre en cache sans lettre latine : titre de Radarr gardé", r[103]["titre"] == "Ip Man: Kung Fu Legend", r[103])
verifier("pas de fiche en cache : titre de Radarr gardé", r[104]["titre"] == "Unknown Sequel", r[104])
verifier("nom de saga français (collections.json) dans la raison", r[101]["raison"] == "Saga Moi, moche et méchant : tu en as 1 sur 2", r[101]["raison"])
verifier("rayon « finir-saga-… » ignoré, « saga-… » retenu", r[102]["raison"].startswith("Saga Qu'est-ce qu'on a fait au Bon Dieu ?"), r[102]["raison"])
verifier("nom vide dans collections.json : nom de Radarr (sans « Collection »)", r[103]["raison"].startswith("Saga Ip Man :"), r[103]["raison"])
verifier("saga absente de collections.json : nom de Radarr", r[104]["raison"].startswith("Saga Inconnue :"), r[104]["raison"])
verifier("champ saga = même nom que la raison", r[101].get("saga") == "Moi, moche et méchant", r[101].get("saga"))

r = lancer(Portail(avec_tfr=False), collec=None)
verifier("portail sans _titre_fr et collections absentes : comportement d'avant (titres et noms de Radarr)",
         r[101]["titre"] == "Despicable Me 4" and r[101]["raison"].startswith("Saga Despicable Me :"), r[101])
r = lancer(Portail(), collec=ValueError("abîmé"))
verifier("collections.json illisible (exception) : pas d'erreur, nom de Radarr", r[101]["raison"].startswith("Saga Despicable Me :") and r[101]["titre"] == "Moi, moche et méchant 4", r[101])
r = lancer(Portail(), collec={"collections": "texte"})
verifier("collections d'un autre type : nom de Radarr", r[102]["raison"].startswith("Saga Serial (Bad) Weddings :"), r[102])
r = lancer(Portail(), profil="enfants")
verifier("profil Enfants : filtre inchangé (seule la saga d'animation reste)", sorted(r) == [101], sorted(r))
verifier("noms_sagas_fr() sans module collec : {}", (sys.modules.pop("collec", None), S.noms_sagas_fr())[1] == {})

src = open(os.path.join(APP, "sorties.py"), encoding="utf-8").read()
verifier("lecture seule : aucune écriture ni requête ajoutée dans sagas()", "open(" not in src[src.index("def noms_sagas_fr"):src.index("# ---------------------------------------------------------------- fil de fond")])

print("pwa-idees-sagas-20261226 : %d essais bons, %d en échec" % (OK, KO))
sys.exit(1 if KO else 0)
