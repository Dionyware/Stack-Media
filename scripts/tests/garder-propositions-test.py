#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""garder-propositions-test.py (garder-intelligent-20261229) : essais HORS LIGNE du proposeur « Garder sur la station »
(scripts/garder-propositions.py). Titres, chemins et identifiants inventés ; aucune requête réseau (urlopen remplacé), aucun fichier
réel lu ni écrit (dossier temporaire). Couvre : budget, seuil d'arrêt, fichier du Trident jamais rendu, lien mort -> refus, seule copie
-> refus, copie hors registre -> refus, double version, aucun appel en écriture, un seul essai par cas, file de rapatrier.py.

usage : python3 -I garder-propositions-test.py"""
import importlib.util, json, os, stat, sys, tempfile, time

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(ICI), "garder-propositions.py")
TMP = tempfile.mkdtemp(prefix="garder-essai-")
os.environ.update(GARDER_POOL="/faux/pool", GARDER_TRIDENT="/faux/trident", GARDER_DEBRID_HOTE="/faux/debrid",
                  GARDER_SORTIE=TMP + "/sortie/garder", GARDER_CONFIG=TMP + "/absent.json", GARDER_SECRETS=TMP + "/secrets",
                  GARDER_DATA=TMP + "/data", GARDER_REGISTRE=TMP + "/registre.json", GARDER_RADARR="http://127.0.0.1:9/api/v3",
                  GARDER_SONARR="http://127.0.0.1:9/api/v3", MEDIA_SEUILS_ESPACE=TMP + "/absent-seuils.json")
spec = importlib.util.spec_from_file_location("garder_propositions", SCRIPT)
G = importlib.util.module_from_spec(spec)
sys.dont_write_bytecode = True
spec.loader.exec_module(G)

OK, KO = [], []


def verifier(nom, cond, detail=""):
    (OK if cond else KO).append(nom)
    print(("  ok   " if cond else "  ÉCHEC ") + nom + ("" if cond else "  -> %s" % detail))


T0 = 1_800_000_000
JOUR = 86400
GOo = 10 ** 9


class Faux(G.Sources):
    """Sources inventées. debrid : {cible: 'ok' | 'absent' | 'illisible' | 'taille'} ; montage : 'ok' | 'vide'."""

    def __init__(self, films=(), series=(), fichiers=None, registre=None, vus=None, liste=None, reprises=None, sagas=None,
                 liens=None, doubles=None, libres=None, debrid=None, montage="ok", reels=None, projection=(None, []), en_file=frozenset()):
        self._films, self._series, self._fichiers = list(films), list(series), fichiers or {}
        self._registre = {} if registre is None else (None if registre is False else registre)   # False : registre illisible
        self._vus, self._liste, self._reprises, self._sagas = vus or {}, liste or {}, reprises or {}, sagas or []
        self._liens, self._doubles = liens or {}, doubles or {}
        self._libres = libres or {"pool": 5000.0, "trident": 5000.0}
        self._debrid, self._mont = debrid or {}, montage
        self._reels = reels or {}           # chemin hôte -> taille d'un VRAI fichier ; sinon c'est un lien vers DEBRID_CONT + nom
        self._proj, self._en_file = projection, en_file
        self.appels_debrid = []

    def films(self): return self._films
    def series(self): return self._series
    def fichiers_serie(self, i): return self._fichiers.get(i, [])
    def ma_liste(self): return self._liste
    def reprises(self): return self._reprises
    def sagas(self): return self._sagas
    def vus(self): return self._vus
    def liens(self): return self._liens
    def versions_gardees(self): return self._doubles
    def registre(self): return self._registre
    def seuils(self): return G.seuils_espace.lire(TMP + "/absent-seuils.json")
    def projection(self): return self._proj
    def en_file(self): return self._en_file
    def libre_go(self, d): return self._libres.get(d)

    def cible_lien(self, h):
        return None if h in self._reels else "/mnt/debrid/alldebrid/__all__/" + os.path.basename(h)

    def taille_fichier(self, h):
        return self._reels.get(h)

    def disque(self, h):
        return "trident" if h.startswith("/faux/trident/") else "pool"

    def debrid(self, cible, taille=None, lire=False):
        self.appels_debrid.append((cible, lire))
        if self._mont == "vide":
            return None, "le montage AllDebrid est vide : non vérifiable"
        e = self._debrid.get(cible, "ok")
        if e == "absent":
            return False, "le lien AllDebrid n'existe plus"
        if e == "taille":
            return False, "le fichier AllDebrid n'a plus la même taille"
        if e == "illisible" and lire:
            return False, "le lien AllDebrid existe mais ne se lit pas"
        return True, ""


def film(i, tmdb, titre, go, chemin=None):
    chemin = chemin or "/data/library/movies/%s/%s.mkv" % (titre, titre)
    return {"id": i, "tmdbId": tmdb, "title": titre, "year": 2031, "movieFile": {"id": 1000 + i, "path": chemin, "size": int(go * GOo)}}


def cfg(**k):
    c = G.config(TMP + "/absent.json")
    for a, b in k.items():
        c[a] = b
    return c


def liste(*tmdbs, tv=()):
    return {"essai": [{"type": "movie", "tmdb": t} for t in tmdbs] + [{"type": "tv", "tmdb": t} for t in tv]}


# ------------------------------------------------------------------------------------------------ 1. budget
print("1. budget")
S = Faux(films=[film(1, 501, "Le Phare des Brumes", 100), film(2, 502, "Les Neiges de Valcorne", 100), film(3, 503, "Orage sur Pelvoux", 110)],
         liste=liste(501, 502, 503))
d = G.calculer(S, cfg(budget_go=300, plancher_libre_go={"pool": 0, "trident": 0}), T0)
verifier("budget : 2 titres retenus sur 3 (300 Go)", d["totaux"]["a_garder"] == 2, d["totaux"])
verifier("budget : jamais dépassé", d["budget"]["propose_go"] <= 300, d["budget"])
verifier("budget : le 3e est dit « budget atteint »", any("budget atteint" in x["motif"] for x in d["non_retenus"]), d["non_retenus"])
verifier("budget : les écartés n'ont ni commande ni demande", all(x["commande"] is None and x["demande"] is None for x in d["non_retenus"]))
verifier("budget : commande exacte de rapatrier.py", d["a_garder"][0]["commande"].endswith("rapatrier.py --ajouter film:1 --appliquer"),
         d["a_garder"][0]["commande"])
verifier("budget : corps de la page", d["a_garder"][0]["demande"] == {"type": "movie", "tmdb": 501, "action": "garder", "origine": "8480"},
         d["a_garder"][0]["demande"])
verifier("budget : score expliqué en mots", "dans Ma liste" in d["a_garder"][0]["pourquoi"] and d["a_garder"][0]["raisons"])
d = G.calculer(S, cfg(budget_go=300, nombre_max=1, plancher_libre_go={"pool": 0, "trident": 0}), T0)
verifier("nombre maximal tenu", d["totaux"]["a_garder"] == 1 and any("nombre" in x["motif"] for x in d["non_retenus"]))
d = G.calculer(Faux(films=[film(4, 504, "Le Géant de Morlaix", 130)], liste=liste(504)), cfg(), T0)
verifier("titre trop gros : non retenu, dit", d["totaux"]["a_garder"] == 0 and "trop gros" in d["non_retenus"][0]["motif"])
d = G.calculer(Faux(films=[film(5, 505, "Sans Raison Aucune", 2)]), cfg(), T0)
verifier("aucun motif de garder : pas proposé", d["totaux"]["a_garder"] == 0 and not d["non_retenus"])

# ------------------------------------------------------------------------------------------------ 2. seuil
print("2. seuil")
S = Faux(films=[film(1, 501, "Le Phare des Brumes", 50), film(2, 502, "Les Neiges de Valcorne", 80)], liste=liste(501, 502),
         libres={"pool": 1100.0, "trident": 5000.0})
d = G.calculer(S, cfg(plancher_libre_go={"pool": 1000, "trident": 500}), T0)
verifier("seuil : 50 Go passent (1 050 restent), 80 Go non", [x["cle"] for x in d["a_garder"]] == ["film:1"], [x["cle"] for x in d["a_garder"]])
verifier("seuil : motif « seuil d'arrêt »", any("seuil d'arrêt" in x["motif"] for x in d["non_retenus"]), d["non_retenus"])
pl = G.planchers(cfg(plancher_libre_go={"pool": 0, "trident": 0}), G.seuils_espace.lire(TMP + "/absent-seuils.json"))
verifier("plancher jamais sous arret_essentiel_go (pool 300) ni arret_go (Trident 300)", pl == {"pool": 300.0, "trident": 300.0}, pl)
S = Faux(films=[film(1, 501, "Le Phare des Brumes", 50)], liste=liste(501), libres={"pool": 340.0, "trident": 5000.0})
d = G.calculer(S, cfg(plancher_libre_go={"pool": 0, "trident": 0}), T0)
verifier("arret_essentiel_go : 340 - 50 < 300 -> refus", d["totaux"]["a_garder"] == 0 and "seuil" in d["non_retenus"][0]["motif"])
S = Faux(films=[film(1, 501, "Le Phare des Brumes", 50)], liste=liste(501), libres={"pool": None, "trident": 5000.0})
d = G.calculer(S, cfg(), T0)
verifier("place illisible : non vérifiable, refus", d["totaux"]["a_garder"] == 0 and "non vérifiable" in d["non_retenus"][0]["motif"])
S = Faux(films=[film(1, 501, "Le Phare des Brumes", 50)], liste=liste(501), libres={"pool": 2000.0, "trident": 5000.0},
         projection=(T0 - 3600, [{"jour": 0, "wd_libre_go": 2000}, {"jour": 9, "wd_libre_go": 1020}, {"jour": 40, "wd_libre_go": 10}]))
d = G.calculer(S, cfg(), T0)
verifier("modèle prudent : le plus bas des 30 jours (1 020 Go) compte, 50 Go refusés",
         d["place"]["pool"]["libre_go"] == 1020 and d["totaux"]["a_garder"] == 0, d["place"]["pool"])
S._proj = (T0 - 5 * JOUR, S._proj[1])
d = G.calculer(S, cfg(), T0)
verifier("projection trop vieille : ignorée et dit", d["place"]["pool"]["libre_go"] == 2000 and "trop vieille" in d["place"]["pool"]["libre_selon"])

# ------------------------------------------------------------------------------------------------ registre commun aux essais « rendre »
CH = "/faux/pool/movies/Le Phare des Brumes/Le Phare des Brumes.mkv"


def entree(cle="film:1", chemin=CH, cas="pool", taille=40 * GOo, tmdb=501, **k):
    e = {"cle": cle, "type": "film", "titre": "Le Phare des Brumes (2031)", "ids": {"radarr_id": 1, "tmdb_id": tmdb}, "etat": "sur_le_disque",
         "cas": cas, "chemin": chemin, "branche": "/faux/branche-a", "cible_origine": "/mnt/debrid/alldebrid/__all__/phare/phare.mkv",
         "lien_origine": chemin, "taille": taille, "sha256": "0" * 64, "source": "webdav", "fichier_id": 2001, "date": "2031-01-01 10:00:00"}
    e.update(k)
    return e


def vus_film(tmdb, quand):
    return {"essai": {"films": [{"tmdb": tmdb, "quand": quand}], "series": []}}


def rendre(registre, reels=None, films=None, **k):
    S = Faux(films=films if films is not None else [film(1, 501, "Le Phare des Brumes", 40, chemin="/data/library/movies/Le Phare des Brumes/Le Phare des Brumes.mkv")],
             registre=registre, reels={CH: 40 * GOo} if reels is None else reels, vus=k.pop("vus", vus_film(501, T0 - 200 * JOUR)), **k)
    S._films and S._films[0]["movieFile"].update(id=2001)
    return S, G.calculer(S, cfg(), T0)


print("3. place à rendre : cas valable")
S, d = rendre({"film:1": entree()})
verifier("copie de l'outil, vue il y a 200 jours, lien vérifié : proposée", d["totaux"]["a_rendre"] == 1, d["non_rendus"])
x = (d["a_rendre"] or [{}])[0]
verifier("commande exacte --retour", str(x.get("commande")).endswith("rapatrier.py --retour film:1 --appliquer"), x.get("commande"))
verifier("corps de la page (retour)", x.get("demande") == {"type": "movie", "tmdb": 501, "action": "retour", "origine": "8480"}, x.get("demande"))
verifier("lien d'origine LU (lire=True) une seule fois", [a for a in S.appels_debrid if a[1]] == [(entree()["cible_origine"], True)], S.appels_debrid)

print("4. fichier du Trident jamais rendu")
CT = "/faux/trident/Séries/Les Veilleurs (2030) {tvdb-1}/Season 01/Les Veilleurs S01E01.mkv"
S, d = rendre({"episode:7": entree(cle="episode:7", chemin=CT, cas="trident-serie", type="episode",
                                   ids={"tmdb_id": 601, "sonarr_serie_id": 3, "saison": 1, "episode": 1})}, reels={CT: 40 * GOo},
              vus={"essai": {"films": [], "series": [{"tmdb": 601, "episodes": [{"s": 1, "e": 1, "quand": T0 - 300 * JOUR}]}]}})
verifier("trident-serie : refusé, raison dite", d["totaux"]["a_rendre"] == 0 and "Trident" in d["non_rendus"][0]["raison"], d["non_rendus"])
S, d = rendre({"film:1": entree(chemin="/faux/trident/Films/Le Phare des Brumes.mkv")})
verifier("cas « pool » mais chemin sur le Trident : refusé", d["totaux"]["a_rendre"] == 0 and "Trident" in d["non_rendus"][0]["raison"])
S, d = rendre({"film:1": entree(branche="/faux/trident")})
verifier("branche Trident : refusé", d["totaux"]["a_rendre"] == 0 and "Trident" in d["non_rendus"][0]["raison"])
verifier("Trident : AllDebrid même pas lu", not S.appels_debrid, S.appels_debrid)

print("5. lien mort -> refus")
S, d = rendre({"film:1": entree()}, debrid={entree()["cible_origine"]: "illisible"})
verifier("lien qui ne se lit pas : refusé", d["totaux"]["a_rendre"] == 0 and "ne se lit pas" in d["non_rendus"][0]["raison"], d["non_rendus"])
verifier("lien mort : dit « seule copie connue »", "seule copie connue" in d["non_rendus"][0]["raison"])
verifier("un seul essai (pas de relance)", len([a for a in S.appels_debrid if a[1]]) == 1, S.appels_debrid)
S, d = rendre({"film:1": entree()}, montage="vide")
verifier("montage vide : non vérifiable, refusé", d["totaux"]["a_rendre"] == 0 and "non vérifiable" in d["non_rendus"][0]["raison"])

print("6. la seule copie -> refus")
S, d = rendre({"film:1": entree()}, debrid={entree()["cible_origine"]: "absent"})
verifier("lien d'origine disparu : refusé (seule copie)", d["totaux"]["a_rendre"] == 0 and "seule copie" in d["non_rendus"][0]["raison"], d["non_rendus"])
S, d = rendre({"film:1": entree()}, debrid={entree()["cible_origine"]: "taille"})
verifier("lien d'origine d'une autre taille : refusé", d["totaux"]["a_rendre"] == 0 and "taille" in d["non_rendus"][0]["raison"])
S, d = rendre({"film:1": entree(cible_origine="")})
verifier("aucun lien d'origine connu : refusé", d["totaux"]["a_rendre"] == 0 and "pas faite lui-même" in d["non_rendus"][0]["raison"])
S, d = rendre({"film:1": entree()}, reels={})
verifier("le fichier en place est déjà un lien : rien à rendre", d["totaux"]["a_rendre"] == 0 and "déjà un lien" in d["non_rendus"][0]["raison"])
S, d = rendre({"film:1": entree()}, films=[])
verifier("Radarr ne désigne plus la copie : non vérifiable", d["totaux"]["a_rendre"] == 0 and "ne désigne plus" in d["non_rendus"][0]["raison"])
S, d = rendre(False)
verifier("registre illisible : rien proposé, dit", d["totaux"]["a_rendre"] == 0 and "illisible" in d["non_rendus"][0]["raison"])

print("7. copie hors registre -> refus")
AUTRE = "/faux/pool/movies/Les Neiges de Valcorne/Les Neiges de Valcorne.mkv"
S, d = rendre({}, reels={AUTRE: 30 * GOo}, films=[film(2, 502, "Les Neiges de Valcorne", 30)])
verifier("vrai fichier hors registre : jamais proposé", d["totaux"]["a_rendre"] == 0 and d["totaux"]["vrais_fichiers_hors_registre"] == 1, d["totaux"])
S, d = rendre({"film:1": entree(sha256=None, source=None)})
verifier("entrée incomplète (copie que l'outil n'a pas faite) : refusée", d["totaux"]["a_rendre"] == 0 and "pas faite lui-même" in d["non_rendus"][0]["raison"])
S, d = rendre({"film:1": entree()}, reels={CH: 39 * GOo})
verifier("fichier en place différent de la copie du registre : refusé", d["totaux"]["a_rendre"] == 0 and "pas la copie du registre" in d["non_rendus"][0]["raison"])
S, d = rendre({"film:1": entree(etat="demande")})
verifier("copie pas terminée : refusée", d["totaux"]["a_rendre"] == 0 and "pas une copie terminée" in d["non_rendus"][0]["raison"])

print("8. favoris et vus")
S, d = rendre({"film:1": entree()}, liste=liste(501))
verifier("dans Ma liste : gardé", d["totaux"]["a_rendre"] == 0 and "Ma liste" in d["non_rendus"][0]["raison"])
S, d = rendre({"film:1": entree()}, vus=vus_film(501, T0 - 10 * JOUR))
verifier("vu il y a 10 jours : gardé", d["totaux"]["a_rendre"] == 0 and "vu il y a 10 jours" in d["non_rendus"][0]["raison"])
S, d = rendre({"film:1": entree()}, vus={})
verifier("pas encore vu : gardé", d["totaux"]["a_rendre"] == 0 and "pas encore vu" in d["non_rendus"][0]["raison"])

print("9. double version")
DOUBLE = {"501": [{"version": "IMAX", "fichier": "/data/library/movies/Le Phare des Brumes - IMAX/Le Phare des Brumes {edition-IMAX}.mkv"}]}
S = Faux(films=[film(1, 501, "Le Phare des Brumes", 20)], liste=liste(501), doubles=DOUBLE)
d = G.calculer(S, cfg(), T0)
r = {x["critere"]: x for x in (d["a_garder"] + d["non_retenus"])[0]["raisons"]}
verifier("double version : malus dit en mots", "double_version" in r and r["double_version"]["points"] < 0 and "IMAX" in r["double_version"]["texte"], r)
CHD = "/faux/pool/movies/Le Phare des Brumes - IMAX/Le Phare des Brumes {edition-IMAX}.mkv"
S, d = rendre({"film:1": entree(chemin=CHD)}, reels={CHD: 40 * GOo}, doubles=DOUBLE)
verifier("version gardée exprès en double : jamais rendue", d["totaux"]["a_rendre"] == 0 and "double" in d["non_rendus"][0]["raison"], d["non_rendus"])

print("10. critères de garde")
EPF = [{"id": 70 + e, "seasonNumber": 2, "path": "/data/library/tv/Les Veilleurs/Season 02/Les Veilleurs S02E%02d.mkv" % e, "size": 2 * GOo} for e in (1, 2, 3)]
EPF += [{"id": 80 + e, "seasonNumber": 5, "path": "/data/library/tv/Les Veilleurs/Season 05/Les Veilleurs S05E%02d.mkv" % e, "size": 2 * GOo} for e in (1, 2)]
S = Faux(series=[{"id": 3, "tmdbId": 601, "tvdbId": 9601, "title": "Les Veilleurs"}], fichiers={3: EPF}, liste=liste(tv=(601,)),
         reprises={"essai": [{"tmdb": 601, "genre": "tv", "type": "reprendre", "episode": "S02E02"}]},
         liens={"saison:Les Veilleurs:S02": {"type": "saison", "sonarr_id": 3, "saison": 2, "morts_total": 1}})
d = G.calculer(S, cfg(), T0)
s2 = next((x for x in d["a_garder"] if x["cle"] == "serie:3:2"), {})
crit = {x["critere"] for x in s2.get("raisons", [])}
verifier("saison : Ma liste + en cours + lien déjà tombé", {"ma_liste", "en_cours", "lien_deja_tombe"} <= crit, crit)
verifier("saison : commande --ajouter serie:ID saison", str(s2.get("commande")).endswith("--ajouter serie:3 2 --appliquer"), s2.get("commande"))
verifier("saison : corps de la page (tvdb + saison)", s2.get("demande") == {"type": "tv", "tvdb": 9601, "saison": 2, "action": "garder", "origine": "8480"})
tous = G.candidats(S, G.Contexte(S, T0), cfg(), {})[0]          # candidats avant le tri (score sous le minimum compris)
s5 = next((x for x in tous if x["cle"] == "serie:3:5"), {})
verifier("saison lointaine : poids réduit « plus tard »", "ma_liste_plus_tard" in {x["critere"] for x in s5.get("raisons", [])}, s5)
S = Faux(films=[film(9, 509, "Le Retour du Phare", 10)], sagas=[{"nom": "Le Phare", "profils": {"essai": {"vus": 1, "prochain": 509}}}],
         vus=vus_film(509, T0 - 400 * JOUR))
tous = G.candidats(S, G.Contexte(S, T0), cfg(), {})[0]
r = {x["critere"] for x in (tous + [{"raisons": []}])[0]["raisons"]}
verifier("saga au volet suivant compté", "saga_volet_suivant" in r, r)
verifier("déjà vu depuis longtemps : malus", "deja_vu_ancien" in r, r)
verifier("saga vue + déjà vu : sous le minimum, pas proposé", G.calculer(S, cfg(), T0)["totaux"]["a_garder"] == 0)
S = Faux(films=[film(1, 501, "Le Phare des Brumes", 20)], liste=liste(501), en_file={"film:1"})
d = G.calculer(S, cfg(), T0)
verifier("déjà dans la file de rapatrier.py : pas reproposé", d["totaux"]["a_garder"] == 0 and d["totaux"]["deja_en_file"] == 1)
S._en_file = None
d = G.calculer(S, cfg(), T0)
verifier("file de rapatrier.py illisible : rien proposé", d["totaux"]["a_garder"] == 0 and d["totaux"]["file_rapatrier_lisible"] is False)
S = Faux(films=[film(1, 501, "Le Phare des Brumes", 20)], liste=liste(501), debrid={"/mnt/debrid/alldebrid/__all__/Le Phare des Brumes.mkv": "absent"})
d = G.calculer(S, cfg(), T0)
verifier("lien AllDebrid déjà mort : pas proposé à garder (rien à copier)", d["totaux"]["a_garder"] == 0 and d["totaux"]["liens_morts_ecartes"] == 1)

print("11. aucun appel en écriture")
appels = []


class Rep:
    def __init__(self, corps): self.corps = corps
    def read(self, *a): return self.corps
    def __enter__(self): return self
    def __exit__(self, *a): return False


def faux_urlopen(req, timeout=None):
    appels.append((req.get_method(), req.full_url, req.data))
    return Rep(b"[]")


os.makedirs(TMP + "/secrets")
with open(TMP + "/secrets/apps.env", "w") as f:
    f.write("RADARR_API_KEY=cle-inventee\nSONARR_API_KEY=cle-inventee\n")
vrai_urlopen = G.urllib.request.urlopen
G.urllib.request.urlopen = faux_urlopen
try:
    R = G.Sources()
    R.films(); R.series(); R.fichiers_serie(3)
finally:
    G.urllib.request.urlopen = vrai_urlopen
verifier("Radarr / Sonarr : 3 requêtes, toutes GET, aucun corps", len(appels) == 3 and all(m == "GET" and dt is None for m, _, dt in appels), appels)
src = open(SCRIPT, encoding="utf-8").read()
verifier("le code n'a ni POST, ni PUT, ni DELETE, ni subprocess, ni shutil",
         not any(m in src for m in ('"POST"', '"PUT"', '"DELETE"', "method=\"P", "subprocess", "shutil", "os.system", "rmtree")))
verifier("une seule suppression possible : le .tmp de propositions.json", src.count("os.unlink(") == 1 and src.count("os.remove(") == 0)
avant = sorted(os.listdir(TMP))
G.calculer(Faux(films=[film(1, 501, "Le Phare des Brumes", 20)], liste=liste(501)), cfg(), T0)
verifier("calculer() n'écrit rien", sorted(os.listdir(TMP)) == avant, os.listdir(TMP))
code = G.main(["--appliquer", "--simuler"])
verifier("--simuler et --appliquer ensemble : refus d'usage", code == 2)
d = G.calculer(Faux(films=[film(1, 501, "Le Phare des Brumes", 20)], liste=liste(501)), cfg(), T0)
G.ecrire(d)
st = os.stat(G.PROPOSITIONS)
verifier("--appliquer écrit seulement propositions.json, 0640", sorted(os.listdir(G.SORTIE)) == ["propositions.json"] and stat.S_IMODE(st.st_mode) == 0o640,
         (os.listdir(G.SORTIE), oct(st.st_mode)))
verifier("dossier de sortie 0750", stat.S_IMODE(os.stat(G.SORTIE).st_mode) == 0o750)
verifier("propositions.json relisible et complet", json.load(open(G.PROPOSITIONS))["a_garder"][0]["cle"] == "film:1")

import shutil  # noqa: E402  (nettoyage du dossier temporaire de l'essai seulement)
shutil.rmtree(TMP, ignore_errors=True)
print("=> %d vérifications, %d échec(s)" % (len(OK) + len(KO), len(KO)))
sys.exit(1 if KO else 0)
