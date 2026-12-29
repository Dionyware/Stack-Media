#!/usr/bin/env bash
# NOTE 13/12/2026 : sde (Seagate) retiré du pool (voir plan/RETRAIT-SDE.md) ; NE PLUS lancer --appliquer (il reformaterait sdc ET sde).
# Formatage des disques médiathèque (accord explicite de jmorin le 12/12/2026).
# WD Purple 5,5 To  -> M1 (point de montage, voir plus bas)
# Seagate 8 To SMR  -> M2
# Pool mergerfs     -> /srv/media/library
# Modes : --simuler | --appliquer | --retour (retire montages et lignes fstab ; les données effacées ne reviennent pas)
set -euo pipefail

MODE="${1:-}"
WD=/dev/disk/by-id/ata-MODELE_NUMERO-DE-SERIE
ST=/dev/disk/by-id/ata-MODELE_NUMERO-DE-SERIE
SAUV=/var/lib/autre-service/sauvegardes/media-disques-20261212
MARQ="# --- médiathèque (formater-gros-disques.sh) ---"
# publication-hygiene-20261229 : points de montage des deux disques. Défaut générique ; ceux de la station d'origine sont dans
# formater-gros-disques.sh.d/20-chemins-station.conf (hors copie publique), lu s'il est là : mêmes chemins qu'avant sur la station.
M1=/mnt/media/disque-1
M2=/mnt/media/disque-2
ICI=$(dirname "$(readlink -f "$0")")
if [[ -f "$ICI/formater-gros-disques.sh.d/20-chemins-station.conf" ]]; then . "$ICI/formater-gros-disques.sh.d/20-chemins-station.conf"; fi

verifier() {
  for d in "$WD" "$ST"; do
    [[ -b "$d" ]] || { echo "ABSENT : $d"; exit 1; }
    local dev; dev=$(readlink -f "$d")
    if grep -q "^${dev}" /proc/mounts; then echo "MONTÉ : $dev"; exit 1; fi
    [[ -z "$(ls /sys/block/$(basename "$dev")/holders)" ]] || { echo "UTILISÉ (holders) : $dev"; exit 1; }
    echo "OK $d -> $dev ($(lsblk -dno SIZE "$dev"))"
  done
}

case "$MODE" in
  --simuler)
    verifier
    echo "Ferait : sauvegarde GPT + 64 Mio d'en-tête dans $SAUV ; wipefs/sgdisk --zap-all ; 1 partition Linux ; mkfs.ext4 -m 0 -T largefile ;"
    echo "         fstab par UUID (nofail) ; apt install mergerfs ; pool $MARQ"
    ;;
  --appliquer)
    verifier
    install -d -m 700 "$SAUV"
    cp -a /etc/fstab "$SAUV/fstab.avant"
    for pair in "wd6t:$WD" "st8t:$ST"; do
      n=${pair%%:*}; d=${pair#*:}
      sgdisk --backup="$SAUV/gpt-$n.bin" "$d"
      dd if="$d" of="$SAUV/entete-$n.bin" bs=1M count=64 status=none
      wipefs -a "$d"
      sgdisk --zap-all "$d"
      sgdisk -n1:0:0 -t1:8300 -c1:"media-$n" "$d"
      partprobe "$d"; udevadm settle
      mkfs.ext4 -F -m 0 -T largefile -L "media-$n" "${d}-part1"
    done
    DEBIAN_FRONTEND=noninteractive apt-get install -y mergerfs >/dev/null
    install -d "$M1" "$M2" /srv/media/library
    U1=$(blkid -s UUID -o value "${WD}-part1"); U2=$(blkid -s UUID -o value "${ST}-part1")
    {
      echo "$MARQ"
      echo "UUID=$U1 $M1 ext4 defaults,noatime,nofail,x-systemd.device-timeout=15s 0 2"
      echo "UUID=$U2 $M2 ext4 defaults,noatime,nofail,x-systemd.device-timeout=15s 0 2"
      echo "$M1:$M2 /srv/media/library fuse.mergerfs defaults,nofail,allow_other,cache.files=off,dropcacheonclose=true,category.create=mfs,minfreespace=100G,moveonenospc=true,fsname=media-pool,x-systemd.requires-mounts-for=$M1,x-systemd.requires-mounts-for=$M2 0 0"
    } >> /etc/fstab
    systemctl daemon-reload
    mount "$M1"; mount "$M2"
    chattr +i /srv/media/library 2>/dev/null || true
    mount /srv/media/library
    install -d -o media -g media /srv/media/library/movies /srv/media/library/tv
    findmnt "$M1" "$M2" /srv/media/library
    df -h "$M1" "$M2" /srv/media/library
    ;;
  --retour)
    umount /srv/media/library 2>/dev/null || true
    umount "$M1" "$M2" 2>/dev/null || true
    cp -a "$SAUV/fstab.avant" /etc/fstab; systemctl daemon-reload
    echo "Montages et fstab restaurés. Les anciens volumes BitLocker sont effacés : pas de retour possible pour les données."
    ;;
  *) echo "Mode attendu : --simuler | --appliquer | --retour"; exit 2 ;;
esac
