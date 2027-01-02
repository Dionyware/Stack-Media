#!/usr/bin/env bash
# Pose la question « disque neuf » (lumiere-20261227), le nom des disques (disques-noms-20261230) et l'accord pour les copies de la station (disques-box-ensemble-20261231) sur la box : 4 fichiers dans /storage/.config/usb-bibliotheque, puis relance du seul
# service usb-bibliotheque. Ni Kodi ni la box ne redémarrent ; base vidéo, sources.xml et add-ons non touchés par la pose.
#   --simuler    lecture seule : box, version en place, prérequis (UUID des volumes, kodi-send), état du service
#   --appliquer  verrou KODI-VERROU, sauvegarde, dépôt, relance, contrôle ; retour automatique si le service ne tient pas
#   --verifier   lecture seule, après la pose : fichiers identiques au kit, service actif, aucune erreur depuis sa relance, disques connus
#   --retour-copies  remet la version des noms, sans la question des copies, si c'est elle qui a été remplacée ; disques.json est gardé tel quel, autorisations comprises (elle les ignore, et le receveur
#                  refuse alors toute copie)
#   --retour-noms  remet la version « disque neuf » d'avant le nom des disques (copie prise à la pose) ; disques.json est gardé, elle sait le lire
#   --retour     remet l'usb-bibliotheque.py d'avant TOUTE question ; etat.json reste, disques.json est mis de côté (choix gardés pour une nouvelle pose)
# La relance fait refaire au service, comme à chaque démarrage de la box, l'analyse ciblée des disques déjà branchés (différée pendant une lecture).
set -euo pipefail
MODE=${1:-}; [[ $MODE == --simuler || $MODE == --appliquer || $MODE == --verifier || $MODE == --retour || $MODE == --retour-noms || $MODE == --retour-copies ]] || { echo "usage : $0 --simuler|--appliquer|--verifier|--retour-copies|--retour-noms|--retour" >&2; exit 2; }
KIT=$(cd "$(dirname "$0")" && pwd)
PILE=${DN_PILE:-/srv/media-stack}; VERROU=$PILE/KODI-VERROU
D=${DN_BANC:-}/storage/.config/usb-bibliotheque; J=${DN_BANC:-}/storage/.claude-usb-biblio.log
AVANT=fb5af1e2c5e504109c9867ce9ca5286fc9005a1394274b78bf3c0e6cf2e849a7      # usb-bibliotheque.py en place sur la box (sauvegarde du 26/12)
POSEE="4598e8fedaf6700d246a74b63195f18fb951a28d77aed0c2b03e89c20c3c5a27 766f1fe2467d92c076ada2ace69af1328dd2d74553328d2f3edb3ea5b774fe85"      # versions « disque neuf » posées le 28/12 (01:00, puis relevé de 13:28) : peuvent être mises à jour
NOMS=85703bcb1f75a0f0cd9501fe5ca13e7feb8b4120f4599e2b8c9514fce0c921da       # version des noms du 30/12, si elle a été posée avant celle-ci : mise à jour, et retour par --retour-copies
FICHIERS="usb-bibliotheque.py disque_neuf.py question.py etiquette.py"
umask 077
T=$(mktemp -d /dev/shm/usb-neuf.XXXX); POSSEDE=0
liberer() { if [[ $POSSEDE == 1 ]]; then rm -f "$VERROU"; fi; rm -rf "$T"; }
trap liberer EXIT
if [[ -n ${DN_BANC:-} ]]; then           # essais hors box : mêmes commandes, dossier local, systemctl simulé par le PATH
  rssh() { sh -c "$*"; }
else
  H=$(grep -m1 '^COREELEC_HOST=' $PILE/secrets/media.env | cut -d= -f2-)
  grep -m1 '^COREELEC_PASSWORD=' $PILE/secrets/media.env | cut -d= -f2- | tr -d '\n' > "$T/p"
  printf '#!/bin/sh\ncat %s/p\n' "$T" > "$T/a"; chmod 700 "$T/a"
  rssh() { SSH_ASKPASS=$T/a SSH_ASKPASS_REQUIRE=force ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=yes -o UserKnownHostsFile=$PILE/config/kodi-ssh/known_hosts -o PubkeyAuthentication=no -o NumberOfPasswordPrompts=1 -o LogLevel=ERROR root@"$H" "$@"; }
  [[ $(rssh hostname) == CoreELEC ]] || { echo "hôte inattendu : arrêt" >&2; exit 1; }
  rssh 'grep -q "^ID=\"coreelec\"" /etc/os-release' || { echo "os-release non CoreELEC : arrêt" >&2; exit 1; }
