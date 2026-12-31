#!/usr/bin/env bash
# media-lingarr-relais-installer.sh (relais-installeur-20261229) : pose la copie installée du relais de traduction
# (media-lingarr-relais.service lance /usr/local/lib/media-lingarr-relais/media-lingarr-relais.py, copie de scripts/media-lingarr-relais.py :
# le dépôt, en 0700, est illisible pour l'utilisateur du service). À lancer par le propriétaire, ou sur son accord direct : rien ici n'est
# lancé par une minuterie ni par la garde. Mode d'emploi : plan/relais-nettoyage-20261229/INSTALLATION.md.
#
# usage : media-lingarr-relais-installer.sh --simuler [--retour [DOSSIER]] | --appliquer | --retour [DOSSIER]
#         options, après le mode : --de-nuit | --forcer | --calme MINUTES
#   --simuler    n'écrit rien, ne redémarre rien : vérifie la source, relève le moment (traduction en cours ?) et dit, ligne par ligne,
#                ce que --appliquer ferait maintenant. « --simuler --retour [DOSSIER] » fait de même pour un retour.
#   --appliquer  1. source vérifiée (compilation en mémoire, empreinte, essai hors ligne du relais s'il est à côté, sans __pycache__) ;
#                2. copie installée déjà identique : rien à faire, code 0 ;
#                3. moment sûr exigé, sinon REPORT (code 75, rien n'est touché) ;
#                4. copie datée de la copie en service, avec son empreinte et un fichier ETAT.txt ;
#                5. pose atomique (fichier temporaire à côté, puis renommage), mêmes propriétaire et droits que l'ancienne ;
#                6. redémarrage du seul service du relais (coupure d'environ une seconde), puis contrôle : service actif, route d'état
#                   qui répond (GET, aucune traduction demandée), ligne « prêt » neuve au journal du relais, empreinte installée =
#                   empreinte source ;
#                7. contrôle raté : RETOUR AUTOMATIQUE (copie d'avant remise, redémarrage, nouveau contrôle), code 3 ; code 4 si le
#                   relais ne passe pas non plus le contrôle avec la copie d'avant (à voir tout de suite).
#   --retour     remet la dernière copie « avant-* » (ou celle du DOSSIER donné), avec les mêmes refus, la même pose et le même contrôle ;
#                la copie retirée est gardée dans retour-<date-heure>/. Ensuite la garde redira l'écart avec le dépôt tant que le
#                commit n'est pas retiré de main : c'est attendu.
# Report (code 75) si l'un de ces signes dit qu'une traduction est en cours ou vient d'avoir lieu :
#   - une unité media-st-traduire*.service active ou en activation ;      - le verrou commun de nuit /run/media-nuit-gpu.lock tenu ;
#   - la route d'état du relais dit « une traduction est en cours », ou reste muette alors que le service est actif (doute) ;
#   - la dernière ligne du journal du relais a moins de 5 minutes (--calme N ou RELAIS_INSTALLER_CALME_MIN ; les lignes « prêt » d'un
#     redémarrage ne comptent pas) ;                                       - un passage de traduction prévu dans moins de 10 minutes ;
#   - fenêtre de nuit 01:00-07:30 (traductions puis contrôle du matin), sauf --de-nuit.
#   --forcer passe outre tous ces reports (urgence : une traduction en cours serait coupée, son élément reviendrait au passage suivant).
# Codes : 0 fait ou rien à faire ; 1 refus ou erreur (rien touché) ; 2 usage ; 3 retour automatique réussi ; 4 retour automatique raté ;
#         75 report.
# Tout est surchargeable pour les essais (scripts/tests/media-lingarr-relais-installer-test.py, qui ne touche jamais au vrai service) :
#   RELAIS_INSTALLER_SOURCE _POSE _SERVICE _UNITE _SAUV _JOURNAL _VERROU _ETAT_URL _SYSTEMCTL _CURL _PYTHON _FLOCK _ESSAI _MOTIF
#   _CALME_MIN _PROCHAIN_MIN _NUIT_DEBUT _NUIT_FIN _ATTENTE_S _PAS_S _STABLE_S _EPOCH
set -euo pipefail
export LC_ALL=C.UTF-8
NOM=media-lingarr-relais.py
SOURCE=${RELAIS_INSTALLER_SOURCE:-/srv/media-stack/scripts/$NOM}                 # même source que la garde (scripts/garde/auto-reparation.py, COPIES)
POSE=${RELAIS_INSTALLER_POSE:-/usr/local/lib/media-lingarr-relais/$NOM}          # même copie installée que la garde
SERVICE=${RELAIS_INSTALLER_SERVICE:-media-lingarr-relais.service}
UNITE=${RELAIS_INSTALLER_UNITE:-/etc/systemd/system/$SERVICE}                     # lue seulement (adresse d'écoute) ; jamais posée ici
SAUV=${RELAIS_INSTALLER_SAUV:-/var/lib/autre-service/sauvegardes/media-lingarr-relais}
JOURNAL=${RELAIS_INSTALLER_JOURNAL:-/var/lib/media-lingarr-relais/relais.log}
VERROU=${RELAIS_INSTALLER_VERROU:-/run/media-nuit-gpu.lock}
SYSTEMCTL=${RELAIS_INSTALLER_SYSTEMCTL:-systemctl}
CURL=${RELAIS_INSTALLER_CURL:-curl}
PYTHON=${RELAIS_INSTALLER_PYTHON:-python3}
FLOCK=${RELAIS_INSTALLER_FLOCK:-flock}
MOTIF=${RELAIS_INSTALLER_MOTIF:-media-st-traduire*}                               # unités (services et minuteries) de la traduction
ESSAI=${RELAIS_INSTALLER_ESSAI-$(dirname "$SOURCE")/tests/lingarr-relais-nettoyage-test.py}   # vide = pas d'essai
CALME_MIN=${RELAIS_INSTALLER_CALME_MIN:-5}
PROCHAIN_MIN=${RELAIS_INSTALLER_PROCHAIN_MIN:-10}
NUIT_DEBUT=${RELAIS_INSTALLER_NUIT_DEBUT:-0100}
NUIT_FIN=${RELAIS_INSTALLER_NUIT_FIN:-0730}
ATTENTE_S=${RELAIS_INSTALLER_ATTENTE_S:-20}                                       # délai laissé au relais pour passer le contrôle
PAS_S=${RELAIS_INSTALLER_PAS_S:-1}
STABLE_S=${RELAIS_INSTALLER_STABLE_S:-3}                                          # second regard après ce délai (relais qui tombe juste après)
EPOCH=${RELAIS_INSTALLER_EPOCH:-$(date +%s)}                                      # « maintenant » des refus de moment (essais)

