#!/usr/bin/env bash
# sauvegarde-github.sh : copie HORS STATION, chaque nuit, des sauvegardes de la pile média vers un dépôt GitHub PRIVÉ (correctifs B, 26/12/2026,
# accord de jmorin). Les archives vont en pièces jointes de Releases (une par nuit), jamais dans l'historique git.
#
#   sauvegarde-github.sh --simuler     dit ce qui serait envoyé (fichiers, tailles, dépôt privé ou non) ; n'écrit rien, n'envoie rien
#   sauvegarde-github.sh --appliquer   paquet chiffré, contrôles, envoi en Release « sauv-AAAAMMJJ-HHMMSS », rétention des 7 dernières
#   sauvegarde-github.sh --restaurer-essai [tag]   télécharge la Release (la dernière par défaut), déchiffre, tar -t, vérifie les sommes,
#                                      puis « sauvegarder-configs.sh --verifier » sur l'archive de configuration récupérée ; n'écrit que dans un dossier jetable
#   sauvegarde-github.sh --retour      désactive seulement le minuteur (systemctl disable --now media-sauvegarde-github.timer) ;
#                                      le dépôt et ses Releases restent : leur suppression est MANUELLE (page GitHub du dépôt, Settings)
#
# Contenu du paquet (tar sans compression, les pièces le sont déjà), puis gpg --symmetric AES256 :
#   - la dernière archive de configuration de sauvegarder-configs.sh (media-config-*.tar.zst.gpg + .sha256, lue sur le NVMe /var/lib/media-sauvegardes) :
#     configurations, secrets/, bases SQLite des *arr et de la page, scripts, plan, unités ;
#   - la dernière sauvegarde de la box (sauvegarde-box.sh : box-*.tar.zst + .sha256 + .addons.txt + .build.json, /var/lib/media-sauvegardes/box) ;
#   - secrets/sauvegarde-config.cle (clé de l'archive de configuration, exclue de celle-ci) : une seule phrase suffit ainsi pour tout relire ;
#   - LISEZMOI.txt (marche à suivre de restauration, sans aucun secret).
# Phrase de passe : secrets/sauvegarde-github.phrase (600, hors git, jamais affichée). ELLE DOIT AUSSI EXISTER HORS DE LA STATION
#   (gestionnaire de mots de passe de jmorin) : sinon la copie distante est illisible le jour où la station est perdue.
# Jeton GitHub : secrets/github-token (jamais affiché ; passé à curl par -K sur un descripteur, jamais en argument).
# Garde-fous : le dépôt doit répondre private:true AVANT tout envoi (sinon arrêt, code 3) ; chaque pièce doit commencer par un en-tête gpg
#   (paquet chiffré symétrique) avant envoi ; découpe en morceaux de 1 900 Mio (limite GitHub : 2 Gio par pièce jointe).
# Codes : 0 fait, 1 erreur, 2 usage, 3 dépôt non privé ou introuvable (rien n'est envoyé).
set -euo pipefail
export LC_ALL=C.UTF-8 PATH=/usr/sbin:/usr/bin:/sbin:/bin

PILE=/srv/media-stack
DEPOT=${SAUV_GITHUB_DEPOT:?indiquer le dépôt privé, compte/nom}
JETON=${SAUV_GITHUB_JETON:-$PILE/secrets/github-token}
PHRASE=${SAUV_GITHUB_PHRASE:-$PILE/secrets/sauvegarde-github.phrase}
CLE_CONFIG=$PILE/secrets/sauvegarde-config.cle
SRC_CONFIG=${SAUV_GITHUB_SRC_CONFIG:-/var/lib/media-sauvegardes}
SRC_BOX=${SAUV_GITHUB_SRC_BOX:-/var/lib/media-sauvegardes/box}
TRAVAIL=${SAUV_GITHUB_TRAVAIL:-/var/lib/media-sauvegardes-github}
GARDER=${SAUV_GITHUB_GARDER:-7}
MORCEAU=${SAUV_GITHUB_MORCEAU:-1900M}
API=https://api.github.com
UPL=https://uploads.github.com

MODE=${1:-}; ARG=${2:-}
case $MODE in --simuler|--appliquer|--restaurer-essai|--retour) ;; *) echo "mode attendu : --simuler | --appliquer | --restaurer-essai [tag] | --retour" >&2; exit 2;; esac