fi
empreinte() { rssh "sha256sum $D/$1 2>/dev/null || true" | cut -d' ' -f1; }
prendre() {
  local fin=$((SECONDS+300))
  until ( set -o noclobber; echo "disque-neuf $(date +%Y-%m-%dT%H:%M:%S)" > "$VERROU" ) 2>/dev/null; do
    (( SECONDS < fin )) || { echo "KODI-VERROU toujours pris après 5 min : arrêt, rien n'est fait" >&2; exit 1; }
    sleep 5
  done; POSSEDE=1
}
# un renommage coupé au milieu n'est protégé que par la version en place : le défaire d'abord
sans_interruption() { if rssh "[ -e $D/renommage-en-cours.json ]"; then echo "renommage de disque interrompu : scripts/disque-box-renommer.py --retour d'abord ; rien fait" >&2; exit 1; fi; }
remettre() {
  rssh "set -e; [ -f $D/usb-bibliotheque.py.avant-disque-neuf ]; cp -p $D/usb-bibliotheque.py.avant-disque-neuf $D/usb-bibliotheque.py.new; mv -f $D/usb-bibliotheque.py.new $D/usb-bibliotheque.py; rm -rf $D/disque_neuf.py $D/question.py $D/etiquette.py $D/avant-noms $D/avant-copies $D/question $D/__pycache__; if [ -f $D/disques.json ]; then mv -f $D/disques.json $D/disques.json.retire; fi; rm -f $D/disques.json.bak; systemctl restart usb-bibliotheque"
}
remettre_noms() {
  rssh "set -e; cd $D; for f in usb-bibliotheque.py disque_neuf.py question.py; do [ -f avant-noms/\$f ]; done; for f in disque_neuf.py question.py usb-bibliotheque.py; do cp -p avant-noms/\$f \$f.new; mv -f \$f.new \$f; done; rm -rf etiquette.py avant-noms avant-copies question __pycache__; systemctl restart usb-bibliotheque"
}
remettre_copies() {
  rssh "set -e; cd $D; for f in $FICHIERS; do [ -f avant-copies/\$f ]; done; for f in etiquette.py disque_neuf.py question.py usb-bibliotheque.py; do cp -p avant-copies/\$f \$f.new; mv -f \$f.new \$f; done; rm -rf avant-copies question __pycache__; systemctl restart usb-bibliotheque"
}
controler() {        # 0 si la pose est saine ; dit ce qui ne va pas
  local f bon=0
  for f in $FICHIERS; do [[ $(empreinte $f) == $(sha256sum "$KIT/$f" | cut -d' ' -f1) ]] || { echo "ANORMAL : $f différent du kit"; bon=1; }; done
  [[ $(rssh 'systemctl is-active usb-bibliotheque || true') == active ]] || { echo "ANORMAL : service inactif"; bon=1; }
  if rssh "awk '/usb-bibliotheque démarré/ {t=\"\"} {t=t \$0 \"\\n\"} END {printf \"%s\", t}' $J" | grep -E "erreur boucle|échec enregistrement"; then echo "ANORMAL : erreur au journal depuis la relance"; bon=1; fi
  return $bon
}
actuel=$(empreinte usb-bibliotheque.py); neuf=$(sha256sum "$KIT/usb-bibliotheque.py" | cut -d' ' -f1)
case $actuel in "$AVANT") etat="version d'avant";; "$neuf") etat="déjà posé";; ${POSEE% *}|${POSEE#* }) etat="version posée, à mettre à jour";; "$NOMS") etat="version des noms, à mettre à jour";; "") etat="absent";; *) etat="version INCONNUE ${actuel:0:12}";; esac
uuid=$(rssh 'ls /dev/disk/by-uuid 2>/dev/null | wc -l' | tr -d ' ')
ks=$(rssh 'if command -v kodi-send >/dev/null; then echo oui; else echo non; fi')
echo "usb-bibliotheque.py : $etat ; volumes identifiés : $uuid ; kodi-send : $ks ; service : $(rssh 'systemctl is-active usb-bibliotheque || true')"
case $MODE in
--simuler)
  rssh "ls -l $D; tail -5 $J" || true
  if [[ ( $etat == "version d'avant" || $etat == "version posée, à mettre à jour" || $etat == "version des noms, à mettre à jour" ) && $uuid -gt 0 && $ks == oui ]]; then echo "prêt : --appliquer déposerait $FICHIERS"; else echo "à regarder avant --appliquer"; fi;;
