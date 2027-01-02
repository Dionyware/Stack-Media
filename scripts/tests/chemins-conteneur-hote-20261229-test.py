#!/usr/bin/env python3
"""Essais HORS LIGNE de chemins-conteneur-hote-20261229 : chemins « vus du conteneur » traduits d'après compose.yaml, sans dépendre d'un
lien de compatibilité posé sur la station. Tout se passe dans un dossier temporaire : compose factice, arborescence factice (pool,
Trident, débrideur), titres inventés. Le chemin de conteneur de l'essai (/conteneur-essai/…) n'existe sur aucune machine : c'est le
cas « lien absent ». Aucun réseau, rien d'écrit ailleurs.

1. lib_commun : montages_compose (formes courte, longue, en ligne, entre accolades ; variables de .env ; volume nommé et variable
   inconnue ignorés ; priorité entre services ; relecture si compose.yaml change ; fichier absent), les deux lectures (PyYAML et ligne
   à ligne) d'accord, y compris sur le compose.yaml du dépôt ; chemin_hote, chemin_reel, chemin_lisible.
2. kodi-coherence.py, lien absent : la série déplacée est comptée, aucune fiche dite périmée ; sans table, elles le seraient toutes.
3. controle-nuit.py : lien de la station absent = « à voir », jamais une anomalie ; série en lien résolue par la table ; lien mort = anomalie.
4. scripts qui passent par chemin_lisible (st-traduire-nuit, bazarr-synchro-lot) : le fichier d'une série déplacée est atteint.
5. fichiers d'installation du lien : syntaxe et déclaration.
6. scripts de la station convertis ensuite, lien absent, chacun avec son témoin (sans traduction : l'ancien résultat) : journal-visionnage,
   reperes-calcul, kodi-nettoyage-cible, kodi-biblio-file, kodi-rattrapage, kodi-fonds-demarrage, pistes-defaut, dv-cm, fonctions/espace.
usage : python3 -I chemins-conteneur-hote-20261229-test.py"""
import importlib.util, os, shutil, subprocess, sys, tempfile, types

ICI = os.path.dirname(os.path.abspath(__file__)); PILE = os.path.abspath(ICI + "/../..")
sys.dont_write_bytecode = True
T = tempfile.mkdtemp(prefix="chemins-essai-")
P = T + "/pile"                                   # fausse pile : compose.yaml, .env, secrets
for d in ("/pile/secrets", "/pile/sauvegardes", "/pool/tv", "/pool/series-deplacees/Les Falaises de Brume/Saison 01", "/trident/Séries/Le Phare Oublié/Saison 01",
          "/trident/Films", "/debrid/alldebrid/Paquet Un", "/station"):
    os.makedirs(T + d)
os.environ.update(MEDIA_STACK_RACINE=P, KODI_VERROU_CHEMIN=T + "/KODI-VERROU")
C_POOL, C_SERIES, C_DEBRID = "/conteneur-essai/library", "/conteneur-essai/trident/series", "/mnt/debrid"
COMPOSE = """x-commun: &commun
  restart: unless-stopped
services:
  decypharr:
    <<: *commun
    volumes:
      - ./config/decypharr:/app
      - type: bind                         # pool
        source: ${LIBRARY_ROOT}
        target: %(pool)s
        bind: { propagation: rslave, create_host_path: false }
      - ${DEBRID_MOUNT}:%(debrid)s:rshared   # montage du débrideur
  sonarr:
    <<: *commun
    volumes:
      - ./config/sonarr:/config
      - type: bind
        source: ${LIBRARY_ROOT}
        target: %(pool)s
      - type: bind
        source: "%(t)s/trident/Séries"
        target: %(series)s
      - { type: bind, source: "${DEBRID_MOUNT}", target: %(debrid)s, read_only: true, bind: { create_host_path: false } }
      - donnees-nommees:/var/lib/nomme
      - ${INCONNUE}/x:/inconnue
      - ${ABSENTE:-%(t)s/defaut}:/defaut
  bandes:
    <<: *commun
    volumes: [ ./config/bandes:/config, "%(t)s/pool/bandes:%(series)s" ]
  sans-volume:
    image: essai
volumes:
  donnees-nommees: {}
""" % {"pool": C_POOL, "series": C_SERIES, "debrid": C_DEBRID, "t": T}
open(P + "/compose.yaml", "w", encoding="utf-8").write(COMPOSE)
open(P + "/.env", "w", encoding="utf-8").write("LIBRARY_ROOT=%s/pool\nDEBRID_MOUNT=%s/debrid\n" % (T, T))
sys.path.insert(0, PILE + "/scripts")
import lib_commun as lc

