#!/usr/bin/env bash
# kodi-scans-demandes-installer.sh : pose (ou retire) le lecteur des demandes de scan Kodi (kodi-scans-demandes-20261230).
# Installé le 31/12/2026 (accord du propriétaire) ; première demande réelle suivie jusqu'au bout le jour même. À lancer depuis la pile.
#
#   --simuler     (défaut) dit ce qui serait posé ; n'écrit rien
#   --appliquer   pose media-kodi-scans.service, .path et .timer, crée le dossier des demandes, met en route le déclencheur et la minuterie
#   --retour      arrête et retire les trois unités (copie datée d'abord) ; les demandes et les réponses restent telles quelles
#
# Variables d'essai : MEDIA_STACK_RACINE, KODI_SCANS_ETC, KODI_SCANS_DOSSIER, KODI_SCANS_SAUVEGARDES.
set -euo pipefail

PILE="${MEDIA_STACK_RACINE:-/srv/media-stack}"
ETC="${KODI_SCANS_ETC:-/etc/systemd/system}"
SCANS="${KODI_SCANS_DOSSIER:-/var/lib/media-disques/scans-kodi}"
SAUVE="${KODI_SCANS_SAUVEGARDES:-/var/lib/autre-service/sauvegardes}/kodi-scans-demandes-$(date +%Y%m%d-%H%M%S)"
UNITES=(media-kodi-scans.service media-kodi-scans.path media-kodi-scans.timer)
MODE=simuler
if [ $# -gt 1 ]; then echo "une seule option : --simuler, --appliquer ou --retour" >&2; exit 2; fi
case "${1:---simuler}" in
  --simuler) MODE=simuler ;;
  --appliquer) MODE=appliquer ;;
  --retour) MODE=retour ;;
  *) echo "option inconnue : $1 (voir l'en-tête du script)" >&2; exit 2 ;;
esac
[ "$MODE" = simuler ] || [ "$(id -u)" = 0 ] || { echo "à lancer en root" >&2; exit 2; }

faire() {   # affiche la commande ; ne l'exécute qu'avec --appliquer ou --retour
  if [ "$MODE" = simuler ]; then printf '[simulation] %s\n' "$*"; else printf 'FAIT  %s\n' "$*"; "$@"; fi
}

copier_avant() {   # copie datée de ce qui est déjà posé
  local u
  for u in "${UNITES[@]}"; do
    if [ -e "$ETC/$u" ]; then faire mkdir -p "$SAUVE"; faire cp -a "$ETC/$u" "$SAUVE/"; fi
  done
}

if [ "$MODE" = retour ]; then
  copier_avant
  # le service aussi : SIGTERM lui fait rendre KODI-VERROU ; un dossier en cours est noté et repris si l'unité revient
  for u in media-kodi-scans.path media-kodi-scans.timer; do
    if [ -e "$ETC/$u" ]; then faire systemctl disable --now "$u"; fi
  done
  if [ -e "$ETC/media-kodi-scans.service" ]; then faire systemctl stop media-kodi-scans.service; fi
  for u in "${UNITES[@]}"; do
    if [ -e "$ETC/$u" ]; then faire rm -f "$ETC/$u"; fi
  done
  faire systemctl daemon-reload
  echo "Retiré. Demandes et réponses gardées : $SCANS. Copies : $SAUVE (si des unités étaient posées)."
  exit 0
fi

for f in kodi-scans-demandes.py kodi-biblio-file.py kodi_verrou.py verrous.py lib_commun.py box-absence-condition.sh "${UNITES[@]}"; do
  [ -f "$PILE/scripts/$f" ] || { echo "REFUS : $PILE/scripts/$f absent (branche pas encore fusionnée ?)" >&2; exit 1; }
done
python3 -I -c 'import sys; compile(open(sys.argv[1], encoding="utf-8").read(), sys.argv[1], "exec")' "$PILE/scripts/kodi-scans-demandes.py"
grep -q '^def correspondances_vitrine' "$PILE/scripts/lib_commun.py" || { echo "REFUS : lib_commun.py sans correspondances_vitrine (branche kodi-partage-disques-20261230 à fusionner d'abord)" >&2; exit 1; }
if command -v systemd-analyze >/dev/null 2>&1; then
  systemd-analyze verify "${UNITES[@]/#/$PILE/scripts/}" 2>&1 | grep 'media-kodi-scans' || true
fi

copier_avant
faire install -d -m 0755 "$SCANS"      # doit exister avant l'unité : ReadWritePaths et PathChanged
for u in "${UNITES[@]}"; do faire install -m 0644 "$PILE/scripts/$u" "$ETC/$u"; done
faire systemctl daemon-reload
faire systemctl enable --now media-kodi-scans.path media-kodi-scans.timer
echo "Contrôle : systemctl list-timers media-kodi-scans.timer ; python3 -I $PILE/scripts/kodi-scans-demandes.py --etat"
echo "Retour : $PILE/scripts/kodi-scans-demandes-installer.sh --retour"
