#!/usr/bin/env python3
"""pertinence-recherche-test.py (pertinence-20261228) : ce que rend la barre de recherche, de la phrase au premier résultat. Hors ligne, sans modèle.

96 demandes variées (pertinence-recherche-20261228.json) : 48 de travail ; 24 gardées de côté pendant la première série de corrections, puis
corrigées ; 24 de contrôle, jamais utilisées pour corriger. Différence avec les bancs de criteres.py : le jugement suit la page. Une phrase dont un seul mot n'est pas compris part en
recherche par titre (portail.chercher_phrase) : elle est comptée fausse, même si ses critères étaient bons. Les titres (fautes, noms
anglais, suites numérotées) passent par la vraie correction et les vrais alias de portail.py.
Toujours l'extrait versionné du catalogue (donnees/catalogue) : le score ne dépend ni de la médiathèque du jour ni d'un service, une
baisse vient donc du code. Seuils : planchers de non-régression, l'essai échoue en dessous.
Option : --detail."""
import json, os, sys, types

os.environ["ESSAIS_DONNEES_ESSAI"] = "1"
ICI = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(ICI, "..", "..", "config", "demandes", "app")
sys.dont_write_bytecode = True
sys.path[:0] = [ICI, APP]
import criteres as C
import donnees_essai as DE
import portail

SEUIL_TRAVAIL, SEUIL_RESERVE, SEUIL_CONTROLE = 47, 20, 17      # mesurés le 28/12/2026 (avant les corrections : 29, 15 et 13)
MAINTENANT = 1798434000            # 28/12/2026 : « récent » ne dépend pas du jour de l'essai
DEF = C.defaut()
# titres d'origine (publics) que la station lit dans Radarr ; l'extrait ne les porte pas
ORIGINAUX = {"zootopie": "Zootopia", "dune : deuxieme partie": "Dune: Part Two", "le seigneur des anneaux : la communaute de l anneau": "The Lord of the Rings: The Fellowship of the Ring",
             "le seigneur des anneaux : les deux tours": "The Lord of the Rings: The Two Towers", "le seigneur des anneaux : le retour du roi": "The Lord of the Rings: The Return of the King"}


def preparer():
    f, _ = DE.catalogue_criteres()
    cat = json.load(open(f, encoding="utf-8"))
    noms, alias, titres, mots = {}, {}, {}, {}
    for it in cat["items"]:
        k = (it["type"], int(it["cle"].rsplit("-", 1)[1])) if it["cle"].rsplit("-", 1)[1].isdigit() else None
        if not k or it["ou"] == "arte":
            continue
        noms[k] = (it["titre"], it["annee"])
        for t in (it["titre"], ORIGINAUX.get(C.norm(it["titre"]))):
            if t:
                alias.setdefault(portail.norm(t), []).append(k)
                titres.setdefault(portail.norm(t), t)
    for n in titres:
        for m in n.split():
            if len(m) >= 3:
                mots[m] = mots.get(m, 0) + 1
    portail.alias_titres = lambda: {"alias": alias, "noms": noms}
    portail.vocabulaire = lambda: {"titres": titres, "mots": mots}
    portail._poster_tmdb = lambda g, t: ""
    portail._decorer = lambda items, profil: {"items": items}
    sys.modules["assistant"] = types.SimpleNamespace(CRIT=C, catalogue_criteres=lambda: cat, _adultes=lambda c: ["parent"], _fiche_gouts=lambda p: None)
    return cat, noms


def page(phrase, cat, noms):
    """-> (r du moteur, servie par les critères ?, [(titre, année)] rendus d'abord), dans l'ordre de portail._chercher."""
    r = C.chercher(phrase, cat["items"], cat["lexique"], "parent", ["parent"], MAINTENANT)
    c = r["criteres"]
    if not (r["repli_titre"] or r["non_compris"] or not r["compris"] or c["action"] != "aucune" or c["intention"] != "recherche"):
        return r, True, [(i["titre"], i["annee"]) for i in r["items"]]
    phrase = portail.sans_edition(phrase)
    ex, de = portail.par_alias(phrase)
    L = [(x["titre"], x["annee"]) for x in ex + de]
    if not L:
        k = portail.correction(phrase)
        if k:
            n = portail.norm(k)
            L = sorted((v for v in noms.values() if n in portail.norm(v[0])), key=lambda v: (portail.norm(v[0]) != n, v[1] or 0))
    return r, False, L


def egal(x, v, champ=""):
    if isinstance(v, dict) and "entre" in v:
        return isinstance(x, (int, float)) and v["entre"][0] <= x <= v["entre"][1]
    if isinstance(v, dict) and "contient" in v:
        return set(v["contient"]) <= set(x)
    if champ == "personnes":
        return len(x) == len(v) and all(any(C.norm(f) in C.norm(p) for p in x) for f in v)
    return sorted(x) == sorted(v) if isinstance(v, list) else x == v


def plat(s):
    return " ".join(C.norm(s).replace(":", " ").split())          # « Mission : Impossible » vaut « mission impossible »


