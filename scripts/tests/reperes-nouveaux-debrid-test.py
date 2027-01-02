#!/usr/bin/env python3
"""reperes-nouveaux-20261231 : passe « nouveaux » de reperes-calcul.py et classement AllDebrid.
  - plafond horaire AllDebrid atteint : le fichier AllDebrid est SAUTÉ (rien en échec, pas marqué « fait »), les fichiers locaux de la
    liste continuent (avant : arrêt de toute la liste au premier fichier AllDebrid) ;
  - historique_depuis n'avance qu'après un passage complet : un passage interrompu est repris au passage suivant, sans relire ce qui est
    déjà lu (avant : le curseur avançait avant tout traitement, les imports restants n'étaient repris que par la nuit) ;
  - est_debrid suit toute la chaîne de liens (fichier et dossiers, cibles relatives, chemins de conteneur), borne contre les boucles,
    sans jamais interroger le montage AllDebrid.
Hors ligne : base en mémoire, Sonarr/Radarr et lectures (R.info, R.audio, R.generique_image, R.cues) remplacés par des faux, liens
fabriqués dans un dossier temporaire (cibles sous /mnt/debrid jamais ouvertes), titres inventés, ni box ni réseau.
usage : python3 -I scripts/tests/reperes-nouveaux-debrid-test.py   (code 0 = tout passe)"""
import atexit, importlib.util, json, os, shutil, sqlite3, sys, tempfile, time, types

R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
REP = R + "/scripts/reperes"
sys.dont_write_bytecode = True
for _v in ("REPERES_DEBRID_GO_H", "REPERES_DEBIT_DEBRID", "REPERES_DEBIT_LOCAL"):
    os.environ.pop(_v, None)
TMP = tempfile.mkdtemp(prefix="reperes-nouveaux-")
atexit.register(shutil.rmtree, TMP, True)
ECHECS = []


def ok(c, m, detail=""):
    print(("ok     " if c else "ÉCHEC  ") + m + ("" if c else "  " + repr(detail)[:300]), flush=True)
    if not c:
        ECHECS.append(m)


def charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    m = importlib.util.module_from_spec(spec)
    sys.modules[nom] = m
    spec.loader.exec_module(m)
    return m


sys.path.insert(0, REP)
sys.modules["lib_commun"] = types.SimpleNamespace(lire_env=lambda nom: {}, box_absente=lambda: True,
                                                  kodi_rpc=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("box interdite")),
                                                  chemin_lisible=lambda p, **k: p)
sys.modules["verrous"] = types.SimpleNamespace(sigterm=lambda: None)
C = charger("reperes_calcul", REP + "/reperes-calcul.py")
L = C.R
C.PUBLIE = os.path.join(TMP, "publie", "reperes.db")
C.NUIT["actif"] = False
C.lecture_en_cours = lambda: False
C.urllib.request.urlopen = lambda *a, **k: (_ for _ in ()).throw(OSError("réseau interdit dans l'essai"))

# ------------------------------------------------------------------ 1. classement : toute la chaîne de liens
B = os.path.join(TMP, "biblio")                      # aucun « debrid » dans ces chemins
for d in ("Serie Un/Saison 1", "relais", "Serie Deux", "pool/Serie Trois", "lib/Serie Quatre", "local/debrid"):
    os.makedirs(os.path.join(B, d), exist_ok=True)
