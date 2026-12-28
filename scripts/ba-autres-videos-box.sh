#!/usr/bin/env bash
# ba-autres-videos-box.sh : liste « Autres vidéos » (teasers, extraits, featurettes de TMDb) lue par la station (27/12/2026, ba-autres-videos-20261227).
#   Add-on plugin.video.bandes.annonces 1.0.6 -> 1.0.7 (main.py, service.py, addon.xml, + reecritures.py) et réécriture « autres-videos »
#   de TMDb Helper (baseview_factories/concrete_classes/videos.py), posée par reecritures.py (motif reconnu, jamais le fichier entier).
#   Rien d'autre : ni config.json (jeton), ni AF3, ni ReloadSkin, ni redémarrage de Kodi, ni (dés)activation d'add-on à la pose.
#
#   --controler  LECTURE SEULE, sans attente : versions, et pour chaque réécriture (principale-fiches, principale-memorisees, autres-videos)
#                « pose » / « absent » / « version inconnue » (motif d'origine introuvable : nouvelle version de TMDb Helper)
#   --simuler    --controler + inactivité, verrou, empreintes box/dépôt : aucune écriture
#   --appliquer  copies datées (box /storage/backup-claude-<horodatage>-ba-autres/, station sauvegardes/ba-autres-videos-<horodatage>/),
#                pose atomique des 4 fichiers de l'add-on, UpdateLocalAddons, puis repose des réécritures de TMDb Helper
#   --reposer    seulement les réécritures de TMDb Helper (après une mise à jour de TMDb Helper ou d'AF3), copie datée avant ;
#                motif introuvable = refus propre pour ce fichier (code 3), rien écrit dedans
#   --retour [DOSSIER]  retire la réécriture « autres-videos » (remplacement inverse) et remet les fichiers de l'add-on de la copie
#                (par défaut la plus récente sur la box) ; reecritures.py retiré s'il n'existait pas avant ; le service de l'add-on est
#                redémarré (désactivation/activation) pour ne pas reposer la réécriture. Les réécritures de la bande-annonce principale
#                restent (retrait : scripts/trailers-box.sh --retour).
# Garde-fous : CoreELEC vérifiée ; aucune écriture pendant une lecture (pause comprise) ; 120 s d'inactivité (deux contrôles à 20 s) ;
#   KODI-VERROU pris en noclobber pendant l'écriture seulement : s'il est tenu par un autre, ATTENTE (jamais forcé) ; secrets jamais affichés.
set -euo pipefail
PILE=/srv/media-stack; RACINE=$(cd "$(dirname "$0")/.." && pwd); KIT=$RACINE/plan/am6b/kit/plugin.video.bandes.annonces
VERROU=$PILE/KODI-VERROU; ID=plugin.video.bandes.annonces; AD=/storage/.kodi/addons/$ID
TMDBH=/storage/.kodi/addons/plugin.video.themoviedb.helper
DB=$TMDBH/resources/tmdbhelper/lib/items/database
TMDB_FICHIERS="$DB/baseview_factories/concrete_classes/videos.py $DB/itemmeta_factories/concrete_classes/baseroutes.py $DB/details/storedmetadata.py"
FICHIERS="main.py service.py addon.xml reecritures.py"
MODE=${1:-}
case $MODE in --controler|--simuler|--appliquer|--reposer|--retour) ;; *) echo "mode attendu : --controler | --simuler | --appliquer | --reposer | --retour [DOSSIER]" >&2; exit 2;; esac
die() { echo "ERREUR : $*" >&2; exit 1; }; info() { echo "  $*"; }
rs() { bash "$PILE/outils/box/kodi-rssh.sh" "$@"; }
rpc() { python3 -I "$PILE/outils/box/kodi-rpc.py" "$@"; }
VERROU_POSE=0; trap '[[ $VERROU_POSE == 1 ]] && rm -f "$VERROU"' EXIT
libre() {   # aucune lecture (pause comprise) ET 120 s sans appui
  [[ $(rpc Player.GetActivePlayers) == *'"result": []'* ]] || return 1
  [[ $(rpc XBMC.GetInfoBooleans '{"booleans":["System.IdleTime(120)"]}') == *'"System.IdleTime(120)": true'* ]]
}
version() { rpc Addons.GetAddonDetails "{\"addonid\":\"$1\",\"properties\":[\"version\",\"enabled\"]}" | grep -o '"version": "[^"]*"\|"enabled": [a-z]*' | tr '\n' ' '; }
reecr() {   # reecritures.py du DÉPÔT exécuté sur la box (python3 de CoreELEC), envoyé sur l'entrée standard : rien n'est copié pour un contrôle
  rs "python3 - $1 $TMDBH" < "$KIT/reecritures.py"
}
heure() { date '+%Y-%m-%d %H:%M:%S'; }

