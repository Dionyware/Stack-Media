#!/usr/bin/env python3
"""correctif soir-dimanche-tmdb (28/12) : « Pas prêt pour ce soir » SONNE sur le téléphone le soir même pendant la semaine d'essai
(décision de jmorin du 28/12 : « mets tout en place »), une seule fois, jamais à partir de 22:00, jamais au profil Enfants.
Les autres messages et l'heure du résumé du matin ne changent pas. Hors ligne : données fabriquées, dossiers temporaires,
faux service de notification en mémoire, aucun réseau, aucun abonnement réel."""
import json, os, sys, tempfile, time

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.dirname(os.path.dirname(ICI))
sys.dont_write_bytecode = True
T = tempfile.mkdtemp(prefix="pas-pret-soir-")
os.environ.update(INTEL_SORTIE=os.path.join(T, "sortie"), INTEL_ETAT=os.path.join(T, "etat"), INTEL_SANS_CHOWN="1",
                  NOTIFS_NTFY_CACHE=os.path.join(T, "cache.db"))
sys.path.insert(0, os.path.join(PILE, "scripts/intelligence"))
sys.path.insert(0, os.path.join(PILE, "scripts/push"))
import notifications as N
import push_lib as P

OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:300]) if not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


def h(j, hh, mm=0):
    return int(time.mktime((2026, 12, j, hh, mm, 0, 0, 0, -1)))


PROFILS = [{"id": "parent"}, {"id": "camille"}, {"id": "enfants", "enfant": True}]
PRET = {"titres": {"film-11": {"pret": False, "controles": [{"quoi": "sous_titres", "ok": False}]}}}
REPRISES = {"profils": {"parent": [{"type": "reprendre", "genre": "movie", "tmdb": 11, "titre": "Film X"}],
                        "enfants": [{"type": "reprendre", "genre": "movie", "tmdb": 11, "titre": "Film X"}]}}


def soir(maintenant, etat=None):
    return N.soirs_pas_pret(etat or {}, PROFILS, REPRISES, {}, PRET, maintenant)


def calcul(maintenant, pp, prefs=None, deja=None):
    return N.calculer(PROFILS, {}, {}, {}, [], [], prefs or {}, maintenant, deja_annonces=deja, pas_pret=pp)


def pp_de(journal):
    return [x for x in journal["elements"] if x["type"] == "pas_pret"]


print("== centre de notifications (scripts/intelligence/notifications.py)")
etat, pp = soir(h(28, 18, 37))
verifier("profil Enfants : aucun « pas prêt » calculé", "enfants" not in pp and "enfants" not in etat["profils"], pp.keys())
verifier("parent : un « pas prêt », semaine d'essai", len(pp.get("parent") or []) == 1 and pp["parent"][0]["essai"] is True, pp)
J, E = calcul(h(28, 18, 37), pp)
x = pp_de(J["parent"])[0]
verifier("essai, 18:37 : sonne le soir même (envoi « immediat »)", x["sonnerait"] is True and x["envoi"] == "immediat", x)
verifier("essai, 18:37 : dans a-envoyer de parent", [e["type"] for e in E["parent"]["elements"]] == ["pas_pret"], E["parent"])
verifier("essai : rien pour le profil Enfants", E["enfants"]["elements"] == [] and pp_de(J["enfants"]) == [], E["enfants"])
J2, E2 = calcul(h(28, 18, 52), pp, deja={"parent": [x["id"]]})
verifier("une seule fois : déjà annoncé au passage de 18:52, plus dans a-envoyer", E2["parent"]["elements"] == [], E2["parent"])
J3, E3 = calcul(h(28, 21, 52), pp)
verifier("essai, 21:52 : sonne encore (avant 22:00)", pp_de(J3["parent"])[0]["envoi"] == "immediat")
J4, E4 = calcul(h(28, 22, 7), pp)
x4 = pp_de(J4["parent"])[0]
verifier("essai, 22:07 : ne sonne plus, cloche seulement (envoi « aucun », jamais au résumé du lendemain)", x4["sonnerait"] is False and x4["envoi"] == "aucun" and E4["parent"]["elements"] == [], x4)
etat_t, pp_t = soir(h(28, 22, 15))
xt = pp_de(calcul(h(28, 22, 15), pp_t)[0]["parent"])[0]
verifier("calcul tardif (station arrêtée, premier calcul à 22:15) : ne sonne pas", xt["envoi"] == "aucun", xt)
J5, _ = calcul(h(29, 12), pp)
verifier("lendemain midi : ne sonne pas", pp_de(J5["parent"])[0]["envoi"] == "aucun")
Jc, _ = calcul(h(28, 18, 37), pp, prefs={"parent": {"calme": {"debut": "18:00", "fin": "07:30"}}})
verifier("heures calmes du profil respectées : ne sonne pas", pp_de(Jc["parent"])[0]["envoi"] != "immediat")
Jm, Em = calcul(h(28, 18, 37), pp, prefs={"parent": {"types": {"pas_pret": False}}})
verifier("type « pas prêt » masqué par le profil : rien", pp_de(Jm["parent"])[0]["envoi"] == "aucun" and Em["parent"]["elements"] == [])
pp_fin = {"parent": [dict(pp["parent"][0], essai=False)]}
xf = pp_de(calcul(h(28, 18, 37), pp_fin)[0]["parent"])[0]
verifier("après la semaine d'essai : réglage du profil (défaut : au résumé, inchangé)", xf["envoi"] == "resume" and xf["sonnerait"] is False, xf)
xs = pp_de(calcul(h(28, 18, 37), pp_fin, prefs={"parent": {"sonner": {"pas_pret": True}}})[0]["parent"])[0]
verifier("après la semaine d'essai, « Sonne » choisi : sonne", xs["envoi"] == "immediat")
verifier("heure du résumé du matin inchangée (07:30)", N.PREF_DEFAUT["resume"]["heure"] == "07:30" and P.PREFS_DEFAUT["resume"]["heure"] == "07:30")
verifier("réglages par défaut « sonner » inchangés", N.PREF_DEFAUT["sonner"] == P.PREFS_DEFAUT["sonner"] and N.PREF_DEFAUT["sonner"]["pas_pret"] is False)

