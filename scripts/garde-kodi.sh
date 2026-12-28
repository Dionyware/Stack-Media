#!/usr/bin/env bash
# garde-kodi.sh : gardes communes des outils shell qui DÉRANGENT la box (arrêt de Kodi, add-on relancé, skin rechargé, capture d'écran).
# reprise-20261227 : lot kodi-verrous (MATRICE-20261226, « Verrous Kodi » P1 kodi-trident / kodi-appliquer, P2 « Kodi muet = pas de lecture »,
#   P3 verrou pris par test puis écriture). À SOURCER (« . garde-kodi.sh ») ; ne fait rien à l'inclusion.
#
# Règles (jmorin) : KODI-VERROU et la lecture sont TOUJOURS respectés. Une box qui ne répond pas n'est PAS une box libre : état « inconnu » = occupé.
#   --forcer (humain au terminal seulement, jamais une unité systemd) ne passe outre QUE l'état inconnu ou des menus utilisés il y a moins
#   de 2 min ; jamais une lecture (pause comprise), jamais KODI-VERROU tenu par un autre, jamais la pause d'absence (config/BOX-ABSENTE).
#
# Fonctions :
#   gk_etat              -> « libre » | « lecture » | « inconnu » | « absente » sur la sortie (lecture seule, une requête)
#   gk_repos             -> code 0 si System.IdleTime(120) est vrai (personne n'a touché la télécommande depuis 2 min)
#   gk_forcer_permis     -> code 0 si --forcer vient d'un humain (entrée standard = terminal, hors unité systemd)
#   gk_exiger_libre F    -> refuse (code 75) sauf box libre et au repos ; F=1 : --forcer (voir plus haut)
#   gk_prendre_verrou PORTEUR [MOTIF] -> création EXCLUSIVE (noclobber) de KODI-VERROU, texte « PORTEUR <date> pid <pid> (MOTIF) » comme
#                          scripts/verrous.py l'attend (pid présent : un verrou d'un processus vivant n'est jamais déclaré périmé) ; code 1 si déjà pris
#   gk_rendre_verrou     -> retire KODI-VERROU seulement s'il est encore le nôtre (à mettre dans le trap EXIT)
#   gk_garder PORTEUR F [MOTIF] -> séquence complète : verrou libre ? box libre ? verrou pris, puis lecture revérifiée (code 75 sinon)
# Variables (essais seulement) : GARDE_KODI_VERROU (chemin du verrou), BOX_ABSENCE_INTERRUPTEUR (comme lib_commun), GARDE_KODI_RPC (commande
#   « CMD METHODE PARAMS_JSON » qui imprime la réponse JSON-RPC brute) ; sinon « kodi-rpc » s'il est dans le PATH (faux Kodi des essais), sinon
#   lib_commun.kodi_rpc (COREELEC_HOST puis repli, identifiants de apps.env jamais affichés, pause d'absence respectée). GARDE_KODI_HOTE : hôte imposé.
GK_PILE=/srv/media-stack
GK_VERROU=${GARDE_KODI_VERROU:-$GK_PILE/KODI-VERROU}
GK_ABSENTE=${BOX_ABSENCE_INTERRUPTEUR:-$GK_PILE/config/BOX-ABSENTE}
GK_PRIS=""
GK_REFUS=75     # EX_TEMPFAIL : « pas maintenant », à relancer plus tard

gk_rpc() {   # METHODE [PARAMS_JSON] -> réponse JSON-RPC brute ; code ≠ 0 si la box n'a pas répondu
  local m=$1 p=${2:-'{}'} c=${GARDE_KODI_RPC:-}
  [[ -z $c ]] && command -v kodi-rpc >/dev/null 2>&1 && c=kodi-rpc
  if [[ -n $c ]]; then timeout 25 "$c" "$m" "$p"; return; fi
  timeout 40 python3 -I - "$m" "$p" "${GARDE_KODI_HOTE:-}" "$GK_PILE/scripts" <<'PY'
import json, sys
sys.path.insert(0, sys.argv[4])
import lib_commun as lc
print(json.dumps(lc.kodi_rpc(sys.argv[1], json.loads(sys.argv[2]), timeout=10, hote=sys.argv[3] or None, brut=True)))
PY
}

