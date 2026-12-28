#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""precedemment-test.py (precedemment-20261227) : essais hors ligne de scripts/fonctions/precedemment.py avec un FAUX modèle (serveur HTTP local
sur 127.0.0.1, port libre) et un faux relais. Vérifie : aucun résumé d'épisode non vu n'est transmis au modèle ; rappel par profil adulte
seulement (jamais Enfants) ; cache (deuxième passage = 0 appel, un résumé changé = 1 seul texte refait) ; plafond d'appels ; station occupée =
arrêt sans insister ; texte en anglais ou avec « S01E05 » refusé ; garde (precedemment-garde-20261227) : caractères hors écriture latine
(CJK), méta, vide, trop long refusés, au plus 2 nouvelles tentatives, purge des textes déjà posés ; sortie additive (fiche série) ; données de la pile intactes.

usage : python3 -I scripts/tests/precedemment-test.py"""
import hashlib, importlib, json, os, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(ICI), "fonctions")
TMP = tempfile.mkdtemp(prefix="precedemment-test-")
BON = ("Les personnages ont quitté la ville après la mort du maire, et la tension monte entre les deux camps qui se sont formés. "
       "Chacun cherche à comprendre qui a trahi le groupe, tandis que le temps presse.")
ETAT_RELAIS = {"pret": True, "raison": ""}
REPONSE = {"texte": BON}
VUS_PAR_LE_MODELE = []


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        b = json.dumps(ETAT_RELAIS).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        c = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        VUS_PAR_LE_MODELE.append(c)
        texte = REPONSE["suite"].pop(0) if REPONSE.get("suite") else REPONSE["texte"]
        b = json.dumps({"message": {"content": texte}}).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b)


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d" % srv.server_address[1]
os.environ.update(FONCTIONS_RACINE=TMP, FONCTIONS_SORTIE=os.path.join(TMP, "sortie"), FONCTIONS_ETAT=os.path.join(TMP, "etat"),
                  FONCTIONS_SANS_CHOWN="1", FONCTIONS_MAINTENANT="1798200000", PRECEDEMMENT_ETAT=os.path.join(TMP, "prec"),
                  PRECEDEMMENT_OLLAMA=URL, PRECEDEMMENT_RELAIS=URL)
sys.path.insert(0, SCRIPTS)
sys.dont_write_bytecode = True
import fonctions_commun as F  # noqa: E402
P = importlib.import_module("precedemment")
P.ATTENTE_S = 0
import fiches  # noqa: E402


def w(rel, d):
    p = os.path.join(TMP, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w", encoding="utf-8").write(json.dumps(d))


EPS = {(1, 1): "SECRET-A premier épisode vu", (1, 2): "SECRET-B deuxième épisode vu", (1, 3): "TROIS-NON-VU révélation finale", (1, 4): "QUATRE-NON-VU suite",
       (1, 5): "CINQ-NON-VU encore"}


def sonarr(sid):
    return {k: {"titre": "Titre %d" % k[1], "resume": v, "date": "2020-01-01"} for k, v in EPS.items()}


w("config/demandes/data/profils/profils.json", {"profils": [{"id": "parent", "enfant": False}, {"id": "enfants", "enfant": True}]})
w("etat/releve.json", {"sonarr": {"series": [{"id": 7, "tmdb": 100}]}})
SERIE = {"tmdb": 100, "titre": "Série Test", "finie": False, "vus": 2, "dernier_vu": {"s": 1, "e": 2}, "episodes": [{"s": 1, "e": 1}, {"s": 1, "e": 2}]}
w("sortie/vus/parent.json", {"series": [SERIE]})
w("sortie/vus/enfants.json", {"series": [dict(SERIE, tmdb=100)]})
VRAI_EPISODES_SONARR = P.episodes_sonarr     # audit-6-7-20261228 : gardé pour les essais « Sonarr muet ou en erreur » (faux Sonarr local)
P.episodes_sonarr = sonarr
CLE = lambda: hashlib.sha256(open(os.path.join(TMP, "etat/releve.json"), "rb").read()).hexdigest()


class Essais(unittest.TestCase):
    def setUp(self):
        for f in (P.CACHE, P.SORTIE):
            if os.path.exists(f):
                os.remove(f)
        VUS_PAR_LE_MODELE.clear()
        ETAT_RELAIS.update(pret=True, raison="")
        REPONSE["texte"] = BON
        REPONSE["suite"] = []
        EPS[(1, 2)] = "SECRET-B deuxième épisode vu"

    def passage(self, **k):
        taches, _ = P.plan()
        cache = P.lire_cache()
        r = P.generer(taches, cache, k.get("plafond", 600), k.get("appels", 20))
        return taches, cache, r

    def test_le_modele_ne_recoit_jamais_un_episode_non_vu(self):
        self.passage()
        corps = json.dumps(VUS_PAR_LE_MODELE[0], ensure_ascii=False)       # le rappel
        self.assertIn("SECRET-A", corps)
        self.assertIn("SECRET-B", corps)
        self.assertNotIn("NON-VU", corps)
        syn = json.dumps(VUS_PAR_LE_MODELE[1:], ensure_ascii=False)         # synopsis : seulement les 2 suivants
        self.assertIn("TROIS-NON-VU", syn)
        self.assertIn("QUATRE-NON-VU", syn)
        self.assertNotIn("CINQ", syn)
        self.assertNotIn("SECRET", syn)

    def test_profil_enfants_exclu_et_sortie(self):
        taches, cache, r = self.passage()
        self.assertEqual(r, (3, 0, None))
        self.assertEqual({t["profil"] for t in taches if t["type"] == "rappel"}, {"parent"})
        out = P.construire(taches, cache)
        s = out["series"]["100"]
        self.assertEqual(list(s["profils"]), ["parent"])
        self.assertEqual(s["profils"]["parent"]["jusqu_a"], "S01E02")
        self.assertEqual(sorted(s["synopsis"]), ["S01E03", "S01E04"])

    def test_cache_aucun_appel_puis_un_seul_si_resume_change(self):
        self.passage()
        n = len(VUS_PAR_LE_MODELE)
        self.passage()
        self.assertEqual(len(VUS_PAR_LE_MODELE), n)
        EPS[(1, 2)] = "SECRET-B deuxième épisode vu, version corrigée"
        _, _, r = self.passage()
        self.assertEqual(r[0], 1)
        self.assertEqual(len(VUS_PAR_LE_MODELE), n + 1)

    def test_plafond_d_appels(self):
        _, _, r = self.passage(appels=1)
        self.assertEqual(r[0], 1)
        self.assertIn("plafond d'appels", r[2])

    def test_station_occupee_arret_sans_appel(self):
        ETAT_RELAIS.update(pret=False, raison="GPU occupé")
        _, _, r = self.passage()
        self.assertEqual(r[0], 0)
        self.assertIn("GPU occupé", r[2])
        self.assertEqual(VUS_PAR_LE_MODELE, [])

    def test_textes_refuses(self):
        for mauvais in ("The characters left the city after the mayor died and the tension rises between the two camps.",
                        "Dans l'épisode S01E05 les personnages ont quitté la ville et la tension monte entre les deux camps qui se sont formés ici.", ""):
            REPONSE["texte"] = mauvais
            _, cache, r = self.passage()
            self.assertEqual(r[0], 0)
            self.assertEqual(cache["rappels"], {})
        self.assertIsNone(P.texte_valide("court", 40, 500))

    def test_fiche_serie_champ_ajoute_et_absent_sans_fichier(self):
        self.assertIsNone(fiches.precedemment_serie(100))
        taches, cache, _ = self.passage()
        F.ecrire_json(P.SORTIE, P.construire(taches, cache))
        b = fiches.precedemment_serie(100)
        self.assertEqual(set(b), {"profils", "synopsis"})
        self.assertIsNone(fiches.precedemment_serie(999))

    def test_simuler_n_ecrit_rien_n_appelle_pas(self):
        avant = CLE()
        self.assertEqual(P.main([]), 0)
        self.assertFalse(os.path.exists(P.SORTIE) or os.path.exists(P.CACHE))
        self.assertEqual(VUS_PAR_LE_MODELE, [])
        self.assertEqual(avant, CLE())

    # ---- garde (precedemment-garde-20261227)
    def test_garde_cjk_meta_vide_trop_long_refuses(self):
        cjk = ("Après une bataille meurtrière, les Scouts regagnent le haut du mur pour发现 que les réponses apportées soulèvent bien plus "
               "de questions qu'elles n'en résolvent.")
        meta = ("En tant que modèle de langage, je résume : les personnages ont quitté la ville et la tension monte entre les deux camps "
                "qui se sont formés dans le groupe.")
        voici = "Voici le rappel : " + BON
        balise = "<p>" + BON + "</p>"
        gras = "**Précédemment** : " + BON
        cyr = BON.replace("ville", "город")
        for mauvais in (cjk, meta, voici, balise, gras, cyr, "", "   ", BON * 12):
            self.assertIsNone(P.texte_valide(mauvais, 40, 1400), mauvais[:60])
        REPONSE["texte"] = cjk
        taches, cache, r = self.passage()
        self.assertEqual(r, (0, 3, None))                          # 3 textes, chacun refusé
        self.assertEqual(len(VUS_PAR_LE_MODELE), 9)                 # 1 essai + 2 nouvelles tentatives par texte, pas plus
        self.assertEqual(cache["rappels"], {})
        self.assertEqual(cache["synopsis"], {})
        self.assertEqual(P.construire(taches, cache)["series"], {})
        self.assertFalse(os.path.exists(P.CACHE))
        journal = open(P.JOURNAL, encoding="utf-8").read()
        self.assertIn("texte abandonné après 3 essais", journal)

    def test_garde_bon_texte_accepte_avec_ponctuation_francaise(self):
        bon = ("« Précédemment » : Ève et Noël l’ont compris — la cité tombe… Au XIXᵉ siècle, 12 survivants (dont l’aîné) se cachent "
               "dans les ruines ; leur cœur hésite, mais il faut agir vite !")
        self.assertEqual(P.texte_valide(bon, 40, 500), bon.strip("«»\"' "))
        self.assertEqual(P.texte_valide(BON, 40, 500), BON)

    def test_garde_nouvelle_tentative_puis_bon_texte(self):
        REPONSE["suite"] = ["Voici : " + BON, "pour发现 " + BON]       # le rappel : deux refus, puis le bon texte
        taches, cache, r = self.passage()
        self.assertEqual(r, (3, 0, None))
        self.assertEqual(len(VUS_PAR_LE_MODELE), 5)
        self.assertEqual(cache["rappels"]["100|parent"]["texte"], BON)

    def test_garde_purge_des_textes_deja_poses(self):
        taches, cache, _ = self.passage()
        cache["synopsis"]["100|S01E04"]["texte"] = "Les Scouts regagnent le mur pour发现 que " + BON
        P.sauver_cache(cache)
        F.ecrire_json(P.SORTIE, P.construire(taches, cache))
        fiche = os.path.join(F.SORTIE, "fiches", "serie-100.json")
        F.ecrire_json(fiche, {"tmdb": 100, "precedemment": fiches.precedemment_serie(100)})
        P.nuit_en_cours = lambda: False
        self.assertEqual(P.purger(False), [("synopsis", "100|S01E04")])       # simulation : rien ne change
        self.assertIn("100|S01E04", P.lire_cache()["synopsis"])
        self.assertEqual(P.purger(True), [("synopsis", "100|S01E04")])
        self.assertNotIn("100|S01E04", P.lire_cache()["synopsis"])
        self.assertIn("100|S01E03", P.lire_cache()["synopsis"])
        out = F.lire_json(P.SORTIE)
        self.assertEqual(sorted(out["series"]["100"]["synopsis"]), ["S01E03"])
        self.assertEqual(sorted(F.lire_json(fiche)["precedemment"]["synopsis"]), ["S01E03"])
        self.assertNotIn("发现", open(fiche, encoding="utf-8").read())
        self.assertEqual(P.a_faire(taches, P.lire_cache())[0]["cle"], "100|S01E04")   # régénéré au prochain passage
        P.nuit_en_cours = lambda: True
        with self.assertRaises(SystemExit):
            P.purger(True)

    # ---- mots anglais et mots inconnus (audit-automatismes-20261228 : « facility », « move », « mutinie » posés le 28/12)
    def test_garde_mot_anglais_refuse(self):
        facility = ("Saga s'est infiltrée dans l'entourage de Jurek pour gagner sa confiance. À l'intérieur du facility, les tensions ont monté "
                    "d'un cran quand Jurek a fait son coup le plus audacieux, et Jonah a découvert quelque chose de sinistre dans les bois.")
        move = ("Une mutinie secoue le groupe et remet en cause la chaîne de commandement. Le tableau est celui d'une organisation gangrenée "
                "par la méfiance, où chacun prépare sa prochaine move.")
        for mauvais in (facility, move):
            self.assertIsNone(P.texte_valide(mauvais, 40, 1400), mauvais[:60])
        self.assertEqual(P.mots_douteux(move), (["move"], ["mutinie", "move"]))

    def test_garde_francais_courant_accepte(self):
        bon = ("Le Grey Sloan Memorial déborde de patients : a-t-il encore les moyens de soigner tout le monde ? Le film « Beyond the "
               "Spider-Verse » passe en streaming, et l'équipe, épuisée, se demande jusqu'où elle tiendra aujourd'hui.")
        self.assertEqual(P.mots_douteux(bon), ([], []))
        self.assertEqual(P.texte_valide(bon, 40, 500), bon)
        self.assertEqual(P.texte_valide(BON, 40, 500), BON)
        deux = BON.replace("la ville", "la criste salinisée")           # deux mots absents du dictionnaire : tolérés
        self.assertEqual(P.texte_valide(deux, 40, 500), deux)

    def test_garde_sans_dictionnaire_controle_saute(self):
        ancien = P._DICOS
        try:
            P._DICOS = (set(), set())
            self.assertEqual(P.mots_douteux("la prochaine move du facility"), ([], []))
        finally:
            P._DICOS = ancien


SONARR_MODE = {"mode": "liste"}


class FauxSonarr(BaseHTTPRequestHandler):
    """audit-6-7-20261228 (point 7) : faux Sonarr local. liste = épisodes normaux ; erreur = HTTP 500 ; objet = réponse qui n'est pas une liste."""
    def log_message(self, *a):
        pass

    def do_GET(self):
        m = SONARR_MODE["mode"]
        if m == "erreur":
            self.send_response(500)
            self.end_headers()
            return
        d = {"message": "erreur"} if m == "objet" else [{"seasonNumber": k[0], "episodeNumber": k[1], "title": "T", "overview": v,
                                                       "airDate": "2020-01-01"} for k, v in EPS.items()]
        b = json.dumps(d).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b)