local = os.path.join(B, "Serie Un/Saison 1/Serie Un - S01E01.mkv")
open(local, "wb").close()
direct = os.path.join(B, "Serie Un/Saison 1/Serie Un - S01E02.mkv")
os.symlink("/mnt/debrid/alldebrid/__all__/Serie.Un.S01/Serie.Un.S01E02.mkv", direct)
direct_srv = os.path.join(B, "Serie Un/Saison 1/Serie Un - S01E03.mkv")
os.symlink("/srv/media/debrid/alldebrid/__all__/Serie.Un.S01/Serie.Un.S01E03.mkv", direct_srv)
relais_cible = os.path.join(B, "relais/E04.mkv")
os.symlink("/mnt/debrid/alldebrid/__all__/Serie.Un.S01/Serie.Un.S01E04.mkv", relais_cible)
deux_sauts = os.path.join(B, "Serie Un/Saison 1/Serie Un - S01E04.mkv")
os.symlink(relais_cible, deux_sauts)
relatif = os.path.join(B, "Serie Un/Saison 1/Serie Un - S01E05.mkv")
os.symlink("../../relais/E04.mkv", relatif)
dossier_lien = os.path.join(B, "Serie Deux/Saison 1")
os.symlink("/mnt/debrid/alldebrid/__all__/Serie.Deux.S01", dossier_lien)
dans_dossier = os.path.join(dossier_lien, "Serie Deux - S01E01.mkv")
# chemin de conteneur : lien écrit « /data/library/... » vers un fichier du pool, lui-même lien AllDebrid
L.MONTAGES = ((os.path.join(B, "pool"), "/data/library"),) + tuple(m for m in L.MONTAGES if m[1] == "/mnt/debrid")
pool_ep = os.path.join(B, "pool/Serie Trois/Serie Trois - S01E01.mkv")
os.symlink("/mnt/debrid/alldebrid/__all__/Serie.Trois/S01E01.mkv", pool_ep)
conteneur = os.path.join(B, "lib/Serie Quatre/Serie Trois - S01E01.mkv")
os.symlink("/data/library/Serie Trois/Serie Trois - S01E01.mkv", conteneur)
pool_local = os.path.join(B, "pool/Serie Trois/Serie Trois - S01E02.mkv")
open(pool_local, "wb").close()
conteneur_local = os.path.join(B, "lib/Serie Quatre/Serie Trois - S01E02.mkv")
os.symlink("/data/library/Serie Trois/Serie Trois - S01E02.mkv", conteneur_local)
boucle_a, boucle_b = os.path.join(B, "relais/a.mkv"), os.path.join(B, "relais/b.mkv")
os.symlink(boucle_b, boucle_a)
os.symlink(boucle_a, boucle_b)
faux_debrid = os.path.join(B, "local/debrid/Film Local (2001).mkv")
open(faux_debrid, "wb").close()
lien_faux_debrid = os.path.join(B, "Serie Un/Film Local (2001).mkv")
os.symlink(faux_debrid, lien_faux_debrid)

ok(L.est_debrid(local) is False, "fichier local : non")
ok(L.est_debrid(direct) is True and L.est_debrid(direct_srv) is True, "lien direct vers /mnt/debrid et /srv/media/debrid : oui")
ok(L.est_debrid(deux_sauts) is True, "lien vers un lien AllDebrid (deux sauts) : oui")
ok(L.est_debrid(relatif) is True, "lien relatif vers un lien AllDebrid : oui")
ok(L.est_debrid(dans_dossier) is True, "fichier sous un dossier qui est un lien AllDebrid : oui (sans interroger le montage)")
ok(L.est_debrid(conteneur) is True, "lien écrit en chemin de conteneur (/data/library) vers un lien AllDebrid : oui")
ok(L.est_debrid(conteneur_local) is False, "lien en chemin de conteneur vers un fichier local du pool : non")
t0 = time.time()
ok(L.est_debrid(boucle_a) is False and time.time() - t0 < 2, "boucle de liens : non, et réponse immédiate (borne)")
ok(L.est_debrid(lien_faux_debrid) is False, "lien vers un dossier local nommé « debrid » : non (plus de recherche de « /debrid/ »)")
ok(L.est_debrid("/data/trident/series/Inexistante/x.mkv") is False, "chemin absent : non, sans erreur")