OK = KO = 0


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:600] if detail and not cond else ""), flush=True)


def ecrire(chemin, texte="x"):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    open(chemin, "w", encoding="utf-8").write(texte)


def charger(rel, station=False):
    """Script du dépôt chargé sans son programme principal, /srv/media-stack remplacé par la fausse pile.
    station=True : les chemins de la station et des conteneurs écrits dans le script sont aussi remplacés par ceux de l'essai."""
    m = types.ModuleType("m_" + os.path.basename(rel).replace("-", "_").replace(".py", "")); m.__file__ = PILE + "/" + rel
    src = open(m.__file__, encoding="utf-8").read().replace("/srv/media-stack", P)
    if station:
        for a, b in (("/srv/media/trident/Séries", T + "/trident/Séries"), ("/srv/media/trident/Films", T + "/trident/Films"), ("/srv/media/trident", T + "/trident"),
                     ("/srv/media/library", T + "/pool"), ("/srv/media/debrid", T + "/debrid"), ("/data/trident/series", C_SERIES), ("/data/library", C_POOL)):
            src = src.replace(a, b)
    exec(compile(src.replace('if __name__ == "__main__":', "if False:").replace("if __name__ == '__main__':", "if False:"), m.__file__, "exec"), m.__dict__)
    return m


def sans_traduction(f, *a):
    """Témoin : le même appel quand rien n'est traduit (le comportement d'avant, lien de compatibilité absent)."""
    sauve = lc.chemin_lisible, lc.chemin_reel
    lc.chemin_lisible, lc.chemin_reel = (lambda p, **k: p), (lambda p, **k: os.path.realpath(p))
    try:
        return f(*a)
    finally:
        lc.chemin_lisible, lc.chemin_reel = sauve


# arborescence : une série restée sur le Trident, une série déplacée sur le pool (lien écrit avec le chemin du conteneur)
SER = T + "/trident/Séries"
DEPL = T + "/pool/series-deplacees/Les Falaises de Brume"
ecrire(SER + "/Le Phare Oublié/Saison 01/Le Phare Oublié - S01E01 - Un.mkv")
for n in ("S01E01 - Un", "S01E02 - Deux"):
    ecrire(DEPL + "/Saison 01/Les Falaises de Brume - %s.mkv" % n)
ecrire(DEPL + "/Saison 01/Les Falaises de Brume - S01E01 - Un.fr.srt", "1\n00:00:01,000 --> 00:00:02,000\nBonjour.\n")
ecrire(T + "/debrid/alldebrid/Paquet Un/episode.mkv")
os.symlink(C_DEBRID + "/alldebrid/Paquet Un/episode.mkv", DEPL + "/Saison 01/Les Falaises de Brume - S01E03 - Trois.mkv")   # lien du débrideur, vu du conteneur
os.symlink(C_POOL + "/series-deplacees/Les Falaises de Brume", SER + "/Les Falaises de Brume")
LIEN = SER + "/Les Falaises de Brume"
verif("mise en place : vu de la station, le lien de la série déplacée est mort (aucun lien de compatibilité)", os.path.islink(LIEN) and not os.path.exists(LIEN))

print("1. lib_commun", flush=True)
t = lc.montages_compose()
verif("montages : pool, séries et débrideur lus dans compose.yaml (variables de .env), du plus long au plus court",
      t[:3] == [(C_SERIES, SER), (C_POOL, T + "/pool"), (C_DEBRID, T + "/debrid")], t)
verif("montages : chemin relatif rapporté à la pile ; premier service de la liste qui monte la cible gagne (/config = sonarr)",
      ("/config", P + "/config/sonarr") in t and ("/app", P + "/config/decypharr") in t, t)
verif("montages : volume nommé et variable inconnue ignorés ; ${VAR:-défaut} compris",
      not [c for c, _ in t if c in ("/var/lib/nomme", "/inconnue")] and ("/defaut", T + "/defaut") in t, t)
verif("montages : un autre service donne sa propre vue du même chemin", dict(lc.montages_compose("bandes")).get(C_SERIES) == T + "/pool/bandes"
      and lc.chemin_hote(C_SERIES + "/a", services="bandes") == T + "/pool/bandes/a")
verif("montages : service inconnu ou sans volume = table vide", lc.montages_compose("absent") == [] and lc.montages_compose("sans-volume") == [])
verif("les deux lectures de compose.yaml (PyYAML, ligne à ligne) donnent la même chose : compose factice", lc._volumes_texte(COMPOSE) == lc._volumes_compose(COMPOSE)
      and len(lc._volumes_texte(COMPOSE)["sonarr"]) == 7, lc._volumes_texte(COMPOSE))
