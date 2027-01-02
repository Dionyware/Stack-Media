#!/usr/bin/env bash
# Tests du kit Kodi contre un FAUX hôte local (aucune connexion à la box, secrets factices, sauvegardes en /tmp).
# Usage : lancer-tests.sh   (crée un dossier temporaire, le supprime à la fin sauf GARDER=1)
set -euo pipefail
ICI=$(cd "$(dirname "$0")" && pwd)
PILE=${MEDIA_STACK_RACINE:-/srv/media-stack}   # essais-racine-20261227 : racine essayable ; dans l'unité de lancer-sans-droits.sh : /srv/media-stack (copie)
SCR=$PILE/scripts
W=$(mktemp -d /tmp/kodi-faux.XXXXXX); F=$W/box
port() { python3 -I -c 'import socket;s=socket.socket();s.bind(("127.0.0.1",0));print(s.getsockname()[1])'; }
PH=$(port); PT=$(port); PA=$(port)
export KODI_FAUX=$F KODI_FAUX_HTTP=$PH KODI_FAUX_TCP=$PT KIT_SECRETS=$W/secrets KIT_SAUVEGARDES=$W/sauvegardes KIT_VERROU=$W/KODI-VERROU-essai
ARR_PID=""
# arrêt du faux Kodi par son faux systemctl (attend la fin : il réécrit guisettings.xml en s'arrêtant, sinon course avec rm -rf)
fin() { [[ -x $F/bin/systemctl ]] && "$F/bin/systemctl" stop kodi 2>/dev/null; [[ -n $ARR_PID ]] && { kill "$ARR_PID" 2>/dev/null; wait "$ARR_PID" 2>/dev/null || true; }; [[ ${GARDER:-0} == 1 ]] || rm -rf "$W"; }
trap fin EXIT
NOK=0; ok() { echo "  [OK] $*"; }; ko() { echo "  [KO] $*"; NOK=$((NOK+1)); }
verif() { local d=$1; shift; if "$@"; then ok "$d"; else ko "$d"; fi; }

# --- faux hôte
UD=$F/storage/.kodi/userdata; P=$UD/profiles/home
mkdir -p "$F/bin" "$F/run" "$F/etc" "$P/Database" "$UD/Database" "$W/secrets" \
  "$F/storage/.kodi/addons/metadata.themoviedb.org.python/resources" "$F/usr/share/kodi/addons/metadata.tvshows.themoviedb.org.python/resources"
printf 'NAME="CoreELEC"\nID="coreelec"\nVERSION="21.3-Omega_avdvplus_R10 (FAUX)"\n' > "$F/etc/os-release"; : > "$F/etc/shadow"
cat > "$F/bin/systemctl" <<EOF
#!/bin/sh
P=$F/run/kodi.pid
vivant() { [ -f \$P ] && kill -0 \$(cat \$P) 2>/dev/null; }
case "\$1" in
 stop) [ -n "\${KIT_VERROU:-}" ] && cat "\$KIT_VERROU" > $F/run/verrou-vu 2>/dev/null; rm -f $F/run/muet   # reprise-20261227 : verrou vu à l'arrêt ; un redémarrage guérit le mutisme
       if vivant; then kill \$(cat \$P); while vivant; do sleep 0.2; done; fi; rm -f \$P ;;
 start) vivant && exit 0; nohup python3 -I $ICI/faux-kodi.py $F $PH $PT >/dev/null 2>&1 & echo \$! > \$P; sleep 0.5 ;;
 restart) "\$0" stop kodi; "\$0" start kodi ;;
