#!/usr/bin/env bash
# maj-images-installer.sh (maj-images-20261229) : pose (ou retire) la minuterie des mises à jour d'images. À lancer à la main, sur accord.
#   --simuler    contrôles, essais hors ligne, liste de ce qui serait fait ; n'écrit rien
#   --appliquer  copie datée des unités déjà en place, media-maj-images.{service,timer} dans /etc/systemd/system, minuterie activée.
#                Aucune mise à jour n'est lancée : la première possible est au prochain passage (10:20 à 17:20).
#   --retour     minuterie et unités retirées (copie gardée). Refusé si une mise à jour est en cours ou coupée. L'état, les sauvegardes, compose.yaml
#                et les versions déjà passées ne sont PAS touchés (défaire une version : maj-images.py --retour APPLI, AVANT ce retour).
set -euo pipefail
export LC_ALL=C.UTF-8
PILE=${MAJ_IMAGES_PILE:-/srv/media-stack}   # variable : seulement pour simuler depuis un arbre de travail
S=$PILE/scripts
U=/etc/systemd/system
SAUV=/var/lib/autre-service/sauvegardes/maj-images-20261229
UNITES=(media-maj-images.service media-maj-images.timer)

mode=${1:-}
case $mode in --simuler|--appliquer|--retour) ;; *) echo "usage : $0 --simuler | --appliquer | --retour" >&2; exit 2;; esac
if [[ $mode != --simuler && $PILE != /srv/media-stack ]]; then echo "REFUS : hors de /srv/media-stack, simulation seulement" >&2; exit 1; fi
run() { if [[ $mode == --simuler ]]; then echo "[simulation] $*"; else echo "+ $*"; "$@"; fi; }

etat() {
  local u
  for u in "${UNITES[@]}"; do
    if [[ -f $U/$u ]]; then
      echo "  $u : installée ($(cmp -s "$U/$u" "$S/$u" && echo "identique au dépôt" || echo "DIFFÉRENTE du dépôt")), $(systemctl is-enabled "$u" 2>/dev/null || true), $(systemctl is-active "$u" 2>/dev/null || true)"
    else
      echo "  $u : non installée"
    fi
  done
}

copie_datee() {
  local d u
  d=$SAUV/$1-$(date +%Y%m%d-%H%M%S)
  for u in "${UNITES[@]}"; do
    if [[ -f $U/$u ]]; then run mkdir -p "$d"; run cp -a "$U/$u" "$d/"; fi
  done
}

if [[ $mode == --retour ]]; then
  echo "État avant le retour :"; etat
  case $(systemctl show -p ActiveState --value media-maj-images.service 2>/dev/null) in
    activating|active) echo "REFUS : un passage est en cours ; attendre sa fin (journalctl -fu media-maj-images)" >&2; exit 1;;
  esac
  if python3 -I "$S/maj-images.py" --etat | grep -q '^En cours'; then
    echo "REFUS : une mise à jour a été coupée ; la finir d'abord : python3 -I $S/maj-images.py --appliquer" >&2; exit 1
  fi
  copie_datee retour
  if [[ -f $U/media-maj-images.timer ]]; then run systemctl disable --now media-maj-images.timer; fi
  for u in "${UNITES[@]}"; do run rm -f "$U/$u"; done
  run systemctl daemon-reload
  echo "Retour fait. Gardés : /var/lib/media-maj-images (état, journal), /var/lib/autre-service/sauvegardes/maj-images, versions en place."
  echo "Le contrôle de 06:25 dira « non installée » tant que les deux unités restent dans scripts/ : défaire aussi la pose (git revert) si c'est définitif."
  exit 0
fi

for f in maj-images.py lib_commun.py poser-sur-main.py diun-preparer.py tests/maj-images-test.py "${UNITES[@]}"; do
  [[ -f $S/$f ]] || { echo "REFUS : $S/$f absent : la branche amelioration/maj-images-20261229 n'est pas posée sur main" >&2; exit 1; }
done
souci=$(systemd-analyze verify "$S/media-maj-images.service" "$S/media-maj-images.timer" 2>&1 | grep -F media-maj-images || true)
if [[ -n $souci ]]; then echo "REFUS : unité incorrecte : $souci" >&2; exit 1; fi
echo "Essais hors ligne (faux docker, faux registre, dépôt temporaire ; environ 1 min) :"
python3 -I "$S/tests/maj-images-test.py" | tail -1
echo "État avant :"; etat
copie_datee avant
for u in "${UNITES[@]}"; do run install -m 0644 "$S/$u" "$U/$u"; done
run systemctl daemon-reload
run systemctl enable --now media-maj-images.timer
if [[ $mode == --appliquer ]]; then
  echo "État après :"; etat
  systemctl is-active --quiet media-maj-images.timer || { echo "ÉCHEC : minuterie inactive ; retour : $0 --retour" >&2; exit 1; }
  echo "Installé. Ce que ferait un passage : python3 -I $S/maj-images.py --simuler ; retour : $0 --retour"
else
  echo "SIMULATION : rien n'est écrit. Installer : $0 --appliquer ; retour : $0 --retour"
fi
