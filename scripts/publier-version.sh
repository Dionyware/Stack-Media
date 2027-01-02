#!/usr/bin/env bash
# publier-version.sh : nom de version lisible (v1.0.0) sur une publication DÉJÀ faite par publier-github.sh.
#   publier-version.sh 1.0.0 --simuler     contrôle tout et affiche ce qui serait créé ; n'envoie rien
#   publier-version.sh 1.0.0 --appliquer   pose l'étiquette signée v1.0.0 sur le commit publié, puis crée la Release GitHub « v1.0.0 »
# Retour : une Release se supprime à la main sur GitHub ; l'étiquette, comme les kit-v…, n'est jamais déplacée ni réutilisée.
# Les maisons installées suivent toujours les étiquettes kit-vAAAA.MM.JJ (installation/serveur/etiquettes.sh) : « v… » ne les concerne pas.
# Refus si : la copie locale n'est pas la tête en ligne, le commit ne porte pas d'étiquette kit-v… en ligne et signée, le journal des
#   versions PUBLIÉ n'a pas de section datée pour cette version, ou la version existe déjà ailleurs.
# Notes de la Release : la section de cette version dans le CHANGELOG.md publié, rien d'autre.
# Essais (scripts/tests/publier-version-test.py) : PUBLIER_ESSAI_DEST, _ORIGINE (dépôt local), _CLE, _API (http://127.0.0.1:…).
set -euo pipefail