esac
EOF
printf '#!/bin/sh\n[ "$1" = kodi.bin ] && [ -f %s/run/kodi.pid ] && kill -0 $(cat %s/run/kodi.pid) 2>/dev/null\n' "$F" "$F" > "$F/bin/pidof"
printf '#!/bin/sh\nIFS= read -r l; printf "%%s" "${l#*:}" > %s/etc/mdp-root\n' "$F" > "$F/bin/chpasswd"
chmod +x "$F/bin/"*
if [[ ${BUSYBOX:-0} == 1 ]]; then   # commandes distantes exécutées par busybox (comme CoreELEC)
  for a in tar sha256sum df ls cat mkdir chmod mv grep rm tail cut sleep stat; do ln -sf "$(command -v busybox)" "$F/bin/$a"; done
  export KODI_FAUX_SH="busybox sh"; echo "(mode busybox)"
fi
cat > "$UD/profiles.xml" <<'EOF'
<profiles><lastloaded>1</lastloaded><useloginscreen>false</useloginscreen>
<profile><name>Master user</name><directory pathversion="1">special://masterprofile/</directory></profile>
<profile><name>home</name><directory pathversion="1">special://masterprofile/profiles/home/</directory><hasdatabases>true</hasdatabases><hassources>true</hassources></profile></profiles>
EOF
printf '<settings version="2"><setting id="services.webserver">false</setting><setting id="filecache.memorysize">256</setting><setting id="services.esenabled" default="true">true</setting></settings>\n' > "$P/guisettings.xml"
cat > "$P/sources.xml" <<'EOF'
<sources><programs><default pathversion="1"></default></programs>
<video><default pathversion="1"></default>
<source><name>AllDebrid</name><path pathversion="1">nfs://https://utilisateur:JETONSECRET@myfiles.debrid.it/magnets/</path><allowsharing>true</allowsharing></source>
<source><name>Disque USB</name><path pathversion="1">/var/media/Nouveau nom/</path><allowsharing>true</allowsharing></source>
</video><music><default pathversion="1"></default></music></sources>
EOF
cp "$P/sources.xml" "$W/sources.orig"
sqlite3 "$P/Database/MyVideos131.db" "CREATE TABLE path (idPath integer primary key, strPath text, strContent text, strScraper text, strHash text, scanRecursive integer, useFolderNames bool, strSettings text, noUpdate bool, exclude bool, allAudio bool, dateAdded text, idParentPath integer); INSERT INTO path(strPath,strContent,strScraper) VALUES ('/var/media/Nouveau nom/','movies','metadata.themoviedb.org.python');"
sqlite3 "$UD/Database/Addons33.db" "CREATE TABLE installed(id integer primary key, addonID text, enabled bool);"
cat > "$F/storage/.kodi/addons/metadata.themoviedb.org.python/resources/settings.xml" <<'EOF'
<settings version="1"><section id="s"><category id="c"><group id="1">
<setting id="language" type="string"><default>en-US</default><constraints><options><option label="1">en-US</option><option label="2">fr-FR</option></options></constraints></setting>
<setting id="searchlanguage" type="string"><default>en-US</default><constraints><options><option label="1">en-US</option><option label="2">fr-FR</option></options></constraints></setting>
<setting id="tmdbcertcountry" type="string"><default>us</default><constraints><options><option label="1">us</option><option label="2">fr</option></options></constraints></setting>
<setting id="certprefix" type="string"><default>Rated </default></setting>
<setting id="enable_fanarttv_artwork" type="boolean"><default>true</default></setting>
<setting id="fanarttv_language" type="string"><default>en</default><constraints><options><option label="1">en</option><option label="2">fr</option></options></constraints></setting>
</group></category></section></settings>
EOF
cat > "$F/usr/share/kodi/addons/metadata.tvshows.themoviedb.org.python/resources/settings.xml" <<'EOF'
<settings version="1"><section id="s"><category id="c"><group id="1">
<setting id="language" type="string"><default>en-US</default></setting>
<setting id="tmdbcertcountry" type="string"><default>us</default></setting>
<setting id="enable_fanarttv" type="boolean"><default>false</default></setting>
</group></category></section></settings>
EOF
printf 'COREELEC_HOST=127.0.0.1\nCOREELEC_USER=root\nCOREELEC_PASSWORD=FauxMdpSsh\n' > "$W/secrets/media.env"
printf 'KODI_WEB_USER=kodi\nKODI_WEB_PASSWORD=FauxWeb123\nSAMBA_USER=kodi\nRADARR_API_KEY=clefaux\nSONARR_API_KEY=clefaux\n' > "$W/secrets/apps.env"
printf 'FauxSamba456\n' > "$W/secrets/samba_kodi_password"
"$F/bin/systemctl" start kodi