vrai = open(PILE + "/compose.yaml", encoding="utf-8").read()
vt = lc._volumes_texte(vrai)
verif("… et sur le compose.yaml du dépôt (tous les services, tous les volumes)", vt == lc._volumes_compose(vrai) and sum(map(len, vt.values())) > 40, sum(map(len, vt.values())))
verif("compose.yaml du dépôt : /data/library, /data/trident/series et /mnt/debrid y sont bien des montages de Sonarr",
      {"/data/library", "/data/trident/series", "/mnt/debrid"} <= {c for _, c in vt.get("sonarr", [])}, vt.get("sonarr"))
verif("chemin_hote : montage le plus précis", lc.chemin_hote(C_SERIES + "/A/b.mkv") == SER + "/A/b.mkv" and lc.chemin_hote(C_POOL + "/tv/A") == T + "/pool/tv/A"
      and lc.chemin_hote(C_POOL) == T + "/pool")
verif("chemin_hote : un nom qui commence pareil n'est pas le montage ; chemin non couvert, vide ou None rendus tels quels",
      lc.chemin_hote(C_POOL + "-bis/x") == C_POOL + "-bis/x" and lc.chemin_hote("/ailleurs/x") == "/ailleurs/x" and lc.chemin_hote("") == "" and lc.chemin_hote(None) is None)
verif("chemin_reel : lien de dossier écrit avec le chemin du conteneur, suivi jusqu'au pool", lc.chemin_reel(LIEN) == DEPL and
      lc.chemin_reel(LIEN + "/Saison 01/Les Falaises de Brume - S01E01 - Un.mkv") == DEPL + "/Saison 01/Les Falaises de Brume - S01E01 - Un.mkv")
E3 = LIEN + "/Saison 01/Les Falaises de Brume - S01E03 - Trois.mkv"
verif("chemin_reel : deux traductions à la suite (dossier vers le pool, puis fichier vers le débrideur)", lc.chemin_reel(E3) == T + "/debrid/alldebrid/Paquet Un/episode.mkv")
verif("chemin_reel dernier=False : le dernier lien n'est pas suivi (on peut le lire soi-même)",
      lc.chemin_reel(E3, dernier=False) == DEPL + "/Saison 01/Les Falaises de Brume - S01E03 - Trois.mkv" and os.path.islink(lc.chemin_reel(E3, dernier=False))
      and lc.chemin_reel(LIEN, dernier=False) == LIEN)
os.symlink("alldebrid", T + "/debrid/raccourci")
verif("chemin_reel arret : rien n'est lu sous le dossier donné (un lien qui s'y trouve n'est pas suivi), le chemin y est rendu traduit",
      lc.chemin_reel(T + "/debrid/raccourci/Paquet Un", arret=(T + "/debrid/",)) == T + "/debrid/raccourci/Paquet Un"
      and lc.chemin_reel(T + "/debrid/raccourci/Paquet Un") == T + "/debrid/alldebrid/Paquet Un"
      and lc.chemin_reel(E3, arret=(T + "/debrid",)) == T + "/debrid/alldebrid/Paquet Un/episode.mkv")
os.symlink("../Le Phare Oublié", SER + "/Le Phare Oublié/retour"); os.symlink(T + "/station/b", T + "/station/a"); os.symlink(T + "/station/a", T + "/station/b")
verif("chemin_reel : lien relatif et « .. » comme realpath ; boucle de liens sans blocage ; chemin sans existence rendu quand même",
      lc.chemin_reel(SER + "/Le Phare Oublié/retour/Saison 01/../Saison 01") == os.path.realpath(SER + "/Le Phare Oublié/Saison 01")
      and lc.chemin_reel(T + "/station/a/x").startswith(T + "/station/") and lc.chemin_reel(T + "/rien/du/tout") == T + "/rien/du/tout")
os.symlink(T + "/pool/tv", T + "/station/vers-pool")
verif("chemin_reel : une cible absolue qui existe sur la station n'est pas traduite", lc.chemin_reel(T + "/station/vers-pool/x") == T + "/pool/tv/x")
verif("chemin_reel : table donnée par l'appelant à la place de compose.yaml", lc.chemin_reel(LIEN, table=[]) == C_POOL + "/series-deplacees/Les Falaises de Brume")
E1 = SER + "/Les Falaises de Brume/Saison 01/Les Falaises de Brume - S01E01 - Un.mkv"
verif("chemin_lisible : fichier que la station lit seule = chemin inchangé", lc.chemin_lisible(SER + "/Le Phare Oublié/Saison 01/Le Phare Oublié - S01E01 - Un.mkv")
      == SER + "/Le Phare Oublié/Saison 01/Le Phare Oublié - S01E01 - Un.mkv" and lc.chemin_lisible(SER + "/Le Phare Oublié/Saison 01/pas-encore.srt") == SER + "/Le Phare Oublié/Saison 01/pas-encore.srt")