def juger(att, r, servie, rendus):
    c = r["criteres"]
    if "_titre" in att:
        if not rendus:
            return ["aucun résultat pour ce titre"]
        t, a = rendus[0]
        return [] if att["_titre"] in plat(t) and att.get("_annee", a) == a else ["premier résultat : %s (%s)" % (t, a)]
    pb = []
    vus = set(att.get("_libre", [])) | {"vu_qui"}

    def bloc(a):
        vus.update(k for k in a if not k.startswith("_"))
        return ["%s = %r" % (k, c[k]) for k, v in a.items() if not k.startswith("_") and not egal(c.get(k, []), v, k)]
    pb += bloc(att)
    if "_un_de" in att:
        e = [bloc(a) for a in att["_un_de"]]
        if all(e):
            pb.append("aucune variante")
    if c["intention"] != "ce_soir" and not servie and "_porte" not in att:
        pb.append("part en recherche par titre (pas compris : %s)" % ", ".join(r["non_compris"]))
    if "_porte" in att and not C.norm(att["_porte"]) in C.norm(" ".join(r["non_compris"] + [x["libelle"] for x in r["compris"]])):
        pb.append("« %s » avalé en silence" % att["_porte"])
    for k, d in DEF.items():
        if k not in vus and c[k] != d and not (k == "sorte" and c["type"] != "tous") and not (k == "type" and "sorte" in att):
            pb.append("%s inventé : %r" % (k, c[k]))
    return pb


LOTS = ("travail", "réserve", "contrôle")


def main(a):
    banc = json.load(open(os.path.join(ICI, "pertinence-recherche-20261228.json"), encoding="utf-8"))["phrases"]
    cat, noms = preparer()
    res, vides = {k: [0, 0] for k in LOTS}, {k: 0 for k in LOTS}
    for p in banc:
        lot = "contrôle" if p.get("controle") else "réserve" if p["reserve"] else "travail"
        r, servie, rendus = page(p["phrase"], cat, noms)
        pb = juger(p["attendu"], r, servie, rendus)
        res[lot][0] += not pb
        vides[lot] += not servie and not rendus and not (portail.chercher_phrase(p["phrase"], "parent", partiel=True) or {}).get("items")
        res[lot][1] += 1
        if pb and lot != "contrôle":
            print("échec   %2d « %s » : %s" % (p["n"], p["phrase"], " ; ".join(pb)[:220]))
        elif pb and "--detail-controle" in a:
            print("CONTRÔLE %2d « %s » : %s" % (p["n"], p["phrase"], " ; ".join(pb)[:220]))
    t, s, q = (res[k] for k in LOTS)
    print("banc pertinence (extrait versionné) : travail %d/%d ; gardées de côté %d/%d ; contrôle %d/%d ; demandes sans aucune réponse %d, %d et %d" % (*t, *s, *q, *vides.values()))
    part = lambda q: portail.chercher_phrase(q, "parent", partiel=True)
    x = part("un film de guerre intimiste") or {}
    y = C.filtrer(dict(DEF, type="movie"), cat["items"], "parent", ["parent"], cat["lexique"], n_max=9999)["items"]
    rangs = [bool(i["vu"].get("parent")) for i in y if i["ou"] == "mediatheque"]
    ident = [open(os.path.join(d, "criteres.py"), encoding="utf-8").read() for d in (APP, os.path.join(ICI, "..", "intelligence"))]
    ko, n = 0, 0
    for nom, cond in (("demande comprise en partie : servie, et le mot laissé de côté est dit", x.get("items") and x["non_compris"] == ["intimiste"]),
                      ("« version longue » retiré du titre cherché", portail.sans_edition("Dune version longue") == "Dune" and portail.sans_edition("Version originale") == "Version originale"),
                      ("un titre inconnu qui contient un genre n'est pas pris pour une demande", part("la guerre des tuques") is None),
                      ("« un film » suivi d'un mot inconnu seul : recherche par titre", part("un film zorglub") is None),
                      ("titre connu tapé en entier : jamais des critères", all(C.comprendre(t, cat["lexique"], MAINTENANT)["repli_titre"]
                                                                               for t in ("Mission : Impossible", "Le Seigneur des anneaux : Les Deux Tours") if C.norm(t) in cat["lexique"]["titres"])),
                      ("déjà vus après les autres", rangs and rangs == sorted(rangs) and any(rangs)),
                      ("criteres.py : deux exemplaires identiques", ident[0] == ident[1]),
                      ("aucune demande de travail sans réponse", not vides["travail"]),
                      ("96 demandes : 48 de travail, 24 gardées de côté, 24 de contrôle", (t[1], s[1], q[1]) == (48, 24, 24)), ("travail >= %d/48" % SEUIL_TRAVAIL, t[0] >= SEUIL_TRAVAIL),
                      ("gardées de côté >= %d/24" % SEUIL_RESERVE, s[0] >= SEUIL_RESERVE), ("contrôle >= %d/24" % SEUIL_CONTROLE, q[0] >= SEUIL_CONTROLE)):
        print(("ok    " if cond else "ÉCHEC ") + nom)
        ko, n = ko + (not cond), n + 1
    print("%d vérification(s), %d échec(s)" % (n, ko))
    return 1 if ko else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