usage() { echo "usage : $0 --simuler [--retour [DOSSIER]] | --appliquer | --retour [DOSSIER]   (options : --de-nuit | --forcer | --calme MINUTES)" >&2; exit 2; }

[[ $# -ge 1 ]] || usage
ecrire=1; action=pose; de_nuit=0; forcer=0; dossier=""
case $1 in
  --simuler) ecrire=0 ;;
  --appliquer) ;;
  --retour) action=retour ;;
  *) usage ;;
esac
premier=$1; shift
while [[ $# -gt 0 ]]; do
  case $1 in
    --de-nuit) de_nuit=1 ;;
    --forcer) forcer=1 ;;
    --calme) [[ $# -ge 2 && $2 =~ ^[0-9]+$ ]] || usage; CALME_MIN=$2; shift ;;
    --retour) [[ $premier == --simuler && $action == pose ]] || usage; action=retour ;;
    --*) usage ;;
    *) [[ $action == retour && -z $dossier ]] || usage; dossier=$1 ;;
  esac
  shift
done
for n in "$CALME_MIN" "$PROCHAIN_MIN" "$ATTENTE_S" "$EPOCH"; do [[ $n =~ ^[0-9]+$ ]] || { echo "REFUS : réglage numérique attendu, lu « $n »" >&2; exit 1; }; done
[[ $NUIT_DEBUT =~ ^[0-9]{4}$ && $NUIT_FIN =~ ^[0-9]{4}$ ]] || { echo "REFUS : fenêtre de nuit attendue en HHMM" >&2; exit 1; }

