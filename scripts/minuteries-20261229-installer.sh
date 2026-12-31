#!/usr/bin/env bash
# minuteries-20261229-installer.sh : pose, contrôle ou retire les deux minuteries acceptées par le propriétaire le 29/12/2026
# (installées ce jour-là à 09:15 ; ce script reprend l'installeur d'origine, gardé dans /var/lib/autre-service/sauvegardes/minuteries-20261229/,
# pour qu'une réinstallation ne dépende plus d'un dossier de sauvegarde).
#   media-pistes-defaut-lot.{service,timer}   05:25 chaque nuit (aléa 2 min) : drapeaux default / forced d'au plus 40 .mkv, rien d'autre
#   media-st-traduire-jour.{service,timer}    10:05, 12:05, 14:05 (aléa 3 min) : 4 traductions au plus par passage, dont 1 film au plus
#     + media-st-traduire-jour.service.d/40-socle-durcissement-20261228.conf
# Copie conforme des fichiers de /srv/media-stack/scripts vers /etc/systemd/system : le dépôt n'est jamais modifié. AUCUN service n'est
# lancé : seules les minuteries sont activées (premier passage à leur heure). Horaires, taille du lot et règles : dans les unités, pas ici.
#
# usage : minuteries-20261229-installer.sh --simuler | --appliquer | --retour
#   --simuler   : dit, fichier par fichier, ce qui serait créé ou remplacé, vérifie les unités du dépôt (systemd-analyze verify) et donne
#                 l'état des minuteries. N'écrit rien, n'active rien.
#   --appliquer : vérifie les unités du dépôt (rien n'est posé si la vérification échoue), garde une copie de tout fichier installé
#                 différent (avant-<horodatage>/) et de ce qui est posé (pose-<horodatage>/) sous
#                 /var/lib/autre-service/sauvegardes/minuteries-20261229/, copie, « daemon-reload », active les deux minuteries.
#                 Sert aussi après une modification des unités dans le dépôt (en-tête compris) : le contrôle de la nuit compare
#                 /etc/systemd/system à scripts/.
#   --retour    : désactive les deux minuteries et retire les cinq fichiers (copie gardée dans retour-<horodatage>/ s'ils différaient du
#                 dépôt). Un passage en cours n'est pas interrompu : il finit. Ce qui a déjà été fait reste :
#                   - drapeaux d'une nuit : python3 -I /srv/media-stack/scripts/qualite/pistes-defaut-corriger.py --retour <journal>
#                     (chemin du journal : champ « journal » de /var/lib/media-pistes-defaut/corriger-resume.json) ;
#                   - traductions : voir --retour de /srv/media-stack/scripts/st-traduire-nuit.py (lire son en-tête).
#                 Retrait durable : ôter aussi "pistes-defaut-lot" et "st-traduire-jour" de VERROU_NUIT (scripts/durees-taches.py) et de
#                 VERROU_SECOURS (scripts/chaine-nuit.py), sinon la ligne « Chaîne complète » dira chaque matin le lot « pas lancé ».
# Variables d'essai (scripts/tests/minuteries-installer-test.py) : MINUTERIES_DEPOT, MINUTERIES_ETC, MINUTERIES_SAUV, MINUTERIES_SYSTEMCTL,
# MINUTERIES_ANALYSE.
set -euo pipefail
DEPOT=${MINUTERIES_DEPOT:-/srv/media-stack/scripts}
ETC=${MINUTERIES_ETC:-/etc/systemd/system}
SAUV=${MINUTERIES_SAUV:-/var/lib/autre-service/sauvegardes/minuteries-20261229}
SYSTEMCTL=${MINUTERIES_SYSTEMCTL:-systemctl}
ANALYSE=${MINUTERIES_ANALYSE:-systemd-analyze}
FICHIERS=(media-pistes-defaut-lot.service media-pistes-defaut-lot.timer media-st-traduire-jour.service media-st-traduire-jour.timer
          media-st-traduire-jour.service.d/40-socle-durcissement-20261228.conf)