if [[ $MODE == --retour ]]; then
  systemctl disable --now media-sauvegarde-github.timer
  echo "minuteur désactivé ; le dépôt $DEPOT et ses Releases restent (suppression manuelle seulement)"
  exit 0
fi

gh() {   # gh <curl args...> : appel authentifié ; le jeton ne passe ni en argument ni dans l'environnement
  curl -sS --fail-with-body --retry 3 --retry-delay 5 \
    -K <(printf 'header = "Authorization: Bearer %s"\nheader = "X-GitHub-Api-Version: 2022-11-28"\n' "$(tr -d '\r\n' < "$JETON")") "$@"
}
# sauvegarde-retention-20270102 : 0 = privé (confirmé) ; 1 = NON privé ou introuvable (réponse de GitHub) ; 2 = injoignable (réseau, 5xx,
# réponse illisible). Seul « injoignable » est réessayé ; sans « private: true » confirmé, rien n'est jamais envoyé (échec du 30/12 05:10).
depot_prive_une_fois() {
  local r v
  r=$(gh -H 'Accept: application/vnd.github+json' "$API/repos/$DEPOT" 2>/dev/null) || true
  v=$(jq -r 'if type != "object" then "" elif has("private") then (.private | tostring) else (.message // "") end' <<<"$r" 2>/dev/null) || v=""
  case $v in
    true) return 0 ;;
    false|"Not Found") return 1 ;;
    ""|*"Server Error"*|*"Bad Gateway"*|*"Service Unavailable"*|*"timeout"*|*"Timeout"*) return 2 ;;
    *) echo "GitHub refuse : $v" >&2; return 3 ;;          # jeton refusé ou expiré, quota… : un nouvel essai n'y changerait rien
  esac
}
ATTENTES_DEPOT=${SAUV_GITHUB_ATTENTES:-"60 180 600"}
depot_prive() {   # 0 / 1 / 2 comme depot_prive_une_fois, avec nouveaux essais espacés quand GitHub est injoignable
  local c=0 a
  depot_prive_une_fois || c=$?
  for a in $ATTENTES_DEPOT; do
    [[ $c == 2 ]] || break
    echo "GitHub injoignable : nouvel essai dans $a s" >&2
    sleep "$a"
    c=0; depot_prive_une_fois || c=$?
  done
  return $c
}
raison_depot() { case $1 in 1) echo "NON PRIVÉ ou introuvable (réponse de GitHub)" ;; 3) echo "REFUSÉ par GitHub (jeton ?)" ;; *) echo "INJOIGNABLE après plusieurs essais (réseau ou GitHub)" ;; esac; }
derniere() { ls -1 "$1"/$2 2>/dev/null | sort | tail -1; }
entete_gpg() {    # vrai si le fichier commence par un paquet OpenPGP « clé de session chiffrée symétriquement » (tag 3, ancien 0x8c ou nouveau 0xc3)
  local o; o=$(head -c 1 "$1" | od -An -tx1 | tr -d ' \n')
  [[ $o == 8c || $o == c3 ]]
}

GNUPGHOME=$(mktemp -d /run/media-gnupg-github.XXXXXX); export GNUPGHOME; chmod 700 "$GNUPGHOME"
NETTOYER=("$GNUPGHOME")
fin() { gpgconf --kill gpg-agent >/dev/null 2>&1 || true; rm -rf "${NETTOYER[@]}"; }
trap fin EXIT

