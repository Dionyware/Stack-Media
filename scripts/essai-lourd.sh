#!/bin/bash
# outillage-20261228 : lance un essai LOURD (navigateur Playwright, batterie, banc) sous le MÊME verrou machine que les suites complètes
# (tout-lancer.py) et en priorité basse. Le 28/12 vers 00:55, des navigateurs lancés à côté d'une suite (WebKit à nice 0, Chromium à -8)
# ont repoussé la charge à 22, le niveau qui avait fait tomber media-demandes le 27/12 à 14:40 ; le verrou ne couvrait que les suites.
#   essai-lourd.sh <commande> [arguments…]
# - attend que le verrou soit libre (ESSAI_LOURD_ATTENTE secondes, 1800 par défaut), puis lance la commande en nice 15 et E/S « idle » ;
#   les processus enfants (renderers Chromium compris) héritent de ces priorités au lancement ;
# - attente épuisée : code 75 (EX_TEMPFAIL), rien lancé, et le porteur du verrou est cité ;
# - appelé depuis une série d'une suite (TESTS_SUITE_PARENT posé par tout-lancer) : la suite tient déjà le verrou, pas de nouvelle attente.
# Code de sortie : celui de la commande.
set -u
[ $# -ge 1 ] || { echo "usage : essai-lourd.sh <commande> [arguments…]" >&2; exit 2; }
VERROU=${TESTS_SUITE_VERROU:-/var/lib/media-tests-nuit/.suite-machine}
ATTENTE=${ESSAI_LOURD_ATTENTE:-1800}
bas() { exec nice -n 15 ionice -c3 "$@"; }
if [ -n "${TESTS_SUITE_PARENT:-}" ]; then bas "$@"; fi
mkdir -p "$(dirname "$VERROU")"
exec 9>>"$VERROU"
if ! flock -n 9; then
	echo "essai-lourd : une suite ou un essai lourd tourne ($(cat "$VERROU.qui" 2>/dev/null || echo inconnu)) : attente de sa fin (au plus ${ATTENTE} s)" >&2
	if ! flock -w "$ATTENTE" 9; then
		echo "essai-lourd : verrou toujours pris après ${ATTENTE} s ($(cat "$VERROU.qui" 2>/dev/null || echo inconnu)) : rien lancé" >&2
		exit 75
	fi
fi
printf 'pid %s, essai lourd %s, depuis %s\n' "$$" "$(basename "$1")" "$(date +%H:%M)" > "$VERROU.qui.tmp" 2>/dev/null && mv -f "$VERROU.qui.tmp" "$VERROU.qui"
# le descripteur 9 (verrou) reste ouvert dans la commande : le verrou est rendu quand elle se termine, enfants compris
bas "$@"