secrets_absents() { ! grep -qE 'FauxWeb123|FauxSamba456|FauxMdpSsh|JETONSECRET' "$1"; }
K="$SCR/kodi-appliquer.sh"
echo "### 1. --simuler (box joignable, serveur web inactif)"
"$K" --simuler > "$W/t1.log" 2>&1 || true
verif "simulation : code 0" grep -q "Simulation terminée" "$W/t1.log"
verif "simulation : box non modifiée" cmp -s "$P/sources.xml" "$W/sources.orig"
verif "simulation : advancedsettings non créé" test ! -e "$UD/advancedsettings.xml"
verif "simulation : voie TCP détectée" grep -q "9090 via tunnel SSH : OK" "$W/t1.log"
verif "simulation : scrapers simulés (2/2)" grep -q "scrapers : 2/2" "$W/t1.log"
verif "simulation : aucun secret affiché" secrets_absents "$W/t1.log"

echo "### 2. --appliquer (voie JSON-RPC TCP)"
"$K" --appliquer > "$W/t2.log" 2>&1 && ok "appliquer : code 0" || { ko "appliquer : code $?"; tail -25 "$W/t2.log"; }
TS2=$(ls "$F/storage" | grep backup-claude- | tail -1 | sed 's/backup-claude-//')
verif "sauvegarde box présente" test -s "$F/storage/backup-claude-$TS2/userdata.tar"
verif "copie station présente" test -s "$W/sauvegardes/kodi-$TS2/userdata.tar"
verif "advancedsettings installé" cmp -s "$UD/advancedsettings.xml" "$PILE/plan/am6b/kit/advancedsettings.xml"
verif "source debrid retirée" bash -c "! grep -q debrid '$P/sources.xml'"
verif "sources movies/tv ajoutées" grep -q 'smb://10.0.0.10/media/tv/' "$P/sources.xml"
verif "listes par genre installées" test -s "$P/playlists/video/kit-films-action.xsp"
verif "USB conservée" grep -q 'Nouveau nom' "$P/sources.xml"
verif "pas de mot de passe dans sources.xml" bash -c "! grep -q FauxSamba456 '$P/sources.xml'"
verif "passwords.xml 600 avec l'identifiant" bash -c "[[ \$(stat -c %a '$P/passwords.xml') == 600 ]] && grep -q 'FauxSamba456@10.0.0.10/media/' '$P/passwords.xml'"
verif "scraper films fr-FR en base" bash -c "sqlite3 '$P/Database/MyVideos131.db' \"select strSettings from path where strPath='smb://10.0.0.10/media/movies/'\" | grep -q '<setting id=\"language\">fr-FR'"
verif "scraper séries tvshows en base" bash -c "[[ \$(sqlite3 '$P/Database/MyVideos131.db' \"select strContent||'|'||strScraper from path where strPath='smb://10.0.0.10/media/tv/'\") == 'tvshows|metadata.tvshows.themoviedb.org.python' ]]"
verif "réglages relus (guisettings écrit par le faux Kodi)" bash -c "systemctl() { :; }; '$F/bin/systemctl' stop kodi; grep -q 'filecache.memorysize\">512' '$P/guisettings.xml' && grep -q 'smb.minprotocol\">3' '$P/guisettings.xml' && grep -q 'filecache.readfactor\">0' '$P/guisettings.xml' && grep -q 'services.webserver\">true' '$P/guisettings.xml'; r=\$?; '$F/bin/systemctl' start kodi; exit \$r"
verif "contrôle OK" grep -q "contrôle OK" "$W/t2.log"
verif "appliquer : aucun secret affiché ni journalisé" bash -c "! grep -qE 'FauxWeb123|FauxSamba456|FauxMdpSsh|JETONSECRET' '$W/t2.log' '$W/sauvegardes/kodi-$TS2/journal.txt'"

