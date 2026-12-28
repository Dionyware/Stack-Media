#!/usr/bin/env bash
# media-garde-canal.sh : chien de garde du canal d'alerte de la pile média (audit B du 26/12/2026, installé par les correctifs B le 26/12).
#
#   media-garde-canal.sh --simuler     contrôles, dit ce qui serait envoyé ; n'envoie rien, n'écrit rien
#   media-garde-canal.sh --appliquer   contrôles ; si tout va bien : « ping » du témoin externe (si configuré) ;
#                                      si ntfy ou un conteneur clé est en panne depuis 2 passages : signal d'échec au témoin externe
#                                      et, si ntfy vit encore, alerte ntfy ; une seule fois par panne ; « revenu » par ntfy au retour
#   media-garde-canal.sh --retour      efface l'état local (/run/media-garde-canal). Retrait des unités : systemctl disable --now media-garde-canal.timer,
#                                      rm /etc/systemd/system/media-garde-canal.{service,timer}, systemctl daemon-reload
#
# Pourquoi : toutes les alertes (OnFailure, smartd, contrôle du matin) passent par ntfy (127.0.0.1:2586). Si ntfy, docker ou la station
# tombent, rien ne part. Un témoin EXTERNE à « interrupteur d'homme mort » (service qui alerte quand les pings S'ARRÊTENT) couvre aussi
# la perte complète de la station ou d'Internet, ce qu'aucun contrôle local ne peut faire.
#
# Configuration (fichier 600 hors git, adresse posée par jmorin, jamais affichée) : /srv/media-stack/secrets/garde-canal.env
#   GARDE_PING_URL=https://...      adresse de ping du témoin (ex. healthchecks.io, Uptime Kuma « push » sur une autre machine) ; vide = pas de témoin
#   GARDE_IGNORER=media-diun ...    (reprise-20261227, facultatif) conteneurs hors clés arrêtés exprès : pas d'alerte (les clés restent surveillées)
# Sans ce fichier, le script se contente de l'état local et du journal (aucun envoi).
#
# auto-reparation-20261226 (lot M) : surveillance étendue à TOUS les conteneurs du projet « media » (alerte seulement ; les conteneurs hors
# CLES ne font pas échouer le témoin externe, qui garde le sens « canal d'alerte vivant ») ; « starting » depuis plus de 10 min = panne ;
# nouvelle alerte si une AUTRE panne s'ajoute pendant un incident ; « témoin injoignable » écrit au niveau avertissement (<4>).
# La relance bornée des conteneurs (liste blanche, opt-in) est dans scripts/garde/auto-reparation.py (unité media-garde-reparation).
# reprise-20261227 : le témoin écrit au niveau notice « signal reçu » une fois par jour (et au retour après un échec), sans l'adresse :
# journalctl -u media-garde-canal suffit à vérifier qu'il est configuré et joignable (audit P3).
# audits-20261227 : sondes de PRÉPARATION lues en plus de l'état Docker (qui ne regarde que /health ou /__porte/sante, la « vie ») :
# /__porte/pret (la porte joint-elle la page ?) ; réponse autre que 200 = panne « pas-prêt » (hors clés : alerte au 2e passage comme les
# autres, le témoin externe garde son « ok »). Lues seulement si le conteneur est en marche et non ignoré ; le healthcheck Docker n'est pas
# changé (une page lente ne fait jamais redémarrer la porte).
# audits-20261227 (reprise après contre-vérification) : /pret de media-trailers n'est PAS lu par défaut. Il répond 503 dès 3 échecs de
# résolution consécutifs, compteur sans délai d'oubli qui compte aussi les défauts de contenu (« aucune bande-annonce trouvée ») et
# l'anti-bot YouTube : ce serait une fausse panne de conteneur toutes les 5 min, en doublon de l'alerte que trailers envoie déjà lui-même.
# Sonde bornée à 5 s (la porte borne elle-même sa question à la page à 3 s) : budget de l'unité, voir TimeoutStartSec.
# Variables d'essai (jamais posées par l'unité) : GARDE_ESSAI_BIN (dossier de faux outils mis en tête du PATH), GARDE_ETAT, GARDE_CONF,
# GARDE_PILE, GARDE_MAINTENANT (epoch), GARDE_PRET (« conteneur=adresse » séparés par des espaces).
set -euo pipefail
export LC_ALL=C.UTF-8 PATH=${GARDE_ESSAI_BIN:+$GARDE_ESSAI_BIN:}/usr/sbin:/usr/bin:/sbin:/bin