# ------------------------------------------------------------------------------------------------ essai de restauration
if [[ $MODE == --restaurer-essai ]]; then
  c=0; depot_prive || c=$?; [[ $c == 0 ]] || { echo "ERREUR : dépôt $DEPOT $(raison_depot $c)" >&2; exit 3; }
  if [[ -n $ARG ]]; then rel=$(gh -H 'Accept: application/vnd.github+json' "$API/repos/$DEPOT/releases/tags/$ARG")
  else rel=$(gh -H 'Accept: application/vnd.github+json' "$API/repos/$DEPOT/releases?per_page=100" | jq 'sort_by(.created_at) | last'); fi
  tag=$(jq -r '.tag_name' <<<"$rel"); echo "Release : $tag"
  mkdir -p "$TRAVAIL"; chmod 700 "$TRAVAIL"
  T=$(mktemp -d "$TRAVAIL/.restauration-essai.XXXXXX"); NETTOYER+=("$T")
  debut=$(date +%s)
  while IFS=$'\t' read -r id nom; do
    gh -L -H 'Accept: application/octet-stream' -o "$T/$nom" "$API/repos/$DEPOT/releases/assets/$id"
    echo "  téléchargé : $nom ($(stat -c %s "$T/$nom") octets)"
  done < <(jq -r '.assets | sort_by(.name)[] | [.id, .name] | @tsv' <<<"$rel")
  (cd "$T" && sha256sum -c --quiet SHA256SUMS) || { echo "ERREUR : sommes des pièces téléchargées incorrectes" >&2; exit 1; }
  echo "  sommes des pièces envoyées : OK"
  entete_gpg "$(ls -1 "$T"/*.gpg* | sort | head -1)" || { echo "ERREUR : pas d'en-tête gpg" >&2; exit 1; }
  echo "  en-tête gpg : OK (aucun octet en clair)"
  mkdir "$T/x"
  cat $(ls -1 "$T"/*.gpg* | sort) | gpg --batch --quiet --no-tty --pinentry-mode loopback --passphrase-file "$PHRASE" --decrypt | tar -xf - -C "$T/x"
  echo "  déchiffré et extrait : $(cd "$T/x" && ls | tr '\n' ' ')"
  (cd "$T/x" && sha256sum -c --quiet media-config-*.tar.zst.gpg.sha256) || { echo "ERREUR : somme de l'archive de configuration" >&2; exit 1; }
  echo "  somme de l'archive de configuration : OK"
  b=$(ls -1 "$T/x"/box-*.tar.zst 2>/dev/null | head -1 || true)
  if [[ -n $b ]]; then
    (cd "$T/x" && sha256sum -c --quiet "$(basename "$b").sha256") || { echo "ERREUR : somme de la box" >&2; exit 1; }
    echo "  box : somme OK, tar -t : $(tar --zstd -tf "$b" | wc -l) entrées"
  fi
  MEDIA_SAUV_CLE="$T/x/sauvegarde-config.cle" "$PILE/scripts/sauvegarder-configs.sh" --verifier "$(ls -1 "$T/x"/media-config-*.tar.zst.gpg)"
  echo "OK : restauration de $tag vérifiée en $(( $(date +%s) - debut )) s"
  exit 0
fi

# ------------------------------------------------------------------------------------------------ simulation / envoi
for f in "$JETON" "$PHRASE" "$CLE_CONFIG"; do [[ -s $f ]] || { echo "ERREUR : fichier absent ou vide : $f" >&2; exit 1; }; done
CONF=$(derniere "$SRC_CONFIG" 'media-config-*.tar.zst.gpg')
[[ -n $CONF && -f $CONF.sha256 ]] || { echo "ERREUR : aucune archive de configuration chiffrée complète dans $SRC_CONFIG" >&2; exit 1; }
(cd "$SRC_CONFIG" && sha256sum -c --quiet "$(basename "$CONF").sha256") || { echo "ERREUR : somme incorrecte : $CONF" >&2; exit 1; }
BOX=$(derniere "$SRC_BOX" 'box-*.tar.zst')
if [[ -n $BOX && -f $BOX.sha256 ]]; then (cd "$SRC_BOX" && sha256sum -c --quiet "$(basename "$BOX").sha256") || { echo "ERREUR : somme incorrecte : $BOX" >&2; exit 1; }
else BOX=""; echo "AVERTISSEMENT : aucune sauvegarde de la box complète dans $SRC_BOX (paquet sans la box)" >&2; fi
age_h=$(( ($(date +%s) - $(stat -c %Y "$CONF")) / 3600 ))
(( age_h <= 30 )) || echo "AVERTISSEMENT : la dernière archive de configuration a $age_h h (sauvegarde de 04:30 manquée ?)" >&2

TS=$(date +%Y%m%d-%H%M%S); TAG=sauv-$TS; NOM=media-stack-$TS.tar.gpg
taille=$(stat -c %s "$CONF"); [[ -z $BOX ]] || taille=$(( taille + $(stat -c %s "$BOX") ))
if [[ $MODE == --simuler ]]; then
  c=0; depot_prive || c=$?; if [[ $c == 0 ]]; then echo "[simulation] dépôt $DEPOT : privé (OK)"; else echo "[simulation] dépôt $DEPOT : $(raison_depot $c) : rien ne serait envoyé"; fi
  echo "[simulation] configuration : $(basename "$CONF") ($(du -h "$CONF" | cut -f1), il y a $age_h h)"
  echo "[simulation] box : $([[ -n $BOX ]] && echo "$(basename "$BOX") ($(du -h "$BOX" | cut -f1))" || echo absente)"
  echo "[simulation] + clé de l'archive de configuration, LISEZMOI.txt ; paquet chiffré ≈ $((taille / 1000000)) Mo -> Release $TAG, pièce $NOM (morceaux de $MORCEAU si besoin)"
  echo "[simulation] rétention : $GARDER Releases ; actuellement : $(gh -H 'Accept: application/vnd.github+json' "$API/repos/$DEPOT/releases?per_page=100" 2>/dev/null | jq 'length' 2>/dev/null || echo '?')"
  exit 0
fi

exec 9>/run/lock/media-sauvegarde-github.lock; flock -n 9 || { echo "un envoi est déjà en cours" >&2; exit 1; }
c=0; depot_prive || c=$?; [[ $c == 0 ]] || { echo "ERREUR : dépôt $DEPOT $(raison_depot $c) : rien n'est envoyé" >&2; exit 3; }
umask 077
mkdir -p "$TRAVAIL"; chmod 700 "$TRAVAIL"
libre=$(df -B1 --output=avail "$TRAVAIL" | tail -1 | tr -d ' ')
(( libre > taille + 20000000000 )) || { echo "ERREUR : place insuffisante dans $TRAVAIL" >&2; exit 1; }
W=$(mktemp -d "$TRAVAIL/.envoi-$TS.XXXXXX"); NETTOYER+=("$W")
debut=$(date +%s)

# 1. paquet : liens durs (même disque) ou copies vers un dossier de préparation, puis tar | gpg (le clair ne quitte jamais la station)
P="$W/paquet"; mkdir "$P"
for f in "$CONF" "$CONF.sha256" ${BOX:+"$BOX" "$BOX.sha256"}; do ln "$f" "$P/" 2>/dev/null || cp -p "$f" "$P/"; done
if [[ -n $BOX ]]; then for f in "${BOX%.tar.zst}.addons.txt" "${BOX%.tar.zst}.build.json"; do [[ -f $f ]] && cp -p "$f" "$P/"; done; fi
cp -p "$CLE_CONFIG" "$P/sauvegarde-config.cle"
cat > "$P/LISEZMOI.txt" <<EOF
Sauvegarde de la pile média du $TS (sauvegarde-github.sh). Aucun secret dans ce fichier.
Relire :  cat media-stack-*.tar.gpg* | gpg --batch --pinentry-mode loopback --passphrase-file sauvegarde-github.phrase -d | tar -xf -
Puis :    gpg --batch --pinentry-mode loopback --passphrase-file sauvegarde-config.cle -d $(basename "$CONF") | tar --zstd -xpf - -C <dossier>
          (contrôle : sha256sum -c $(basename "$CONF").sha256 ; sauvegarder-configs.sh --verifier avec MEDIA_SAUV_CLE=sauvegarde-config.cle)
Box :     $([[ -n $BOX ]] && echo "$(basename "$BOX") (tar.zst, voir sauvegarde-box.sh pour la remise en place)" || echo "absente ce jour-là")
EOF
tar -C "$P" -cf - . | gpg --batch --yes --quiet --no-tty --pinentry-mode loopback --passphrase-file "$PHRASE" \
  --symmetric --cipher-algo AES256 --compress-algo none -o "$W/$NOM"
rm -rf "$P"
t_paquet=$(stat -c %s "$W/$NOM")
entete_gpg "$W/$NOM" || { echo "ERREUR : le paquet ne commence pas par un en-tête gpg : rien n'est envoyé" >&2; exit 1; }
# contrôle : le paquet se relit avec la phrase (tar -t), avant tout envoi
gpg --batch --quiet --no-tty --pinentry-mode loopback --passphrase-file "$PHRASE" --decrypt "$W/$NOM" | tar -tf - >/dev/null \
  || { echo "ERREUR : le paquet chiffré ne se relit pas : rien n'est envoyé" >&2; exit 1; }
echo "1/4 paquet chiffré : $NOM ($((t_paquet / 1000000)) Mo, en-tête gpg OK, relu)"

# 2. découpe si besoin (limite 2 Gio par pièce jointe)
mkdir "$W/pieces"
if (( t_paquet > 1900 * 1048576 )); then split -b "$MORCEAU" -d -a 2 "$W/$NOM" "$W/pieces/$NOM.part-"; rm -f "$W/$NOM"
else mv "$W/$NOM" "$W/pieces/"; fi
(cd "$W/pieces" && sha256sum -- * > "$W/SHA256SUMS")
echo "2/4 pièces : $(ls "$W/pieces" | wc -l)"

# 3. Release + pièces jointes (le dépôt est revérifié privé juste avant)
c=0; depot_prive || c=$?; [[ $c == 0 ]] || { echo "ERREUR : dépôt $DEPOT $(raison_depot $c) juste avant l'envoi : rien n'est envoyé" >&2; exit 3; }
corps=$(jq -n --arg t "$TAG" --arg b "Sauvegarde chiffrée (gpg AES256) du $TS : configuration $(basename "$CONF")${BOX:+, box $(basename "$BOX")}. $((t_paquet / 1000000)) Mo." \
  '{tag_name:$t, name:$t, body:$b, draft:true, prerelease:false}')
rid=$(gh -H 'Accept: application/vnd.github+json' -X POST "$API/repos/$DEPOT/releases" -d "$corps" | jq -r '.id')
[[ $rid =~ ^[0-9]+$ ]] || { echo "ERREUR : création de la Release impossible" >&2; exit 1; }
envoyer() {   # $1 = fichier, lu en flux par -T (--data-binary @ chargerait tout en mémoire) ; vérifie la taille renvoyée par GitHub
  local n r; n=$(basename "$1")
  r=$(gh -H 'Accept: application/vnd.github+json' -H 'Content-Type: application/octet-stream' -X POST -T "$1" "$UPL/repos/$DEPOT/releases/$rid/assets?name=$n" | jq -r '.size')
  [[ $r == "$(stat -c %s "$1")" ]] || { echo "ERREUR : envoi incomplet de $n (taille distante : $r)" >&2; return 1; }
  echo "    envoyé : $n ($r octets)"
}
entete_gpg "$(ls -1 "$W"/pieces/* | sort | head -1)" || { echo "ERREUR : première pièce sans en-tête gpg : rien n'est envoyé" >&2; exit 1; }
for f in "$W"/pieces/*; do envoyer "$f"; done
envoyer "$W/SHA256SUMS"
gh -H 'Accept: application/vnd.github+json' -X PATCH "$API/repos/$DEPOT/releases/$rid" -d '{"draft":false}' >/dev/null
echo "3/4 Release $TAG publiée dans le dépôt privé (en $(( $(date +%s) - debut )) s)"

# 4. rétention : on garde les $GARDER Releases les plus récentes (Release puis étiquette)
# Tri sur published_at (puis le nom sauv-AAAAMMJJ-HHMMSS) : created_at est la date du COMMIT visé par l'étiquette, la même pour toutes ;
# trié sur elle, la Release du jour pouvait partir aussitôt publiée (31/12/2026 et 01/01/2027).
mapfile -t vieilles < <(gh -H 'Accept: application/vnd.github+json' "$API/repos/$DEPOT/releases?per_page=100" |
  jq -r --argjson g "$GARDER" 'map(select(.draft == false and (.tag_name | startswith("sauv-")))) | sort_by(.published_at // .created_at, .tag_name) | reverse | .[$g:][] | "\(.id)\t\(.tag_name)"')
for l in "${vieilles[@]}"; do
  [[ -n $l ]] || continue
  gh -X DELETE "$API/repos/$DEPOT/releases/${l%%$'\t'*}" >/dev/null
  gh -X DELETE "$API/repos/$DEPOT/git/refs/tags/${l#*$'\t'}" >/dev/null || true
  echo "    supprimée (rétention) : ${l#*$'\t'}"
done
echo "4/4 OK : $TAG ($((t_paquet / 1000000)) Mo, $(( $(date +%s) - debut )) s) ; Releases gardées : $GARDER au plus"
