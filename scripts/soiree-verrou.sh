#!/usr/bin/env bash
# Réserve Kodi pour une soirée de visionnage : pose KODI-VERROU à l'heure donnée, le rend après la fin des lectures.
# usage : soiree-verrou.sh [HH:MM]   (20:30 par défaut ; à lancer à la main ou par systemd-run, le processus tient toute la soirée)
# reprise-20261227 (lot kodi-verrous, MATRICE P2 « réservation de soirée retirée en silence après 2 h ») : le verrou était écrit SANS pid ;
#   scripts/verrous.py le déclare périmé après 2 h et kodi-biblio-file.py (chaque minute) le renommait en .perime-* au milieu de la soirée.
#   Désormais : « pid $$ » écrit dans le verrou (ce processus vit toute la soirée : verrou jamais périmé tant qu'il tourne, périmé dès qu'il
#   meurt) ; pose par création exclusive (noclobber, plus de course entre le test et l'écriture) ; verrou rendu à la sortie, SIGTERM compris,
#   seulement s'il est encore le nôtre ; identifiants Kodi passés à curl par l'entrée standard (plus en argument, visibles dans ps).
#   Inchangé : Kodi muet ou éteint compte comme « calme » (box éteinte = soirée finie ; le verrou ne doit pas bloquer la nuit).
# Fichier jusqu'ici hors dépôt (non suivi par git) : versé au dépôt avec ce correctif.
set -euo pipefail
DEBUT="${1:-20:30}"; V=${SOIREE_VERROU:-/srv/media-stack/KODI-VERROU}   # SOIREE_VERROU : essais seulement
[[ $DEBUT =~ ^[0-2][0-9]:[0-5][0-9]$ ]] || { echo "usage : $0 [HH:MM]" >&2; exit 2; }
set -a; . /srv/media-stack/secrets/apps.env; set +a
actif(){ printf 'user = "%s:%s"\n' "$KODI_WEB_USER" "$KODI_WEB_PASSWORD" | curl -s -m 8 -K - -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":0,"method":"Player.GetActivePlayers"}' http://10.0.0.20:8080/jsonrpc | grep -q playerid; }
PRIS=""
rendre(){ [[ -n $PRIS && $(head -n1 "$V" 2>/dev/null) == "$PRIS" ]] && rm -f "$V"; PRIS=""; }
trap rendre EXIT; trap 'exit 143' TERM; trap 'exit 130' INT
until [[ "$(date +%H:%M)" > "$DEBUT" || "$(date +%H:%M)" == "$DEBUT" ]]; do sleep 20; done
t="soiree-maison $(date -Is) pid $$ (visionnage : ne rien écrire sur Kodi)"
until ( set -o noclobber; printf '%s\n' "$t" > "$V" ) 2>/dev/null; do sleep 5; done
PRIS=$t
calme=0
while :; do sleep 60; h=$(date +%H%M)
  if actif; then calme=0; else calme=$((calme+1)); fi
  { [ "$h" -ge 2130 ] && [ $calme -ge 20 ]; } && break
  { [ "$h" -lt 1900 ] && [ "$h" -ge 30 ] && [ $calme -ge 5 ]; } && break
done
exit 0