MODE=${1:-}
case $MODE in --simuler|--appliquer|--retour) ;; *) echo "mode attendu : --simuler | --appliquer | --retour" >&2; exit 2;; esac
ETAT=${GARDE_ETAT:-/run/media-garde-canal}
CONF=${GARDE_CONF:-/srv/media-stack/secrets/garde-canal.env}
PILE=${GARDE_PILE:-/srv/media-stack}
CLES=(media-ntfy media-demandes media-porte media-radarr media-sonarr media-decypharr media-samba)
PRET=${GARDE_PRET:-media-porte=http://127.0.0.1:8480/__porte/pret}   # audits-20261227 (trailers retiré à la reprise : voir l'en-tête)
DEMARRAGE_MAX_S=600   # auto-reparation-20261226 : « starting » plus longtemps = panne
MAINTENANT=${GARDE_MAINTENANT:-$(date +%s)}

if [[ $MODE == --retour ]]; then rm -rf "$ETAT"; echo "état local effacé"; exit 0; fi

GARDE_PING_URL=; GARDE_IGNORER=
if [[ -r $CONF ]]; then
  while IFS='=' read -r k v; do
    [[ $k == GARDE_PING_URL ]] && GARDE_PING_URL=$v
    [[ $k == GARDE_IGNORER ]] && GARDE_IGNORER=${v//[^a-zA-Z0-9_. -]/}   # noms seuls (rien d'interprété)
  done < <(grep -E '^GARDE_(PING_URL|IGNORER)=' "$CONF" || true)
fi

pannes=(); pannes_cles=()
# 1. ntfy répond-il ?
sante=$(curl -fsS --max-time 8 http://127.0.0.1:2586/v1/health 2>/dev/null || true)   # pas de « | grep -q » : avec pipefail, un SIGPIPE ferait une fausse panne
[[ $sante == *'"healthy":true'* ]] || { pannes+=("ntfy"); pannes_cles+=("ntfy"); }
# 2. conteneurs en marche et sains (pas « unhealthy », pas arrêtés, pas « starting » depuis plus de 10 min) : les clés (absentes comprises)
#    et tous les conteneurs du projet compose « media » (auto-reparation-20261226)
autres=$(docker ps -a --filter label=com.docker.compose.project=media --format '{{.Names}}' 2>/dev/null || true)
declare -A vus=() etats=()
for c in "${CLES[@]}" $autres; do
  [[ -n ${vus[$c]:-} ]] && continue; vus[$c]=1
  cle=0; [[ " ${CLES[*]} " == *" $c "* ]] && cle=1
  ((cle)) || [[ " $GARDE_IGNORER " != *" $c "* ]] || continue   # reprise-20261227 : arrêté exprès (garde-canal.env), jamais une clé
  l=$(docker inspect -f '{{.State.Status}}/{{if .State.Health}}{{.State.Health.Status}}{{else}}aucun{{end}}|{{.State.StartedAt}}' "$c" 2>/dev/null || echo "absent/absent|")
  s=${l%%|*}; depuis=${l#*|}
  if [[ $s == running/starting ]]; then
    t=$(date -d "$depuis" +%s 2>/dev/null || echo "$MAINTENANT")
    (( MAINTENANT - t > DEMARRAGE_MAX_S )) && s="running/starting-depuis-$(( (MAINTENANT - t) / 60 ))min"
  fi
  etats[$c]=$s
  case $s in running/healthy|running/aucun|running/starting) ;; *) pannes+=("$c:$s"); ((cle)) && pannes_cles+=("$c:$s");; esac
done
# 2 bis. audits-20261227 : préparation (« prêt ») des conteneurs qui la disent, seulement s'ils tournent et sont sains (sinon : déjà vu au 2.)
for p in $PRET; do
  c=${p%%=*}; u=${p#*=}
  [[ ${etats[$c]:-} == running/healthy || ${etats[$c]:-} == running/aucun ]] || continue
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "$u" 2>/dev/null || true)
  [[ $code == 200 ]] || pannes+=("$c:pas-prêt-${code:-000}")
done
# 3. la pile elle-même
systemctl is-failed --quiet media-stack.service && { pannes+=("media-stack.service"); pannes_cles+=("media-stack.service"); }

resume=$( ((${#pannes[@]})) && printf '%s ' "${pannes[@]}" || echo "rien")
# Les unités media-* gardent le journal au niveau « notice » (10-journal-sobre.conf) : les pannes sont écrites en <4>, le retour en <5>.
if [[ $MODE == --appliquer ]] && ((${#pannes[@]})); then echo "<4>pannes : $resume"; else echo "pannes : $resume"; fi

if [[ $MODE == --simuler ]]; then
  if ((${#pannes_cles[@]})); then echo "[simulation] 2e passage en panne : signal d'échec au témoin ${GARDE_PING_URL:+(configuré)}${GARDE_PING_URL:-(non configuré : journal seulement)}"
  elif ((${#pannes[@]})); then echo "[simulation] 2e passage en panne (hors conteneurs clés) : alerte ntfy ; témoin : ping ${GARDE_PING_URL:+(configuré)}${GARDE_PING_URL:-(non configuré)}"
  else echo "[simulation] ping du témoin ${GARDE_PING_URL:+(configuré)}${GARDE_PING_URL:-(non configuré)}"; fi
  exit 0
fi

mkdir -p "$ETAT"; chmod 700 "$ETAT"
ping_temoin() {   # $1 = "" (succès) | "/fail" ; le corps (≤ 200 car.) ne contient que des noms de conteneurs
  [[ -n $GARDE_PING_URL ]] || return 0
  if printf 'url = "%s%s"\n' "$GARDE_PING_URL" "$1" | curl -fsS --max-time 15 --retry 2 -K - -o /dev/null --data-raw "${2:0:200}"; then
    # reprise-20261227 : preuve au journal (niveau notice, sans l'adresse) une fois par jour et au retour après un échec
    local d; d=$(stat -c %Y "$ETAT/temoin-ok" 2>/dev/null || echo 0)
    if (( MAINTENANT - d > 86400 )); then echo "<5>témoin : signal « ${1:-ok} » reçu (rappel quotidien)"; touch -d "@$MAINTENANT" "$ETAT/temoin-ok"; fi
  else
    echo "<4>témoin injoignable"; rm -f "$ETAT/temoin-ok"
  fi
}
if ((${#pannes[@]} == 0)); then
  if [[ -f $ETAT/alerte ]]; then
    rm -f "$ETAT/alerte" "$ETAT/compte"; echo "<5>revenu à la normale"
    printf '%s' "ntfy et conteneurs de nouveau en service." |
      timeout 40 python3 -I "$PILE/scripts/lib_commun.py" ntfy "Revenu : canal d'alerte en service" --priorite 3 --categorie probleme || true
  fi
  rm -f "$ETAT/compte"; ping_temoin "" "ok"; exit 0
fi
n=$(( $(cat "$ETAT/compte" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$ETAT/compte"
# Pannes hors conteneurs clés seulement : le canal d'alerte vit, le témoin externe reçoit son « ping » habituel à chaque passage.
((${#pannes_cles[@]})) || ping_temoin "" "ok"
(( n < 2 )) && { echo "<5>1er passage en panne : on attend le suivant (redémarrage en cours possible)"; exit 0; }
# Une alerte par incident ; une nouvelle si une AUTRE panne s'ajoute (noms seuls, sans l'état : « starting-depuis-12min » ne réalerte pas)
noms=$(printf '%s\n' "${pannes[@]}" | cut -d: -f1 | sort -u)
nouveaux=$(comm -13 <(sort -u "$ETAT/alerte" 2>/dev/null || true) <(echo "$noms") | tr '\n' ' ')
if [[ ! -f $ETAT/alerte || -n ${nouveaux// } ]]; then
  [[ -f $ETAT/alerte ]] && echo "<4>nouvelle panne pendant l'incident : $nouveaux"
  { cat "$ETAT/alerte" 2>/dev/null || true; echo "$noms"; } | sort -u > "$ETAT/alerte.tmp"; mv -f "$ETAT/alerte.tmp" "$ETAT/alerte"
  ((${#pannes_cles[@]})) && ping_temoin "/fail" "Station media : $resume"
  # ntfy encore vivant (seul un conteneur est tombé) : il porte aussi l'alerte, sur le canal habituel
  [[ " ${pannes[*]} " == *" ntfy "* ]] || printf '%s' "Conteneurs en panne : $resume" |
    timeout 40 python3 -I "$PILE/scripts/lib_commun.py" ntfy "Problème : conteneur en panne" --priorite 4 --categorie probleme || true
fi
exit 1   # l'unité passe en échec : visible au contrôle du matin et dans media-erreurs-unites
