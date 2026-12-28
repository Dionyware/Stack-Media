#!/usr/bin/env bash
# mesure-base.sh : ligne de base des performances de la box AM6B+ et de la pile (SPEC-PRODUIT § 3.10, tâche V0-02).
# LECTURE SEULE : aucune écriture sur la box, aucun verrou pris, aucune commande CEC, aucune lecture lancée,
#   aucun redémarrage. Sur la box : cat de kodi.log / kodi.old.log, /proc, journalctl, ls des crashlogs, ip route.
#   Sur la station : API Radarr/Sonarr en GET, JSON-RPC Kodi en lecture (Player.GetActivePlayers, GUI.GetProperties, XBMC.GetInfo*).
#
# Usage :
#   mesure-base.sh --mesurer [--sortie FICHIER.md] [--duree SECONDES] [--remplacer]
#     --sortie    défaut : plan/produit-20261218/MESURES-AVANT.md (V4 : MESURES-APRES.md)
#     --duree     durée de l'échantillon processeur de kodi.bin (défaut 60 s)
#     --remplacer autorise l'écrasement du fichier de sortie (l'ancien est copié sous sauvegardes/mise-en-oeuvre-20261218/)
# Données brutes (JSON, sans secret) : <dossier de la sortie>/mesures/mesure-base-<horodatage>.json
# Les journaux de la box sont copiés en mémoire (/dev/shm, 700) le temps du calcul, puis supprimés.
# Secrets : mot de passe SSH par SSH_ASKPASS (fichier temporaire 600), identifiants JSON-RPC et clés Arr lus par Python : jamais affichés.
# Retour arrière : rien à défaire (supprimer le fichier .md et le .json produits si besoin).
set -euo pipefail
umask 077

PILE=/srv/media-stack
PLAN=$PILE/plan/produit-20261218
SORTIE=$PLAN/MESURES-AVANT.md
DUREE=60
MODE=""; REMPLACER=0
usage() { echo "usage : $0 --mesurer [--sortie FICHIER.md] [--duree SECONDES] [--remplacer]" >&2; exit 2; }
while [[ $# -gt 0 ]]; do
  case $1 in
    --mesurer) MODE=mesurer ;;
    --sortie) [[ $# -ge 2 ]] || usage; SORTIE=$2; shift ;;
    --duree) [[ $# -ge 2 && $2 =~ ^[0-9]+$ && $2 -ge 10 && $2 -le 600 ]] || usage; DUREE=$2; shift ;;
    --remplacer) REMPLACER=1 ;;
    *) usage ;;
  esac
  shift
done
[[ $MODE == mesurer ]] || usage
[[ $SORTIE == *.md ]] || usage
if [[ -e $SORTIE && $REMPLACER == 0 ]]; then echo "$SORTIE existe déjà : ajouter --remplacer (copie datée faite avant)" >&2; exit 3; fi

sec() { grep -m1 "^$1=" "$PILE/secrets/$2" | cut -d= -f2- | tr -d '\n'; }
TMP=$(mktemp -d /dev/shm/mesure-base.XXXXXX 2>/dev/null || mktemp -d); chmod 700 "$TMP"
trap 'rm -rf "$TMP"' EXIT
sec COREELEC_PASSWORD media.env > "$TMP/pw"; printf '#!/bin/sh\ncat %s\n' "$TMP/pw" > "$TMP/ap"; chmod 700 "$TMP/ap"
H=$(sec COREELEC_HOST media.env)
rssh() { SSH_ASKPASS=$TMP/ap SSH_ASKPASS_REQUIRE=force ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=accept-new \
  -o UserKnownHostsFile=$PILE/config/kodi-ssh/known_hosts -o PubkeyAuthentication=no \
  -o PreferredAuthentications=password,keyboard-interactive -o NumberOfPasswordPrompts=1 -o LogLevel=ERROR root@"$H" "$@" </dev/null; }

# Vérification de la cible (même en lecture seule)
[[ $(rssh hostname) == CoreELEC ]] && rssh 'grep -qi coreelec /etc/os-release' || { echo "hôte non CoreELEC : arrêt" >&2; exit 4; }
echo "cible : CoreELEC confirmé"
D=$TMP/d; mkdir -m 700 "$D"
date '+%F %T %z' > "$D/debut.txt"
[[ -e $PILE/KODI-VERROU ]] && head -c 200 "$PILE/KODI-VERROU" > "$D/verrou.txt" || : > "$D/verrou.txt"

# État Kodi avant l'échantillon
python3 -I "$PILE/scripts/mesure-base.py" rpc "$D/rpc-avant.json"

# Échantillon processeur de kodi.bin (lecture de /proc sur la box)
echo "échantillon processeur : ${DUREE} s"
rssh "P=\$(pidof kodi.bin | cut -d' ' -f1); [ -n \"\$P\" ] || { echo 'pid absent'; exit 0; }
n=\$(grep -c ^processor /proc/cpuinfo)
s() { u=\$(cut -d' ' -f1 /proc/uptime); c=\$(awk '/^cpu /{t=0;for(i=2;i<=NF;i++)t+=\$i; print t, \$5+\$6}' /proc/stat); k=\$(sed 's/.*) //' /proc/\$P/stat | awk '{print \$12+\$13}'); echo \"\$u \$c \$k\"; }
echo \"pid \$P\"; echo \"ncpu \$n\"; echo \"s1 \$(s)\"; sleep $DUREE; echo \"s2 \$(s)\"
echo \"pid2 \$(pidof kodi.bin | cut -d' ' -f1)\"; echo \"rss \$(awk '/VmRSS/{print \$2}' /proc/\$P/status)\"; echo \"load \$(cut -d' ' -f1-3 /proc/loadavg)\"" > "$D/proc.txt"

python3 -I "$PILE/scripts/mesure-base.py" rpc "$D/rpc-apres.json"

# Journaux et compteurs de la box
rssh 'cat /storage/.kodi/temp/kodi.old.log 2>/dev/null' > "$D/old.log" || true
rssh 'cat /storage/.kodi/temp/kodi.log' > "$D/cur.log"
rssh 'journalctl -k -b 0 --no-pager -o short-iso | grep "hdmitx: system: setting mode"' > "$D/hdmitx.txt" || true
rssh 'journalctl --list-boots --no-pager 2>/dev/null | tail -n +2 | while read -r i id rest; do
  echo "BOOT $i"
  journalctl -b "$i" --no-pager -o short-iso 2>/dev/null | head -1
  journalctl -b "$i" -u kodi --no-pager -o short-iso 2>/dev/null | grep -E "Started kodi|Stopped kodi|status=|Failed with result|SIGKILL|Killed|Control process exited"
done' > "$D/boots.txt" || true
rssh 'ls -1 /storage/.kodi/temp/ | grep "^kodi_crashlog_"' > "$D/crash.txt" || true
rssh 'cat /storage/.claude-autostart.log 2>/dev/null' > "$D/autostart.txt" || true
rssh 'ip route show default; cat /proc/uptime' > "$D/route.txt" || true
date '+%F %T %z' > "$D/fin.txt"

MES=$(dirname "$SORTIE")/mesures; mkdir -p "$MES"
if [[ -e $SORTIE ]]; then
  B=$PILE/sauvegardes/mise-en-oeuvre-20261218; mkdir -p "$B"
  cp -p "$SORTIE" "$B/$(basename "$SORTIE").$(date +%Y%m%d-%H%M%S)"
fi
python3 -I "$PILE/scripts/mesure-base.py" analyser "$D" "$SORTIE" "$MES"
echo "rapport : $SORTIE"
