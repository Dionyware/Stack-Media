#!/usr/bin/env python3
"""notifications-20261228 (audit des notifications, accord de jmorin le 28/12) : décision de l'alerte « corbeille Radarr » de bilan-media.sh.

Avant : avec une corbeille à 7 jours (95bf261), il y a toujours un fichier à moins de 3 jours de la purge : l'alerte partait TOUS les jours
(« purge … dans 0 j, garder ? »). Maintenant :
  - purge en échec (un fichier a dépassé la durée de corbeille de plus de RETARD_ECHEC_J jours : le ménage de Radarr ne passe plus)
    -> alerte à CHAQUE passage ;
  - fichiers purgés depuis le dernier récapitulatif, ou fichiers purgés dans les 3 jours -> récapitulatif, AU PLUS une fois tous les 7 jours ;
  - rien de notable -> aucune alerte (la ligne d'information du bilan reste).
« Purgé » = un fichier vu au passage précédent, absent maintenant, qui avait atteint la durée de corbeille (un fichier sorti plus tôt a été
remis en place à la main, il n'est pas compté).

Usage (appelé par bilan-media.sh, check_corbeille_radarr) :
  corbeille_alerte.py <dossier> <jours> <fichier d'état> [--simuler]
Sortie : lignes « LIGNE<TAB>texte » (information du bilan) et « ALERTE<TAB>texte » (0, 1 ou 2). --simuler : l'état n'est pas écrit.
Premier passage sans état : le récapitulatif est daté de maintenant (l'alerte venait de partir tous les jours) : le suivant au bout de 7 jours.
Retour arrière : git revert du commit ; supprimer le fichier d'état (/var/lib/media-bilan/corbeille-radarr.json)."""
import json, os, sys, time

RECAP_S = 7 * 86400        # au plus un récapitulatif par semaine
RETARD_ECHEC_J = 2         # Radarr fait son ménage toutes les 24 h : au-delà de la durée + 2 j, la purge est en échec
PROCHE_J = 3               # « purgés dans les 3 jours » (seuil d'avant, gardé pour le texte du récapitulatif)
MIN_OCTETS = 1024 * 1024   # mêmes fichiers que le comptage d'avant (find -size +1M)


def h(o):
    for u in ("o", "Ko", "Mo", "Go", "To"):
        if o < 1024 or u == "To":
            return "%d o" % o if u == "o" else "%.1f %s" % (o, u)
        o /= 1024.0


def lister(dossier):
    """-> {chemin: [mtime, taille]} des fichiers de plus de 1 Mo."""
    res = {}
    for racine, _, noms in os.walk(dossier):
        for n in noms:
            p = os.path.join(racine, n)
            try:
                s = os.lstat(p)
            except OSError:
                continue
            if s.st_size > MIN_OCTETS and not os.path.islink(p):
                res[p] = [int(s.st_mtime), int(s.st_size)]
    return res


def decider(fichiers, etat, jours, maintenant, dossier=""):
    """fichiers : {chemin: [mtime, taille]} ; etat : dict lu (None = premier passage). -> (lignes, alertes, nouvel_etat)."""
    premier = etat is None
    etat = dict(etat or {})
    vus = etat.get("vus") or {}
    duree = jours * 86400
    purges_n, purges_o = int(etat.get("purges_n", 0)), int(etat.get("purges_o", 0))
    for p, (mt, taille) in vus.items():
        if p not in fichiers and mt + duree <= maintenant + 3600:   # parti à l'heure de la purge (1 h de tolérance) : purgé
            purges_n += 1
            purges_o += taille
    depuis = etat.get("dernier_recap") or (maintenant if premier else 0)
    n = len(fichiers)
    lignes, alertes = [], []
    if n:
        vieux = min(mt for mt, _ in fichiers.values())
        reste = (vieux + duree - maintenant) // 86400
        proches = [p for p, (mt, _) in fichiers.items() if mt + duree - maintenant <= PROCHE_J * 86400]
        en_retard = [p for p, (mt, _) in fichiers.items() if maintenant - mt > duree + RETARD_ECHEC_J * 86400]
        lignes.append("Corbeille Radarr : %d fichier(s) de plus de 1 Mo, purge automatique a %d j, premiers supprimes dans %d j" % (n, jours, reste))
    else:
        proches, en_retard = [], []
        lignes.append("Corbeille Radarr : vide (purge a %d j)" % jours)
    if purges_n:
        lignes.append("Corbeille Radarr : %d fichier(s) purge(s) (%s) depuis le %s" % (purges_n, h(purges_o), time.strftime("%d/%m", time.localtime(depuis or maintenant))))
    if en_retard:
        alertes.append("Corbeille Radarr : purge en echec, %d fichier(s) gardes au-dela de %d j (le plus ancien depuis %d j, %s) ; voir le menage de Radarr (Systeme > Taches)"
                       % (len(en_retard), jours, (maintenant - min(fichiers[p][0] for p in en_retard)) // 86400, dossier))
    notable = purges_n > 0 or bool(proches)
    if notable and maintenant - depuis >= RECAP_S:
        morceaux = []
        if purges_n:
            morceaux.append("%d fichier(s) purge(s) depuis le %s (%s)" % (purges_n, time.strftime("%d/%m", time.localtime(depuis)) if depuis else "dernier releve", h(purges_o)))
        if proches:
            morceaux.append("%d purge(s) dans les %d j" % (len(proches), PROCHE_J))
        alertes.append("Corbeille Radarr (recapitulatif de la semaine) : %s ; garder ? voir plan/trident/REMPLACEMENT-VF.md" % ", ".join(morceaux))
        depuis, purges_n, purges_o = maintenant, 0, 0
    nouvel = {"vus": fichiers, "dernier_recap": depuis, "purges_n": purges_n, "purges_o": purges_o, "maj": maintenant, "jours": jours}
    return lignes, alertes, nouvel


def main(argv):
    if len(argv) not in (4, 5) or (len(argv) == 5 and argv[4] != "--simuler") or not argv[2].isdigit():
        sys.stderr.write("usage : corbeille_alerte.py <dossier> <jours> <etat.json> [--simuler]\n")
        return 2
    dossier, jours, f_etat, simuler = argv[1], int(argv[2]), argv[3], len(argv) == 5
    try:
        with open(f_etat, encoding="utf-8") as f:
            etat = json.load(f)
        if not isinstance(etat, dict):
            etat = None
    except (OSError, ValueError):
        etat = None
    lignes, alertes, nouvel = decider(lister(dossier), etat, jours, int(time.time()), dossier)
    for l in lignes:
        print("LIGNE\t" + l)
    for a in alertes:
        print("ALERTE\t" + a)
    if not simuler:
        tmp = f_etat + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(nouvel, f, ensure_ascii=False)
        os.replace(tmp, f_etat)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