srv_sonarr = HTTPServer(("127.0.0.1", 0), FauxSonarr)
threading.Thread(target=srv_sonarr.serve_forever, daemon=True).start()
_s = __import__("socket").socket()
_s.bind(("127.0.0.1", 0))
PORT_MUET = _s.getsockname()[1]
_s.close()                                   # port fermé : Sonarr « muet » (connexion refusée), aucune vraie panne provoquée


class SonarrEnPanne(unittest.TestCase):
    """audit-6-7-20261228 (point 7) : Sonarr muet ou en erreur au passage de 03:00 = precedemment.json gardé tel quel, panne au journal,
    code de sortie non nul (comme le refus de --purger) ; aucun appel au modèle, cache intact."""
    ANCIEN = {"series": {"100": {"titre": "Série Test", "profils": {"parent": {"jusqu_a": "S01E02", "rappel": BON, "maj": 1}}, "synopsis": {}}}}

    def setUp(self):
        P.episodes_sonarr = VRAI_EPISODES_SONARR
        w("sortie/precedemment.json", self.ANCIEN)
        self.avant = open(P.SORTIE, "rb").read()
        if os.path.exists(P.CACHE):
            os.remove(P.CACHE)
        VUS_PAR_LE_MODELE.clear()
        ETAT_RELAIS.update(pret=True, raison="")
        REPONSE.update(texte=BON, suite=[])

    def tearDown(self):
        P.episodes_sonarr = sonarr
        P.SONARR = "http://127.0.0.1:1/api/v3/"

    def panne(self, url):
        P.SONARR = url
        with self.assertRaises(SystemExit) as e:
            P.main(["--appliquer"])
        self.assertNotIn(e.exception.code, (0, None))
        self.assertEqual(open(P.SORTIE, "rb").read(), self.avant, "precedemment.json réécrit malgré la panne de Sonarr")
        self.assertEqual(VUS_PAR_LE_MODELE, [], "modèle appelé malgré la panne de Sonarr")
        self.assertFalse(os.path.exists(P.CACHE))
        self.assertIn("Sonarr muet ou en erreur", open(P.JOURNAL, encoding="utf-8").read().splitlines()[-1])

    def test_sonarr_muet_fichier_garde(self):
        self.panne("http://127.0.0.1:%d/api/v3/" % PORT_MUET)

    def test_sonarr_erreur_http_fichier_garde(self):
        SONARR_MODE["mode"] = "erreur"
        self.panne("http://127.0.0.1:%d/api/v3/" % srv_sonarr.server_address[1])

    def test_sonarr_reponse_inattendue_fichier_garde(self):
        SONARR_MODE["mode"] = "objet"
        self.panne("http://127.0.0.1:%d/api/v3/" % srv_sonarr.server_address[1])

    def test_sonarr_muet_simulation_code_0(self):
        P.SONARR = "http://127.0.0.1:%d/api/v3/" % PORT_MUET
        self.assertEqual(P.main([]), 0)
        self.assertEqual(open(P.SORTIE, "rb").read(), self.avant)

    def test_sonarr_revenu_passage_normal(self):
        SONARR_MODE["mode"] = "liste"
        P.SONARR = "http://127.0.0.1:%d/api/v3/" % srv_sonarr.server_address[1]
        self.assertEqual(P.main(["--appliquer"]), 0)
        out = json.load(open(P.SORTIE, encoding="utf-8"))
        self.assertIn("parent", out["series"]["100"]["profils"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
