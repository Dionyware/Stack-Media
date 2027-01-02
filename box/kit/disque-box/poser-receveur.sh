#!/usr/bin/env bash
# Pose receveur.py (« Copier sur la box ») dans /storage/.config/disque-box. Un seul fichier ; aucun service, rien n'est lancé, aucun disque n'est touché.
#   --simuler    lecture seule : ce qui changerait, et si le service des disques (noms et copies) est en place
#   --appliquer  verrou KODI-VERROU, copie de l'ancien (receveur.py.avant), dépôt, essai de compilation par le Python de la box, relecture
#   --verifier   lecture seule : code 0 si le fichier de la box est celui du kit
#   --retour     remet receveur.py.avant, ou retire le fichier s'il n'y en avait pas (les disques et leur .station ne sont pas touchés)
set -euo pipefail
MODE=${1:-}; [[ $# == 1 && $MODE =~ ^--(simuler|appliquer|verifier|retour)$ ]] || { echo "usage : $0 --simuler|--appliquer|--verifier|--retour" >&2; exit 2; }
KIT=$(cd "$(dirname "$0")" && pwd); PILE=${DBR_PILE:-/srv/media-stack}; VERROU=$PILE/KODI-VERROU
C=${DBR_BANC:-}/storage/.config; D=$C/disque-box; F=$D/receveur.py; RUN=${DBR_BANC:-}/run/disque-box
umask 077
T=$(mktemp -d /dev/shm/receveur.XXXX); POSSEDE=0
liberer() { if [[ $POSSEDE == 1 ]]; then rm -f "$VERROU"; fi; rm -rf "$T"; }
trap liberer EXIT
if [[ -n ${DBR_BANC:-} ]]; then          # essais hors box : mêmes commandes, dossier local
  rssh() { sh -c "$*"; }
else
  H=$(grep -m1 '^COREELEC_HOST=' "$PILE/secrets/media.env" | cut -d= -f2-)
  grep -m1 '^COREELEC_PASSWORD=' "$PILE/secrets/media.env" | cut -d= -f2- | tr -d '\n' > "$T/p"
  printf '#!/bin/sh\ncat %s/p\n' "$T" > "$T/a"; chmod 700 "$T/a"
  rssh() { SSH_ASKPASS=$T/a SSH_ASKPASS_REQUIRE=force ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$PILE/config/kodi-ssh/known_hosts" -o PubkeyAuthentication=no -o NumberOfPasswordPrompts=1 -o LogLevel=ERROR root@"$H" "$@"; }
  rssh 'grep -q "^ID=\"coreelec\"" /etc/os-release' || { echo "ce n'est pas la box CoreELEC : arrêt" >&2; exit 1; }
fi
prendre() {
  local fin=$((SECONDS+300))
  until ( set -o noclobber; echo "receveur $(date +%Y-%m-%dT%H:%M:%S)" > "$VERROU" ) 2>/dev/null; do
    (( SECONDS < fin )) || { echo "KODI-VERROU toujours pris après 5 min : arrêt, rien n'est fait" >&2; exit 1; }
    sleep 5
  done; POSSEDE=1
}
libre() {                                # une copie en cours garde l'ancien programme en mémoire : ne pas en changer dessous
  rssh "python3 -I -c 'import fcntl,sys
try: f=open(sys.argv[1])
except OSError: sys.exit(0)
try: fcntl.flock(f,fcntl.LOCK_SH|fcntl.LOCK_NB)
except OSError: sys.exit(1)' $RUN/verrou" || { echo "une copie est en cours sur la box : arrêt, rien n'est fait" >&2; exit 1; }
}
voulu=$(sha256sum "$KIT/receveur.py" | cut -d' ' -f1)
actuel=$(rssh "sha256sum $F 2>/dev/null || true" | cut -d' ' -f1)
if rssh "grep -Eq '^PROTECTION_NOMS = [1-9]' $C/usb-bibliotheque/usb-bibliotheque.py && grep -Eq '^COPIES_BOX = [1-9]' $C/usb-bibliotheque/usb-bibliotheque.py && [ -f $C/usb-bibliotheque/etiquette.py ]"; then kit=oui; else kit=non; fi
echo "receveur.py : $(if [[ -z $actuel ]]; then echo absent; elif [[ $actuel == "$voulu" ]]; then echo "déjà posé"; else echo "autre version"; fi) ; service des disques (noms et copies) : $kit"
case $MODE in
--simuler) if [[ $kit == oui ]]; then echo "prêt : --appliquer déposerait $F"; else echo "à poser d'abord : usb-bibliotheque/poser-disque-neuf.sh (noms de disques et accord pour les copies)"; fi;;
--verifier) [[ $actuel == "$voulu" && $kit == oui ]];;
--appliquer)
  [[ $kit == oui ]] || { echo "service des disques absent ou trop ancien (noms, copies) : arrêt, rien n'est fait" >&2; exit 1; }
  if [[ $actuel == "$voulu" ]]; then exit 0; fi
  libre; prendre
  rssh "mkdir -p $D && cat > $F.new" < "$KIT/receveur.py"
  if ! rssh "python3 -I -c 'import sys; compile(open(sys.argv[1], encoding=\"utf-8\").read(), sys.argv[1], \"exec\")' $F.new" || [[ $(rssh "sha256sum $F.new" | cut -d' ' -f1) != "$voulu" ]]; then
    rssh "rm -f $F.new"; echo "fichier refusé par le Python de la box, ou mal reçu : arrêt, rien n'est changé" >&2; exit 1; fi
  if [[ -n $actuel ]]; then rssh "cp -p $F $F.avant"; else rssh "rm -f $F.avant"; fi
  rssh "chmod 755 $F.new && mv -f $F.new $F"
  echo "posé ; retour : $0 --retour";;
--retour)
  libre; prendre
  rssh "if [ -f $F.avant ]; then mv -f $F.avant $F; else rm -f $F; rmdir $D 2>/dev/null || true; fi"
  echo "retour fait";;
esac
