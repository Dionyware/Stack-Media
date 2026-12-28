#!/usr/bin/env bash
# trailers-maj.sh : mise à jour de yt-dlp dans l'image locale « media-trailers » (14/12/2026). Minuteur : media-trailers-maj.timer (dimanche 05:10).
#   --simuler    dit ce qui serait fait (version installée / version stable retenue sur PyPI), ne change rien
#   Version retenue : la plus récente publiée depuis au moins AGE_MIN_JOURS jours (3 par défaut ; audits-20261227), jamais celle du jour.
#   --appliquer  si une version plus récente existe : construit media-trailers:yt-<version>, la TESTE (résolution d'une vidéo), puis seulement
#                alors la fait passer en « actuel » et recrée le conteneur ; sinon l'image actuelle reste en place (échec = code 1 -> ntfy via OnFailure)
#   --forcer     avec --appliquer : reconstruit même si la version est identique
#   --retour     remet l'image « précédent » (celle d'avant la dernière mise à jour) en « actuel »
# Sauvegarde « avant » : l'ancienne image garde son étiquette media-trailers:yt-<ancienne version> et media-trailers:precedent.
set -euo pipefail
PILE=/srv/media-stack; B=$PILE/config/trailers/build; MODE=""; FORCE=0
for a in "$@"; do case $a in --simuler|--appliquer|--retour) MODE=$a;; --forcer) FORCE=1;; *) echo "usage : $0 --simuler|--appliquer [--forcer]|--retour" >&2; exit 2;; esac; done
[[ -n $MODE ]] || { echo "usage : $0 --simuler|--appliquer [--forcer]|--retour" >&2; exit 2; }
cd "$PILE"
recreer() {
  docker compose -p media up -d --no-deps trailers >/dev/null
  for i in $(seq 1 30); do
    [[ $(docker inspect -f '{{.State.Health.Status}}' media-trailers 2>/dev/null) == healthy ]] && { echo "conteneur sain ($(docker exec media-trailers yt-dlp --version))"; return 0; }
    sleep 2
  done
  echo "conteneur non sain après 60 s" >&2; return 1
}
if [[ $MODE == --retour ]]; then
  docker image inspect media-trailers:precedent >/dev/null 2>&1 || { echo "aucune image « precedent »" >&2; exit 1; }
  docker tag media-trailers:precedent media-trailers:actuel
  v=$(docker run --rm --entrypoint yt-dlp media-trailers:actuel --version); echo "$v" > "$B/ytdlp.version"
  recreer; echo "retour fait (yt-dlp $v)"; exit 0
