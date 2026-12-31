#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""corbeille_delai.py : délai de purge de la corbeille de Radarr et de Sonarr, LU et non plus écrit en dur (corbeille-delai-lu-20261229).

Le délai (recycleBinCleanupDays) a changé trois fois en une semaine (30 -> 14 le 25/12, 14 -> 7 le 26/12, 7 -> 14 le 29/12) : chaque
script qui le recopiait donnait des prévisions d'espace fausses après le changement. Une seule fonction, delais(), pour tous :

  1. lecture de l'API de chaque application, SÉPARÉMENT (GET /config/mediamanagement : recycleBinCleanupDays ; GET /system/task :
     prochain passage de la tâche CleanUpRecycleBin). Clé lue dans secrets/apps.env par lib_commun.env, jamais affichée ni écrite ;
  2. cache court : une valeur lue depuis moins de CACHE_S secondes dans le fichier d'état est reprise sans rappeler l'API ;
  3. repli si l'API est muette (application arrêtée, tâche sans réseau, secrets hors de portée) : dernière valeur connue du fichier
     d'état (source « etat », avec sa date de lecture), sinon DEFAUT_JOURS (source « defaut », « valeur supposée » dans les sorties).

0 jour = purge automatique coupée dans l'application : rien n'est rendu (echeance -> None).
Le fichier d'état est hors dépôt (/var/lib/media-fonctions/corbeille-delai.json, CORBEILLE_DELAI_ETAT pour les essais) ; il n'est écrit
que si l'appelant le demande (ecrire=True, mode --appliquer) et un échec d'écriture est ignoré (tâche en lecture seule).
Aucune écriture dans Radarr ni Sonarr : GET seulement.

Essais : scripts/tests/corbeille-delai-test.py. Variables d'essai : CORBEILLE_DELAI_ETAT, CORBEILLE_DELAI_SANS_API=1 (API jamais appelée),
CORBEILLE_DELAI_RADARR_URL, CORBEILLE_DELAI_SONARR_URL.

