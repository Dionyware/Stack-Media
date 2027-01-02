#!/usr/bin/env bash
# temoin-station-box.sh : la box surveille la station et le dit à l'écran (kit temoin-station, 28/12/2026).
#   --simuler    LECTURE SEULE : ce qui changerait, et un contrôle fait depuis la box sans rien y déposer
#   --appliquer  copie datée, dépôt du script et du service, démarrage
#   --verifier   code 0 si les fichiers de la box sont ceux du kit et si le service tourne
#   --pause MIN  maintenance prévue de la station : aucun contrôle pendant MIN minutes (1 à 1440) ; --reprise y met fin
#   --retour     arrête et retire le service, le script et la pause (le journal reste dans /storage/.kodi/temp)
# Ni Kodi, ni le skin, ni la bibliothèque ne sont touchés ; aucun redémarrage. Pose et retrait refusés pendant une lecture (garde-kodi.sh).
set -euo pipefail
P=/srv/media-stack; R=$P/outils/box/kodi-rssh.sh; K=$(cd "$(dirname "$0")/.." && pwd)/plan/am6b/kit/temoin-station
C=/storage/.config; S=temoin-station
usage() { echo "usage : $0 --simuler | --appliquer | --verifier | --pause MINUTES | --reprise | --retour" >&2; exit 2; }
MODE=${1:-}; MIN=${2:-}
case $MODE in --simuler|--appliquer|--verifier|--reprise|--retour) [[ $# == 1 ]] || usage ;;
  --pause) [[ $# == 2 && $MIN =~ ^[0-9]{1,4}$ ]] && (( 10#$MIN >= 1 && 10#$MIN <= 1440 )) || usage ;; *) usage ;; esac
. "$P/scripts/garde-kodi.sh"
[[ $("$R" 'cat /etc/os-release') == *$'\nID="coreelec"'* ]] || { echo "la cible n'est pas la box CoreELEC : arrêt" >&2; exit 1; }
etat() {   # une ligne par fichier : conforme, différent ou absent
  local f d b n=0
  for f in $S.py:$C/$S.py $S.service:$C/system.d/$S.service; do
    d=${f#*:}; b=$("$R" "sha256sum $d 2>/dev/null | cut -c1-64")
    if [[ -z $b ]]; then echo "absent     $d"; n=1; elif [[ $b == "$(sha256sum < "$K/${f%%:*}" | cut -c1-64)" ]]; then echo "conforme   $d"; else echo "différent  $d"; n=1; fi
  done; return $n
}
case $MODE in
--simuler) etat || true; echo "contrôle fait depuis la box :"; "$R" 'python3 - --etat' < "$K/$S.py"; echo "simulation : rien n'est écrit" ;;
--verifier) etat; "$R" "systemctl is-active $S && systemctl is-enabled $S; python3 $C/$S.py --etat; tail -n 3 /storage/.kodi/temp/$S.log 2>/dev/null; true"
  [[ $("$R" "systemctl is-active $S || true") == active ]] ;;
--pause) "$R" "echo $(( $(date +%s) + 10#$MIN * 60 )) > $C/$S.pause"; echo "témoin en pause pendant $MIN min (fin anticipée : $0 --reprise)" ;;
--reprise) "$R" "rm -f $C/$S.pause"; echo "témoin actif" ;;
--appliquer)
  gk_garder temoin-station 0 "pose du témoin de la station"; trap gk_rendre_verrou EXIT
  B=/storage/backup-claude-$(date +%Y%m%d-%H%M%S)-$S
  "$R" "mkdir -p $B; for f in $C/$S.py $C/system.d/$S.service; do [ -e \$f ] && cp -p \$f $B/; done; true"
  "$R" "cat > $C/$S.py.new && chmod 755 $C/$S.py.new && mv -f $C/$S.py.new $C/$S.py" < "$K/$S.py"
  "$R" "cat > $C/system.d/$S.service.new && chmod 644 $C/system.d/$S.service.new && mv -f $C/system.d/$S.service.new $C/system.d/$S.service" < "$K/$S.service"
  etat
  "$R" "systemctl daemon-reload && systemctl enable $S 2>&1 && systemctl restart $S && sleep 2 && systemctl is-active $S"
  echo "posé (copie d'avant : $B). Retour : $0 --retour" ;;
--retour)
  gk_garder temoin-station 0 "retrait du témoin de la station"; trap gk_rendre_verrou EXIT
  "$R" "systemctl disable --now $S 2>&1; rm -f $C/$S.py $C/$S.pause $C/system.d/$S.service $C/system.d/multi-user.target.wants/$S.service; systemctl daemon-reload; [ ! -e $C/$S.py ] && echo retiré" ;;
esac
