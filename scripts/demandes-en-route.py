#!/usr/bin/env python3
"""demandes-en-route.py (chaine-import-20261228) : où en sont les demandes, de la recherche au fichier rangé, et POURQUOI un élément est bloqué.

Lecture seule : Radarr et Sonarr en GET (4 appels : file et liste des titres de chaque application). Rien n'est écrit, rien n'est envoyé,
aucune recherche n'est lancée, aucune version n'est choisie ni prise. Les noms de médias sont des données.

Étapes comptées :
  recherche       film surveillé, sorti, sans fichier et absent de la file ; série surveillée sans aucun épisode reçu et absente de la file
  attente         dans la file, pas encore parti (délai, mise en file, pause)
  telechargement  envoyé au débrideur (Decypharr / AllDebrid), pas encore rendu
  import          rendu par le débrideur, import en cours dans Radarr / Sonarr
  bloque          avertissement ou erreur dans la file : la raison est donnée en français, avec quoi faire
Un import « en cours » depuis plus de IMPORT_LENT_H (2 h) est signalé : c'est l'échec silencieux type (rien n'alerte, rien n'arrive).

usage : python3 -I demandes-en-route.py [--texte | --ligne | --json]
  --texte (défaut) : la ligne « Demandes en route », puis le détail des éléments bloqués ou lents
  --ligne          : la seule ligne, pour un bilan
  --json           : tout en JSON (clés stables : ligne, etapes, bloques, lents, erreurs, appels)
Depuis un autre script (le bilan, plus tard) : charger le module puis releve() -> dictionnaire ; ligne(releve) -> texte.
Code 0 : lu ; 1 : une application n'a pas répondu (la ligne le dit) ; 2 : usage.
Essais : python3 -I scripts/tests/demandes-en-route-test.py
"""
import json, os, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chaine_lib as cl   # noqa: E402

ETAPES = ("recherche", "attente", "telechargement", "import", "bloque")
NOMS = {"recherche": "en recherche", "attente": "en attente", "telechargement": "chez le débrideur", "import": "en import", "bloque": "bloquée(s)"}
IMPORT_LENT_H = 2


def _film_en_recherche(m):
    return bool(m.get("monitored")) and not m.get("hasFile") and bool(m.get("isAvailable"))


def _serie_en_recherche(s, maintenant):
    st = s.get("statistics") or {}
    diffuse = cl.epoch(s.get("firstAired")) or cl.epoch(s.get("previousAiring"))
    return (bool(s.get("monitored")) and int(st.get("episodeFileCount") or 0) == 0 and int(st.get("episodeCount") or 0) > 0
            and 0 < diffuse <= maintenant)