gk_lire() {   # CHAMP < réponse -> « vide » | « non-vide » | « vrai » | « faux » | « ? » (réponse illisible ou erreur Kodi)
  python3 -I -c '
import json, sys
try:
    d = json.loads(sys.stdin.read())
except ValueError:
    print("?"); sys.exit()
r = d.get("result") if isinstance(d, dict) and "error" not in d else None
c = sys.argv[1]
if c == "lecteurs":
    print("vide" if r == [] else "non-vide" if isinstance(r, list) and r else "?")
else:
    v = r.get(c) if isinstance(r, dict) else None
    print("vrai" if v is True else "faux" if v is False else "?")' "$1"
}

gk_etat() {
  [[ -e $GK_ABSENTE ]] && { echo absente; return 0; }
  local r
  r=$(gk_rpc Player.GetActivePlayers '{}' 2>/dev/null) || { echo inconnu; return 0; }
  case $(gk_lire lecteurs <<<"$r") in vide) echo libre ;; non-vide) echo lecture ;; *) echo inconnu ;; esac
}

gk_repos() {
  local r
  r=$(gk_rpc XBMC.GetInfoBooleans '{"booleans":["System.IdleTime(120)"]}' 2>/dev/null) || return 1
  [[ $(gk_lire 'System.IdleTime(120)' <<<"$r") == vrai ]]
}

gk_forcer_permis() { [[ -t 0 && -z ${INVOCATION_ID:-} ]]; }

gk_refuser() { echo "REFUS : $*" >&2; exit "$GK_REFUS"; }

gk_exiger_libre() {   # $1 = 1 si --forcer
  local f=${1:-0} e
  if [[ $f == 1 ]] && ! gk_forcer_permis; then gk_refuser "--forcer est réservé à un humain au terminal (pas d'unité systemd, pas de tube)"; fi
  e=$(gk_etat)
  case $e in
    libre)
      if ! gk_repos; then
        [[ $f == 1 ]] || gk_refuser "box utilisée il y a moins de 2 min (ou Kodi ne répond plus) : rien n'est fait, réessayer plus tard"
        echo "ATTENTION : --forcer : box utilisée récemment ou muette, on continue (aucune lecture en cours)" >&2
      fi ;;
    lecture) gk_refuser "lecture en cours sur la box (pause comprise) : rien n'est fait (--forcer n'y change rien)" ;;
    absente) gk_refuser "box en pause d'absence (config/BOX-ABSENTE) : rien n'est envoyé" ;;
    *)
      [[ $f == 1 ]] || gk_refuser "Kodi ne répond pas : état de lecture inconnu, traité comme occupé (un humain devant la télé peut relancer avec --forcer)"
      echo "ATTENTION : --forcer : Kodi ne répond pas, on continue sur la parole de l'opérateur" >&2 ;;
  esac
}

gk_prendre_verrou() {   # PORTEUR [MOTIF]
  local t
  t="$1 $(date -Is) pid $$${2:+ ($2)}"
  if ( set -o noclobber; printf '%s\n' "$t" > "$GK_VERROU" ) 2>/dev/null; then GK_PRIS=$t; return 0; fi
  return 1
}

gk_rendre_verrou() {
  [[ -n $GK_PRIS ]] || return 0
  [[ $(head -n1 "$GK_VERROU" 2>/dev/null) == "$GK_PRIS" ]] && rm -f "$GK_VERROU"
  GK_PRIS=""
  return 0
}

gk_garder() {   # PORTEUR FORCER [MOTIF]
  [[ -e $GK_VERROU ]] && gk_refuser "KODI-VERROU déjà pris : $(head -c 120 "$GK_VERROU" 2>/dev/null) (attendre qu'il soit rendu)"
  gk_exiger_libre "${2:-0}"
  gk_prendre_verrou "$1" "${3:-}" || gk_refuser "KODI-VERROU pris entre-temps : $(head -c 120 "$GK_VERROU" 2>/dev/null)"
  if [[ $(gk_etat) == lecture ]]; then gk_rendre_verrou; gk_refuser "lecture démarrée pendant la prise du verrou : rien n'est fait"; fi
  echo "garde : box libre, KODI-VERROU pris ($GK_PRIS)"
}
