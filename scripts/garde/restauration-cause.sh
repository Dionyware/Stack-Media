#!/usr/bin/env bash
# restauration-cause.sh (auto-reparation-20261226, lot M point 3) : CAUSE d'un échec de media-restauration-essai, remise dans le journal.
# Pourquoi : restauration-essai-complet.sh envoie toute sa sortie (erreurs comprises) dans rapport.txt par « exec > >(tee …) 2>&1 », donc vers la
# sortie STANDARD de l'unité, que 60-journal-erreurs-socle-20261224.conf écarte (StandardOutput=null). L'échec du 23/12 05:53 n'a laissé que
# « status=1/FAILURE » ; la cause (prowlarr.indexer : TimeoutError dans la copie hors ligne) n'était que dans le rapport.
# Lancé en ExecStopPost (drop-in 70-cause-echec-20261226.conf), APRÈS le nettoyage : si l'unité a échoué ($SERVICE_RESULT ≠ success), écrit sur la
# sortie d'erreur (gardée au niveau notice) au plus 3 lignes : les points en échec du dernier rapport, puis le verdict. journal-erreurs-unites.py
# garde les 3 dernières lignes d'erreur de l'unité avant « Failed with result » : la cause entre ainsi dans erreurs.json.
# Lecture seule ; aucun secret (le rapport n'en contient pas ; masquage de prudence des mots-clés jeton/clé/mot de passe).
#   restauration-cause.sh            (en ExecStopPost : lit SERVICE_RESULT, EXIT_STATUS posés par systemd)
#   ESSAI_RAPPORTS=…  RESTAU_MAINTENANT=epoch  (essais)
set -uo pipefail
export LC_ALL=C.UTF-8
RAPPORTS=${ESSAI_RAPPORTS:-/var/lib/media-restauration-essai}
MAINTENANT=${RESTAU_MAINTENANT:-$(date +%s)}
[[ ${SERVICE_RESULT:-success} == success ]] && exit 0
# vague-20261227 : mot-clé entier (\b : « cleanuparr » n'est pas « clé ») et valeur collée au « = » masquée (avant : « apikey=abc » restait lisible)
masquer() { sed -E 's/\b((token|jeton|apikey|api_key|password|mot.de.passe|secret|cl[eé])\b[^[:space:]:=]*[ :=]+)[^[:space:]]+/\1***/Ig' | cut -c1-200; }
r=$(ls -1d "$RAPPORTS"/[0-9]*-[0-9]*/ 2>/dev/null | sort | tail -1); r=${r%/}
if [[ -z $r || ! -f $r/rapport.txt ]] || (( MAINTENANT - $(stat -c %Y "$r/rapport.txt") > 45 * 60 )); then
  echo "essai de restauration en échec (${SERVICE_RESULT:-?}, code ${EXIT_STATUS:-?}) avant tout rapport : voir les lignes d'erreur précédentes (archive, clé, place, essai déjà en cours)" >&2
  exit 0
fi
f=$r/rapport.txt
# points en échec : comparaison (« KO »), ÉCHEC/ERREUR/FUITE écrits par le script, « RESTE » du nettoyage, pile réelle modifiée
mapfile -t L < <(grep -E ' KO( |$)|ÉCHEC|ERREUR|FUITE|RESTE |ATTENTION' "$f" | grep -vE '^\s*[0-9]+ point\(s\) KO' | sed -E 's/[[:space:]]+/ /g; s/^ //' | masquer | head -2)
v=$(grep -E 'VERDICT' "$f" | tail -1 | sed -E 's/^\[[^]]*\] //; s/ ; rapport .*//' | masquer)
for l in "${L[@]}"; do echo "essai de restauration : $l" >&2; done
echo "essai de restauration (${SERVICE_RESULT:-?}, code ${EXIT_STATUS:-?}) : ${v:-pas de verdict (arrêt en cours de route)} ; rapport $(basename "$r")/rapport.txt" >&2
exit 0