verif("chemin_lisible : fichier d'une série déplacée = le même fichier, atteint sur le pool (et un fichier à créer à côté aussi)",
      not os.path.exists(E1) and os.path.isfile(lc.chemin_lisible(E1)) and lc.chemin_lisible(E1[:-4] + ".nouveau.srt") == DEPL + "/Saison 01/Les Falaises de Brume - S01E01 - Un.nouveau.srt")
verif("chemin_lisible : le lien du débrideur reste un lien (pas suivi)", os.path.islink(lc.chemin_lisible(E3)))
open(P + "/compose.yaml", "w", encoding="utf-8").write(COMPOSE.replace(T + "/trident/Séries", T + "/trident/AutresSeries"))
verif("montages : relus quand compose.yaml change (rien n'est gardé d'une ancienne version)", dict(lc.montages_compose())[C_SERIES] == T + "/trident/AutresSeries")
os.rename(P + "/compose.yaml", P + "/compose.parti")
verif("compose.yaml absent : table vide, chemins rendus tels quels, aucune exception",
      lc.montages_compose() == [] and lc.chemin_hote(C_POOL + "/x") == C_POOL + "/x" and lc.chemin_reel(LIEN) == C_POOL + "/series-deplacees/Les Falaises de Brume")
open(P + "/compose.yaml", "w", encoding="utf-8").write("services: [ceci, n'est: pas, un compose\n")
verif("compose.yaml fautif : table vide, aucune exception", lc.montages_compose() == [])
os.unlink(P + "/compose.yaml"); os.unlink(P + "/compose.parti")
open(P + "/compose.yaml", "w", encoding="utf-8").write(COMPOSE)
open(P + "/compose.maison.yaml", "w", encoding="utf-8").write("services:\n  sonarr:\n    volumes:\n      - %s/maison:/maison\n" % T)
open(P + "/.env", "a", encoding="utf-8").write("COMPOSE_FILE=compose.yaml:compose.maison.yaml\n")
verif("COMPOSE_FILE de .env : les fichiers nommés sont tous lus", lc.chemin_hote("/maison/x") == T + "/maison/x" and lc.chemin_hote(C_POOL) == T + "/pool")

print("2. kodi-coherence.py, lien de compatibilité absent", flush=True)
C = charger("scripts/kodi-coherence.py")
verif("racine du débrideur lue dans compose.yaml", C.DEBRID == (C_DEBRID + "/", T + "/debrid/"), C.DEBRID)
PER = [("smb://st/series/", SER + "/", "series", "serie", [SER], None)]
ep = lambda i, sh, e, f: {"episodeid": i, "tvshowid": sh, "season": 1, "episode": e, "title": "Titre", "label": "x", "plot": "Un résumé.", "file": "smb://st/series/" + f}
REL = {"tvshows": {"tvshows": [{"tvshowid": 1, "title": "Le Phare Oublié"}, {"tvshowid": 2, "title": "Les Falaises de Brume"}]}, "episodes": {"episodes": [
    ep(1, 1, 1, "Le Phare Oublié/Saison 01/Le Phare Oublié - S01E01 - Un.mkv"),
    ep(2, 2, 1, "Les Falaises de Brume/Saison 01/Les Falaises de Brume - S01E01 - Un.mkv"),
    ep(3, 2, 3, "Les Falaises de Brume/Saison 01/Les Falaises de Brume - S01E03 - Trois.mkv"),
    ep(4, 2, 9, "Les Falaises de Brume/Saison 01/Les Falaises de Brume - S01E09 - Parti.mkv")]}}
R = C.analyser(REL, PER, 0, debrid="")
p = R["perimetres"]["series"]
verif("série déplacée comptée sous le chemin que Kodi connaît : 4 fichiers sur la station, 1 dossier lié suivi, aucun lien dit mort",
      p["fichiers_station"] == 4 and p["dossiers_lies"] == 1 and p["liens_de_dossier_morts"] == [], p)
verif("seule la fiche du fichier vraiment parti est périmée (pas les fiches de la série déplacée)",
      [x["chemin"].rsplit(" - ", 1)[-1] for x in R["fiches_perimees"]["liste"]] == ["Parti.mkv"] if "liste" in R["fiches_perimees"] else R["fiches_perimees"]["nombre"] == 1, R["fiches_perimees"])
