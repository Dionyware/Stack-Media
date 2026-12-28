#!/usr/bin/env bash
# ba-hors-biblio-box.sh : met à jour sur la box l'add-on plugin.video.bandes.annonces 1.0.5 -> 1.0.6 (27/12/2026, ba-hors-biblio-20261227).
#   Seuls main.py et addon.xml changent (message « Préparation de la bande-annonce » au premier appui, nouvel essai sur 503, message 502).
#   Rien d'autre : ni config.json (jeton), ni service.py, ni TMDb Helper, ni AF3, ni ReloadSkin, ni redémarrage de Kodi.
#   --simuler    contrôles seulement (identité, lecture, inactivité, verrou, empreintes avant/après) : aucune écriture
#   --appliquer  copie datée des 2 fichiers (box : /storage/backup-claude-<horodatage>-ba/ ; station : sauvegardes/ba-hors-biblio-<horodatage>/),
#                pose atomique des 2 fichiers, UpdateLocalAddons, contrôle de la version 1.0.6
#   --retour [DOSSIER]  remet les 2 fichiers de la copie (par défaut la plus récente sur la box), UpdateLocalAddons
# Garde-fous : CoreELEC vérifiée ; aucune écriture pendant une lecture (pause comprise) ; 120 s d'inactivité (deux contrôles à 20 s) ;
#   KODI-VERROU pris pendant l'écriture seulement (refus s'il est tenu) ; secrets jamais affichés (outils/box/kodi-rssh.sh, kodi-rpc.py).
set -euo pipefail
PILE=/srv/media-stack; RACINE=$(cd "$(dirname "$0")/.." && pwd); KIT=$RACINE/plan/am6b/kit/plugin.video.bandes.annonces
VERROU=$PILE/KODI-VERROU; ID=plugin.video.bandes.annonces; AD=/storage/.kodi/addons/$ID; FICHIERS="main.py addon.xml"
MODE=${1:-}; [[ $MODE == --simuler || $MODE == --appliquer || $MODE == --retour ]] || { echo "mode attendu : --simuler | --appliquer | --retour [DOSSIER]" >&2; exit 2; }
die() { echo "ERREUR : $*" >&2; exit 1; }; info() { echo "  $*"; }
rs() { bash "$PILE/outils/box/kodi-rssh.sh" "$@"; }
rpc() { python3 -I "$PILE/outils/box/kodi-rpc.py" "$@"; }
VERROU_POSE=0; trap '[[ $VERROU_POSE == 1 ]] && rm -f "$VERROU"' EXIT
libre() {   # aucune lecture (pause comprise) ET 120 s sans appui
  [[ $(rpc Player.GetActivePlayers) == *'"result": []'* ]] || return 1
  [[ $(rpc XBMC.GetInfoBooleans '{"booleans":["System.IdleTime(120)"]}') == *'"System.IdleTime(120)": true'* ]]
}
echo "== Contrôles"
[[ $(rs hostname) == CoreELEC ]] || die "hostname inattendu : ce n'est pas la box CoreELEC"
rs 'grep -q "^NAME=\"CoreELEC\"" /etc/os-release' || die "os-release : pas CoreELEC"
info "identité CoreELEC confirmée"
info "version installée : $(rpc Addons.GetAddonDetails "{\"addonid\":\"$ID\",\"properties\":[\"version\",\"enabled\"]}" | grep -o '"version": "[^"]*"\|"enabled": [a-z]*' | tr '\n' ' ')"
for f in $FICHIERS; do info "$f : box $(rs "md5sum $AD/$f" | cut -c1-12) / dépôt $(md5sum "$KIT/$f" | cut -c1-12)"; done
if [[ $MODE == --simuler ]]; then
  libre && info "box libre (aucune lecture, 120 s sans appui)" || info "box occupée ou active : --appliquer attendrait"
  info "verrou : $( [[ -e $VERROU ]] && echo "tenu ($(head -c 80 "$VERROU"))" || echo libre )"
  echo "(simulation : rien écrit)"; exit 0
fi
echo "== Attente de la box libre (jusqu'à 30 min)"
ok=0; for i in $(seq 1 90); do if libre; then ok=$((ok + 1)); [[ $ok -ge 2 ]] && break; else ok=0; fi; sleep 20; done
[[ $ok -ge 2 ]] || die "box jamais libre pendant 30 min : rien écrit"
( set -o noclobber; echo "agent ba-hors-biblio $(date +%FT%T) (add-on bandes-annonces 1.0.6)" > "$VERROU" ) 2>/dev/null || die "KODI-VERROU tenu : $(head -c 80 "$VERROU") : rien écrit"
VERROU_POSE=1; libre || die "activité sur la box entre-temps : rien écrit"
TS=$(date +%Y%m%d-%H%M%S)
if [[ $MODE == --appliquer ]]; then
  echo "== Écriture"
  SB=/storage/backup-claude-$TS-ba; SL=$PILE/sauvegardes/ba-hors-biblio-$TS; mkdir -p "$SL"
  rs "mkdir -p $SB && cp -p $AD/main.py $AD/addon.xml $SB/"
  for f in $FICHIERS; do rs "cat $AD/$f" > "$SL/$f.avant"; done
  info "copies avant : box $SB/ ; station $SL/"
  for f in $FICHIERS; do rs "cat > $AD/$f.new && mv -f $AD/$f.new $AD/$f" < "$KIT/$f"; done
  info "main.py et addon.xml posés"
else
  echo "== Retour arrière"
  SB=${2:-$(rs 'ls -d /storage/backup-claude-*-ba 2>/dev/null | sort | tail -1')}
  [[ -n $SB ]] && rs "[ -f $SB/main.py ] && [ -f $SB/addon.xml ]" || die "copie introuvable sur la box ($SB)"
  for f in $FICHIERS; do rs "cp -p $SB/$f $AD/$f.new && mv -f $AD/$f.new $AD/$f"; done
  info "fichiers remis depuis $SB"
fi
rs 'kodi-send --action="UpdateLocalAddons" >/dev/null 2>&1 || true'; sleep 6
info "version maintenant : $(rpc Addons.GetAddonDetails "{\"addonid\":\"$ID\",\"properties\":[\"version\",\"enabled\"]}" | grep -o '"version": "[^"]*"\|"enabled": [a-z]*' | tr '\n' ' ')"
rm -f "$VERROU"; VERROU_POSE=0; echo "verrou levé"