fi
actuelle=$(cat "$B/ytdlp.version")
# audits-20261227 (audit 23/12, F5) : plus de version prise le jour même de sa sortie. On ne retient que la plus récente version stable
# publiée sur PyPI depuis au moins AGE_MIN_JOURS jours (date de son fichier le plus récent, releases[version][].upload_time_iso_8601 ;
# versions retirées « yanked » écartées). Une version plus jeune attend le passage suivant ; jamais de retour à une version plus ancienne
# que celle installée. Essais : TRAILERS_MAJ_PYPI_JSON (fichier JSON local à la place de PyPI), TRAILERS_MAJ_MAINTENANT (époque Unix).
AGE_MIN_JOURS=${TRAILERS_MAJ_AGE_JOURS:-3}
if [[ -n ${TRAILERS_MAJ_PYPI_JSON:-} ]]; then pypi=$(cat "$TRAILERS_MAJ_PYPI_JSON")
else pypi=$(curl -fsS --max-time 30 https://pypi.org/pypi/yt-dlp/json); fi
choix=$(printf '%s' "$pypi" | python3 -I -c '
import datetime, json, os, re, sys, time
age_min = float(sys.argv[1]) * 86400
maintenant = float(os.environ.get("TRAILERS_MAJ_MAINTENANT") or time.time())
d = json.load(sys.stdin)
derniere = d["info"]["version"]
retenues = []
for v, fichiers in (d.get("releases") or {}).items():
    if not re.fullmatch(r"[0-9]{4}\.[0-9]+\.[0-9]+", v) or not fichiers or any(f.get("yanked") for f in fichiers):
        continue
    try:
        quand = max(datetime.datetime.fromisoformat((f.get("upload_time_iso_8601") or f["upload_time"] + "+00:00").replace("Z", "+00:00")).timestamp()
                    for f in fichiers)
    except (KeyError, ValueError):
        continue
    if maintenant - quand >= age_min:
        retenues.append((tuple(int(x) for x in v.split(".")), v, int((maintenant - quand) // 86400)))
if not retenues:
    print("- %s -" % derniere)
else:
    t, v, jours = max(retenues)
    print("%s %s %d" % (v, derniere, jours))
' "$AGE_MIN_JOURS")
read -r derniere plus_recente age_j <<<"$choix"
plus_neuve() { [[ $1 != "$2" && $(printf '%s\n%s\n' "$1" "$2" | sort -t. -k1,1n -k2,2n -k3,3n | tail -1) == "$1" ]]; }   # $1 > $2 ?
if [[ $derniere == - ]]; then
  echo "yt-dlp installé : $actuelle ; aucune version stable publiée depuis au moins $AGE_MIN_JOURS j : rien ne change"
  [[ $FORCE == 1 ]] || exit 0
  derniere=$actuelle; plus_recente=$actuelle; age_j="?"   # --forcer : reconstruit la version installée, rien de plus neuf
fi
[[ $derniere =~ ^[0-9]{4}\.[0-9]+\.[0-9]+$ ]] || { echo "version PyPI inattendue : $derniere" >&2; exit 1; }
echo "yt-dlp installé : $actuelle ; version stable retenue : $derniere (publiée il y a $age_j j ; délai minimal $AGE_MIN_JOURS j)"
[[ $plus_recente != "$derniere" ]] && echo "  $plus_recente, plus récente, est trop jeune : elle attend le passage suivant"
# audits-20261227 : --forcer ne fait jamais redescendre : si la version retenue est plus ancienne que l'installée, c'est l'installée qui est reconstruite
if [[ $FORCE == 1 ]] && plus_neuve "$actuelle" "$derniere"; then echo "  --forcer : $derniere est plus ancienne que la version installée : reconstruction de $actuelle"; derniere=$actuelle; fi
if ! plus_neuve "$derniere" "$actuelle" && [[ $FORCE == 0 ]]; then echo "à jour"; exit 0; fi
[[ $MODE == --simuler ]] && { echo "(simulation : construirait media-trailers:yt-$derniere, la testerait, puis recréerait le conteneur)"; exit 0; }
docker build -q --build-arg "YTDLP_VERSION=$derniere" -t "media-trailers:yt-$derniere" "$B" >/dev/null
echo "image construite : media-trailers:yt-$derniere"
# test : l'extraction YouTube doit lister des formats (client par défaut de yt-dlp), conteneur jetable, mêmes restrictions que le service
docker run --rm --network media-net --dns 1.1.1.1 --user 985:966 --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges:true -e HOME=/tmp \
  --entrypoint yt-dlp "media-trailers:yt-$derniere" --no-warnings -F "https://www.youtube.com/watch?v=-kQnR_39zDs" | grep -q 'mp4' \
  || { echo "ÉCHEC du test de la nouvelle image : l'image actuelle reste en place" >&2; exit 1; }
echo "test de la nouvelle image : OK"
docker tag media-trailers:actuel media-trailers:precedent
docker tag "media-trailers:yt-$derniere" media-trailers:actuel
echo "$derniere" > "$B/ytdlp.version"
recreer || { echo "ÉCHEC après bascule : retour à l'image précédente" >&2; "$0" --retour || true; exit 1; }
echo "mise à jour faite : yt-dlp $actuelle -> $derniere (retour arrière : $0 --retour)"
