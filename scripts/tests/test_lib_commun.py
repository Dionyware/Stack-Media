#!/usr/bin/env python3
"""Tests unitaires simples de scripts/lib_commun.py (aucun accès réseau externe, aucun vrai secret : racine temporaire, faux serveurs locaux).
Lancer : python3 -I scripts/tests/test_lib_commun.py"""
import http.server, json, os, sys, tempfile, threading, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import lib_commun as lc


class Serveur:
    """Faux serveur HTTP local : enregistre les requêtes reçues et répond `reponse`."""
    def __init__(self, reponse=b"{}"):
        recu = self.recu = []
        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(s):
                n = int(s.headers.get("Content-Length", 0))
                recu.append((s.path, dict(s.headers), s.rfile.read(n)))
                s.send_response(200); s.send_header("Content-Type", "application/json"); s.end_headers(); s.wfile.write(reponse)
            def log_message(s, *a): pass
        self.srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        self.hote = "127.0.0.1:%d" % self.srv.server_port
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
    def fermer(self): self.srv.shutdown()


class FauxKodi:
    """Faux Kodi JSON-RPC : `reponses` = {méthode: result | ("erreur", message) | ("http", code)} ; enregistre les méthodes reçues."""
    def __init__(self, reponses):
        self.methodes = []
        me = self
        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(s):
                req = json.loads(s.rfile.read(int(s.headers.get("Content-Length", 0))))
                me.methodes.append(req["method"])
                r = reponses.get(req["method"], {})
                if isinstance(r, tuple) and r[0] == "http":
                    s.send_response(r[1]); s.end_headers(); return
                rep = {"jsonrpc": "2.0", "id": req["id"]}
                if isinstance(r, tuple) and r[0] == "erreur":
                    rep["error"] = {"code": -32601, "message": r[1]}
                else:
                    rep["result"] = r
                s.send_response(200); s.send_header("Content-Type", "application/json"); s.end_headers(); s.wfile.write(json.dumps(rep).encode())
            def log_message(s, *a): pass
        self.srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        self.hote = "127.0.0.1:%d" % self.srv.server_port
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
    def fermer(self): self.srv.shutdown()


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        os.makedirs(self.d.name + "/secrets")
        self.ancien = (lc.SECRETS, lc.RACINE)
        lc.RACINE = self.d.name; lc.SECRETS = self.d.name + "/secrets"
        self.ecrire("apps.env", '# commentaire\n\nNTFY_TOKEN="tok-test"\nNTFY_TOPIC=sujet\nKODI_WEB_USER=u\nKODI_WEB_PASSWORD=p\nVIDE=\nSANS_EGAL\n')
        self.ecrire("media.env", "COREELEC_HOST=1.2.3.4\r\nNTFY_TOPIC=autre\r\n")
    def tearDown(self):
        lc.SECRETS, lc.RACINE = self.ancien; self.d.cleanup()
    def ecrire(self, nom, texte):
        open(os.path.join(self.d.name, "secrets", nom), "w", newline="").write(texte)

    def test_lire_env(self):
        e = lc.lire_env("apps.env")
        self.assertEqual(e["NTFY_TOKEN"], "tok-test")        # guillemets retirés
        self.assertNotIn("SANS_EGAL", e); self.assertNotIn("# commentaire", e)
        self.assertEqual(lc.lire_env("media.env")["COREELEC_HOST"], "1.2.3.4")   # fin de ligne Windows retirée
        self.assertEqual(lc.lire_env("absent.env"), {})
        self.assertEqual(lc.lire_env(self.d.name + "/secrets/apps.env")["NTFY_TOPIC"], "sujet")   # chemin absolu

    def test_env_priorite_et_defaut(self):
        self.assertEqual(lc.env("NTFY_TOPIC"), "sujet")      # apps.env avant media.env
        self.assertEqual(lc.env("COREELEC_HOST"), "1.2.3.4")
        self.assertEqual(lc.env("VIDE", "def"), "def")
        self.assertEqual(lc.env("INCONNUE", "x"), "x")
        os.environ["LIB_COMMUN_TEST"] = "venv"
        self.assertEqual(lc.env("LIB_COMMUN_TEST"), "venv"); del os.environ["LIB_COMMUN_TEST"]

    def test_journal(self):
        f = self.d.name + "/sous/dossier/j.log"
        l = lc.journal("bonjour", f, afficher=False)
        self.assertRegex(l, r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d bonjour$")
        lc.journal("deux", f, afficher=False)
        self.assertEqual(open(f).read().splitlines()[1][20:], "deux")

    def test_ntfy(self):
        s = Serveur()
        try:
            self.assertTrue(lc.ntfy("Titre é", "msg", priorite=4, tags=["a"], clic="http://x", url="http://" + s.hote + "/"))
            chemin, ent, corps = s.recu[0]
            c = json.loads(corps)
            self.assertEqual((c["topic"], c["title"], c["priority"], c["tags"], c["click"]), ("sujet", "Titre é", 4, ["a"], "http://x"))
            self.assertEqual(ent["Authorization"], "Bearer tok-test")
        finally:
            s.fermer()
        self.assertFalse(lc.ntfy("t", "m", url="http://127.0.0.1:9/", timeout=2))   # injoignable : False, pas d'exception
        self.ecrire("apps.env", "NTFY_TOPIC=x\n")
        self.assertFalse(lc.ntfy("t", "m"))                                          # sans jeton : False

    def test_ntfy_categorie(self):
        """22/12/2026 : émoji + priorité par catégorie, bouton Ouvrir, affiche TMDb ; la lecture des messages récents est impossible ici (faux serveur) : publication simple."""
        s = Serveur()
        try:
            self.assertTrue(lc.ntfy("Dune", "ajouté", categorie="ajout", fiche=("movie", 438631), affiche="/abc.jpg", url="http://" + s.hote + "/"))
            chemin, ent, corps = s.recu[0]
            self.assertTrue(chemin.startswith("/sujet/ajout-"))
            self.assertEqual(ent["Priority"], "2")
            self.assertIn("Ouvrir", ent["Actions"]); self.assertIn("#fiche/movie/438631", ent["Click"]); self.assertTrue(ent["Icon"].endswith("/abc.jpg"))
            self.assertTrue(lc.ntfy("Disque plein", "x", categorie="probleme", priorite=3, url="http://" + s.hote + "/"))
            self.assertEqual(s.recu[1][1]["Priority"], "4")
        finally:
            s.fermer()
        self.assertEqual(lc.deviner_categorie("Écran noir résolu"), "repare")
        self.assertIsNone(lc.deviner_categorie("Autre chose", priorite=3))

    def test_rpc(self):
        s = Serveur(b'{"jsonrpc":"2.0","id":1,"result":[]}')
        try:
            self.assertEqual(lc.rpc("Player.GetActivePlayers", hote=s.hote), [])
            corps = json.loads(s.recu[0][2])
            self.assertEqual((corps["method"], corps["params"]), ("Player.GetActivePlayers", {}))
            self.assertTrue(s.recu[0][1]["Authorization"].startswith("Basic "))
            os.environ["KODI_RPC_HOTE"] = s.hote
            self.assertEqual(lc.kodi_hote(), s.hote); self.assertEqual(lc.rpc("X", {"a": 1}, brut=True)["id"], 1)
        finally:
            os.environ.pop("KODI_RPC_HOTE", None); s.fermer()
        self.assertEqual(lc.kodi_hote(), "1.2.3.4:8080")

    def test_kodi_rpc(self):
        k = FauxKodi({"Player.GetActivePlayers": [], "Files.GetDirectory": {"files": [1]}, "VideoLibrary.GetMovies": ("erreur", "Invalid params.")})
        try:
            self.assertEqual(lc.kodi_rpc("Player.GetActivePlayers", hote=k.hote), [])
            self.assertEqual(lc.kodi_rpc("Files.GetDirectory", {"directory": "x"}, hote=k.hote), {"files": [1]})
            with self.assertRaises(lc.KodiErreur) as c:
                lc.kodi_rpc("VideoLibrary.GetMovies", hote=k.hote)
            self.assertIn("Invalid params", str(c.exception)); self.assertNotIn("Basic", str(c.exception))
            self.assertIn("error", lc.kodi_rpc("VideoLibrary.GetMovies", hote=k.hote, brut=True))
            os.environ["KODI_RPC_HOTE"] = k.hote
            self.assertEqual(lc.kodi_rpc("Player.GetActivePlayers"), [])
        finally:
            os.environ.pop("KODI_RPC_HOTE", None); k.fermer()

    def test_kodi_rpc_liste_noire(self):
        k = FauxKodi({})
        try:
            for m in ("VideoLibrary.Clean", "videolibrary.clean", "Profiles.LoadProfile", "System.Shutdown", "System.Reboot", "System.Suspend", "System.Hibernate"):
                with self.assertRaises(lc.KodiErreur, msg=m):
                    lc.kodi_rpc(m, hote=k.hote)
            self.assertEqual(k.methodes, [])                                   # refusé AVANT tout envoi
            with self.assertRaises(lc.KodiErreur):
                lc.kodi_rpc("VideoLibrary.Clean", hote=k.hote, autorise_systeme=True)   # Clean : jamais, même avec l'autorisation
            lc.kodi_rpc("System.Suspend", hote=k.hote, autorise_systeme=True)           # System.* : seulement avec l'autorisation explicite
            self.assertEqual(k.methodes, ["System.Suspend"])
        finally:
            k.fermer()

    def test_kodi_rpc_erreurs_reseau(self):
        with self.assertRaises(lc.KodiInjoignable) as c:
            lc.kodi_rpc("Player.GetActivePlayers", hote="127.0.0.1:9", timeout=2)
        self.assertIsInstance(c.exception, OSError); self.assertIn("injoignable", str(c.exception))
        k = FauxKodi({"A.B": ("http", 401), "C.D": ("http", 500)})
        try:
            with self.assertRaises(lc.KodiErreur) as c:
                lc.kodi_rpc("A.B", hote=k.hote)
            self.assertIn("identifiants", str(c.exception)); self.assertNotIn("Basic", str(c.exception))
            with self.assertRaises(lc.KodiInjoignable):
                lc.kodi_rpc("C.D", hote=k.hote)
        finally:
            k.fermer()
        self.ecrire("apps.env", "KODI_WEB_USER=u\n")
        with self.assertRaises(lc.KodiErreur) as c:
            lc.kodi_rpc("X.Y", hote="127.0.0.1:9")
        self.assertIn("absents", str(c.exception))

    def test_kodi_rpc_repli_et_hotes(self):
        self.assertEqual(lc.kodi_hotes(), ["1.2.3.4:8080", "10.0.0.21:8080"])
        k = FauxKodi({"Player.GetActivePlayers": []})
        ancien = lc.kodi_hotes
        lc.kodi_hotes = lambda: ["127.0.0.1:9", k.hote]       # première adresse morte : repli sur la seconde
        try:
            self.assertEqual(lc.kodi_rpc("Player.GetActivePlayers", timeout=2), [])
            self.assertEqual(lc._kodi_etat["bon"], k.hote)
        finally:
            lc.kodi_hotes = ancien; lc._kodi_etat["bon"] = None; k.fermer()

    def test_kodi_libre(self):
        cle = "System.IdleTime(120)"
        cas = [({"Player.GetActivePlayers": [], "XBMC.GetInfoBooleans": {cle: True}}, True),
               ({"Player.GetActivePlayers": [{"playerid": 1, "type": "video"}], "XBMC.GetInfoBooleans": {cle: True}}, False),   # lecture (ou pause) : occupée
               ({"Player.GetActivePlayers": [], "XBMC.GetInfoBooleans": {cle: False}}, False),                                 # activité récente
               ({"Player.GetActivePlayers": [], "XBMC.GetInfoBooleans": ("erreur", "boom")}, False)]
        for rep, attendu in cas:
            k = FauxKodi(rep)
            try:
                self.assertEqual(lc.kodi_libre(120, hote=k.hote), attendu, rep)
            finally:
                k.fermer()
        self.assertFalse(lc.kodi_libre(120, hote="127.0.0.1:9", timeout=2))   # injoignable : pas libre

    def test_ligne_bilan_accords(self):
        """bilan-juste-20261229 : accord et ordre des mots des lignes « À voir sans urgence » (le 28/12 : « 7 avec une langue manquante titres »)."""
        self.assertEqual(lc.ligne_bilan("Langues : 7 nouveau(x) defaut(s)", "7 regle(s) de langue violee(s)"), "7 titres avec une langue manquante")
        self.assertEqual(lc.ligne_bilan("Langues : 1 nouveau(x) defaut(s)", "x"), "1 titre avec une langue manquante")
        self.assertEqual(lc.ligne_bilan("Santé des fichiers : 3 nouveaux", "tronqué : 2"), "3 fichiers à vérifier (dont 2 incomplets)")
        self.assertEqual(lc.ligne_bilan("Santé des fichiers : 1 nouveau", "tronqué : 1"), "1 fichier à vérifier (dont 1 incomplet)")
        self.assertEqual(lc.ligne_bilan("Santé des fichiers : 12 nouveaux", ""), "12 fichiers à vérifier")
        self.assertEqual(lc.ligne_bilan("Santé des fichiers", ""), "des fichiers à vérifier")
        # aucune ligne ne finit par un nom orphelin après son complément (« … manquante titres ») ni ne compte « 1 » au pluriel
        cas = [("Langues : %d nouveau(x) defaut(s)" % n, "") for n in (1, 2, 30)] + [("Santé des fichiers : %d nouveau%s" % (n, "x" * (n > 1)), "tronqué : %d" % n) for n in (1, 2)]
        for t, m in cas:
            l = lc.ligne_bilan(t, m)
            self.assertNotRegex(l, r"(manquante|vérifier) (titres?|fichiers?)$", l)
            self.assertNotRegex(l, r"\b1 (titres|fichiers|incomplets)\b", l)

    def test_objets_film_pret_a_regarder(self):
        """bilan-juste-20261229 (I4) : le film en VO « X (2024) : prêt à regarder » est le même objet que le « Disponible » de la page."""
        dispo = lc.objets("Disponible", "Sonic 3 (2024) est disponible.")
        self.assertEqual(dispo, {"f:sonic 3 (2024)"})
        self.assertEqual(lc.objets("Sonic 3 (2024) : prêt à regarder", "Film en version originale, sous-titres français prêts. Tu peux le regarder sur la TV ou sur ton téléphone."), dispo)
        self.assertEqual(lc.objets("Sonic 3 (2024) : prêt à regarder", "Film en version originale, sans sous-titres français pour l'instant : ils arriveront tout seuls."), dispo)
        # un épisode reste un épisode ; les titres au pluriel sans épisode reconnu ne deviennent pas des films
        self.assertEqual(lc.objets("Serie VF : prêt à regarder", "Saison 3, épisode 5. Tu peux le regarder."), {"e:serie vf:3:5"})
        self.assertEqual(lc.objets("A : 2 épisodes prêts à regarder", ""), set())
        self.assertEqual(lc.objets("A : nouvel épisode", ""), set())
        self.assertEqual(lc.objets("Prêt à regarder : 5 épisodes", ""), set())

    def test_film_vo_pas_annonce_deux_fois(self):
        """bilan-juste-20261229 (I4), effet réel : après le « Disponible » de la page (24 h), « prêt à regarder » du même film n'est PAS publié
        (ntfy rend True sans rien envoyer : pas de fusion, le second message est supprimé) ; un autre film part normalement."""
        s = Serveur()
        anciens = (lc._recents, lc.heures_calmes_maintenant, lc.politique_coupee, lc.en_essai)
        lc._recents = lambda *a, **k: [{"id": "x1", "time": 1, "event": "message", "title": "Disponible", "message": "Sonic 3 (2024) est disponible.", "tags": []}]
        lc.heures_calmes_maintenant = lambda *a, **k: False
        lc.politique_coupee = lambda: False
        lc.en_essai = lambda *a, **k: ""               # sinon tout part sur le sujet d'essai, sans dédoublonnage (faux serveur local de toute façon)
        os.environ["NOTIFS_POLITIQUE"] = "force"       # la politique ne s'applique d'elle-même qu'au vrai serveur ntfy
        try:
            url = "http://" + s.hote + "/"
            self.assertTrue(lc.ntfy("Sonic 3 (2024) : prêt à regarder", "Film en version originale, sous-titres français prêts.", 3, ["movie_camera"], categorie="ajout", url=url))
            self.assertEqual(s.recu, [])
            self.assertTrue(lc.ntfy("Autre film (2023) : prêt à regarder", "Film en version originale, sous-titres français prêts.", 3, ["movie_camera"], categorie="ajout", url=url))
            self.assertEqual(len(s.recu), 1)
            self.assertEqual(s.recu[0][1]["Priority"], "3")            # il sonne : c'est bien la voie « sonne » qui a été essayée
        finally:
            lc._recents, lc.heures_calmes_maintenant, lc.politique_coupee, lc.en_essai = anciens
            os.environ.pop("NOTIFS_POLITIQUE", None)
            s.fermer()


if __name__ == "__main__":
    unittest.main(verbosity=1)