# ------------------------------------------------------------------ 2. passe « nouveaux » : plafond atteint, le fichier AllDebrid est sauté
LUS = []
C.R.info = lambda p: LUS.append(("info", p)) or {"duree": 2400.0, "debit": 0, "taille": 10, "chapitres": [], "audio": 1, "video": 1}
C.R.audio = lambda p, d, n, m: LUS.append(("audio", p)) or (C.np.zeros(8000 * 30, C.np.float32), 1000)
C.R.generique_image = lambda p, duree, fenetre=900.0, pas=6.0: LUS.append(("image", p)) or (None, 1000, {"raison": "essai"})
C.R.cues = lambda p: LUS.append(("cues", p)) or ([], 100)
HISTO = {"sonarr": [{"seriesId": 7}], "radarr": [{"movieId": 1}, {"movieId": 2}, {"movieId": 3}, {"movieId": 4}]}
APPELS = []


def faux_arr(app, chemin, params=None, delai=120):
    APPELS.append((app, chemin, dict(params or {})))
    if chemin == "/history/since":
        return list(HISTO[app])
    raise AssertionError("appel Arr inattendu : %s %s" % (app, chemin))


C.arr = faux_arr
c = sqlite3.connect(":memory:")
C.base(c)
maint = int(time.time())
F = "/srv/media/library/Films/%s/%s.mkv"
D1, L1, L2, D2 = (F % (t, t) for t in ("Film Lien (2026)", "Film Local (2026)", "Autre Local (2026)", "Lien Signale (2025)"))
E1 = "/srv/media/library/Series/Serie Inventee/Season 01/Serie Inventee - S01E01.mkv"
E2 = "/srv/media/library/Series/Serie Inventee/Season 01/Serie Inventee - S01E02.mkv"
for k, (p, deb) in enumerate(((D1, 1), (L1, 0), (L2, 0), (D2, 1)), 1):
    c.execute("INSERT INTO fichier (chemin, genre, serie, titre, tmdb, radarr, taille, mtime, debrid, ajoute, prio) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
              (p, "film", "film:%d" % k, os.path.basename(p)[:-4], 100 + k, k, 10, 10, deb, maint, 1))
