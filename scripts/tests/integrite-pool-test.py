#!/usr/bin/env python3
"""reprise-20261227 (bibliotheque-reconciliation-20261226, audit 26/12 P2/P3) : le contrôle « Santé des fichiers » (scripts/integrite-biblio.py)
parcourt aussi le pool WD pour les vidéos que ni Radarr ni Sonarr ne gèrent, et le rapport dit combien d'entrées le plafond de 400 coupe.

HORS LIGNE : arbre temporaire, Radarr/Sonarr/Bazarr remplacés par des fonctions du test (aucun accès réseau), préfixe « conteneur »
inexistant (/donnees-essai-integ) ; aucun fichier vidéo lu (inventaire = listage seulement), aucun état ni rapport réel écrit.
Lancement : python3 -I integrite-pool-test.py (code 0 = tout vert)."""
import importlib.util, os, shutil, sys, tempfile
PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")   # essais-racine-20261227 : racine essayable (arbre de travail), défaut inchangé

sys.dont_write_bytecode = True
sys.path.insert(0, PILE + "/scripts")
sp = importlib.util.spec_from_file_location("integ_pool", PILE + "/scripts/integrite-biblio.py")
I = importlib.util.module_from_spec(sp)
sp.loader.exec_module(I)

T = tempfile.mkdtemp(prefix="integrite-pool-test-")
for nom in ("EXCEPTIONS", "LAISSES", "ETAT", "RAPPORT", "JOURNAL"):
    setattr(I, nom, os.path.join(T, nom.lower() + ".json"))
ECHECS = []


def verifier(nom, cond):
    print(("[OK] " if cond else "[ECHEC] ") + nom)
    if not cond:
        ECHECS.append(nom)


# ---------------------------------------------------------------- périmètre de production (constantes)
prefixes = {p for _, _, p in I.HORS}
verifier("Trident : clés « h:Films/ » et « h:Séries/ » inchangées (état des nuits précédentes conservé)", {"h:Films/", "h:Séries/"} <= prefixes)
verifier("pool : movies, tv, trident-series, arrivee-disques, documentaires-arte, seance parcourus (clés h:pool/…)",
         {"h:pool/" + r + "/" for r in ("movies", "tv", "trident-series", "arrivee-disques", "documentaires-arte", "seance")} <= prefixes)
verifier("aucune racine vers le montage distant ni hors /srv/media", all(h.startswith("/srv/media/") and "debrid" not in h for _, h, _ in I.HORS))
verifier("admis() accepte une vidéo du pool hors Radarr/Sonarr", I.admis("/srv/media/library/seance/2026-S52/01.mkv")
         and I.admis("/srv/media/library/movies/Film (2020) {tmdb-1} - Version IMAX/f.mkv"))

# ---------------------------------------------------------------- arbre temporaire
CONT = "/donnees-essai-integ"
LIB, TRI = os.path.join(T, "library") + "/", os.path.join(T, "trident") + "/"


def fichier(p, taille=1000):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(b"\0" * taille)
    return p


fichier(LIB + "movies/Film A (2020) {tmdb-1}/Film A.mkv")                                  # géré par Radarr
fichier(LIB + "movies/Film A (2020) {tmdb-1} - Version IMAX/Film A IMAX.mkv")              # version gardée : contrôlée (lisibilité)
fichier(LIB + "movies/Perdu (2001)/Perdu.mkv")                                             # vidéo locale non gérée
os.makedirs(LIB + "movies/Distant (2002)")
os.symlink("/mnt/debrid-essai/x.mkv", LIB + "movies/Distant (2002)/x.mkv")                 # lien : jamais suivi
fichier(LIB + "tv/Serie S/Season 01/Serie S - S01E01.mkv")                                 # géré par Sonarr
fichier(LIB + "trident-series/Arrow/Season 04/Arrow - S04E01.mkv")                         # géré par Sonarr via le lien du Trident
fichier(LIB + "trident-series/Arrow/Season 04/Arrow - S04E09.mkv")                         # non géré
fichier(LIB + "arrivee-disques/disque.mkv")
fichier(LIB + "documentaires-arte/Films/Doc/Doc.mkv")
fichier(LIB + "seance/2026-S52/01-a.mkv")
fichier(LIB + "seance/.travail/cache.mkv")                                                  # dossier caché : jamais parcouru
fichier(LIB + "movies/Perdu (2001)/notes.txt")                                              # pas une vidéo
fichier(TRI + "Films/Tri/Vieux.mkv")                                                        # Trident non géré (comportement du 22/12)
os.makedirs(TRI + "Séries")
os.symlink(CONT + "/library/trident-series/Arrow", TRI + "Séries/Arrow")

I.RACINES = [(CONT + "/library/movies/", LIB + "movies/"), (CONT + "/library/tv/", LIB + "tv/"),
             (CONT + "/trident/films/", TRI + "Films/"), (CONT + "/trident/series/", TRI + "Séries/")] + \
            [(CONT + "/library/%s/" % r, LIB + r + "/") for r in ("trident-series", "arrivee-disques", "documentaires-arte", "seance")]