echo "== Contrôles"
[[ $(rs hostname) == CoreELEC ]] || die "hostname inattendu : ce n'est pas la box CoreELEC"
rs 'grep -q "^NAME=\"CoreELEC\"" /etc/os-release' || die "os-release : pas CoreELEC"
info "identité CoreELEC confirmée"
info "TMDb Helper : $(version plugin.video.themoviedb.helper)"
info "$ID : $(version $ID) (dépôt : $(grep -o 'version="[0-9.]*"' "$KIT/addon.xml" | sed -n 2p))"
echo "== Réécritures de TMDb Helper (lecture seule)"
reecr controler | sed 's/^/  /' || true
if [[ $MODE == --controler ]]; then exit 0; fi
for f in $FICHIERS; do info "$f : box $(rs "[ -f $AD/$f ] && md5sum $AD/$f | cut -c1-12 || echo absent") / dépôt $(md5sum "$KIT/$f" | cut -c1-12)"; done
if [[ $MODE == --simuler ]]; then
  libre && info "box libre (aucune lecture, 120 s sans appui)" || info "box occupée ou active : les modes d'écriture attendraient"
  info "verrou : $( [[ -e $VERROU ]] && echo "tenu ($(head -c 80 "$VERROU"))" || echo libre )"
  echo "(simulation : rien écrit)"; exit 0
fi

echo "== Attente de la box libre et du verrou (jusqu'à 60 min ; un verrou tenu par un autre n'est jamais forcé)"
pris=0
for i in $(seq 1 180); do
  if libre && sleep 20 && libre; then
    if ( set -o noclobber; echo "agent ba-autres-videos $(date +%FT%T) (add-on bandes-annonces 1.0.7, autres vidéos)" > "$VERROU" ) 2>/dev/null; then
      VERROU_POSE=1
      if libre; then pris=1; break; fi
      rm -f "$VERROU"; VERROU_POSE=0
    elif (( i == 1 || i % 15 == 0 )); then info "verrou tenu par : $(head -c 80 "$VERROU" 2>/dev/null) : attente"; fi
  fi
  sleep 20
done
[[ $pris == 1 ]] || die "box jamais libre ou verrou jamais disponible pendant 60 min : rien écrit"
info "verrou pris à $(heure)"
TS=$(date +%Y%m%d-%H%M%S); SB=/storage/backup-claude-$TS-ba-autres; SL=$PILE/sauvegardes/ba-autres-videos-$TS

sauver_tmdbh() {
  mkdir -p "$SL"; rs "mkdir -p $SB"
  local f; for f in $TMDB_FICHIERS; do
    if rs "[ -f $f ]"; then rs "cp -p $f $SB/$(basename "$f")"; rs "cat $f" > "$SL/$(basename "$f").avant"; fi
  done
}
reposer() {
  sauver_tmdbh
  info "copie avant de videos.py, baseroutes.py, storedmetadata.py : box $SB/ ; station $SL/"
  local code=0; echo "  [$(heure)] écriture : réécritures de TMDb Helper"
  reecr appliquer | sed 's/^/    /' || code=$?
  [[ $code == 0 ]] || info "au moins une réécriture refusée (motif introuvable) : fichier concerné laissé intact"
  return 0
}

case $MODE in
--appliquer)
  echo "== Écriture"
  mkdir -p "$SL"; rs "mkdir -p $SB"
  for f in $FICHIERS; do
    if rs "[ -f $AD/$f ]"; then rs "cp -p $AD/$f $SB/$f"; rs "cat $AD/$f" > "$SL/$f.avant"; else rs "echo absent > $SB/$f.absent"; echo absent > "$SL/$f.absent"; fi
  done
  info "copies avant de l'add-on : box $SB/ ; station $SL/"
  echo "  [$(heure)] écriture : add-on ($FICHIERS)"
  for f in reecritures.py main.py service.py addon.xml; do rs "cat > $AD/$f.new && mv -f $AD/$f.new $AD/$f" < "$KIT/$f"; done
  rs 'kodi-send --action="UpdateLocalAddons" >/dev/null 2>&1 || true'; sleep 6
  info "add-on maintenant : $(version $ID)"
  reposer ;;
--reposer)
  echo "== Repose des réécritures"
  reposer ;;
--retour)
  echo "== Retour arrière"
  SBR=${2:-$(rs 'ls -d /storage/backup-claude-*-ba-autres 2>/dev/null | sort | tail -1')}
  [[ -n $SBR ]] && rs "[ -f $SBR/main.py ] && [ -f $SBR/addon.xml ] && [ -f $SBR/service.py ]" || die "copie de l'add-on introuvable sur la box ($SBR)"
  echo "  [$(heure)] écriture : add-on remis depuis $SBR"
  for f in $FICHIERS; do
    if rs "[ -f $SBR/$f ]"; then rs "cp -p $SBR/$f $AD/$f.new && mv -f $AD/$f.new $AD/$f"
    elif rs "[ -f $SBR/$f.absent ]"; then rs "rm -f $AD/$f"; fi
  done
  rs 'kodi-send --action="UpdateLocalAddons" >/dev/null 2>&1 || true'; sleep 6
  # le service en mémoire (1.0.7) reposerait la réécriture : redémarrage du service de l'add-on avant de la retirer
  rpc Addons.SetAddonEnabled "{\"addonid\":\"$ID\",\"enabled\":false}" >/dev/null; sleep 3
  rpc Addons.SetAddonEnabled "{\"addonid\":\"$ID\",\"enabled\":true}" >/dev/null; sleep 3
  echo "  [$(heure)] écriture : réécriture « autres-videos » retirée"
  reecr retour-autres | sed 's/^/    /' || true
  info "add-on maintenant : $(version $ID)" ;;
esac
rm -f "$VERROU"; VERROU_POSE=0; echo "verrou levé à $(heure)"
