#!/usr/bin/env bash
# skin-candidate-box.sh : pose sur la box d'une version candidate du skin préparée par skin-suivi.py (af3-suivi, 27/12/2026).
# JAMAIS lancé tout seul : seulement après accord de jmorin, personne ne regardant la box.
#   --simuler   MANIFESTE.json   reconstruit la candidate à la station (URL et empreintes du manifeste) et compare les versions de la box ;
#                                LECTURE SEULE sur la box
#   --appliquer MANIFESTE.json   reconstruit, envoie, vérifie chaque fichier, arrête Kodi, met de côté les dossiers actuels (skin et dépendances)
#                                et une copie des réglages du skin et d'Addons33.db, installe, redémarre Kodi, contrôle (skin chargé, versions).
#                                Kodi muet, ou skin refusé par Kodi : retour automatique. Rafraîchit la copie locale lue par af3-lint
#                                (sauvegardes/af3-copie ; l'ancienne est gardée à côté, « af3-copie-avant-<HORODATAGE> »)
#   --controler MANIFESTE.json   refait seulement le contrôle d'après pose (lecture seule)
#   --retour    HORODATAGE       remet les dossiers et réglages mis de côté par --appliquer (horodatage affiché à la fin de la pose)
# Le skin reconstruit ses menus et widgets à son premier chargement (1 à 2 min, profil par profil), comme après une mise à jour normale.
# TMDb Helper n'est jamais mis à jour ici : ses correctifs ont leurs outils (af3-patchs.sh, ba-autres-videos-box.sh --reposer).
# Rien n'est supprimé sur la box : l'ancien est déplacé dans backup-claude-<HORODATAGE>-skin, le nouveau aussi en cas de retour.
# Garde : garde-kodi.sh (lecture, KODI-VERROU, absence, 2 min sans appui). Code 75 = pas maintenant.
# Essais : BOX_RSSH, BOX_ST, SKIN_SUIVI, COPIE_LINT, ATTENTE_TOURS, ATTENTE_PAS, GARDE_KODI_RPC, GARDE_KODI_VERROU.
set -euo pipefail
umask 077
ICI=$(cd "$(dirname "$0")" && pwd)
ST=${BOX_ST:-/storage}; COPIE=${COPIE_LINT:-/srv/media-stack/sauvegardes/af3-copie}; AD=$ST/.kodi/addons; UD=$ST/.kodi/userdata
MODE=${1:-}; ARG=${2:-}; VALIDE=0
case $MODE in
  --simuler|--appliquer|--controler) [[ $# -eq 2 && -f $ARG ]] && VALIDE=1 ;;
  --retour) [[ $# -eq 2 && $ARG =~ ^[0-9]{8}-[0-9]{6}$ ]] && VALIDE=1 ;;
esac
[[ $VALIDE == 1 ]] || { echo "usage : $0 --simuler|--appliquer|--controler MANIFESTE.json | --retour HORODATAGE" >&2; exit 2; }
# shellcheck source=/dev/null
. "$ICI/garde-kodi.sh"
[[ -e $GK_ABSENTE ]] && gk_refuser "box en pause d'absence : rien n'est envoyé"
die() { echo "ERREUR : $*" >&2; exit 1; }
rs() { if [[ -n ${BOX_RSSH:-} ]]; then "$BOX_RSSH" "$@"; else bash "$ICI/../outils/box/kodi-rssh.sh" "$@"; fi; }
TS=""; T=$(mktemp -d /var/tmp/skin-candidate.XXXXXX); ARRETE=0; B=""; POSE=0
fin() {   # sortie quelle qu'en soit la cause : ancienne version remise si la pose est restée au milieu, Kodi relancé, verrou rendu
  local c=$?
  trap - EXIT
  if [[ $POSE == 1 ]]; then
    echo "pose inachevée : ancienne version remise" >&2
    if [[ $ARRETE == 0 ]]; then ARRETE=1; rs 'systemctl stop kodi; sleep 5' </dev/null || true; fi
    remettre "$B" || echo "À FAIRE À LA MAIN : $0 --retour $TS" >&2
  fi
  if [[ $ARRETE == 1 ]]; then rs 'systemctl start kodi' </dev/null || echo "Kodi n'a pas pu être relancé" >&2; fi
  gk_rendre_verrou
  rm -rf "${T:?}"
  exit $c
}
trap fin EXIT
trap 'exit 130' INT TERM HUP
arreter() {   # noté AVANT la commande : une coupure au milieu ne laisse pas la télé sans Kodi
  ARRETE=1
  rs 'systemctl stop kodi; i=0; while pidof kodi.bin >/dev/null 2>&1; do i=$((i+1)); [ $i -gt 40 ] && exit 1; sleep 1; done' </dev/null || die "Kodi ne s'arrête pas"
}
demarrer() { rs 'systemctl start kodi' </dev/null; ARRETE=0; }
attendre() { local i; for ((i=0; i<${ATTENTE_TOURS:-36}; i++)); do sleep "${ATTENTE_PAS:-5}"; [[ $(gk_etat) =~ ^(libre|lecture)$ ]] && return 0; done; return 1; }
remettre() {   # $1 = mise de côté. Peut être rejoué : un dossier n'est rendu que s'il est encore de côté.
  rs "set -e; B=$1; [ -f \$B/liste ]; mkdir -p \$B/retire
    for i in \$(cat \$B/liste); do
      if [ -d \$B/addons/\$i ]; then
        if [ -d $AD/\$i ]; then mv $AD/\$i \$B/retire/\$i.\$\$; fi
        mv \$B/addons/\$i $AD/\$i
      fi
    done
    if [ -f \$B/reglages.tar ] && [ ! -e \$B/reglages.rendus ]; then tar -C $UD -xpf \$B/reglages.tar; : > \$B/reglages.rendus; fi
    sync" </dev/null
}
controler() {   # skin réellement chargé par Kodi, versions vues par Kodi, menus reconstruits. 0 = bon, 1 = mauvais (retour), 2 = à regarder
  local r i v n=0 c=0
  for ((n=0; n<${ATTENTE_TOURS:-36}; n++)); do
    r=$(gk_rpc GUI.GetProperties '{"properties":["skin"]}' 2>/dev/null || true)
    [[ $r == *"\"id\": \"$SKIN\""* || $r == *"\"id\":\"$SKIN\""* ]] && break
    sleep "${ATTENTE_PAS:-5}"
  done
  [[ $r == *"$SKIN\""* ]] || { echo "  ÉCART : Kodi n'a pas chargé $SKIN"; return 1; }
  echo "  ok : Kodi affiche $SKIN"
  while read -r i v; do
    r=$(gk_rpc Addons.GetAddonDetails "{\"addonid\":\"$i\",\"properties\":[\"version\",\"enabled\"]}" 2>/dev/null | tr -d ' ' || true)
    if [[ $r == *"\"version\":\"$v\""* && $r == *'"enabled":true'* ]]; then echo "  ok : $i $v actif"; else echo "  ÉCART : $i n'est pas en $v actif"; c=1; fi
  done <<<"$IDS"
  [[ $c == 0 ]] || return 1
  for ((n=0; n<${ATTENTE_TOURS:-36}; n++)); do
    rs "[ -f $AD/$SKIN/1080i/script-skinvariables-generator-includes-.xml ]" </dev/null && { echo "  ok : menus et widgets reconstruits par le skin"; return 0; }
    sleep "${ATTENTE_PAS:-5}"
  done
  echo "  À REGARDER : menus pas encore reconstruits (choisir le profil à la télé si Kodi le demande, attendre 2 min, puis --controler)"
  return 2
}

[[ $(rs hostname </dev/null) == CoreELEC ]] || die "ce n'est pas la box CoreELEC (ou elle ne répond pas)"
if [[ $MODE == --retour ]]; then
  TS=$ARG; B=$ST/backup-claude-$TS-skin
  rs "[ -f $B/liste ]" </dev/null || die "$B introuvable sur la box"
  gk_garder skin-candidate 0 "retour $TS"
  arreter; remettre "$B" || die "retour incomplet : relancer la même commande"
  demarrer
  if [[ -d $COPIE-avant-$TS ]]; then
    if [[ -d $COPIE ]]; then mv "$COPIE" "$COPIE-retire-$TS-$$"; fi
    mv "$COPIE-avant-$TS" "$COPIE"; echo "copie locale d'avant remise ($COPIE)"
  fi
  attendre || die "dossiers remis, mais Kodi ne répond pas encore : regarder la télé"
  echo "retour fait : Kodi répond. Remettre aussi les anciennes versions dans plan/am6b/kit/af3-patchs/versions-attendues.txt si elles ont été changées."
  exit 0
fi

IDS=$(python3 -I - "$ARG" <<'P'
import json, re, sys
m = json.load(open(sys.argv[1], encoding="utf-8"))
d = {m["id"]: m["version"], **{i: x["version"] for i, x in m["dependances_a_mettre_a_jour"].items()}}
if not m["prete"] or not all(re.fullmatch(r"[a-z0-9][a-z0-9._]*", i) and re.fullmatch(r"[0-9][0-9A-Za-z.+~]*", v) for i, v in d.items()):
    sys.exit("candidate incomplète ou manifeste inattendu")
if "plugin.video.themoviedb.helper" in d:
    sys.exit("cette version demande un autre TMDb Helper : à traiter à part avant (correctifs TMDBH-FR et bandes-annonces)")
for i, v in d.items():
    print(i, v)
P
) || die "manifeste refusé"
SKIN=${IDS%% *}
if [[ $MODE == --controler ]]; then controler; exit $?; fi

echo "== Versions : box -> candidate"
while read -r i v; do
  b=$(rs "cat $AD/$i/addon.xml" </dev/null 2>/dev/null | python3 -I -c 'import sys,xml.etree.ElementTree as E; print(E.fromstring(sys.stdin.buffer.read()).get("version"))' 2>/dev/null || true)
  echo "  $i : ${b:-absent ou illisible} -> $v"
done <<<"$IDS"
echo "== Construction à la station (téléchargements vérifiés par empreinte)"
python3 -I "${SKIN_SUIVI:-$ICI/skin-suivi.py}" --construire "$ARG" "$T/c" --avec-dependances
BESOIN=$(( $(du -sm "$T/c" | cut -f1) + 200 ))
LIBRE=$(rs "df -Pm $ST" </dev/null | awk 'NR==2{print $4}')
[[ $LIBRE =~ ^[0-9]+$ && $LIBRE -gt $BESOIN ]] || die "place insuffisante sur la box (${LIBRE:-?} Mo libres, $BESOIN nécessaires)"
if [[ $MODE == --simuler ]]; then echo "simulation : $BESOIN Mo nécessaires, $LIBRE libres ; état de la box : $(gk_etat) ; rien d'écrit"; exit 0; fi

[[ -e $GK_VERROU ]] && gk_refuser "KODI-VERROU déjà pris : rien n'est envoyé"
gk_exiger_libre 0
TS=$(date +%Y%m%d-%H%M%S); B=$ST/backup-claude-$TS-skin; N=$ST/.skin-candidate-$TS
chmod -R u=rwX,go=rX "$T/c"
(cd "$T/c" && find . -type f -print0 | sort -z | xargs -0 md5sum) > "$T/sommes"
echo "== Envoi (Kodi continue de tourner)"
tar -C "$T/c" -cf - . | rs "mkdir -p $N && tar -C $N -xf -"
rs "cat > $N/.sommes" < "$T/sommes"
rs "cd $N && md5sum -c .sommes >/dev/null 2>&1" </dev/null || die "copie abîmée pendant l'envoi : rien n'a été changé (dossier d'envoi à retirer : $N)"
gk_garder skin-candidate 0 "pose de $SKIN"
arreter
echo "== Pose (mise de côté : $B)"
LISTE=$(cut -d' ' -f1 <<<"$IDS" | tr '\n' ' ')
rs "set -e; mkdir $B; mkdir $B/addons; cp -p $UD/Database/Addons33.db $B/; cd $UD
  l=; for p in addon_data/$SKIN addon_data/script.skinvariables profiles/*/addon_data/$SKIN profiles/*/addon_data/script.skinvariables; do if [ -d \$p ]; then l=\"\$l \$p\"; fi; done
  if [ -n \"\$l\" ]; then tar -cpf $B/reglages.tar \$l; fi
  echo $LISTE > $B/liste" </dev/null || die "mise de côté impossible : rien n'a été changé"
POSE=1
rs "set -e; for i in $LISTE; do if [ -d $AD/\$i ]; then mv $AD/\$i $B/addons/\$i; fi; mv $N/\$i $AD/\$i; done; mv $N $B/envoi; sync" </dev/null || die "pose interrompue"
demarrer
echo "== Contrôle"
ETAT=1
if attendre; then ETAT=0; controler || ETAT=$?; fi
if [[ $ETAT == 1 ]]; then echo "contrôle mauvais : retour automatique" >&2; arreter; exit 1; fi   # fin() remet l'ancienne version et relance Kodi
POSE=0
if mkdir -p "$COPIE-neuf-$TS" && cp -a "$T/c/$SKIN" "$COPIE-neuf-$TS/" && { [[ ! -d $COPIE ]] || mv "$COPIE" "$COPIE-avant-$TS"; } && mv "$COPIE-neuf-$TS" "$COPIE"; then
  echo "copie locale pour af3-lint rafraîchie ($COPIE)"
else echo "ATTENTION : copie locale pour af3-lint non rafraîchie ($COPIE)" >&2; fi
echo "posé. Retour : bash $ICI/skin-candidate-box.sh --retour $TS"
echo "à faire ensuite : versions dans plan/am6b/kit/af3-patchs/versions-attendues.txt, puis scripts/af3-patchs.sh --verifier"