I.HORS = [(CONT + "/trident/films/", TRI + "Films/", "h:Films/"), (CONT + "/trident/series/", TRI + "Séries/", "h:Séries/")] + \
         [(c, h, "h:pool/" + h[len(LIB):]) for c, h in I.RACINES if h.startswith(LIB)]


def faux_arr(service, chemin):
    if service == "radarr" and chemin == "movie":
        return [{"id": 1, "title": "Film A", "year": 2020, "tmdbId": 1, "hasFile": True, "path": CONT + "/library/movies/Film A (2020) {tmdb-1}",
                 "movieFile": {"id": 11, "path": CONT + "/library/movies/Film A (2020) {tmdb-1}/Film A.mkv", "size": 1000}}]
    if service == "sonarr" and chemin == "series":
        return [{"id": 1, "title": "Serie S", "tmdbId": 10, "path": CONT + "/library/tv/Serie S", "statistics": {"episodeFileCount": 1}},
                {"id": 2, "title": "Arrow", "tmdbId": 20, "path": CONT + "/trident/series/Arrow", "statistics": {"episodeFileCount": 1}}]
    if service == "sonarr" and chemin == "episodefile?seriesId=1":
        return [{"id": 21, "path": CONT + "/library/tv/Serie S/Season 01/Serie S - S01E01.mkv", "relativePath": "Season 01/Serie S - S01E01.mkv", "size": 1000}]
    if service == "sonarr" and chemin == "episodefile?seriesId=2":
        return [{"id": 22, "path": CONT + "/trident/series/Arrow/Season 04/Arrow - S04E01.mkv", "relativePath": "Season 04/Arrow - S04E01.mkv", "size": 1000}]
    raise AssertionError("requête inattendue %s %s" % (service, chemin))


I.arr = faux_arr
I.profils_bazarr = lambda: ({}, {})
items = I.inventaire()
hors = {x["cle"]: x for x in items if x["type"] == "hors"}
geres = [x for x in items if x["type"] != "hors"]
verifier("3 fichiers gérés (Radarr 1, Sonarr 2)", len(geres) == 3)
verifier("vidéo locale non gérée de movies/ contrôlée (h:pool/movies/…)", "h:pool/movies/Perdu (2001)/Perdu.mkv" in hors)
verifier("version gardée « - Version IMAX » contrôlée", "h:pool/movies/Film A (2020) {tmdb-1} - Version IMAX/Film A IMAX.mkv" in hors)
verifier("arrivee-disques, documentaires-arte, seance contrôlés",
         {"h:pool/arrivee-disques/disque.mkv", "h:pool/documentaires-arte/Films/Doc/Doc.mkv", "h:pool/seance/2026-S52/01-a.mkv"} <= set(hors))
verifier("trident-series : S04E09 non géré contrôlé une seule fois ; S04E01 (géré via le lien du Trident) jamais en double",
         "h:pool/trident-series/Arrow/Season 04/Arrow - S04E09.mkv" in hors and not any("S04E01" in k for k in hors)
         and not any(k.startswith("h:Séries/") for k in hors))
verifier("fichiers gérés par Radarr/Sonarr jamais repris en « hors »", not any(k.endswith(("Film A.mkv", "S01E01.mkv")) for k in hors))
verifier("lien vers le montage distant jamais suivi, dossier caché et non-vidéo ignorés",
         not any("Distant" in k or ".travail" in k or k.endswith(".txt") for k in hors))
verifier("Trident non géré toujours contrôlé (h:Films/Tri/Vieux.mkv)", "h:Films/Tri/Vieux.mkv" in hors)
x = hors.get("h:pool/movies/Perdu (2001)/Perdu.mkv") or {}
verifier("chemin « conteneur » et taille de l'élément hors", x.get("chemin") == CONT + "/library/movies/Perdu (2001)/Perdu.mkv" and x.get("taille") == 1000)
verifier("vers_hote() ramène le chemin conteneur de l'élément hors au disque", I.vers_hote(x.get("chemin")) == LIB + "movies/Perdu (2001)/Perdu.mkv")

# ---------------------------------------------------------------- rapport : entrées coupées par le plafond de 400
etat = {"res": {"k%d" % i: {"titre": "T%d" % i, "type": "hors", "pb": [{"cat": "illisible", "texte": "x"}], "t": 0} for i in range(450)}}
r = I.rapport(etat, [])
verifier("rapport : 400 problèmes au plus, 50 comptés comme coupés", len(r["problemes"]) == 400 and r.get("problemes_tronques") == 50)
r = I.rapport({"res": {"k": {"titre": "T", "type": "hors", "pb": [{"cat": "illisible", "texte": "x"}], "t": 0}}}, [])
verifier("rapport : rien coupé -> 0", r.get("problemes_tronques") == 0)

shutil.rmtree(T, ignore_errors=True)
print("Résultat : %d en échec" % len(ECHECS))
sys.exit(1 if ECHECS else 0)