verif("le fichier absent de Kodi est trouvé dans la série déplacée (S01E02)", [x["fichier"].rsplit(" - ", 2)[-2] for x in R["absents_de_kodi"]["fichiers"]] == ["S01E02"], R["absents_de_kodi"])
R2 = C.analyser(REL, PER, 0, debrid="figé")
verif("débrideur indisponible : le lien du débrideur de la série déplacée est « non jugé », rien n'est dit périmé à tort",
      R2["montage_debrid"]["fiches_non_jugees"] == 1 and R2["fiches_perimees"]["nombre"] == 1, (R2["montage_debrid"], R2["fiches_perimees"]))
os.unlink(T + "/debrid/alldebrid/Paquet Un/episode.mkv")
verif("lien du débrideur sans cible, dans la série déplacée : fiche périmée (2)", C.analyser(REL, PER, 0, debrid="")["fiches_perimees"]["nombre"] == 2)
ecrire(T + "/debrid/alldebrid/Paquet Un/episode.mkv")
sauve = lc.montages_compose
lc.montages_compose = lambda *a, **k: []
R3 = C.analyser(REL, PER, 0, debrid="")
lc.montages_compose = sauve
verif("témoin : sans la table (comportement d'avant, lien absent), les 3 fiches de la série déplacée sont dites périmées et son dossier « lien mort »",
      R3["fiches_perimees"]["nombre"] == 3 and R3["perimetres"]["series"]["liens_de_dossier_morts"] == ["Les Falaises de Brume"], (R3["fiches_perimees"], R3["perimetres"]))

print("3. controle-nuit.py", flush=True)
spec = importlib.util.spec_from_file_location("controle_nuit", PILE + "/scripts/controle-nuit.py")
cn = importlib.util.module_from_spec(spec); spec.loader.exec_module(cn)
os.makedirs(T + "/samba"); os.symlink("/srv-media", T + "/samba/library")
open(T + "/rep.conf", "w").write("L %s - - - - %s/pool\n" % (C_POOL, T)); shutil.copy(T + "/rep.conf", T + "/inst.conf")
cn.LIENS_COMPAT = ((T + "/station/library", T + "/pool"), (T + "/samba/library", "/srv-media"))
cn.TMPFILES_COMPAT = (T + "/inst.conf", T + "/rep.conf")
TABLE = [(C_POOL, T + "/pool")]                  # LIENS_COMPAT attend T/pool : la table le donne aussi
SER2 = T + "/series-nuit"; os.makedirs(SER2 + "/Le Phare Oublié"); os.symlink(C_POOL + "/series-deplacees/Les Falaises de Brume", SER2 + "/Les Falaises de Brume")
cn.R.clear(); cn.liens_compat(SER2, table=TABLE)
a, b = cn.R[-2], cn.R[-1]
verif("lien de la station absent : ligne « à voir », jamais une anomalie, et elle dit comment le recréer",
      not a["ok"] and a["grave"] is False and "absent" in a["detail"] and "liens-compat.sh --appliquer" in a["detail"] and "/data/library" in a["nom"], a)
verif("lien de la station absent : la série en lien est quand même résolue (table), la ligne d'origine reste verte", b["ok"] and "1 série(s)" in b["detail"], b)
os.symlink(T + "/pool", T + "/station/library")
cn.R.clear(); cn.liens_compat(SER2, table=TABLE)
verif("lien présent et déclaré : deux lignes vertes", cn.R[-2]["ok"] and cn.R[-1]["ok"], cn.R[-2:])
cn.R.clear(); cn.liens_compat(SER2, table=[])
verif("montage introuvable dans compose.yaml : « à voir »", not cn.R[-2]["ok"] and not cn.R[-2]["grave"] and "compose.yaml" in cn.R[-2]["detail"], cn.R[-2])
os.unlink(T + "/station/library"); os.symlink(T + "/ailleurs", T + "/station/library")
cn.R.clear(); cn.liens_compat(SER2, table=TABLE)
verif("lien de la station vers une autre cible : « à voir », cible lue et cible attendue dites", not cn.R[-2]["ok"] and not cn.R[-2]["grave"] and "attendu" in cn.R[-2]["detail"], cn.R[-2])
os.symlink(C_POOL + "/series-deplacees/Série Envolée", SER2 + "/Série Envolée")
cn.R.clear(); cn.liens_compat(SER2, table=TABLE)
verif("série en lien dont la cible n'existe pas sur le pool : anomalie (ligne d'origine), nommée", not cn.R[-1]["ok"] and cn.R[-1]["grave"] and "Série Envolée" in cn.R[-1]["detail"], cn.R[-1])
os.unlink(SER2 + "/Série Envolée"); os.unlink(T + "/samba/library")
cn.R.clear(); cn.liens_compat(SER2, table=TABLE)
verif("lien de Samba absent (Kodi ne lirait plus ces séries) : reste une anomalie", not cn.R[-1]["ok"] and cn.R[-1]["grave"] and "absent" in cn.R[-1]["detail"], cn.R[-1])
verif("aucune des deux lignes n'est jamais absente du rapport", len(cn.R) == 2 and all("groupe" in x for x in cn.R))