print("== envoi (scripts/push/push_lib.py)")
prefs = P.preferences("parent", "/nonexistent")
el = {"id": "pp1", "type": "pas_pret", "titre": "Pas prêt pour ce soir", "phrase": "Pour ce soir : Film X n'a pas encore ses sous-titres français.",
      "cle": "pas-pret-2026-12-28", "quand": h(28, 18, 37), "envoi": "immediat", "lien": "#fiche/movie/11"}
verifier("décision 18:38 : pousser", P.decider(el, prefs, h(28, 18, 38)) == "pousser")
verifier("décision 21:59 : pousser", P.decider(el, prefs, h(28, 21, 59)) == "pousser")
verifier("décision 22:00 : rien (trop tard pour ce soir)", P.decider(el, prefs, h(28, 22, 0)) == "rien")
verifier("décision le lendemain 18:40 : rien", P.decider(el, prefs, h(29, 18, 40)) == "rien")
ep = {"depuis": h(27, 12), "dernier_resume": h(28, 7, 30)}
J = {"elements": [el]}
s = P.trier("parent", J, prefs, ep, h(28, 18, 38))
m = P.composer("parent", prefs, ep, h(28, 18, 38))
verifier("passe de 18:38 : un message seul « pas prêt »", len(m) == 1 and m[0]["type"] == "pas_pret" and m[0]["titre"] == "Pas prêt pour ce soir", m)
P.trier("parent", J, prefs, ep, h(28, 18, 40))
m2 = P.composer("parent", prefs, ep, h(28, 18, 40))
verifier("passe suivante : rien de plus (une seule fois)", m2 == [], m2)
ep = {"depuis": h(27, 12), "dernier_resume": h(28, 7, 30), "dernier_envoi": h(28, 21, 58), "attente": [dict(el)]}
m3 = P.composer("parent", prefs, ep, h(28, 22, 1))
verifier("en file à 21:58 (intervalle de 5 min), passe de 22:01 : retiré, ni poussé ni mis au résumé", m3 == [] and ep["attente"] == [] and not ep.get("resume"), (m3, ep))
m4 = P.composer("parent", prefs, ep, h(29, 7, 30))
verifier("résumé du lendemain 07:30 : rien sur « ce soir »", all("ce soir" not in (x.get("phrase") or "").lower() for x in m4), m4)
epi = {"id": "e1", "type": "episode", "titre": "Nouvel épisode", "phrase": "Y : S1 · É2", "quand": h(28, 22, 30)}
verifier("autre type inchangé : un nouvel épisode à 22:30 sonne toujours", P.decider(epi, prefs, h(28, 22, 31)) == "pousser")
verifier("autre type inchangé : une montée attend le résumé", P.decider(dict(epi, type="montee"), prefs, h(28, 18, 40)) == "resume")
ok_enf, raison = P.abonnement_valide({"profil": "enfants"}, {"enfants": {"enfant": True}})
verifier("profil Enfants : abonnement refusé (aucune notification)", ok_enf is False and "enfant" in raison, raison)

print("\n%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