usage : corbeille_delai.py --lire      (lecture seule : montre ce qui est lu et d'où ; n'écrit rien)
"""
import datetime, json, os, sys, time, urllib.request

sys.dont_write_bytecode = True

DEFAUT_JOURS = 7             # seulement si ni l'API ni le fichier d'état ne répondent : toujours dit « valeur supposée »
CACHE_S = 600                # une lecture de moins de 10 minutes est reprise telle quelle
DELAI_API_S = 4
ETAT_DEFAUT = "/var/lib/media-fonctions/corbeille-delai.json"
APPS = {"radarr": {"nom": "Radarr", "quoi": "films", "url": "http://127.0.0.1:7878/api/v3", "cle": "RADARR_API_KEY"},
        "sonarr": {"nom": "Sonarr", "quoi": "séries", "url": "http://127.0.0.1:8989/api/v3", "cle": "SONARR_API_KEY"}}


def chemin_etat():
    return os.environ.get("CORBEILLE_DELAI_ETAT") or ETAT_DEFAUT


def _iso_vers_ts(s):
    try:
        d = datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=datetime.timezone.utc)
        return int(d.timestamp())
    except (TypeError, ValueError):
        return None


def _get(app, chemin):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import lib_commun as lc
    cle = lc.env(APPS[app]["cle"], fichiers=("apps.env",))
    if not cle:
        raise OSError("clé illisible")
    base = os.environ.get("CORBEILLE_DELAI_%s_URL" % app.upper()) or APPS[app]["url"]
    r = urllib.request.Request(base.rstrip("/") + chemin, headers={"X-Api-Key": cle, "Accept": "application/json"})
    with urllib.request.urlopen(r, timeout=DELAI_API_S) as f:
        return json.load(f)


def lire_api(app, get=None):
    """-> {"jours": int >= 0, "prochain": epoch ou None, "intervalle_s": int ou None}. Lève si le délai est illisible.
    get(app, chemin) -> JSON : pour les essais."""
    get = get or _get
    mm = get(app, "/config/mediamanagement") or {}
    j = mm.get("recycleBinCleanupDays")
    if isinstance(j, bool) or not isinstance(j, int) or j < 0:
        raise ValueError("recycleBinCleanupDays illisible")
    res = {"jours": j, "prochain": None, "intervalle_s": None}
    try:                                            # le passage de la tâche affine l'échéancier ; son absence ne retire pas le délai
        for x in get(app, "/system/task") or []:
            if x.get("taskName") == "CleanUpRecycleBin":
                res["prochain"] = _iso_vers_ts(x.get("nextExecution"))
                res["intervalle_s"] = int(x.get("interval") or 1440) * 60
    except Exception:
        pass
    return res


def _lire_etat(chemin):
    try:
        with open(chemin, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    for app in APPS:
        x = (d.get("apps") or {}).get(app) if isinstance(d, dict) else None
        if isinstance(x, dict) and isinstance(x.get("jours"), int) and not isinstance(x.get("jours"), bool) and x["jours"] >= 0 \
                and isinstance(x.get("lu"), (int, float)):
            out[app] = x
    return out


def _ecrire_etat(chemin, apps):
    try:
        os.makedirs(os.path.dirname(chemin) or ".", exist_ok=True)
        tmp = "%s.tmp-%d" % (chemin, os.getpid())
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"_lisezmoi": "Dernier délai de purge lu dans Radarr et Sonarr (scripts/corbeille_delai.py). Repli quand l'API est muette. "
                                    "Peut être supprimé : il est réécrit à la lecture suivante.", "apps": apps}, f, ensure_ascii=False, indent=1)
        os.chmod(tmp, 0o644)
        os.replace(tmp, chemin)
        return True
    except OSError:
        try:
            os.unlink(tmp)
        except (OSError, NameError):
            pass
        return False


def delais(maintenant=None, lire=None, ecrire=False, etat=None, cache_s=CACHE_S):
    """-> {"radarr": {...}, "sonarr": {...}}, chacun {"jours", "source" (api | etat | defaut), "supposee" (bool), "lu" (epoch ou None),
    "prochain", "intervalle_s", "depuis" (epoch du dernier changement constaté, ou None)}. Ne lève jamais.
    lire(app) -> comme lire_api (essais) ; ecrire=True : garde ce qui vient d'être lu dans le fichier d'état."""
    t = int(maintenant if maintenant is not None else time.time())
    chemin = etat or chemin_etat()
    connu = _lire_etat(chemin)
    sans_api = lire is None and bool(os.environ.get("CORBEILLE_DELAI_SANS_API"))
    out, neuf = {}, False
    for app in APPS:
        c = connu.get(app)
        if c and lire is None and 0 <= t - c["lu"] < cache_s:
            out[app] = dict(c, source="api", supposee=False, cache=True)
            continue
        try:
            if sans_api:
                raise OSError("API coupée (essais)")
            r = (lire or lire_api)(app)
            j = r["jours"]
            if isinstance(j, bool) or not isinstance(j, int) or j < 0:
                raise ValueError("délai illisible")
            depuis = (c.get("depuis") if c["jours"] == j else t) if c else None
            out[app] = {"jours": j, "lu": t, "prochain": r.get("prochain"), "intervalle_s": r.get("intervalle_s"), "depuis": depuis,
                        "source": "api", "supposee": False}
            neuf = True
        except Exception:
            if c:
                out[app] = dict(c, source="etat", supposee=False)
            else:
                out[app] = {"jours": DEFAUT_JOURS, "lu": None, "prochain": None, "intervalle_s": None, "depuis": None,
                            "source": "defaut", "supposee": True}
    if ecrire and neuf:
        garde = {a: {k: d.get(k) for k in ("jours", "lu", "prochain", "intervalle_s", "depuis")} for a, d in out.items() if d["source"] != "defaut"}
        _ecrire_etat(chemin, garde)
    return out


def dernier_connu(app, etat=None):
    """Dernier délai lu pour cette application d'après le fichier d'état (jours), ou None. Aucun appel à l'API."""
    c = _lire_etat(etat or chemin_etat()).get(app)
    return c["jours"] if c else None


def mention(d):
    """« valeur supposée », « dernière valeur connue, lue le 29/12 à 06:35 » ou "" (lue à l'instant)."""
    if d.get("source") == "defaut":
        return "valeur supposée"
    if d.get("source") == "etat":
        return "dernière valeur connue, lue le %s" % time.strftime("%d/%m à %H:%M", time.localtime(d["lu"]))
    return ""