UNITES=(media-pistes-defaut-lot.service media-pistes-defaut-lot.timer media-st-traduire-jour.service media-st-traduire-jour.timer)
MINUTERIES=(media-pistes-defaut-lot.timer media-st-traduire-jour.timer)
mode=${1:-}

presents() {   # tous les fichiers sont dans le dépôt, sinon rien n'est fait
  local f
  for f in "${FICHIERS[@]}"; do
    [[ -f $DEPOT/$f ]] || { echo "ABSENT du dépôt : $DEPOT/$f" >&2; return 1; }
  done
}

verifier() {   # unités du dépôt relues par systemd
  "$ANALYSE" verify "${UNITES[@]/#/$DEPOT/}"
}

case $mode in
  --simuler)
    presents
    for f in "${FICHIERS[@]}"; do
      if [[ -e $ETC/$f ]]; then
        if cmp -s "$DEPOT/$f" "$ETC/$f"; then echo "identique, rien à faire : $ETC/$f"
        else echo "SERAIT REMPLACÉ (copie d'avant gardée) : $ETC/$f"; fi
      else echo "serait créé : $ETC/$f"; fi
    done
    echo "vérification (fichiers du dépôt) :"
    verifier && echo "  systemd-analyze verify : rien à signaler"
    for m in "${MINUTERIES[@]}"; do
      echo "état de $m : $("$SYSTEMCTL" is-enabled "$m" 2>/dev/null || true) / $("$SYSTEMCTL" is-active "$m" 2>/dev/null || true)"
    done
    echo "seraient activées : ${MINUTERIES[*]} (aucun service lancé)"
    echo "(simulation : rien écrit, rien activé)" ;;
  --appliquer)
    presents
    verifier
    h=$(date +%Y%m%d-%H%M%S)
    for f in "${FICHIERS[@]}"; do
      if [[ -e $ETC/$f ]] && ! cmp -s "$DEPOT/$f" "$ETC/$f"; then
        install -D -m 0600 "$ETC/$f" "$SAUV/avant-$h/$f"; echo "copie d'avant : $SAUV/avant-$h/$f"
      fi
      install -D -m 0644 "$DEPOT/$f" "$ETC/$f"; echo "posé : $ETC/$f"
      install -D -m 0644 "$DEPOT/$f" "$SAUV/pose-$h/$f"
    done
    "$SYSTEMCTL" daemon-reload
    "$SYSTEMCTL" enable --now "${MINUTERIES[@]}"
    "$SYSTEMCTL" list-timers --no-pager "${MINUTERIES[@]}"
    echo "aucun service lancé : premier passage à l'heure de chaque minuterie"
    echo "retour : $0 --retour" ;;
  --retour)
    "$SYSTEMCTL" disable --now "${MINUTERIES[@]}" || true
    h=$(date +%Y%m%d-%H%M%S)
    for f in "${FICHIERS[@]}"; do
      if [[ -e $ETC/$f ]] && ! cmp -s "$DEPOT/$f" "$ETC/$f"; then
        install -D -m 0600 "$ETC/$f" "$SAUV/retour-$h/$f"; echo "différait du dépôt, copie gardée : $SAUV/retour-$h/$f"
      fi
      rm -f "$ETC/$f"
    done
    rmdir "$ETC/media-st-traduire-jour.service.d" 2>/dev/null || true
    "$SYSTEMCTL" daemon-reload
    echo "minuteries retirées (un passage en cours finit) ; rien de ce qui a été fait n'est défait :"
    echo "  drapeaux d'une nuit : python3 -I /srv/media-stack/scripts/qualite/pistes-defaut-corriger.py --retour <journal>"
    echo "  traductions : --retour de /srv/media-stack/scripts/st-traduire-nuit.py (lire son en-tête)"
    echo "  retrait durable : ôter les deux tâches de VERROU_NUIT (scripts/durees-taches.py) et de VERROU_SECOURS (scripts/chaine-nuit.py)"
    echo "reposer : $0 --appliquer" ;;
  *) echo "usage : $0 --simuler | --appliquer | --retour" >&2; exit 2 ;;
esac