--appliquer)
  [[ $etat == "déjà posé" || $etat == "version d'avant" || $etat == "version posée, à mettre à jour" || $etat == "version des noms, à mettre à jour" ]] || { echo "fichier de la box inattendu : arrêt, rien n'est fait" >&2; exit 1; }
  [[ $uuid -gt 0 && $ks == oui ]] || { echo "prérequis absents (UUID ou kodi-send) : arrêt, rien n'est fait" >&2; exit 1; }
  for f in $FICHIERS; do python3 -I -c 'import sys; compile(open(sys.argv[1], encoding="utf-8").read(), sys.argv[1], "exec")' "$KIT/$f"; done
  prendre
  if [[ $etat == "version d'avant" ]]; then rssh "cp -p $D/usb-bibliotheque.py $D/usb-bibliotheque.py.avant-disque-neuf"; fi
  if ! rssh "[ -f $D/usb-bibliotheque.py.avant-disque-neuf ]"; then echo "copie d'avant absente : arrêt" >&2; exit 1; fi
  if [[ $etat == "version d'avant" ]] && rssh "[ -f $D/disques.json.retire ] && [ ! -f $D/disques.json ]"; then rssh "mv $D/disques.json.retire $D/disques.json"; fi
  if [[ $etat == "version posée, à mettre à jour" ]]; then rssh "set -e; cd $D; rm -rf avant-noms; mkdir avant-noms; cp -p usb-bibliotheque.py disque_neuf.py question.py avant-noms/"; fi
  if [[ $etat == "version des noms, à mettre à jour" ]]; then rssh "set -e; cd $D; rm -rf avant-copies; mkdir avant-copies; cp -p $FICHIERS avant-copies/"; fi
  # déposés à côté, compilés par le Python de la box (3.11 en R10, 3.13 en T5a), puis mis en place ensemble
  for f in $FICHIERS; do rssh "cat > $D/$f.new && chmod 755 $D/$f.new" < "$KIT/$f"; done
  for f in $FICHIERS; do
    if ! rssh "python3 -c 'import sys; compile(open(sys.argv[1], encoding=\"utf-8\").read(), sys.argv[1], \"exec\")' $D/$f.new"; then
      rssh "cd $D && rm -f usb-bibliotheque.py.new disque_neuf.py.new question.py.new etiquette.py.new"; echo "$f refusé par le Python de la box : arrêt, version en place inchangée" >&2; exit 1; fi
  done
  for f in disque_neuf.py question.py etiquette.py usb-bibliotheque.py; do rssh "mv -f $D/$f.new $D/$f"; done
  rssh "systemctl restart usb-bibliotheque"; sleep "${DN_ATTENTE:-12}"
  if ! controler; then echo "contrôle en échec : retour à la version d'avant" >&2; if rssh "[ -d $D/avant-copies ]"; then remettre_copies; elif rssh "[ -d $D/avant-noms ]"; then remettre_noms; else remettre; fi; exit 1; fi
  rssh "tail -8 $J" | cut -c1-200
  echo "posé ; retour : $0 --retour";;
--verifier)
  if controler; then echo "pose saine"; else exit 1; fi
  rssh "if [ -f $D/disques.json ]; then grep -E '\"(statut|label|questions|copies)\"' $D/disques.json || true; fi; tail -8 $J" | cut -c1-200;;
--retour-copies)
  sans_interruption
  rssh "[ -d $D/avant-copies ]" || { echo "copie avant-copies absente : rien à remettre" >&2; exit 1; }
  prendre; remettre_copies
  [[ $(empreinte usb-bibliotheque.py) == "$NOMS" ]] || { echo "empreinte inattendue après retour" >&2; exit 1; }
  echo "version des noms remise, sans la question des copies";;
--retour-noms)
  sans_interruption
  rssh "[ -d $D/avant-noms ]" || { echo "copie avant-noms absente : rien à remettre" >&2; exit 1; }
  prendre; remettre_noms
  case " $POSEE " in *" $(empreinte usb-bibliotheque.py) "*) ;; *) echo "empreinte inattendue après retour" >&2; exit 1;; esac
  echo "version « disque neuf » remise, sans le nom des disques";;
--retour)
  sans_interruption
  rssh "[ -f $D/usb-bibliotheque.py.avant-disque-neuf ]" || { echo "copie d'avant absente : rien à remettre" >&2; exit 1; }
  prendre; remettre
  [[ $(empreinte usb-bibliotheque.py) == "$AVANT" ]] || { echo "empreinte inattendue après retour" >&2; exit 1; }
  echo "version d'avant remise (choix mis de côté dans disques.json.retire)";;
esac