def releve(maintenant=None, arrs=None):
    """Relevé complet. `arrs` : {app: client} (essais) ; sinon clients en lecture seule."""
    maintenant = maintenant or time.time()
    arrs = arrs or {a: cl.Arr(a) for a in cl.APPS}
    elements, erreurs = [], []
    for app in ("radarr", "sonarr"):
        arr = arrs[app]
        try:
            file_ = cl.file_complete(arr)
            titres = arr.get("/movie" if app == "radarr" else "/series") or []
        except Exception as e:                       # application arrêtée, clé absente : dit, jamais masqué
            erreurs.append("%s illisible (%s)" % (app.capitalize(), type(e).__name__))
            continue
        en_file = set()
        for r in file_:
            en_file.add(r.get("movieId") if app == "radarr" else r.get("seriesId"))
            x = {"app": app, "etape": cl.etape(r), "nom": cl.nom_element(app, r), "depuis": cl.epoch(r.get("added")),
                 "telechargement": r.get("title") or "", "download_id": r.get("downloadId") or "",
                 "trident": cl.sur_trident(cl.chemin_titre(app, r))}
            if x["etape"] == "bloque":
                x["raison"], x["quoi_faire"], x["message"] = cl.raison_fr(r)
            elements.append(x)
        for t in titres:
            if t.get("id") in en_file:
                continue
            if _film_en_recherche(t) if app == "radarr" else _serie_en_recherche(t, maintenant):
                nom = "%s (%s)" % (t.get("title"), t["year"]) if t.get("year") else t.get("title") or "?"
                elements.append({"app": app, "etape": "recherche", "nom": nom, "depuis": cl.epoch(t.get("added")),
                                 "trident": cl.sur_trident(t.get("path"))})
    etapes = {}
    for e in ETAPES:
        xs = [x for x in elements if x["etape"] == e]
        dates = [x for x in xs if x["depuis"]]
        vieux = min(dates, key=lambda x: x["depuis"]) if dates else None
        etapes[e] = {"n": len(xs), "plus_ancienne": ({"nom": vieux["nom"], "depuis": cl.iso(vieux["depuis"]),
                                                     "age_s": int(maintenant - vieux["depuis"])} if vieux else None)}

    def fiche(x):
        d = {k: x[k] for k in ("app", "nom", "telechargement", "download_id", "trident", "raison", "quoi_faire", "message") if k in x}
        d["depuis"] = cl.iso(x["depuis"]) if x["depuis"] else None
        d["age_s"] = int(maintenant - x["depuis"]) if x["depuis"] else None
        return d

    r = {"genere": cl.iso(maintenant), "etapes": etapes,
         "bloques": [fiche(x) for x in sorted((x for x in elements if x["etape"] == "bloque"), key=lambda x: x["depuis"] or maintenant)],
         "lents": [fiche(x) for x in elements if x["etape"] == "import" and x["depuis"] and maintenant - x["depuis"] > IMPORT_LENT_H * 3600],
         "erreurs": erreurs, "appels": sum(a.appels for a in arrs.values() if hasattr(a, "appels"))}
    r["ligne"] = ligne(r)
    return r


def ligne(r):
    """« Demandes en route : 3 en recherche (la plus ancienne : X, 4 j) ; 1 bloquée (Y, 12 h : raison). »"""
    bouts = []
    for e in ETAPES:
        d = r["etapes"][e]
        if not d["n"]:
            continue
        nom = NOMS[e] if e != "bloque" else ("bloquée" if d["n"] == 1 else "bloquées")
        b = "%d %s" % (d["n"], nom)
        v = d["plus_ancienne"]
        if v:
            b += " (%s%s, %s" % ("la plus ancienne : " if d["n"] > 1 else "", v["nom"], cl.duree_fr(v["age_s"]))
            if e == "bloque" and r["bloques"]:
                b += " : " + r["bloques"][0]["raison"].split(" : ")[0]
            b += ")"
        bouts.append(b)
    if r["lents"]:
        bouts.append("%d import(s) sans fin depuis plus de %d h" % (len(r["lents"]), IMPORT_LENT_H))
    texte = "Demandes en route : " + (" ; ".join(bouts) if bouts else "aucune")
    if r["erreurs"]:
        texte += " ; " + ", ".join(r["erreurs"])
    return texte + "."


def texte(r):
    L = [r["ligne"]]
    for x in r["bloques"]:
        L.append("  bloqué  %s [%s]%s, depuis %s" % (x["nom"], x["app"], " (titre du Trident)" if x.get("trident") else "", cl.duree_fr(x["age_s"])))
        L.append("          fichier reçu : %s" % x["telechargement"])
        L.append("          raison : %s" % x["raison"])
        L.append("          à faire : %s" % x["quoi_faire"])
    for x in r["lents"]:
        L.append("  lent    %s [%s] : import en cours depuis %s, sans message de l'application" % (x["nom"], x["app"], cl.duree_fr(x["age_s"])))
    return "\n".join(L)


def main(a):
    mode = a[0] if a else "--texte"
    if mode not in ("--texte", "--ligne", "--json") or len(a) > 1:
        print(__doc__.split("usage :")[1].split("Depuis un autre")[0], file=sys.stderr)
        return 2
    r = releve()
    print(json.dumps(r, ensure_ascii=False, indent=1) if mode == "--json" else r["ligne"] if mode == "--ligne" else texte(r))
    return 1 if r["erreurs"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