for n, (p, deb) in enumerate(((E1, 0), (E2, 1)), 1):
    c.execute("""INSERT INTO fichier (chemin, genre, serie, titre, saison, episode, episodes, sonarr_serie, sonarr_ep, taille, mtime, debrid, ajoute, prio)
                 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (p, "ep", "sonarr:7", "Serie Inventee", 1, n, json.dumps([n]), 7, json.dumps([70 + n]),
                                                           10, 10, deb, maint, 1))
# D2 : film AllDebrid déjà analysé, signalé (à refaire), image du générique à relire
c.execute("INSERT INTO analyse (chemin, taille, mtime, duree, info, image, etat, algo) VALUES (?,?,?,?,?,?,?,?)",
          (D2, 10, 10, 6000.0, json.dumps({"chapitres": [], "audio": 1}), None, "a_refaire", C.VERSION_ALGO))
DEPART = "2026-12-30T00:00:00Z"
C.meta_ecrire(c, "historique_depuis", DEPART)
c.execute("INSERT INTO debit(heure, debrid) VALUES (?, ?)", (time.strftime("%Y%m%d%H"), int(10e9)))   # 10 Go dans l'heure : plafond (3 Go) dépassé
c.commit()


def passage():
    """Le passage « nouveaux » tel que main() le monte : plan, budget (40 fichiers, sans attente), exécution, publication, curseur."""
    taches = C.plan(c, "nouveaux")
    b = C.Budget(c, None, 40, attendre=False)
    b.derniere_verif = 1e18
    faits = C.executer(c, taches, b)
    C.publier(c)
    if hasattr(C, "fin_nouveaux"):
        C.fin_nouveaux(c, faits >= len(taches) and not getattr(b, "sautes", None))
    return taches


def lus(p):
    return [k for k, q in LUS if q == p]


def etat(p):
    r = c.execute("SELECT etat FROM analyse WHERE chemin=?", (p,)).fetchone()
    return r[0] if r else None


t1 = passage()
ok(lus(L1) and lus(L2) and lus(E1), "passage 1 : fichiers locaux lus malgré le plafond AllDebrid (films et épisode)", [x for x in LUS][:6])
ok(not lus(D1) and not lus(D2) and not lus(E2), "passage 1 : aucun fichier AllDebrid lu au-delà du plafond", [x for x in LUS if x[1] in (D1, D2, E2)])
ok(all(etat(p) != "echec" for p in (D1, D2, E2)), "passage 1 : fichiers AllDebrid sautés, jamais notés en échec", [etat(p) for p in (D1, D2, E2)])
ok(etat(D2) != "fait" and C.a_faire(c, C.fichiers_de(c, "chemin=?", (D2,))[0]), "passage 1 : film AllDebrid à refaire non marqué « fait »", etat(D2))
ok(etat(E2) != "fait" and C.a_faire(c, C.fichiers_de(c, "chemin=?", (E2,))[0]), "passage 1 : épisode AllDebrid non marqué « fait »", etat(E2))
ok(C.meta_lire(c, "historique_depuis") == DEPART, "passage 1 incomplet : historique_depuis n'avance pas", C.meta_lire(c, "historique_depuis"))
ok(any("sautés" in t for (t,) in c.execute("SELECT texte FROM journal")), "passage 1 : saut noté au journal de la base")
ok(not any("arrêt : plafond" in t for (t,) in c.execute("SELECT texte FROM journal")), "passage 1 : plus d'« arrêt » de la liste sur le plafond")

# ------------------------------------------------------------------ 3. passage suivant (heure suivante, plafond libre) : reprise exacte
c.execute("DELETE FROM debit")
c.commit()
avant = len(LUS)
t2 = passage()
neufs = LUS[avant:]
ok(APPELS[-1][2].get("date") == DEPART, "passage 2 : historique relu depuis l'ancien curseur", APPELS[-1])
ok({q for _, q in neufs} == {D1, D2, E2}, "passage 2 : les fichiers AllDebrid sautés sont repris, les locaux ne sont pas relus",
   sorted({os.path.basename(q) for _, q in neufs}))
ok(all(etat(p) == "fait" for p in (D1, L1, L2, D2, E1, E2)), "passage 2 : tout est « fait »", [etat(p) for p in (D1, L1, L2, D2, E1, E2)])
c2 = C.meta_lire(c, "historique_depuis")
ok(c2 and c2 != DEPART, "passage 2 complet : historique_depuis avance", c2)

# ------------------------------------------------------------------ 4. arrêt « 40 fichiers » : le curseur reste, le reste est repris
C.meta_ecrire(c, "historique_depuis", DEPART)
c.execute("UPDATE analyse SET etat='a_refaire', image=NULL WHERE chemin IN (?, ?)", (L1, L2))
c.commit()
avant = len(LUS)
taches = C.plan(c, "nouveaux")
b = C.Budget(c, None, 1, attendre=False)       # un seul fichier permis : arrêt au deuxième
b.derniere_verif = 1e18
faits = C.executer(c, taches, b)
if hasattr(C, "fin_nouveaux"):
    C.fin_nouveaux(c, faits >= len(taches) and not getattr(b, "sautes", None))
ok(C.meta_lire(c, "historique_depuis") == DEPART, "arrêt au nombre de fichiers : historique_depuis n'avance pas")
t4 = passage()
ok({q for _, q in LUS[avant:]} == {L1, L2}, "passage suivant : le film resté est repris, aucun autre relu", [os.path.basename(q) for _, q in LUS[avant:]])
ok(C.meta_lire(c, "historique_depuis") != DEPART, "passage suivant complet : historique_depuis avance")

# ------------------------------------------------------------------ 5. rien de neuf : le curseur avance, rien n'est lu
HISTO.update(sonarr=[], radarr=[])
C.meta_ecrire(c, "historique_depuis", DEPART)
c.commit()
avant = len(LUS)
ok(C.plan(c, "nouveaux") == [] and C.meta_lire(c, "historique_depuis") != DEPART and len(LUS) == avant, "aucun import : curseur avancé, rien lu")

print("\n%s" % ("TOUT PASSE" if not ECHECS else "%d ÉCHEC(S)" % len(ECHECS)))
sys.exit(1 if ECHECS else 0)