def jours_texte(j):
    return "jamais vidée" if not j else "%d jour%s" % (j, "s" if j > 1 else "")


def duree_texte(dl):
    """« 14 jours » si les deux applications ont le même délai, sinon « 14 jours pour les films, 7 jours pour les séries ».
    Sans nom d'application : affichable dans la page."""
    js = {a: dl[a]["jours"] for a in APPS}
    if len(set(js.values())) == 1:
        return jours_texte(js["radarr"])
    return ", ".join("%s pour les %s" % (jours_texte(js[a]), APPS[a]["quoi"]) for a in APPS)


def mention_texte(dl, noms=False):
    """Mentions des deux applications réunies ("" si tout vient d'être lu). noms=True : avec « Radarr », « Sonarr » (sorties techniques)."""
    ms = {a: mention(dl[a]) for a in APPS}
    if not any(ms.values()):
        return ""
    if len(set(ms.values())) == 1:
        return ms["radarr"]
    return " ; ".join("%s : %s" % (APPS[a]["nom"] if noms else APPS[a]["quoi"], ms[a]) for a in APPS if ms[a])


def jours_prudents(dl):
    """Délai à retenir pour ce qui n'est pas encore en corbeille (on ne sait pas quelle application le recevra) : le plus long des deux,
    la place est rendue au plus tard. None si une des deux ne vide jamais sa corbeille."""
    js = [dl[a]["jours"] for a in APPS]
    return None if 0 in js else max(js)


def echeance(mtime, d, maintenant=None):
    """Jour (datetime.date) où un fichier entré en corbeille à `mtime` sera supprimé, ou None si la corbeille n'est jamais vidée.
    Passage de la tâche connu : premier passage à venir où le fichier a au moins `jours` jours (un fichier entré après l'heure du
    passage part le lendemain du jour « entrée + délai »). Passage inconnu : jour d'entrée + délai, jamais avant aujourd'hui."""
    t = int(maintenant if maintenant is not None else time.time())
    j = d.get("jours")
    if not j:
        return None
    du = mtime + j * 86400
    p, pas = d.get("prochain"), d.get("intervalle_s") or 86400
    if not p or pas <= 0:
        return max(datetime.date.fromtimestamp(mtime) + datetime.timedelta(days=j), datetime.date.fromtimestamp(t))
    if p <= t:
        p += ((t - p) // pas + 1) * pas
    if du > p:
        p += -((p - du) // pas) * pas
    return datetime.date.fromtimestamp(p)


def echeancier(entrees, dl, maintenant=None):
    """entrees : itérable de (app, mtime, valeur) -> ({jour: {app: somme}}, {app: somme jamais rendue}). La valeur est dans l'unité de
    l'appelant (octets, Go). Une application inconnue de dl (autre dossier de la corbeille) est comptée « jamais rendue »."""
    par_jour, jamais = {}, {}
    for app, mtime, v in entrees:
        d = echeance(mtime, dl[app], maintenant) if app in dl else None
        if d is None:
            jamais[app] = jamais.get(app, 0) + v
        else:
            par_jour.setdefault(d, {})
            par_jour[d][app] = par_jour[d].get(app, 0) + v
    return par_jour, jamais


def passage_texte(dl):
    """« 17:37 » si les deux tâches passent à la même minute, « 17:37 (films), 17:40 (séries) » sinon, "" si inconnu."""
    hs = {a: time.strftime("%H:%M", time.localtime(dl[a]["prochain"])) for a in APPS if dl[a].get("prochain") and dl[a].get("jours")}
    if not hs:
        return ""
    if len(set(hs.values())) == 1 and len(hs) == len(APPS):
        return next(iter(hs.values()))
    return ", ".join("%s (%s)" % (h, APPS[a]["quoi"]) for a, h in hs.items())


def main(a):
    if a != ["--lire"]:
        print("usage : corbeille_delai.py --lire", file=sys.stderr)
        return 2
    dl = delais()
    for app in APPS:
        d = dl[app]
        print("%s : %s%s%s" % (APPS[app]["nom"], jours_texte(d["jours"]), " (%s)" % mention(d) if mention(d) else " (lu dans l'application)",
                               " ; prochain passage de la purge : %s" % time.strftime("%d/%m %H:%M", time.localtime(d["prochain"])) if d.get("prochain") else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