refus() { echo "REFUS : $*" >&2; exit 1; }
empreinte() { sha256sum "$1" | cut -d' ' -f1; }
heure() { date '+%Y-%m-%d %H:%M:%S'; }

compile() {   # compilation en mémoire : équivaut à « python3 -m py_compile » sans écrire de __pycache__ à côté de la source
  "$PYTHON" -I -c 'import sys; f = sys.argv[1]; compile(open(f, "rb").read(), f, "exec")' "$1"
}

url_etat() {   # route d'état du relais : adresse d'écoute de l'unité installée, sinon celle par défaut du relais
  local e=""
  if [[ -n ${RELAIS_INSTALLER_ETAT_URL:-} ]]; then echo "$RELAIS_INSTALLER_ETAT_URL"; return; fi
  if [[ -r $UNITE ]]; then e=$(sed -n 's/^Environment=LINGARR_RELAIS_ECOUTE=//p' "$UNITE" | tail -n 1); fi
  echo "http://${e:-172.31.90.1:11435}/etat"
}
ETAT_URL=$(url_etat)

lire_etat() {   # GET de la route d'état : une ligne « pret=0|1 raison=… » ; échec si muet ou si la réponse n'est pas celle du relais
  local rep
  rep=$("$CURL" -s -f --max-time 5 "$ETAT_URL" 2>/dev/null) || return 1
  printf '%s' "$rep" | "$PYTHON" -I -c '
import json, sys
d = json.load(sys.stdin)
if not isinstance(d, dict) or not isinstance(d.get("pret"), bool):
    sys.exit(1)
print("pret=%d raison=%s" % (d["pret"], str(d.get("raison") or "").replace("\n", " ")))' 2>/dev/null
}

service_actif() { [[ $("$SYSTEMCTL" is-active "$SERVICE" 2>/dev/null || true) == active ]]; }