echo "### 3. --appliquer bis (idempotence, serveur web déjà actif)"
sleep 1; "$K" --appliquer > "$W/t3.log" 2>&1 && ok "2e passage : code 0" || { ko "2e passage"; tail -20 "$W/t3.log"; }
verif "2e passage : sources non dupliquées" bash -c "[[ \$(grep -c 'media/movies/' '$P/sources.xml') == 1 ]]"
verif "2e passage : web déjà actif" grep -q "déjà actif" "$W/t3.log"
verif "2e passage : chemins déjà configurés gardés" grep -q "movies : smb://10.0.0.10/media/movies/ mis à jour" "$W/t3.log"

echo "### 4. --retour vers la 1re sauvegarde"
"$K" --retour "$TS2" > "$W/t4.log" 2>&1 && ok "retour : code 0" || { ko "retour"; tail -20 "$W/t4.log"; }
verif "retour : sources.xml d'origine" cmp -s "$P/sources.xml" "$W/sources.orig"
verif "retour : advancedsettings retiré" test ! -e "$UD/advancedsettings.xml"
verif "retour : passwords.xml retiré" test ! -e "$P/passwords.xml"
verif "retour : listes kit-*.xsp retirées" bash -c "! ls '$P/playlists/video/'kit-*.xsp >/dev/null 2>&1"
verif "retour : base sans les chemins smb" bash -c "[[ \$(sqlite3 '$P/Database/MyVideos131.db' \"select count(*) from path where strPath like 'smb:%'\") == 0 ]]"

echo "### 5. --appliquer avec JSON-RPC TCP fermé (repli guisettings Kodi arrêté)"
# reprise-20261227 : serveur web inactif ET TCP fermé = état de lecture inconnu : refus sans --forcer, puis --forcer d'un humain (terminal simulé)
FAUX_SANS_TCP=1 "$F/bin/systemctl" restart kodi   # le faux Kodi en cours a encore son TCP : le relancer TCP fermé (serveur web inactif depuis le retour)
sleep 1; rc=0; FAUX_SANS_TCP=1 "$K" --appliquer > "$W/t5a.log" 2>&1 < /dev/null || rc=$?
verif "Kodi muet (ni HTTP ni TCP) : refus code 75" test "$rc" = 75
verif "Kodi muet : Kodi pas arrêté" "$F/bin/pidof" kodi.bin
verif "Kodi muet : motif dit" grep -q "ne répond pas" "$W/t5a.log"
FAUX_SANS_TCP=1 env -u INVOCATION_ID script -qec "$K --appliquer --forcer" /dev/null > "$W/t5.log" 2>&1 && ok "repli : code 0 (--forcer au terminal)" || { ko "repli"; tail -25 "$W/t5.log"; }
verif "repli emprunté" grep -q "repli, édition" "$W/t5.log"
verif "repli : contrôle OK" grep -q "contrôle OK" "$W/t5.log"
verif "repli : aucun secret affiché" secrets_absents "$W/t5.log"