SRC=/srv/media-stack
DEST=/srv/media-stack-publication
PROJET=Dionyware/Stack-Media
ORIGINE="https://github.com/$PROJET.git"
API=https://api.github.com
JETON="$SRC/secrets/github-token"
CLE="$SRC/secrets/signature-kit.key"
usage() { echo "usage : $0 X.Y.Z --simuler | --appliquer" >&2; exit 2; }
[ $# = 2 ] || usage
[[ $1 =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || usage
case "$2" in --simuler|--appliquer) ;; *) usage ;; esac
VERSION=$1; MODE=$2; NOM="v$1"
if [ -n "${PUBLIER_ESSAI_DEST:-}${PUBLIER_ESSAI_ORIGINE:-}${PUBLIER_ESSAI_CLE:-}${PUBLIER_ESSAI_API:-}" ]; then
	case "${PUBLIER_ESSAI_ORIGINE:-}" in /tmp/*|/var/tmp/*) ;; *) echo "essai : PUBLIER_ESSAI_ORIGINE doit être un dépôt local sous /tmp ou /var/tmp" >&2; exit 2 ;; esac
	case "${PUBLIER_ESSAI_DEST:-}" in /tmp/*|/var/tmp/*) ;; *) echo "essai : PUBLIER_ESSAI_DEST doit être sous /tmp ou /var/tmp" >&2; exit 2 ;; esac
	case "${PUBLIER_ESSAI_API:-}" in http://127.0.0.1:*) ;; *) echo "essai : PUBLIER_ESSAI_API doit être sur 127.0.0.1" >&2; exit 2 ;; esac
	[ -n "${PUBLIER_ESSAI_CLE:-}" ] || { echo "essai : PUBLIER_ESSAI_CLE manquante" >&2; exit 2; }
	DEST=$PUBLIER_ESSAI_DEST; ORIGINE=$PUBLIER_ESSAI_ORIGINE; API=$PUBLIER_ESSAI_API; CLE=$PUBLIER_ESSAI_CLE; JETON=/dev/null
fi
refus() { echo "REFUS : $*" >&2; exit 1; }

avec_jeton() {  # le jeton passe par GIT_ASKPASS : jamais dans une URL, un argument ni la configuration git
	local aide rc=0; aide=$(mktemp); chmod 700 "$aide"
	printf '#!/bin/sh\ncase "$1" in *sername*) echo x-access-token ;; *) cat %q ;; esac\n' "$JETON" > "$aide"
	GIT_ASKPASS="$aide" GIT_TERMINAL_PROMPT=0 git -C "$DEST" "$@" || rc=$?
	rm -f "$aide"; return $rc
}
release() {  # $1 = lire | creer ; le jeton est lu dans son fichier par python, jamais passé en argument. Affiche l'adresse ; code 3 = absente
	API=$API PROJET=$PROJET JETON=$JETON NOM=$NOM NOTES=${NOTES:-} python3 -I - "$1" <<'P'
import json, os, sys, urllib.error, urllib.request
e = os.environ
base = "%s/repos/%s/releases" % (e["API"], e["PROJET"])
h = {"Accept": "application/vnd.github+json", "User-Agent": "publier-version", "X-GitHub-Api-Version": "2022-11-28"}
j = open(e["JETON"], encoding="utf-8").read().strip()
if j:
    h["Authorization"] = "Bearer " + j
if sys.argv[1] == "lire":
    r = urllib.request.Request(base + "/tags/" + e["NOM"], headers=h)
else:
    corps = {"tag_name": e["NOM"], "name": e["NOM"], "body": open(e["NOTES"], encoding="utf-8").read(), "draft": False, "prerelease": False}
    r = urllib.request.Request(base, data=json.dumps(corps).encode(), headers=dict(h, **{"Content-Type": "application/json"}), method="POST")
try:
    d = json.load(urllib.request.urlopen(r, timeout=30))
except urllib.error.HTTPError as x:
    if x.code == 404 and sys.argv[1] == "lire":
        sys.exit(3)
    print("GitHub répond %d" % x.code, file=sys.stderr); sys.exit(1)
except OSError as x:
    print("GitHub injoignable (%s)" % type(x).__name__, file=sys.stderr); sys.exit(1)
if d.get("tag_name") != e["NOM"]:
    print("réponse inattendue de GitHub", file=sys.stderr); sys.exit(1)
print(d.get("html_url", ""))
P
}

[ -d "$DEST/.git" ] || refus "copie publique absente ($DEST) : lancer d'abord publier-github.sh"
. "$DEST/installation/serveur/etiquettes.sh"
. "$DEST/installation/serveur/etiquettes-publication.sh"
SIGNATAIRES="$DEST/installation/serveur/signataires-autorises"
ep_cle_autorisee "$CLE" "$SIGNATAIRES" || refus "clé de signature non autorisée"

# 1. la copie locale est exactement ce qui est en ligne, et ce commit est une publication signée
TETE=$(git -C "$DEST" rev-parse HEAD)
LIGNE=$(avec_jeton ls-remote "$ORIGINE" refs/heads/main 'refs/tags/*') || refus "dépôt public injoignable"
[ "$(printf '%s\n' "$LIGNE" | awk '$2=="refs/heads/main"{print $1}')" = "$TETE" ] || refus "la copie locale n'est pas la tête en ligne"
KIT=$(git -C "$DEST" tag --points-at HEAD -l 'kit-v*' | ep_noms | tail -1 || true)
[ -n "$KIT" ] || refus "le commit publié ne porte pas d'étiquette kit-v…"
[ "$(printf '%s\n' "$LIGNE" | awk -v t="refs/tags/$KIT" '$2==t{print $1}')" = "$(git -C "$DEST" rev-parse "refs/tags/$KIT")" ] || refus "$KIT n'est pas en ligne"
ep_controler "$DEST" "$KIT" "$SIGNATAIRES" || refus "$KIT mal signée"

# 2. notes : la section de cette version, telle que publiée, avec sa date
NOTES=$(mktemp); trap 'rm -f "$NOTES"' EXIT
git -C "$DEST" show HEAD:CHANGELOG.md 2>/dev/null | awk -v v="$VERSION" '
	/^## /{ if (dans) exit; if (index($0, "## " v " (")==1) { dans=1; print > "/dev/stderr"; next } } dans' > "$NOTES" 2> "$NOTES.titre" || true
TITRE=$(cat "$NOTES.titre"); rm -f "$NOTES.titre"
[[ $TITRE =~ \([0-9]{2}/[0-9]{2}/[0-9]{4}\)$ ]] || refus "pas de section « ## $VERSION (JJ/MM/AAAA) » dans le CHANGELOG.md publié"
grep -q '[^[:space:]]' "$NOTES" || refus "section $VERSION vide dans le CHANGELOG.md publié"
printf '\nVersion du kit : `%s`.\n' "$KIT" >> "$NOTES"

# 3. l'étiquette v… : absente, ou déjà posée par nous sur ce même commit (reprise d'un envoi interrompu)
EXISTE=$(printf '%s\n' "$LIGNE" | awk -v t="refs/tags/$NOM" '$2==t{print $1}')
LOCALE=$(git -C "$DEST" rev-parse -q --verify "refs/tags/$NOM" || true)
EP_FORME='^v[0-9]+\.[0-9]+\.[0-9]+$'   # ep_creer : forme acceptée ici, pour cette étiquette seulement
if [ -n "$LOCALE" ]; then
	[ "$(git -C "$DEST" rev-parse "refs/tags/$NOM^{commit}")" = "$TETE" ] || refus "$NOM existe déjà sur un autre commit : jamais déplacée"
	ep_controler "$DEST" "$NOM" "$SIGNATAIRES" || refus "$NOM mal signée"
fi
[ -z "$EXISTE" ] || [ "$EXISTE" = "$LOCALE" ] || refus "$NOM existe déjà en ligne et n'est pas celle d'ici"
rc=0; ADRESSE=$(release lire) || rc=$?
case $rc in 0) echo "Release $NOM déjà en ligne : $ADRESSE" ;; 3) ADRESSE="" ;; *) refus "état des Releases illisible" ;; esac

echo "Version $NOM : commit $(git -C "$DEST" rev-parse --short HEAD), $KIT, $(wc -l < "$NOTES") lignes de notes ; étiquette $([ -n "$EXISTE" ] && echo "déjà en ligne" || echo "à envoyer")"
if [ "$MODE" = --simuler ]; then sed 's/^/  | /' "$NOTES"; echo "Simulation : contrôles passés, rien n'a été envoyé."; exit 0; fi

if [ -z "$LOCALE" ]; then
	ep_creer "$DEST" "$NOM" "$CLE" "Stack-Media $NOM

Même contenu que $KIT." || refus "étiquette non créée"
	ep_controler "$DEST" "$NOM" "$SIGNATAIRES" || { git -C "$DEST" tag -d "$NOM" >/dev/null; refus "étiquette non vérifiée"; }
fi
[ -n "$EXISTE" ] || avec_jeton push -q "$ORIGINE" "refs/tags/$NOM:refs/tags/$NOM" || refus "étiquette non envoyée ; relancer --appliquer"
[ "$(avec_jeton ls-remote --refs "$ORIGINE" "refs/tags/$NOM" | cut -f1)" = "$(git -C "$DEST" rev-parse "refs/tags/$NOM")" ] || refus "l'étiquette en ligne n'est pas celle créée ici"
[ -n "$ADRESSE" ] || ADRESSE=$(release creer) || refus "étiquette $NOM en ligne, mais Release non créée ; relancer --appliquer"
echo "En ligne : $NOM ($KIT, commit $TETE) ; $ADRESSE"