print("4. scripts qui passent par chemin_lisible", flush=True)
ST = charger("scripts/st-traduire-nuit.py")
ST.HOTE_VERS_CONTENEUR = ((SER, C_SERIES), (T + "/pool", C_POOL))
v = ST.vers_hote(C_SERIES + "/Les Falaises de Brume/Saison 01/Les Falaises de Brume - S01E01 - Un.fr.srt")
verif("st-traduire-nuit (et bazarr-arrivees, qui s'en sert) : sous-titre d'une série déplacée atteint sans lien de compatibilité", os.path.isfile(v), v)
verif("st-traduire-nuit : série restée sur le Trident = chemin inchangé", ST.vers_hote(C_SERIES + "/Le Phare Oublié/Saison 01/x.srt") == SER + "/Le Phare Oublié/Saison 01/x.srt")
verif("bazarr-arrivees : le lien du débrideur d'une série déplacée est reconnu comme tel",
      os.readlink(ST.vers_hote(C_SERIES + "/Les Falaises de Brume/Saison 01/Les Falaises de Brume - S01E03 - Trois.mkv")).startswith(C_DEBRID))

print("5. installation du lien", flush=True)
verif("scripts/liens-compat.sh : syntaxe bash", subprocess.run(["bash", "-n", PILE + "/scripts/liens-compat.sh"]).returncode == 0)
conf = open(PILE + "/scripts/media-liens-compat.tmpfiles.conf", encoding="utf-8").read()
verif("tmpfiles.d du dépôt : /data/library déclaré en type L (jamais remplacé s'il existe : installation rejouable)",
      any(l.split()[:2] == ["L", "/data/library"] and l.split()[-1] == "/srv/media/library" for l in conf.splitlines() if l and not l.startswith("#")), conf[-300:])
sh = open(PILE + "/scripts/liens-compat.sh", encoding="utf-8").read()
verif("liens-compat.sh : modes --simuler, --appliquer, --retour, arrêt à la première erreur", all(x in sh for x in ("--simuler)", "--appliquer)", "--retour)", "set -euo pipefail")))
verif("migration : la pose du lien est écrite dans le guide (liens-compat.sh)", "scripts/liens-compat.sh" in open(PILE + "/installation/MIGRATION-NUC.md", encoding="utf-8").read())

print("6. scripts de la station convertis ensuite, lien de compatibilité absent", flush=True)
for d in ("/scripts", "/scripts/qualite", "/scripts/reperes", "/scripts/fonctions"):
    sys.path.insert(0, PILE + d)
os.environ.update(FONCTIONS_LIB=T + "/pool", FONCTIONS_TRIDENT=T + "/trident")
S1 = "/Les Falaises de Brume/Saison 01/Les Falaises de Brume - S01E01 - Un.mkv"          # fichier réel d'une série déplacée
S3 = "/Les Falaises de Brume/Saison 01/Les Falaises de Brume - S01E03 - Trois.mkv"       # lien du débrideur dans la série déplacée
S9 = "/Les Falaises de Brume/Saison 01/Les Falaises de Brume - S01E09 - Parti.mkv"       # fichier qui n'existe pas
RESTE = "/Le Phare Oublié/Saison 01/Le Phare Oublié - S01E01 - Un.mkv"                   # série restée sur le Trident
ecrire(DEPL + "/Saison 01/Les Falaises de Brume - S01E01 - Un.nfo", "<episodedetails/>")
ecrire(DEPL + "/fanart.jpg", "image")
verif("mise en place : la station ne lit toujours aucun fichier de la série déplacée par son chemin du Trident", not os.path.lexists(SER + S1) and not os.path.lexists(SER + S3))

JV = charger("scripts/journal-visionnage.py", station=True)
verif("journal-visionnage : provenance d'un épisode de la série déplacée (lien du débrideur = A, fichier du disque = H, série restée = H)",
      JV.provenance("smb://st/x", SER + S3) == "A" and JV.provenance("smb://st/x", SER + S1) == "H" and JV.provenance("smb://st/x", SER + RESTE) == "H")