# ---------------------------------------------------------------------------------------------------------------- moment sûr
REPORTS=()
moment() {   # relève, en lecture seule, les signes d'une traduction en cours ou récente ; remplit REPORTS
  local sortie u charge actif reste occupees=() e ligne t age hm j h prochain
  REPORTS=()
  sortie=$("$SYSTEMCTL" list-units --all --plain --no-legend --type=service "$MOTIF") || refus "« $SYSTEMCTL list-units » ne répond pas"
  while read -r u charge actif reste; do
    case ${actif:-} in active|activating|reloading|deactivating) occupees+=("$u ($actif)") ;; esac
  done <<<"$sortie"
  if [[ ${#occupees[@]} -gt 0 ]]; then
    REPORTS+=("unité de traduction en cours : ${occupees[*]}"); echo "  REPORT  unités $MOTIF : ${occupees[*]}"
  else echo "  ok      unités $MOTIF : aucune active ni en activation"; fi

  if [[ -e $VERROU ]] && ! "$FLOCK" -n "$VERROU" true 2>/dev/null; then
    REPORTS+=("verrou commun de nuit tenu ($VERROU)"); echo "  REPORT  verrou $VERROU : tenu par une tâche"
  else echo "  ok      verrou $VERROU : libre"; fi

  if e=$(lire_etat); then
    if [[ $e == pret=0* && $e == *"traduction"*"en cours"* ]]; then
      REPORTS+=("le relais dit : ${e#* raison=}"); echo "  REPORT  route d'état $ETAT_URL : ${e#* raison=}"
    else echo "  ok      route d'état $ETAT_URL : aucune demande en cours (${e})"; fi
  elif service_actif; then
    REPORTS+=("route d'état muette alors que le service est actif (doute)"); echo "  REPORT  route d'état $ETAT_URL : muette alors que $SERVICE est actif (doute)"
  else echo "  note    route d'état $ETAT_URL : muette et $SERVICE n'est pas actif (aucune traduction possible)"; fi

  ligne=""
  if [[ -r $JOURNAL ]]; then ligne=$(grep -v ' prêt : ' "$JOURNAL" | tail -n 1 || true); fi
  if [[ -n $ligne ]]; then
    t=$(date -d "${ligne:0:19}" +%s 2>/dev/null) || t=$(stat -c %Y "$JOURNAL")
    age=$((EPOCH - t))
    if [[ $age -lt $((CALME_MIN * 60)) ]]; then
      REPORTS+=("dernière ligne du journal du relais il y a $((age / 60)) min (moins de $CALME_MIN min)")
      echo "  REPORT  journal $JOURNAL : dernière ligne à ${ligne:0:19}, il y a $((age / 60)) min (seuil $CALME_MIN min)"
    else echo "  ok      journal $JOURNAL : dernière ligne à ${ligne:0:19} (plus de $CALME_MIN min)"; fi
  else echo "  ok      journal $JOURNAL : aucune ligne de demande"; fi

  prochain=""
  sortie=$("$SYSTEMCTL" list-timers --all --plain --no-legend "$MOTIF" 2>/dev/null) || sortie=""
  while read -r _ j h reste; do
    t=$(date -d "${j:-} ${h:-}" +%s 2>/dev/null) || continue
    if [[ $t -ge $EPOCH && $((t - EPOCH)) -lt $((PROCHAIN_MIN * 60)) ]]; then prochain="$j $h"; fi
  done <<<"$sortie"
  if [[ -n $prochain ]]; then
    REPORTS+=("passage de traduction prévu à $prochain (dans moins de $PROCHAIN_MIN min)"); echo "  REPORT  minuteries $MOTIF : passage à $prochain, dans moins de $PROCHAIN_MIN min"
  else echo "  ok      minuteries $MOTIF : aucun passage dans les $PROCHAIN_MIN min"; fi

  hm=$(date -d "@$EPOCH" +%H%M)
  if [[ $((10#$hm)) -ge $((10#$NUIT_DEBUT)) && $((10#$hm)) -lt $((10#$NUIT_FIN)) ]]; then
    if [[ $de_nuit == 1 ]]; then echo "  note    il est ${hm:0:2}:${hm:2}, dans la fenêtre de nuit ${NUIT_DEBUT:0:2}:${NUIT_DEBUT:2}-${NUIT_FIN:0:2}:${NUIT_FIN:2} : accepté (--de-nuit)"
    else
      REPORTS+=("fenêtre de nuit ${NUIT_DEBUT:0:2}:${NUIT_DEBUT:2}-${NUIT_FIN:0:2}:${NUIT_FIN:2} (option --de-nuit pour passer outre)")
      echo "  REPORT  il est ${hm:0:2}:${hm:2} : fenêtre de nuit ${NUIT_DEBUT:0:2}:${NUIT_DEBUT:2}-${NUIT_FIN:0:2}:${NUIT_FIN:2} (traductions, contrôle du matin)"
    fi
  else echo "  ok      il est ${hm:0:2}:${hm:2} : hors fenêtre de nuit ${NUIT_DEBUT:0:2}:${NUIT_DEBUT:2}-${NUIT_FIN:0:2}:${NUIT_FIN:2}"; fi
}

decider_moment() {   # 0 = on peut agir ; sinon sort en 75 (ou le dit, en simulation)
  local r
  echo "Moment :"
  moment
  [[ ${#REPORTS[@]} -gt 0 ]] || return 0
  if [[ $forcer == 1 ]]; then echo "  --forcer : ${#REPORTS[@]} motif(s) de report ignoré(s)"; return 0; fi
  if [[ $ecrire == 0 ]]; then
    echo "SIMULATION : lancé maintenant, l'outil REPORTERAIT (code 75) sans rien toucher :"
    for r in "${REPORTS[@]}"; do echo "  - $r"; done
    return 0
  fi
  echo "REPORT (code 75) : rien n'est touché, à relancer plus tard." >&2
  for r in "${REPORTS[@]}"; do echo "  - $r" >&2; done
  exit 75
}

# ---------------------------------------------------------------------------------------------------------------- pose et contrôle
TMP=""; EN_COURS=0; AVANT=""; H_AVANT=""; PROP=""; DROITS=""; ETAT_F=""
noter() { if [[ -n $ETAT_F ]]; then echo "$*" >> "$ETAT_F"; fi; }

poser() {   # $1 = fichier à poser, $2 = son empreinte : fichier temporaire à côté, propriétaire et droits de l'ancienne, renommage
  TMP=$(dirname "$POSE")/.$NOM.pose-$$
  cp -- "$1" "$TMP"
  chmod "$DROITS" "$TMP"
  chown "$PROP" "$TMP"
  [[ $(empreinte "$TMP") == "$2" ]] || { rm -f "$TMP"; TMP=""; echo "ÉCHEC : la copie temporaire n'a pas l'empreinte attendue" >&2; return 1; }
  mv -f -- "$TMP" "$POSE"
  TMP=""
  echo "+ posé : $POSE ($PROP, $DROITS, empreinte ${2:0:12}…)"
}

pret_au_journal() {   # une ligne « prêt » écrite après l'octet $1 du journal (journal tourné entre-temps : tout le fichier neuf)
  local taille
  [[ -r $JOURNAL ]] || return 1
  taille=$(stat -c %s "$JOURNAL")
  if [[ $taille -lt $1 ]]; then grep -q ' prêt : ' "$JOURNAL"; else tail -c "+$(($1 + 1))" "$JOURNAL" | grep -q ' prêt : '; fi
}

controle() {   # $1 = empreinte attendue, $2 = taille du journal avant le redémarrage ; 0 = tout bon
  local fin=$((SECONDS + ATTENTE_S)) a=0 e=0 p=0 s=0 h=0 rep=""
  while :; do
    a=0; e=0; p=0
    if service_actif; then a=1; fi
    if rep=$(lire_etat); then e=1; fi
    if pret_au_journal "$2"; then p=1; fi
    if [[ $a$e$p == 111 || $SECONDS -ge $fin ]]; then break; fi
    sleep "$PAS_S"
  done
  if [[ $a$e$p == 111 ]]; then
    sleep "$STABLE_S"
    if service_actif && lire_etat >/dev/null; then s=1; fi
  fi
  if [[ -f $POSE && $(empreinte "$POSE") == "$1" ]]; then h=1; fi
  echo "  $([[ $a == 1 ]] && echo "ok    " || echo "ÉCHEC ") service $SERVICE actif"
  echo "  $([[ $e == 1 ]] && echo "ok    " || echo "ÉCHEC ") route d'état $ETAT_URL répond${rep:+ ($rep)}"
  echo "  $([[ $p == 1 ]] && echo "ok    " || echo "ÉCHEC ") ligne « prêt » neuve dans $JOURNAL"
  echo "  $([[ $s == 1 ]] && echo "ok    " || echo "ÉCHEC ") toujours actif et joignable ${STABLE_S} s plus tard"
  echo "  $([[ $h == 1 ]] && echo "ok    " || echo "ÉCHEC ") empreinte installée = empreinte attendue (${1:0:12}…)"
  [[ $a$e$p$s$h == 11111 ]]
}

redemarrer_et_controler() {   # $1 = empreinte attendue
  local taille=0
  if [[ -r $JOURNAL ]]; then taille=$(stat -c %s "$JOURNAL"); fi
  echo "+ $SYSTEMCTL restart $SERVICE"
  "$SYSTEMCTL" restart "$SERVICE" || echo "  « restart » a rendu une erreur"
  echo "Contrôle :"
  controle "$1" "$taille"
}

retour_auto() {   # remet la copie d'avant ; 0 = le relais d'avant tourne et passe le contrôle
  echo "RETOUR AUTOMATIQUE : la copie d'avant est remise ($AVANT)." >&2
  noter "retour automatique : commencé à $(heure)"
  if poser "$AVANT" "$H_AVANT" && redemarrer_et_controler "$H_AVANT"; then
    noter "retour automatique : réussi à $(heure), la copie d'avant est en service"
    return 0
  fi
  noter "retour automatique : RATÉ à $(heure), le relais est à voir"
  return 1
}

fin() {   # sortie imprévue (signal, erreur) pendant la pose : on ne laisse pas une copie non contrôlée en service
  local c=$?
  if [[ -n $TMP ]]; then rm -f "$TMP"; fi
  if [[ $EN_COURS == 1 ]]; then
    EN_COURS=0
    echo "INTERRUPTION pendant la pose (code $c)." >&2
    if retour_auto; then echo "ÉCHEC : pose interrompue, la copie d'avant est remise et contrôlée." >&2; exit 3; fi
    echo "ÉCHEC GRAVE : pose interrompue et retour automatique raté ; copie d'avant : $AVANT" >&2; exit 4
  fi
  exit "$c"
}

operation() {   # $1 = fichier à mettre en service, $2 = son empreinte, $3 = préfixe du dossier de copie (avant | retour), $4 = libellé
  local d
  exec 9<"$(dirname "$POSE")"
  "$FLOCK" -n 9 || refus "un autre passage de cet outil est en cours"
  d=$SAUV/$3-$(date +%Y%m%d-%H%M%S)
  [[ ! -e $d ]] || refus "$d existe déjà (deux passages dans la même seconde)"
  install -d -m 0750 "$d"
  cp -a -- "$POSE" "$d/$NOM"
  AVANT=$d/$NOM
  [[ $(empreinte "$AVANT") == "$H_AVANT" ]] || refus "la copie datée n'a pas l'empreinte de la copie en service"
  echo "$H_AVANT  $NOM" > "$d/EMPREINTE.sha256"
  ETAT_F=$d/ETAT.txt
  {
    echo "opération : $4"
    echo "début : $(heure)"
    echo "service : $SERVICE"
    echo "copie en service : $POSE ($PROP, droits $DROITS)"
    echo "empreinte de la copie gardée ici : $H_AVANT"
    echo "fichier mis en service : $1"
    echo "empreinte du fichier mis en service : $2"
    echo "remettre cette copie : $0 --retour $d"
  } > "$ETAT_F"
  echo "+ copie datée : $d ($NOM, EMPREINTE.sha256, ETAT.txt)"
  trap fin EXIT
  trap 'exit 130' INT TERM HUP
  EN_COURS=1
  if poser "$1" "$2" && redemarrer_et_controler "$2"; then
    EN_COURS=0
    noter "résultat : fait et contrôlé à $(heure)"
    return 0
  fi
  EN_COURS=0
  noter "résultat : contrôle RATÉ à $(heure)"
  echo "ÉCHEC du contrôle : la copie posée ne donne pas un relais sain." >&2
  if retour_auto; then
    echo "ÉCHEC : $4 non faite. La copie d'avant est remise, le relais est reparti et passe le contrôle. Rien d'autre à faire ; trace : $ETAT_F" >&2
    exit 3
  fi
  echo "ÉCHEC GRAVE : $4 non faite ET le relais ne passe pas le contrôle avec la copie d'avant. À voir tout de suite :" >&2
  echo "  $SYSTEMCTL status $SERVICE ; tail $JOURNAL ; copie d'avant : $AVANT ; trace : $ETAT_F" >&2
  exit 4
}

plan() {   # $1 = fichier à mettre en service, $2 = son empreinte, $3 = préfixe du dossier de copie
  if [[ ${#REPORTS[@]} -gt 0 && $forcer == 0 ]]; then echo "Au moment sûr, l'outil ferait, dans l'ordre (rien n'est écrit ni redémarré par cette simulation) :"
  else echo "SIMULATION : rien n'est écrit, rien n'est redémarré. Lancé maintenant, l'outil ferait, dans l'ordre :"; fi
  echo "  1. copie datée de $POSE (empreinte ${H_AVANT:0:12}…) dans $SAUV/$3-<date-heure>/, avec EMPREINTE.sha256 et ETAT.txt"
  echo "  2. copie de $1 vers $(dirname "$POSE")/.$NOM.pose-<pid>, chown $PROP, chmod $DROITS, empreinte revérifiée"
  echo "  3. renommage en $POSE (remplacement atomique)"
  echo "  4. $SYSTEMCTL restart $SERVICE (coupure d'environ une seconde ; aucune autre unité touchée, pas de daemon-reload)"
  echo "  5. contrôle (au plus $ATTENTE_S s) : service actif, GET $ETAT_URL, ligne « prêt » neuve dans $JOURNAL, empreinte installée = ${2:0:12}…"
  echo "  6. contrôle raté : retour automatique à la copie de l'étape 1, redémarrage, nouveau contrôle, code 3 (ou 4)"
}

# ---------------------------------------------------------------------------------------------------------------- déroulement
[[ -f $POSE ]] || refus "$POSE absent : le relais n'est pas installé (cet outil remplace une copie en service, il ne pose pas l'unité)"
H_AVANT=$(empreinte "$POSE")
PROP=$(stat -c '%u:%g' "$POSE")
DROITS=$(stat -c '%a' "$POSE")
echo "Copie en service : $POSE ($(stat -c '%U:%G' "$POSE"), droits $DROITS)"
echo "  empreinte : $H_AVANT"
echo "  service $SERVICE : $("$SYSTEMCTL" is-active "$SERVICE" 2>/dev/null || true)"

if [[ $action == retour ]]; then
  if [[ -z $dossier ]]; then
    for d in "$SAUV"/avant-*/; do
      if [[ -f $d$NOM ]]; then dossier=${d%/}; fi
    done
    [[ -n $dossier ]] || refus "aucune copie « avant-* » sous $SAUV : donner le dossier en argument"
  fi
  dossier=${dossier%/}
  A_POSER=$dossier/$NOM
  [[ -f $A_POSER ]] || refus "$A_POSER absent"
  H_NEUF=$(empreinte "$A_POSER")
  echo "Copie à remettre : $A_POSER"
  echo "  empreinte : $H_NEUF"
  if [[ -f $dossier/EMPREINTE.sha256 ]]; then
    [[ $(cut -d' ' -f1 "$dossier/EMPREINTE.sha256") == "$H_NEUF" ]] || refus "la copie de $dossier n'a plus l'empreinte notée à sa sauvegarde"
    echo "  conforme à EMPREINTE.sha256"
  else echo "  note : pas de fichier EMPREINTE.sha256 dans ce dossier (copie faite à la main)"; fi
  compile "$A_POSER" || refus "la copie à remettre ne compile pas"
  if [[ $H_NEUF == "$H_AVANT" ]] && cmp -s "$A_POSER" "$POSE"; then
    echo "Déjà en place : la copie en service est identique à celle de $dossier. Rien à faire."
    exit 0
  fi
  decider_moment
  if [[ $ecrire == 0 ]]; then
    plan "$A_POSER" "$H_NEUF" retour
    echo "Pour le faire : $0 --retour $dossier"
    exit 0
  fi
  operation "$A_POSER" "$H_NEUF" retour "retour à la copie de $dossier (--retour)"
  echo "RETOUR FAIT : la copie de $dossier est en service et contrôlée ; la copie retirée est gardée dans $(dirname "$AVANT")."
  if [[ -f $SOURCE ]] && ! cmp -s "$SOURCE" "$POSE"; then
    echo "La garde dira « copie installée différente du dépôt » tant que $SOURCE reste différent : attendu après un retour."
  fi
  exit 0
fi

[[ -f $SOURCE ]] || refus "source absente : $SOURCE"
H_NEUF=$(empreinte "$SOURCE")
echo "Source : $SOURCE"
echo "  empreinte : $H_NEUF"
compile "$SOURCE" || refus "la source ne compile pas : rien n'est posé"
echo "  compilation : bonne"
if [[ -n $ESSAI && -f $ESSAI ]]; then
  if sortie=$(LINGARR_RELAIS_FICHIER=$SOURCE "$PYTHON" -I -B "$ESSAI" 2>&1); then echo "  essai hors ligne $(basename "$ESSAI") : $(tail -n 1 <<<"$sortie")"
  else tail -n 15 <<<"$sortie" >&2; refus "l'essai hors ligne du relais échoue sur cette source : rien n'est posé"; fi
else echo "  essai hors ligne : aucun à côté de la source"; fi
if [[ $H_NEUF == "$H_AVANT" ]] && cmp -s "$SOURCE" "$POSE"; then
  echo "Déjà à jour : la copie en service est identique à la source. Rien à faire, rien n'est redémarré."
  exit 0
fi
echo "La copie en service DIFFÈRE de la source : à reposer."
decider_moment
if [[ $ecrire == 0 ]]; then
  plan "$SOURCE" "$H_NEUF" avant
  echo "Pour le faire : $0 --appliquer   ·   retour ensuite : $0 --retour"
  exit 0
fi
operation "$SOURCE" "$H_NEUF" avant "pose de la source (--appliquer)"
echo "POSÉ ET CONTRÔLÉ : $POSE est identique à $SOURCE, $SERVICE est reparti."
echo "Retour arrière : $0 --retour $(dirname "$AVANT")"
