#!/usr/bin/env bash
# trident-fusion-demandes-installer.sh (trident-fusion-demandes-20261229) : pose (ou retire) l'unité qui exécute les demandes « Fusionner »
# déposées par la page. À lancer par le propriétaire, ou sur son accord direct : rien ici n'est installé par une minuterie ni par un agent seul.
# Mode d'emploi complet : plan/trident-fusion-20261228/INSTALLER-DEMANDES.md.
#   --simuler    dit ce qui serait fait et l'état actuel ; n'écrit rien
#   --appliquer  contrôles (branche posée sur main, syntaxe, essais hors ligne), copie datée des unités déjà en place s'il y en a,
#                dossiers demandes/ (media:media 0770, écrit par la page) et etats/ (media:media 0755, écrit par la station),
#                media-trident-fusion-demandes.{path,service,timer} copiées dans /etc/systemd/system, daemon-reload,
#                .path et .timer activées et démarrées. Aucune fusion n'est lancée : il faut une demande déposée par la page.
#   --retour     .path et .timer arrêtées et désactivées, service arrêté s'il tourne (SIGTERM : la fusion en cours est défaite proprement
#                par l'outil, la demande repasse « en_attente »), les trois unités retirées de /etc/systemd/system (copie gardée),
#                daemon-reload. Les dossiers, les états, le journal et les lots déjà faits ne sont PAS touchés.
set -euo pipefail
export LC_ALL=C.UTF-8
PILE=${TRIDENT_DEMANDES_PILE:-/srv/media-stack}   # variable : seulement pour relire le script en simulation depuis un arbre de travail
S=$PILE/scripts
U=/etc/systemd/system
SAUV=/var/lib/autre-service/sauvegardes/trident-fusion-demandes-20261229
DONNEES=/srv/media-stack/config/demandes/data
PAGE=$DONNEES/trident-fusion
UNITES=(media-trident-fusion-demandes.path media-trident-fusion-demandes.service media-trident-fusion-demandes.timer)
ACTIVES=(media-trident-fusion-demandes.path media-trident-fusion-demandes.timer)

mode=${1:-}
case $mode in --simuler|--appliquer|--retour) ;; *) echo "usage : $0 --simuler | --appliquer | --retour" >&2; exit 2;; esac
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
  echo "  dossier des demandes : $([[ -d $PAGE/demandes ]] && stat -c '%U:%G %a' "$PAGE/demandes" || echo absent) ; états : $([[ -d $PAGE/etats ]] && stat -c '%U:%G %a' "$PAGE/etats" || echo absent)"
}

copie_datee() {   # copie des unités en place avant de les changer ou de les retirer
  local d=$SAUV/$1-$(date +%Y%m%d-%H%M%S) u n=0
  for u in "${UNITES[@]}"; do
    if [[ -f $U/$u ]]; then run mkdir -p "$d"; run cp -a "$U/$u" "$d/"; n=$((n + 1)); fi
  done
  if [[ $n -gt 0 ]]; then echo "copie datée : $d ($n unité(s))"; fi
}

if [[ $mode == --retour ]]; then
  echo "État avant le retour :"; etat
  copie_datee retour
  for u in "${ACTIVES[@]}"; do
    if [[ -f $U/$u ]]; then run systemctl disable --now "$u"; fi
  done
  if systemctl is-active --quiet media-trident-fusion-demandes.service; then run systemctl stop media-trident-fusion-demandes.service; fi
  for u in "${UNITES[@]}"; do
    if [[ -f $U/$u ]]; then run rm -f "$U/$u"; fi
  done
  run systemctl daemon-reload
  echo "Retour fait : plus aucune demande de la page n'est exécutée (elles resteraient dans $PAGE/demandes)."
  echo "Non touchés : $PAGE, /var/lib/media-trident-fusion (journal, file interne, états), les lots de .corbeille-doublons/a-garder."
  echo "Le contrôle de 06:25 dira « non installée » pour ces 3 unités tant qu'elles restent dans scripts/ : voir INSTALLER-DEMANDES.md."
  exit 0
fi

# --simuler / --appliquer : contrôles d'abord (lecture seule)
for f in "${UNITES[@]/#/$S/}" "$S/qualite/trident-fusion-demandes.py" "$S/qualite/trident-fusion.py" "$S/tests/trident-fusion-demandes-test.py"; do
  [[ -f $f ]] || { echo "REFUS : $f absent : la branche amelioration/trident-fusion-demandes-20261229 n'est pas posée sur main (voir INSTALLER-DEMANDES.md)" >&2; exit 1; }
done
grep -q 'retour fait' "$S/qualite/trident-fusion.py" || { echo "REFUS : trident-fusion.py n'a pas la sortie --json de --retour (branche non posée ?)" >&2; exit 1; }
python3 -I -c 'import ast, sys; [ast.parse(open(f, encoding="utf-8").read(), f) for f in sys.argv[1:]]' "$S/qualite/trident-fusion-demandes.py" "$S/qualite/trident-fusion.py"
id media >/dev/null 2>&1 || { echo "REFUS : compte « media » absent" >&2; exit 1; }
[[ -d $DONNEES ]] || { echo "REFUS : $DONNEES absent" >&2; exit 1; }
echo "Essais hors ligne de l'exécuteur (faux dossier, faux outil ; dossier temporaire) :"
python3 -I "$S/tests/trident-fusion-demandes-test.py" | tail -1
echo "État avant :"; etat

copie_datee avant
run install -d -o media -g media -m 0755 "$PAGE"
run install -d -o media -g media -m 0770 "$PAGE/demandes"
run install -d -o media -g media -m 0755 "$PAGE/etats"
for u in "${UNITES[@]}"; do run install -m 0644 "$S/$u" "$U/$u"; done
run systemctl daemon-reload
for u in "${ACTIVES[@]}"; do run systemctl enable --now "$u"; done
if [[ $mode == --appliquer ]]; then
  echo "État après :"; etat
  for u in "${ACTIVES[@]}"; do
    systemctl is-active --quiet "$u" || { echo "ÉCHEC : $u n'est pas active ; retour arrière : $0 --retour" >&2; exit 1; }
  done
  echo "Installé. Aucune fusion n'est lancée : il faut une demande déposée par la page. Passage à blanc, sans rien écrire :"
  echo "  python3 -I $S/qualite/trident-fusion-demandes.py --traiter --simuler"
  echo "Retour arrière : $0 --retour"
else
  echo "SIMULATION : rien n'est écrit. Pour installer : $0 --appliquer (accord du propriétaire) ; retour arrière : $0 --retour"
fi