echo "### 6. kodi-activer-connexions.sh"
python3 -I "$ICI/faux-arr.py" "$PA" clefaux kodi FauxWeb123 & ARR_PID=$!; sleep 0.6
export KIT_RADARR_URL=http://127.0.0.1:$PA/radarr/api/v3 KIT_SONARR_URL=http://127.0.0.1:$PA/sonarr/api/v3 KIT_KODI_HOTE=127.0.0.1 KIT_KODI_PORT=$PH
C="$SCR/kodi-activer-connexions.sh"
"$C" --simuler > "$W/t6a.log" 2>&1 && ok "connexions simuler : code 0" || { ko "connexions simuler"; cat "$W/t6a.log"; }
verif "simuler : PUT annoncé seulement" grep -q "\[simulation\] POST /notification/test" "$W/t6a.log"
"$C" --appliquer > "$W/t6b.log" 2>&1 && ok "connexions appliquer : code 0" || { ko "connexions appliquer"; cat "$W/t6b.log"; }
verif "tests Radarr/Sonarr OK" bash -c "[[ \$(grep -c 'Kodi : OK' '$W/t6b.log') == 2 ]]"
verif "scan lancé" grep -q "VideoLibrary.Scan lancé" "$W/t6b.log"
verif "connexions : aucun secret affiché" secrets_absents "$W/t6b.log"
"$C" --retour > "$W/t6c.log" 2>&1 && ok "connexions retour : code 0" || { ko "connexions retour"; cat "$W/t6c.log"; }
sed -i 's/KODI_WEB_PASSWORD=FauxWeb123/KODI_WEB_PASSWORD=Mauvais999/' "$W/secrets/apps.env"
"$C" --appliquer > "$W/t6d.log" 2>&1 && ko "mauvais mot de passe : devait échouer" || ok "mauvais mot de passe Kodi : refus sans modification"
sed -i 's/KODI_WEB_PASSWORD=Mauvais999/KODI_WEB_PASSWORD=FauxWeb123/' "$W/secrets/apps.env"

echo "### 7. --changer-mdp-ssh"
if [[ ${BUSYBOX:-0} == 1 ]]; then echo "  (ignoré en mode busybox : son applet chpasswd agirait sur la station)"; else
"$K" --changer-mdp-ssh --simuler > "$W/t7a.log" 2>&1 && ok "mdp simuler : code 0" || ko "mdp simuler"
"$K" --changer-mdp-ssh --appliquer > "$W/t7b.log" 2>&1 && ko "mdp sans autorisation : devait être refusé" || ok "mdp sans KODI_AUTORISER_MDP_SSH=oui : refusé"
verif "media.env inchangé sans autorisation" grep -q '^COREELEC_PASSWORD=FauxMdpSsh$' "$W/secrets/media.env"
KODI_AUTORISER_MDP_SSH=oui "$K" --changer-mdp-ssh --appliquer > "$W/t7c.log" 2>&1 && ok "mdp autorisé : code 0" || { ko "mdp autorisé"; cat "$W/t7c.log"; }
verif "media.env = nouveau mot de passe box" bash -c "[[ \$(grep '^COREELEC_PASSWORD=' '$W/secrets/media.env' | cut -d= -f2-) == \$(cat '$F/etc/mdp-root') ]] && ! grep -q FauxMdpSsh '$W/secrets/media.env'"
verif "mdp : aucun secret affiché" bash -c "! grep -qF \"\$(cat '$F/etc/mdp-root')\" '$W/t7c.log'"