verif("journal-visionnage, témoin : sans traduction le lien du débrideur était noté H", sans_traduction(JV.provenance, "smb://st/x", SER + S3) == "H")

RC = charger("scripts/reperes/reperes-calcul.py", station=True)
verif("reperes-calcul : taille du fichier d'une série déplacée lue (et celle du lien du débrideur, par sa cible)",
      RC.stat_fichier(SER + S1).st_size == 1 and RC.stat_fichier(SER + S3).st_size == 1 and RC.stat_fichier(SER + RESTE).st_size == 1)
verif("reperes-calcul : fichier présent (jamais retiré du catalogue), lien du débrideur reconnu, fichier parti toujours absent",
      os.path.exists(RC.lis(SER + S1)) and os.path.isfile(RC.lis(SER + S1)) and RC.R.est_debrid(RC.lis(SER + S3)) and not os.path.exists(RC.lis(SER + S9)))
try:
    sans_traduction(RC.stat_fichier, SER + S1); temoin = False
except OSError:
    temoin = True
verif("reperes-calcul, témoin : sans traduction le fichier était introuvable (retiré du catalogue)", temoin and not sans_traduction(lambda p: os.path.exists(RC.lis(p)), SER + S1))

KN = charger("scripts/kodi-nettoyage-cible.py", station=True)
verif("kodi-nettoyage-cible : fichiers de la série déplacée présents (fichier, lien du débrideur), fichier parti absent",
      KN.existe(SER + S1) and KN.existe(SER + S3) and KN.existe(SER + RESTE) and not KN.existe(SER + S9))
verif("kodi-nettoyage-cible : version remplacée reconnue dans le dossier de la série déplacée (même SxxEyy, autre fichier)",
      KN.remplace("episode", SER + S1.replace("Un.mkv", "Ancienne.avi"), 1, 1) and not KN.remplace("episode", SER + S9, 1, 9))
verif("kodi-nettoyage-cible, témoin : sans traduction les fiches de la série déplacée étaient dites « fichier disparu »", not sans_traduction(KN.existe, SER + S1))


class FauxKodi:
    """Faux Kodi en mémoire : aucune fiche de film ni d'épisode, deux séries sans épisode ; les retraits demandés sont gardés."""
    def __init__(self):
        self.retraits = []

    def __call__(self, methode, params=None, timeout=60):
        if methode == "VideoLibrary.GetTVShows":
            return {"tvshows": [{"tvshowid": 7, "label": "Les Falaises de Brume", "file": "smb://st/series/Les Falaises de Brume/", "episode": 0},
                                {"tvshowid": 8, "label": "Le Phare Oublié", "file": "smb://st/series/Le Phare Oublié/", "episode": 0},
                                {"tvshowid": 9, "label": "Série Envolée", "file": "smb://st/series/Série Envolée/", "episode": 0}]}
        if methode.startswith("VideoLibrary.Remove"):
            self.retraits.append((methode.split(".")[1], list(params.values())[0]))
        return [] if methode == "Player.GetActivePlayers" else {}


KN.PERIMETRES = [("smb://st/series/", SER + "/", "trident-series")]; KN.racine_saine = lambda n: True; KN.log = lambda x: None
verif("mise en place : le dossier de la série déplacée est un lien que la station ne suit pas", os.path.islink(LIEN) and not os.path.isdir(LIEN) and os.path.isdir(DEPL))
KN.rpc = k = FauxKodi(); KN.nettoyer(True, None)
verif("kodi-nettoyage-cible, série vide dont le dossier (un lien) est présent sur le pool : fiche GARDÉE ; seule la série sans dossier est retirée",
      k.retraits == [("RemoveTVShow", 9)], k.retraits)
KN.rpc = k = FauxKodi(); sans_traduction(KN.nettoyer, True, None)
verif("kodi-nettoyage-cible, témoin : sans traduction la fiche de la série déplacée était retirée elle aussi", k.retraits == [("RemoveTVShow", 7), ("RemoveTVShow", 9)], k.retraits)

KB = charger("scripts/kodi-biblio-file.py", station=True)
KB.KODI_LOCAL = [("smb://st/series/", SER + "/")]
verif("kodi-biblio-file : épisodes de la série déplacée présents, fichier parti absent",
      KB.existe("smb://st/series" + S1) and KB.existe("smb://st/series" + S3) and KB.existe("smb://st/series" + RESTE) and not KB.existe("smb://st/series" + S9))
verif("kodi-biblio-file, témoin : sans traduction la fiche aurait été retirée", not sans_traduction(KB.existe, "smb://st/series" + S1))

KR = charger("scripts/kodi-rattrapage.py", station=True)
KR.ARR_LOCAL = [(C_SERIES + "/", SER + "/")]; KR.ARR_DISQUE = [(C_POOL + "/", T + "/pool/"), (C_SERIES + "/", SER + "/")]
verif("kodi-rattrapage : épisode de la série déplacée lisible par le partage, fiche .nfo vue à côté de lui (et absente pour le suivant)",
      KR.sur_disque(C_SERIES + S1) is True and KR.sur_disque(C_SERIES + S3) is True and KR.sur_disque(C_SERIES + S9) is False
      and KR.sans_nfo(C_SERIES + S1) is False and KR.sans_nfo(C_SERIES + S1.replace("S01E01 - Un", "S01E02 - Deux")) is True)
verif("kodi-rattrapage, témoin : sans traduction l'épisode était dit absent du disque et sans fiche",
      sans_traduction(KR.sur_disque, C_SERIES + S1) is False and sans_traduction(KR.sans_nfo, C_SERIES + S1) is True)

open(P + "/secrets/media.env", "w", encoding="utf-8").write("COREELEC_HOST=192.0.2.1\nKODI_USER=essai\nKODI_PASSWORD=essai\n")   # adresse de documentation, jamais jointe
KF = charger("scripts/kodi-fonds-demarrage.py", station=True)
KF.LOCAUX = [("smb://st/series/", SER + "/")]
im = KF.url_image("smb://st/series/Les Falaises de Brume/fanart.jpg")
verif("kodi-fonds-demarrage : image d'une série déplacée trouvée ; rien hors de la racine, rien pour une image absente",
      im and os.path.isfile(im) and KF.url_image("smb://st/series/../../pool/tv") is None and KF.url_image("smb://st/series/Les Falaises de Brume/absente.jpg") is None, im)
verif("kodi-fonds-demarrage, témoin : sans traduction l'image n'était pas trouvée", sans_traduction(KF.url_image, "smb://st/series/Les Falaises de Brume/fanart.jpg") is None)

PD = charger("scripts/qualite/pistes-defaut.py", station=True)
PD.RACINES = {C_SERIES + "/": SER + "/", C_POOL + "/": T + "/pool/"}
verif("pistes-defaut : lien du débrideur d'une série déplacée reconnu (jamais lu par le réseau), fichier du disque non",
      PD.sur_debrid(C_SERIES + S3) is True and PD.sur_debrid(C_SERIES + S1) is False and PD.sur_debrid(C_SERIES + RESTE) is False)
verif("pistes-defaut, témoin : sans traduction ce lien passait pour un fichier du disque", sans_traduction(PD.sur_debrid, C_SERIES + S3) is False)

DV = charger("scripts/qualite/dv-cm.py", station=True)
verif("dv-cm : provenance « débrideur » pour le lien d'une série déplacée, pas pour son fichier du disque",
      DV.provenance(C_SERIES + S3) == "débrideur" and DV.provenance(C_SERIES + S1) != "débrideur")
verif("dv-cm, témoin : sans traduction le lien n'était pas reconnu", sans_traduction(DV.provenance, C_SERIES + S3) != "débrideur")

faux = types.ModuleType("releve"); faux.RADARR, faux.SONARR = "radarr", "sonarr"
faux.api = lambda base, cle, chemin, delai=60: ([] if base == "radarr" else [{"id": 1, "seriesType": "standard"}] if chemin == "series" else
                                                [{"path": C_SERIES + x, "dateAdded": "2026-12-24T10:00:00Z"} for x in (S1, S3, S9, RESTE)])
sys.modules["releve"] = faux
ES = charger("scripts/fonctions/espace.py", station=True)
fp = ES.fichiers_pile()
# le lien du débrideur (0 octet) est rangé « trident », comme il l'est quand le lien de compatibilité existe (sa cible finale n'est pas sur le pool)
verif("fonctions/espace : fichier de la série déplacée compté sur le WD, série restée sur le Trident, lien du débrideur pour 0 octet, fichier parti ignoré",
      sorted((d, lien, o > 0) for d, _, o, _, lien in fp) == [("trident", False, True), ("trident", True, False), ("wd", False, True)], fp)
verif("fonctions/espace, témoin : sans traduction la série déplacée n'était plus comptée du tout", [d for d, *_ in sans_traduction(ES.fichiers_pile)] == ["trident"])
del sys.modules["releve"]

shutil.rmtree(T, ignore_errors=True)
print("%d vérifications, %d échec(s)" % (OK + KO, KO))
sys.exit(1 if KO else 0)