fi
echo "### 9. gardes de lecture et KODI-VERROU avant l'arrêt de Kodi (reprise-20261227, lot kodi-verrous)"
nb_sauv() { ls -1d "$F/storage"/backup-claude-* 2>/dev/null | wc -l; }
garde_ko() {   # garde_ko NOM FICHIER_JOURNAL MOTIF COMMANDE... : refus attendu (code 75), Kodi toujours actif, aucune sauvegarde ni verrou laissés
  local nom=$1 j=$2 motif=$3 rc=0 n; shift 3; n=$(nb_sauv); : > "$F/run/verrou-vu"
  "$@" > "$j" 2>&1 < /dev/null || rc=$?
  verif "$nom : refus code 75" test "$rc" = 75
  verif "$nom : motif « $motif »" grep -q "$motif" "$j"
  verif "$nom : Kodi jamais arrêté" bash -c "'$F/bin/pidof' kodi.bin && [[ ! -s '$F/run/verrou-vu' ]]"
  verif "$nom : aucune sauvegarde, aucun fichier écrit" bash -c "[[ \$(ls -1d '$F/storage'/backup-claude-* 2>/dev/null | wc -l) == $n ]]"
}
cp "$P/sources.xml" "$W/sources.av9"
touch "$F/run/lecture"
garde_ko "lecture en cours, --appliquer" "$W/t9a.log" "lecture en cours" "$K" --appliquer
garde_ko "lecture en cours, --retour" "$W/t9b.log" "lecture en cours" "$K" --retour "$TS2"
rc=0; env -u INVOCATION_ID script -qec "$K --appliquer --forcer" /dev/null > "$W/t9c.log" 2>&1 || rc=$?
verif "lecture en cours : --forcer au terminal refusé aussi (code 75)" test "$rc" = 75
verif "lecture : sources.xml inchangé" cmp -s "$P/sources.xml" "$W/sources.av9"
"$K" --simuler > "$W/t9d.log" 2>&1 && ok "lecture en cours : --simuler (lecture seule) permis" || ko "--simuler refusé pendant une lecture"
rm -f "$F/run/lecture"; touch "$F/run/occupe"
garde_ko "télécommande touchée < 2 min" "$W/t9e.log" "moins de 2 min" "$K" --appliquer
rm -f "$F/run/occupe"; echo "autre-agent 2026-12-27T20:00:00+01:00 pid 1 (essai)" > "$KIT_VERROU"
garde_ko "KODI-VERROU tenu par un autre" "$W/t9f.log" "KODI-VERROU déjà pris" "$K" --appliquer
verif "verrou de l'autre laissé intact" grep -q "^autre-agent" "$KIT_VERROU"
rm -f "$KIT_VERROU"; touch "$F/run/muet"
garde_ko "Kodi muet (tourne, ne répond pas)" "$W/t9g.log" "ne répond pas" "$K" --appliquer
garde_ko "--forcer sans terminal (unité, tube)" "$W/t9h.log" "réservé à un humain" "$K" --appliquer --forcer
rm -f "$F/run/muet"
sleep 1; "$K" --appliquer > "$W/t9i.log" 2>&1 < /dev/null && ok "box libre : --appliquer passe (code 0)" || { ko "box libre : --appliquer"; tail -20 "$W/t9i.log"; }
verif "box libre : KODI-VERROU tenu pendant l'arrêt de Kodi (pid du kit)" grep -q "^kodi-appliquer .* pid [0-9]" "$F/run/verrou-vu"
verif "box libre : KODI-VERROU rendu à la fin" test ! -e "$KIT_VERROU"
"$F/bin/systemctl" stop kodi; : > "$F/run/verrou-vu"
"$K" --retour "$TS2" > "$W/t9j.log" 2>&1 < /dev/null && ok "Kodi déjà arrêté : --retour passe (rien à protéger)" || { ko "Kodi arrêté : --retour"; tail -20 "$W/t9j.log"; }
verif "Kodi arrêté : verrou pris puis rendu" bash -c "grep -q 'KODI-VERROU pris' '$W/t9j.log' && [[ ! -e '$KIT_VERROU' ]]"

echo "### 8. arguments invalides"
"$K" > /dev/null 2>&1 && ko "sans argument accepté" || ok "sans argument : refus (code 2)"
"$K" --appliquer 20261212-101010 > /dev/null 2>&1 && ko "horodatage hors retour accepté" || ok "horodatage hors --retour refusé"
"$K" --simuler --forcer > /dev/null 2>&1 && ko "--forcer avec --simuler accepté" || ok "--forcer hors --appliquer/--retour refusé"
echo; [[ $NOK == 0 ]] && echo "TOUS LES TESTS OK" || { echo "$NOK test(s) KO (journaux : $W, GARDER=1 pour conserver)"; exit 1; }
