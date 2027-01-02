#!/usr/bin/env python3
"""lumiere-atmos.py (chantier dv-atmos-station-20261231) : précalcul de nuit, par la station, de la « Lumière du film » (Dolby Vision) et
des « Sons dans la pièce » (Atmos) de chaque film LOCAL, pour les deux cartes de la page (idée reprise de Moonlight 4.4.0 et 4.4.1, de
Skolven : là-bas lues en direct sur la box ; ici précalculées, la box ne fait rien de plus).

Comment : UNE lecture du fichier, dans le conteneur de sonde SANS réseau de dv-cm.py (montages en lecture seule, --cap-drop ALL, 1 cœur,
poids disque 10, nice 19 et ionice « idle » à l'intérieur) : ffmpeg COPIE (-c copy, aucun réencodage, rien n'est décodé)
  - la piste vidéo vers dovi_tool extract-rpu, puis « dovi_tool export -l level1 » : L1 (min, max, moyenne en PQ) de chaque image ;
  - la première piste TrueHD vers atmos_oamd.py (repris de Moonlight, lum/atmos.py) : métadonnées d'objets (OAMD) seulement.
Jamais : écriture dans un fichier de la médiathèque, conversion, réencodage, requête vers la box ou la TV. Le profil Enfants est sans objet
ici (c'est la page qui n'affiche jamais les cartes dans ce profil).

Gardes, relues AVANT CHAQUE titre (celles de dv-cm.py, réutilisées telles quelles) : disques sains, aucune lecture en cours (media-samba,
media-stream, media-mobile-flux < 300 ko/s), aucun transfert en cours (attente bornée à 10 min). En plus :
  - de nuit seulement (23:00 à 07:00), et JAMAIS de 02:30 (compris) à 04:45 (exclu) : aucun titre n'y commence, celui en cours est arrêté
    (conteneur tué) et repris la nuit suivante ; --jusqua HH:MM borne la passe de la même façon ;
  - films LOCAUX seulement (Trident, pool) par défaut ; --avec-debrideur admet aussi AllDebrid (sans seuil : critère levé le 31/12) ;
  - PENDANT la sonde, toutes les 10 s environ : garde de lecture (box en lecture, KODI-VERROU) ; si une lecture démarre, le conteneur est
    tué, rien n'est écrit pour ce film (il reste à faire) et la passe de la nuit s'arrête sans attendre (le disque est en mq-deadline :
    ionice et blkio ne protègent pas une lecture) ; si c'est KODI-VERROU seul (tâche courte : scan Kodi…), même arrêt du film, puis
    attente de 2 min au plus (relu toutes les 10 s, dans les gardes horaires et --jusqua) et reprise avec le film suivant ; avant un film,
    KODI-VERROU est attendu de la même façon ;
  - SIGTERM ou SIGINT (arrêt de l'unité) : le conteneur NOMMÉ de la passe est tué puis retiré (docker kill, docker rm -f), rien n'est écrit
    pour le film en cours ; le conteneur tourne avec --init (tini relaie les signaux) ; l'unité a un ExecStopPost de secours limité à
    l'étiquette media.lumiere-atmos=1 ET au préfixe de nom lumiere-atmos- ;
  - un fichier déjà calculé (même clé radarr:fichier:taille) n'est pas refait ; un échec est retenté après 7 jours.

Usage :
  lumiere-atmos.py --simuler [--n N]                     plan : gardes et films qui seraient lus ; AUCUNE lecture de média, rien d'écrit
  lumiere-atmos.py --simuler --lire [--fichier radarr:FILMID] [--jour] [--sortie DOSSIER]
                                                         lit (mêmes gardes) et affiche le résultat ; n'écrit rien, sauf dans --sortie
  lumiere-atmos.py --appliquer [--n N] [--jusqua HH:MM] [--pause S] [--avec-debrideur] [--fichier radarr:FILMID [--jour]]
                                                         lit et écrit les courbes et les positions (écritures atomiques)
  lumiere-atmos.py --etat                                résumé de l'index (lecture seule)
  lumiere-atmos.py --nettoyer [--appliquer] [--forcer]   sorties des films dont le fichier source n'existe plus (film retiré de Radarr,
                                                         fichier remplacé) ; simulation sans --appliquer ; seulement sous lumiere-atmos/ ;
                                                         refus si les disques ne sont pas sains, ou si plus de la moitié serait retirée
                                                         (montage douteux) sans --forcer ; entrées AllDebrid jamais retirées
  lumiere-atmos.py --retour [--appliquer]                retour arrière : sorties mises de côté dans la sauvegarde, minuterie arrêtée et
                                                         retirée si elle est installée ; sans --appliquer, dit ce qui serait fait
--jour : un seul film (--fichier), de jour, pour mesurer (la plage 02:30-04:45 reste interdite).
Codes : 0 fait (ou passage arrêté proprement par une garde, une lecture ou l'heure), 2 usage, 143 / 130 arrêt par SIGTERM / SIGINT.

Sorties (hors git, vues par la page sous /data/qualite/lumiere-atmos/ du conteneur media-demandes) :
  index.json             {"version": 1, "films": {clé: entrée}} ; entrée : id, radarr_id, tmdb_id, titre, annee, chemin (Radarr),
                         chemin_hote (celui de reperes.VERS_STATION), taille, date, lumiere {fichier, points, pointe_max} ou null,
                         lumiere_raison, atmos {dossier, objets, tranches, duree_s} ou null, atmos_raison, erreur, duree_calcul_s
  lumiere/<id>.json      {"v": 1, "pas_s": 1, "debut_s", "ips", "images", "pointe": [nits par seconde], "moyenne": [nits par seconde],
                         "pointe_max", "moyenne_film"} ; point k = seconde [debut_s + k, debut_s + k + 1[ du film ; pointe = la plus
                         haute des L1 max de la seconde, moyenne = moyenne des L1 avg ; null = seconde sans métadonnée
  atmos/<id>/index.json  {"v": 1, "par_s": 10, "tranche_s": 30, "objets": N, "tranches": K, "debut_s", "duree_s", ...}
  atmos/<id>/NNNN.bin    tranche NNNN = secondes [NNNN * 30, NNNN * 30 + 30[ ; 300 relevés de N x 3 octets : x (gauche -> droite),
                         y (écran -> fond), z (sol -> plafond), de 0 à 250 (valeur / 250) ; 255, 255, 255 = objet muet
Lecture par la page : scripts/qualite/lumiere_atmos_contrat.py (par identifiant, jamais par chemin) ; format détaillé : dv-atmos-station.md.
"""
import base64, datetime, importlib.util, json, os, re, shutil, signal, subprocess, sys, tempfile, time, unicodedata

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import qualite_lib as Q          # noqa: E402
_spec = importlib.util.spec_from_file_location('dv_cm', os.path.join(ICI, 'dv-cm.py'))
DV = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(DV)     # gardes, provenance, catégorie : celles de dv-cm.py, telles quelles
lc = DV.lc

MARQUEUR = 'dv-atmos-station-20261231'
PILE = '/srv/media-stack'
SORTIE = os.environ.get('LUMIERE_ATMOS_SORTIE', PILE + '/config/demandes/data/qualite/lumiere-atmos')
SAUVE = os.environ.get('LUMIERE_ATMOS_SAUVE', '/var/lib/autre-service/sauvegardes/' + MARQUEUR)
UNITE = 'media-lumiere-atmos'
# lumiere-atmos-retour-essai-20270102 : réglables pour que l'essai ne touche jamais le vrai système (le 02/01 à 10:42, la suite lancée
# en root avait désinstallé la minuterie réelle en appelant retour(True)).
ETC_SYSTEMD = '/etc/systemd/system'
SYSTEMCTL = lambda *a: subprocess.run(['systemctl', *a], capture_output=True, timeout=60)
ATMOS_PY = os.path.join(ICI, 'atmos_oamd.py')
NUIT = ('23:00', '07:00')                   # de nuit seulement : [23:00, 07:00[
INTERDIT = ('02:30', '04:45')               # chaîne de nuit : [02:30, 04:45[ , rien n'y commence, rien n'y continue
VERROU_KODI = os.environ.get('LUMIERE_ATMOS_VERROU_KODI', PILE + '/KODI-VERROU')   # tâche en cours avec la box (comme kodi-*.py)
PREFIXE = 'lumiere-atmos-'                  # nom des conteneurs : lumiere-atmos-<passe>-<fichier> (ExecStopPost : ce préfixe seulement)
ETIQUETTE = 'media.lumiere-atmos=1'
ATTENTE_VERROU_S, VERROU_PAS_S = 120, 10     # KODI-VERROU (tâche courte : scan Kodi…) : attendre 2 min au plus, relu toutes les 10 s
VEILLE_PAS_S = 10                           # garde de lecture relue toutes les 10 s pendant la sonde (+ 4 s de mesure : 14 s)
RX_ID = re.compile(r'^r[0-9]{1,9}-f[0-9]{1,9}$')
DEBIT_ESTIME = 100e6                        # octets/s lus par la sonde : 109 Mo/s mesurés le 31/12 (54 Go en 496 s), arrondi par prudence
PAR_S, TRANCHE_S, OBJETS_MAX = 10, 30, 16
REFAIRE_ECHEC_J = 7


# ------------------------------------------------------------------------------------------------ heures
def _min(hhmm):
    h, m = (int(x) for x in hhmm.split(':'))
    return h * 60 + m


def dans(t, plage):
    """t (datetime) dans [début, fin[ ; la plage peut passer minuit."""
    m, a, b = t.hour * 60 + t.minute, _min(plage[0]), _min(plage[1])
    return a <= m < b if a <= b else (m >= a or m < b)


def refus_horaire(t, jour=False):
    """Raison (texte) si rien ne doit commencer à l'heure t, sinon None."""
    if dans(t, INTERDIT):
        return f'chaîne de nuit ({INTERDIT[0]}-{INTERDIT[1]}, heure de la station) : rien fait, réessayer après {INTERDIT[1]}'
    if not jour and not dans(t, NUIT):
        return f'de nuit seulement ({NUIT[0]}-{NUIT[1]}) : rien fait (--jour avec --fichier pour une mesure)'
    return None


def prochaine(t, hhmm):
    x = t.replace(hour=_min(hhmm) // 60, minute=_min(hhmm) % 60, second=0, microsecond=0)
    return x if x > t else x + datetime.timedelta(days=1)


def limite_effective(t, jusqua=None, jour=False):
    """Heure à laquelle tout s'arrête : la plus proche de --jusqua, du début de la plage interdite et (sauf --jour) de la fin de la nuit."""
    bornes = [prochaine(t, INTERDIT[0])]
    if jusqua:
        bornes.append(prochaine(t, jusqua))
    if not jour:
        bornes.append(prochaine(t, NUIT[1]))
    return min(bornes)


# ------------------------------------------------------------------------------------------------ candidats
def fiches():
    try:
        return (json.load(open(DV.FICHE)).get('titres') or {})
    except (OSError, ValueError):
        return {}


def atmos_annonce(f, fiche=None):
    """Vrai si le fichier a (probablement) une piste TrueHD Atmos : fiche image de dv-cm (pistes son, objets), Radarr ou nom d'origine."""
    for p in ((fiche or {}).get('image') or {}).get('audio') or []:
        if p.get('objets') and 'truehd' in (p.get('format') or '').lower():
            return True
    mi = f.get('mediaInfo') or {}
    texte = ' '.join(str(mi.get(k) or '') for k in ('audioCodec', 'audioAdditionalFeatures'))
    if 'truehd' in texte.lower() and 'atmos' in texte.lower():
        return True
    return bool(Q.RX_TRUEHD_ATMOS.search((f.get('sceneName') or '').replace('.', ' ')))


def sans_accents(t):
    return unicodedata.normalize('NFKD', t or '').encode('ascii', 'ignore').decode().lower()


def ident(c):
    return f"r{c['radarr_id']}-f{c['fichier_id']}"


def vers_hote(chemin):
    return chemin.replace('/data/trident/films', '/srv/media/trident/Films').replace('/data/trident/series', '/srv/media/trident/Séries') \
                 .replace('/data/library', '/srv/media/library')


def candidats(films=None, fiche=None):
    """Films Radarr avec fichier, Dolby Vision (lumière) et/ou TrueHD Atmos (sons). Liste de dicts (cle, chemin, provenance, dv, atmos...)."""
    films = Q.Arr('radarr')('GET', '/movie') if films is None else films
    fiche = fiches() if fiche is None else fiche
    out = []
    for m in films:
        f = m.get('movieFile')
        if not (m.get('hasFile') and f):
            continue
        cle = f"radarr:{f['id']}:{f['size']}"
        dv, at = DV.est_dv(f), atmos_annonce(f, fiche.get(cle))
        if not (dv or at):
            continue
        out.append({'cle': cle, 'chemin': f['path'], 'titre': m.get('title'), 'annee': m.get('year'), 'radarr_id': m['id'],
                    'tmdb_id': m.get('tmdbId'), 'fichier_id': f['id'], 'taille': f['size'], 'nom_origine': f.get('sceneName') or '',
                    'provenance': DV.provenance(f['path']), 'dv': dv, 'atmos': at})
    return out


def a_faire(cands, index, n, avec_debrideur=False, maintenant=None):
    """Films pas encore calculés (ou en échec depuis plus de 7 jours), locaux (débrideur seulement si demandé) : les deux, puis Dolby
    Vision, puis Atmos ; au plus n."""
    films = index.get('films') or {}
    t = maintenant or datetime.datetime.now()
    vieux = (t - datetime.timedelta(days=REFAIRE_ECHEC_J)).strftime('%Y-%m-%d')
    def refaire(e):
        return bool(e.get('erreur')) and e.get('date', '') < vieux
    out = [c for c in cands if (c['provenance'] != 'débrideur' or avec_debrideur) and (c['cle'] not in films or refaire(films[c['cle']]))]
    out.sort(key=lambda c: (c['provenance'] == 'débrideur', not (c['dv'] and c['atmos']), not c['dv'], sans_accents(c['titre']), c['chemin']))
    return out[:n]


class LectureDemarree(Exception):
    """Une lecture a démarré pendant la sonde (ou KODI-VERROU a été pris) : conteneur tué, rien écrit pour ce film."""

    def __init__(self, raison):
        super().__init__(raison)
        self.verrou = str(raison).startswith('KODI-VERROU')     # tâche courte avec la box, pas une lecture de film


class Arret(BaseException):
    """SIGTERM ou SIGINT reçu : conteneur tué, rien écrit pour le film en cours."""

    def __init__(self, signum):
        super().__init__(signum)
        self.signum = signum


def verrou_kodi():
    return 'KODI-VERROU présent (tâche en cours avec la box)' if os.path.exists(VERROU_KODI) else None


def veille_lecture():
    """Garde relue PENDANT la sonde : box en lecture (même mesure que dv-cm : media-samba, media-stream, media-mobile-flux), KODI-VERROU."""
    return DV.lecture_en_cours() or verrou_kodi()          # une vraie lecture passe avant le verrou : elle arrête la passe


def attendre_verrou(maintenant, limite, jour, dormir):
    """KODI-VERROU pris sans lecture de film : attendre qu'il se libère, relu toutes les 10 s, 2 min au plus, sans franchir l'heure limite
    ni la plage interdite. Vrai s'il est libre."""
    attendu = 0
    while verrou_kodi():
        t = maintenant()
        if attendu >= ATTENTE_VERROU_S or t >= limite or refus_horaire(t, jour):
            return False
        dormir(VERROU_PAS_S)
        attendu += VERROU_PAS_S
    return True


# ------------------------------------------------------------------------------------------------ sonde (conteneur sans réseau)
SCRIPT = r'''
F="$1"; V="$2"; AT="$3"
ffprobe -v error -show_entries stream=index,codec_type,codec_name,r_frame_rate,avg_frame_rate,sample_rate,start_time:stream_side_data_list:format=duration,start_time -of json "$F" > /tmp/p.json 2>/tmp/p.err || { echo "ERREUR lecture"; head -c 200 /tmp/p.err; exit 0; }
echo "=====ENTETE"
cat /tmp/p.json
A=""
[ "$AT" = 1 ] && A=$(ffprobe -v error -select_streams a -show_entries stream=index,codec_name -of csv=p=0 "$F" | sed -n 's/^\([0-9]*\),truehd$/\1/p' | head -1)
UPS=1200
if [ -n "$A" ]; then
  R=$(ffprobe -v error -select_streams $A -show_entries stream=sample_rate -of csv=p=0 "$F" 2>/dev/null | head -1)
  case "$R" in 44100|88200|176400) UPS=1102.5 ;; esac
fi
echo "=====PISTES video=$V truehd=${A:--} unites_s=$UPS"
O=""
if [ "$V" = 1 ]; then
  mkfifo /tmp/v
  O="$O -map 0:v:0 -c:v copy -bsf:v hevc_mp4toannexb -f hevc /tmp/v"
  ( dovi_tool extract-rpu -i - -o /tmp/rpu.bin < /tmp/v > /dev/null 2>&1; echo $? > /tmp/v.rc ) &
fi
if [ -n "$A" ]; then
  mkfifo /tmp/a
  O="$O -map 0:$A -c copy -f truehd /tmp/a"
  ( python3 -I /opt/la/atmos_oamd.py --flux $UPS --par-s PAR_S --objets OBJETS < /tmp/a > /tmp/atmos.out 2>/tmp/atmos.err; echo $? > /tmp/a.rc ) &
fi
[ -n "$O" ] || { echo "=====FIN rien à lire"; exit 0; }
T0=$(date +%s)
ffmpeg -v error -nostdin -y -i "$F" $O 2>/tmp/ff.err
echo "=====FFMPEG $? $(head -c 300 /tmp/ff.err | tr '\n' ' ')"
# ffmpeg arrêté avant d'ouvrir un tube : son lecteur attendrait sans fin ; une ouverture brève en écriture le libère (5 s au plus)
for T in /tmp/v /tmp/a; do [ -p $T ] && timeout 5 sh -c ": > $T" 2>/dev/null; done
wait
echo "=====LECTURE $(( $(date +%s) - T0 ))"
if [ "$V" = 1 ]; then
  echo "=====L1 rc=$(cat /tmp/v.rc 2>/dev/null)"
  if [ -s /tmp/rpu.bin ]; then
    dovi_tool info -i /tmp/rpu.bin --summary 2>&1 | head -20
    echo "=====CSV"
    dovi_tool export -i /tmp/rpu.bin -l level1=/tmp/l1.csv > /dev/null 2>&1 && cat /tmp/l1.csv
    rm -f /tmp/rpu.bin /tmp/l1.csv
  else
    echo "SANS RPU"
  fi
fi
if [ -n "$A" ]; then
  echo "=====ATMOS rc=$(cat /tmp/a.rc 2>/dev/null) $(head -c 200 /tmp/atmos.err | tr '\n' ' ')"
  cat /tmp/atmos.out
fi
echo "=====FIN"
'''.replace('PAR_S', str(PAR_S)).replace('OBJETS', str(OBJETS_MAX))

MONTAGES = [('/srv/media/library', '/data/library', 'ro,rslave'), ('/srv/media/debrid', '/mnt/debrid', 'ro,rslave'),
            ('/srv/media/trident/Films', '/data/trident/films', 'ro'), ('/srv/media/trident/Séries', '/data/trident/series', 'ro')]


def commande_sonde(chemin, dv, atmos, nom, montages=None):
    cmd = ['docker', 'run', '--rm', '--init', '--name', nom, '--label', ETIQUETTE, '--network', 'none', '--user', f'{Q.PUID}:{Q.PGID}', '--cap-drop', 'ALL',
           '--security-opt', 'no-new-privileges', '--read-only', '--tmpfs', '/tmp:size=512m', '--memory', '1g', '--cpus', '1',
           '--cpu-shares', '64', '--blkio-weight', '10',
           '-v', f'{Q.DOVI_TOOL}:/usr/local/bin/dovi_tool:ro', '-v', f'{ATMOS_PY}:/opt/la/atmos_oamd.py:ro']
    for hote, conteneur, opts in (MONTAGES if montages is None else montages):
        cmd += ['-v', f'{hote}:{conteneur}:{opts}']
    return cmd + ['--entrypoint', 'nice', DV.image_sonde(), '-n', '19', 'ionice', '-c', '3', 'sh', '-c', SCRIPT, 'sh', chemin,
                  '1' if dv else '0', '1' if atmos else '0']


PASSE = {'id': None}                        # identifiant de la passe (nom unique des conteneurs)
COURANT = {'nom': None}                     # conteneur en cours (pour un arrêt par signal)


def nom_conteneur(c):
    if not PASSE['id']:
        PASSE['id'] = f'{time.strftime("%Y%m%d%H%M%S")}-{os.getpid()}'
    return f"{PREFIXE}{PASSE['id']}-{c['fichier_id']}"


def arreter_conteneur(nom, tuer=subprocess.run):
    """docker kill puis docker rm -f de CE conteneur seulement (nom exact). Jamais d'exception."""
    for cmd in (['docker', 'kill', nom], ['docker', 'rm', '-f', nom]):
        try:
            tuer(cmd, capture_output=True, timeout=60)
        except (OSError, subprocess.SubprocessError):
            pass
    for _ in range(60):                         # --rm peut être encore en train d'effacer : attendre qu'il ait disparu (30 s au plus)
        try:
            r = tuer(['docker', 'ps', '-aq', '--filter', f'name=^{nom}$'], capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return
        if not (getattr(r, 'stdout', '') or '').strip():
            return
        time.sleep(0.5)


def sonder(c, delai, montages=None, veille=veille_lecture, pas=VEILLE_PAS_S, lancer=subprocess.Popen, tuer=subprocess.run,
           horloge=time.monotonic):
    """Sortie texte de la sonde ; None si l'heure limite est atteinte ; LectureDemarree si veille() signale une lecture. Dans ces deux cas,
    et sur toute interruption (Arret : SIGTERM, SIGINT), le conteneur nommé est tué puis retiré avant de rendre la main."""
    nom = nom_conteneur(c)
    fin = horloge() + max(30, delai)
    with tempfile.TemporaryFile(mode='w+', encoding='utf-8') as out:
        p = lancer(commande_sonde(c['chemin'], c['dv'], c['atmos'], nom, montages), stdout=out, stderr=subprocess.DEVNULL, text=True)
        COURANT['nom'] = nom
        try:
            while True:
                try:
                    p.wait(timeout=max(0.1, min(pas, fin - horloge())))
                    break
                except subprocess.TimeoutExpired:
                    pass
                if horloge() >= fin:
                    raise TimeoutError
                r = veille() if veille else None
                if r:
                    raise LectureDemarree(r)
        except BaseException as e:
            arreter_conteneur(nom, tuer)
            try:
                p.kill(); p.wait(timeout=30)
            except (OSError, subprocess.SubprocessError):
                pass
            if isinstance(e, TimeoutError):
                return None
            raise
        finally:
            COURANT['nom'] = None
        out.seek(0)
        return out.read()


# ------------------------------------------------------------------------------------------------ analyse (pure)
M1, M2, C1, C2, C3 = 2610 / 16384, 2523 / 4096 * 128, 3424 / 4096, 2413 / 4096 * 32, 2392 / 4096 * 32


def pq_nits(v):
    """Code PQ sur 12 bits (0-4095, SMPTE ST 2084) -> nits."""
    e = max(0.0, min(1.0, v / 4095)) ** (1 / M2)
    return 10000 * (max(e - C1, 0.0) / (C2 - C3 * e)) ** (1 / M1)


def arrondi(v):
    return None if v is None else (round(v) if v >= 100 else round(v, 1) if v >= 1 else round(v, 2))


def fraction(t):
    try:
        a, _, b = str(t).partition('/')
        x = float(a) / float(b or 1)
        return x if x > 0 else None
    except (ValueError, ZeroDivisionError):
        return None


def sections(sortie):
    """{nom de section: (ligne d'en-tête, corps)}."""
    out = {}
    for bloc in ('\n' + (sortie or '')).split('\n=====')[1:]:
        tete, _, corps = bloc.partition('\n')
        nom = tete.split(' ')[0]
        out[nom] = (tete, corps)
    return out


def courbe(csv, ips, debut_s=0.0):
    """CSV de « dovi_tool export -l level1 » (frame,min_pq,max_pq,avg_pq) -> dict lumière (pointe et moyenne par seconde). Pure."""
    pointe, somme, nombre, images = [], [], [], 0
    for ligne in (csv or '').splitlines():
        p = ligne.split(',')
        if len(p) < 4 or not p[0].isdigit():
            continue
        try:
            k = int(int(p[0]) / ips)
            mx, av = pq_nits(int(p[2])), pq_nits(int(p[3]))
        except ValueError:
            continue
        images += 1
        while len(pointe) <= k:
            pointe.append(None); somme.append(0.0); nombre.append(0)
        pointe[k] = mx if pointe[k] is None else max(pointe[k], mx)
        somme[k] += av; nombre[k] += 1
    if not images:
        return None
    moy = [arrondi(s / n) if n else None for s, n in zip(somme, nombre)]
    pts = [arrondi(x) for x in pointe]
    vus = [x for x in moy if x is not None]
    return {'v': 1, 'pas_s': 1, 'debut_s': round(debut_s, 3), 'ips': round(ips, 3), 'images': images, 'pointe': pts, 'moyenne': moy,
            'pointe_max': max(x for x in pts if x is not None), 'moyenne_film': arrondi(sum(vus) / len(vus)) if vus else None}


def analyser(sortie):
    """Sortie de la sonde -> {lumiere, lumiere_raison, atmos (avec 'octets'), atmos_raison, lecture_s, erreur}. Pure."""
    r = {'lumiere': None, 'lumiere_raison': None, 'atmos': None, 'atmos_raison': None, 'lecture_s': None, 'erreur': None}
    s = sortie or ''
    if not s.strip():
        r['erreur'] = 'sortie vide'; return r
    if s.startswith('ERREUR'):
        r['erreur'] = s.strip()[:200]; return r
    S = sections(s)
    try:
        ent = json.loads(S['ENTETE'][1])
    except (KeyError, ValueError):
        r['erreur'] = 'en-tête illisible'; return r
    flux = ent.get('streams') or []
    video = next((x for x in flux if x.get('codec_type') == 'video'), {})
    debut_film = float((ent.get('format') or {}).get('start_time') or 0)
    ips = fraction(video.get('avg_frame_rate')) or fraction(video.get('r_frame_rate')) or 24000 / 1001
    duree = float((ent.get('format') or {}).get('duration') or 0)
    if 'LECTURE' in S:
        try:
            r['lecture_s'] = int(S['LECTURE'][0].split()[1])
        except (IndexError, ValueError):
            pass
    ff = S.get('FFMPEG', ('FFMPEG ?', ''))[0].split(' ', 2)
    if len(ff) > 1 and ff[1] != '0':
        r['erreur'] = ('ffmpeg : ' + (ff[2] if len(ff) > 2 else ff[1])).strip()[:200]
    pistes = S.get('PISTES', ('', ''))[0]
    if 'video=1' not in pistes:
        r['lumiere_raison'] = 'pas de Dolby Vision'
    elif 'CSV' in S:
        debut_v = float(video.get('start_time') or 0) - debut_film
        r['lumiere'] = courbe(S['CSV'][1], ips, debut_v)
        if r['lumiere'] is None:
            r['lumiere_raison'] = 'RPU sans L1'
    else:
        r['lumiere_raison'] = 'pas de RPU Dolby Vision' if 'SANS RPU' in S.get('L1', ('', ''))[1] else 'RPU illisible'
    m = re.search(r'truehd=(\S+)', pistes)
    if not m or m.group(1) == '-':
        r['atmos_raison'] = 'pas de piste TrueHD' if 'truehd=' in pistes else 'pas d’Atmos annoncé'
    elif 'ATMOS' in S:
        lignes = S['ATMOS'][1].split('\n')
        try:
            tete = json.loads(lignes[0])
            octets = base64.b64decode(lignes[1].strip()) if len(lignes) > 1 else b''
        except (ValueError, IndexError):
            tete, octets = {}, b''
        piste = next((x for x in flux if str(x.get('index')) == m.group(1)), {})
        if tete.get('positions') and tete.get('objets'):
            r['atmos'] = {'objets': tete['objets'], 'releves': tete['releves'], 'par_s': tete['par_s'], 'unites': tete['unites'],
                          'debut_s': round(float(piste.get('start_time') or 0) - debut_film, 3), 'duree_s': round(duree, 3),
                          'piste': int(m.group(1)), 'octets': octets}
        else:
            r['atmos_raison'] = 'TrueHD sans objets Atmos' if tete else 'piste TrueHD illisible'
    else:
        r['atmos_raison'] = 'piste TrueHD illisible'
    if r['erreur']:                                      # lecture incomplète : rien n'est gardé, le film sera retenté
        r['lumiere'] = r['atmos'] = None
    return r


def tranches(octets, objets, par_s=PAR_S, tranche_s=TRANCHE_S):
    """Octets des relevés -> [octets de chaque tranche de tranche_s secondes]. Pure."""
    w = par_s * tranche_s * objets * 3
    return [octets[i:i + w] for i in range(0, len(octets), w)] if w else []


# ------------------------------------------------------------------------------------------------ écriture (atomique)
def _ecrire_json(obj, chemin, compact=True):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = chemin + '.tmp'
    with open(tmp, 'w') as f:
        if compact:
            json.dump(obj, f, ensure_ascii=False, separators=(',', ':'))
        else:
            json.dump(obj, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.chmod(tmp, 0o644)
    os.replace(tmp, chemin)


def lire_index(racine=None):
    try:
        return json.load(open(os.path.join(racine or SORTIE, 'index.json')))
    except (OSError, ValueError):
        return {'version': 1, 'marqueur': MARQUEUR, 'films': {}}


LISEZ_MOI = ('Précalcul de nuit (dv-atmos-station-20261231) des cartes « Lumière du film » et « Les sons dans la pièce ». Une entrée par '
             'fichier de film (clé radarr:fichier_id:taille). lumiere/<id>.json : pointe et moyenne en nits, un point par seconde '
             '(seconde k = [debut_s + k, debut_s + k + 1[ ; null = sans métadonnée). atmos/<id>/index.json puis NNNN.bin : tranches de '
             '30 s, 10 relevés par seconde, objets x 3 octets (x gauche->droite, y écran->fond, z sol->plafond, 0 à 250 ; 255 = muet). '
             'Données de la médiathèque : jamais publiées.')


def ecrire_index(index, racine=None):
    racine = racine or SORTIE
    index.update(version=1, marqueur=MARQUEUR, genere=Q.horodatage(), lisez_moi=LISEZ_MOI)
    _ecrire_json(index, os.path.join(racine, 'index.json'), compact=False)


def sous(racine, *parts):
    """Chemin sous racine/lumiere ou racine/atmos, ou None s'il en sortirait (lien, ..)."""
    p = os.path.realpath(os.path.join(racine, *parts))
    bases = [os.path.realpath(os.path.join(racine, x)) + os.sep for x in ('lumiere', 'atmos')]
    return p if any(p.startswith(b) for b in bases) else None


def retirer(e, racine, appliquer=True):
    """Sorties d'une entrée (chemins construits depuis son identifiant, jamais depuis un champ libre) ; rend la liste des chemins."""
    i = str(e.get('id') or '')
    if not RX_ID.match(i):
        return []
    out = [x for x in (sous(racine, 'lumiere', i + '.json'), sous(racine, 'atmos', i)) if x and os.path.lexists(x)]
    if appliquer:
        for x in out:
            if os.path.isdir(x) and not os.path.islink(x):
                shutil.rmtree(x, ignore_errors=True)
            else:
                try:
                    os.remove(x)
                except OSError:
                    pass
    return out


def nettoyer(appliquer=False, forcer=False, racine=None, existe=os.path.exists, garde=None):
    """Retire les sorties des films dont le fichier source n'existe plus. Simulation sans appliquer."""
    racine = racine or SORTIE
    garde = garde or DV.garde_disques
    g = garde()
    if g:
        Q.log(f'nettoyage refusé : {g}'); return 0
    index = lire_index(racine)
    films = index.get('films') or {}
    partis = [k for k, e in films.items() if e.get('provenance') != 'débrideur'
              and not existe(e.get('chemin_hote') or lc.chemin_lisible(vers_hote(e.get('chemin') or '')))]
    if partis and len(partis) * 2 > len(films) and not forcer:
        Q.log(f'nettoyage refusé : {len(partis)} film(s) sur {len(films)} sans fichier source (montage douteux ?) ; --forcer pour passer outre')
        return 0
    for k in partis:
        e = films[k]
        chemins = retirer(e, racine, appliquer)
        Q.log(f"{'retiré' if appliquer else '[simulation] à retirer'} : {e.get('titre')} ({e.get('id')}) : {len(chemins)} sortie(s)")
        if appliquer:
            films.pop(k)
    if appliquer and partis:
        ecrire_index(index, racine)
    Q.log(f"{len(partis)} film(s) {'retiré(s)' if appliquer else 'à retirer (simulation : rien fait)'} sur {len(films) + (len(partis) if appliquer else 0)}")
    return 0


def enregistrer(index, c, r, racine=None):
    """Écrit les sorties d'un film et son entrée dans l'index (sans écrire l'index lui-même)."""
    racine = racine or SORTIE
    films = index.setdefault('films', {})
    for cle in [k for k, e in films.items() if e.get('radarr_id') == c['radarr_id'] and k != c['cle']]:
        retirer(films.pop(cle), racine)                  # ancien fichier du même film : remplacé
    i = ident(c)
    e = {k: c[k] for k in ('radarr_id', 'tmdb_id', 'titre', 'annee', 'chemin', 'taille', 'provenance')}
    e.update(id=i, type='film', chemin_hote=lc.chemin_lisible(vers_hote(c['chemin'])), date=Q.horodatage(), erreur=r.get('erreur'),
             lumiere=None, atmos=None, lumiere_raison=r.get('lumiere_raison'), atmos_raison=r.get('atmos_raison'),
             duree_calcul_s=r.get('duree_s'), lecture_s=r.get('lecture_s'))
    if r.get('lumiere'):
        f = f'lumiere/{i}.json'
        _ecrire_json(dict(r['lumiere'], id=i), os.path.join(racine, f))
        e['lumiere'] = {'fichier': f, 'points': len(r['lumiere']['pointe']), 'pointe_max': r['lumiere']['pointe_max']}
    if r.get('atmos'):
        a = r['atmos']
        parts = tranches(a['octets'], a['objets'], a['par_s'])
        d = f'atmos/{i}/'
        tmp = os.path.join(racine, 'atmos', f'.{i}.tmp')
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        for k, p in enumerate(parts):
            with open(os.path.join(tmp, f'{k:04d}.bin'), 'wb') as h:
                h.write(p)
        tete = {'v': 1, 'id': i, 'par_s': a['par_s'], 'tranche_s': TRANCHE_S, 'objets': a['objets'], 'octets_par_releve': 3 * a['objets'],
                'tranches': len(parts), 'releves': a['releves'], 'debut_s': a['debut_s'], 'duree_s': a['duree_s'], 'piste': a['piste'],
                'codage': 'x, y, z sur un octet chacun, 0 à 250 (valeur / 250) ; 255, 255, 255 = muet',
                'repere': 'x de gauche à droite, y de l’écran au fond, z du sol au plafond (vu du fauteuil)'}
        _ecrire_json(tete, os.path.join(tmp, 'index.json'))
        for x in os.listdir(tmp):
            os.chmod(os.path.join(tmp, x), 0o644)
        os.chmod(tmp, 0o755)
        fin = os.path.join(racine, d)
        shutil.rmtree(fin, ignore_errors=True)
        os.replace(tmp, fin.rstrip('/'))
        e['atmos'] = {'dossier': d, 'objets': a['objets'], 'tranches': len(parts), 'duree_s': a['duree_s']}
    films[c['cle']] = e
    return e


def resume(index):
    films = (index.get('films') or {}).values()
    return {'films': len(films), 'lumiere': sum(1 for e in films if e.get('lumiere')), 'atmos': sum(1 for e in films if e.get('atmos')),
            'erreurs': sum(1 for e in films if e.get('erreur')), 'dernier_passage': index.get('dernier_passage')}


# ------------------------------------------------------------------------------------------------ retour arrière
def retour(appliquer):
    actions = []
    if os.path.exists(SORTIE):
        actions.append(f'{SORTIE} déplacé vers {SAUVE}/lumiere-atmos.retour-<date>')
    for u in (UNITE + '.timer', UNITE + '.service'):
        if os.path.exists(ETC_SYSTEMD + '/' + u):
            actions.append(f'arrêt et retrait de {ETC_SYSTEMD}/{u} (copie gardée dans scripts/)')
    print(f'Retour arrière {MARQUEUR}' + ('' if appliquer else ' (simulation : rien n\'est fait)'))
    for a in actions or ['rien à faire']:
        print(' -', a)
    if not appliquer:
        return 0
    if os.path.exists(ETC_SYSTEMD + '/' + UNITE + '.timer'):
        SYSTEMCTL('disable', '--now', UNITE + '.timer')
    retire = False
    for u in (UNITE + '.timer', UNITE + '.service'):
        p = ETC_SYSTEMD + '/' + u
        if os.path.exists(p):
            os.remove(p); retire = True
    if retire:
        SYSTEMCTL('daemon-reload')
    if os.path.exists(SORTIE):
        os.makedirs(SAUVE, exist_ok=True)
        shutil.move(SORTIE, f'{SAUVE}/lumiere-atmos.retour-{datetime.datetime.now():%Y%m%d-%H%M%S}')
    print('fait (le code reste dans le dépôt : git revert du commit pour le retirer)')
    return 0


# ------------------------------------------------------------------------------------------------ principal
def principal(a, maintenant=datetime.datetime.now, sonde=sonder, cands_de=candidats, gardes=DV.gardes, dormir=time.sleep):
    def opt(nom, defaut=None):
        return a[a.index(nom) + 1] if nom in a and a.index(nom) + 1 < len(a) else defaut
    if '--etat' in a:
        print(json.dumps(resume(lire_index()), ensure_ascii=False, indent=1)); return 0
    if not ('--simuler' in a or '--appliquer' in a or '--retour' in a or '--nettoyer' in a):
        print('usage : voir l\'en-tête du script (--simuler, --appliquer, --etat, --retour)', file=sys.stderr); return 2
    appliquer = '--appliquer' in a
    jour = '--jour' in a
    if jour and '--fichier' not in a:
        print('--jour : seulement avec --fichier radarr:FILMID (un seul film)', file=sys.stderr); return 2
    t0 = maintenant()
    if dans(t0, INTERDIT):                               # rien du tout dans la plage interdite, pas même un retour ou un plan
        Q.log(refus_horaire(t0)); return 0
    if '--retour' in a:
        return retour(appliquer)
    if '--nettoyer' in a:
        return nettoyer(appliquer, '--forcer' in a)
    lire = appliquer or '--lire' in a
    if lire:
        r = refus_horaire(t0, jour)
        if r:
            Q.log(r); return 0
    racine = opt('--sortie') if not appliquer else None
    ecrire = appliquer or bool(racine)
    racine = racine or SORTIE
    n = int(opt('--n', '6'))
    pause = float(opt('--pause', '10'))
    avec_debrideur = '--avec-debrideur' in a
    limite = limite_effective(t0, opt('--jusqua'), jour)
    index = lire_index(racine)
    cands = cands_de()
    if '--fichier' in a:
        service, _, fid = (opt('--fichier') or '').partition(':')
        if service != 'radarr' or not fid.isdigit():
            print('--fichier radarr:FILMID (films seulement)', file=sys.stderr); return 2
        choix = [c for c in cands if str(c['radarr_id']) == fid and (c['provenance'] != 'débrideur' or avec_debrideur)]
    else:
        choix = a_faire(cands, index, n, avec_debrideur, t0)
    Q.log(f'{MARQUEUR} : {len(choix)} film(s) retenu(s){", lecture" if lire else ", plan seulement"}'
          f'{", écriture dans " + racine if ecrire and lire else ""} ; arrêt au plus tard à {limite:%H:%M}')
    if not lire:
        g = gardes()
        print('gardes :', g or 'toutes passées')
        for c in choix:
            print(f"  [{c['provenance']}] {c['titre']} ({c.get('annee')}) : {'lumière' if c['dv'] else ''}"
                  f"{' + ' if c['dv'] and c['atmos'] else ''}{'sons' if c['atmos'] else ''} ; {c['taille'] / 1e9:.0f} Go,"
                  f" environ {c['taille'] / DEBIT_ESTIME / 60:.0f} min")
        return 0
    def signal_recu(signum, _):
        raise Arret(signum)
    anciens = {x: signal.signal(x, signal_recu) for x in (signal.SIGTERM, signal.SIGINT)}
    try:
        return passe(choix, index, racine, ecrire, limite, jour, pause, maintenant, sonde, gardes, dormir)
    except Arret as e:
        nom = signal.Signals(e.signum).name
        Q.log(f'{nom} reçu : conteneur arrêté et retiré, rien écrit pour le film en cours')
        return 128 + e.signum
    finally:
        for x, h in anciens.items():
            signal.signal(x, h)


def passe(choix, index, racine, ecrire, limite, jour, pause, maintenant, sonde, gardes, dormir):
    faits = attendu = 0
    for i, c in enumerate(choix):
        t = maintenant()
        r = refus_horaire(t, jour)
        if r:
            Q.log(r + f' ({faits} fait(s))'); break
        reste = (limite - t).total_seconds()
        estime = c['taille'] / DEBIT_ESTIME + 120
        if estime > reste:
            Q.log(f"{c['titre']} ({c['taille'] / 1e9:.0f} Go) : pas le temps avant {limite:%H:%M} (environ {estime / 60:.0f} min), une autre nuit")
            continue
        g = gardes() or verrou_kodi()
        if g and g.startswith('KODI-VERROU'):
            Q.log(f'{g} : attente de sa libération (2 min au plus)')
            g = (gardes() or verrou_kodi()) if attendre_verrou(maintenant, limite, jour, dormir) else g
        if g and g.startswith('lecture en cours'):
            Q.log(f'{g} : nouvelle vérification dans 60 s'); dormir(60); g = gardes() or verrou_kodi()
        while g and g.startswith('transfert') and attendu < DV.ATTENTE_TRANSFERT_S and maintenant() < limite:
            Q.log(f'{g} : nouvelle vérification dans 60 s'); dormir(60); attendu += 60; g = gardes() or verrou_kodi()
        if g:
            Q.log(f'arrêt du passage : {g} ({faits} fait(s))'); break
        debut = time.time()
        try:
            sortie = sonde(c, (limite - maintenant()).total_seconds())
        except LectureDemarree as e:
            if not e.verrou:
                Q.log(f"{c['titre']} : {e} pendant le calcul : conteneur arrêté, rien écrit, film laissé à faire ; passe arrêtée ({faits} fait(s))")
                break
            Q.log(f"{c['titre']} : {e} pendant le calcul : conteneur arrêté, rien écrit, film laissé à faire ; attente du verrou (2 min au plus)")
            if attendre_verrou(maintenant, limite, jour, dormir):
                Q.log('KODI-VERROU libéré : reprise avec le film suivant')
                continue
            Q.log(f'KODI-VERROU toujours pris : passe arrêtée ({faits} fait(s))')
            break
        if sortie is None:
            Q.log(f"{c['titre']} : arrêté à {limite:%H:%M} (heure limite), repris une autre nuit"); break
        res = analyser(sortie)
        res['duree_s'] = round(time.time() - debut, 1)
        faits += 1
        L, A = res['lumiere'], res['atmos']
        Q.log(f"{faits:3d} [{c['provenance']}] {(c['titre'] or '')[:40]} : lumière "
              f"{'%d points, pointe %s nits' % (len(L['pointe']), L['pointe_max']) if L else '- (' + str(res['lumiere_raison']) + ')'} ; sons "
              f"{'%d objets, %d relevés' % (A['objets'], A['releves']) if A else '- (' + str(res['atmos_raison']) + ')'}"
              f"{' ; ' + res['erreur'] if res['erreur'] else ''} ({res['duree_s']} s, lecture {res['lecture_s']} s)")
        if ecrire:
            enregistrer(index, c, res, racine)
            ecrire_index(index, racine)
        if i < len(choix) - 1:
            dormir(pause)
    if ecrire:
        index['dernier_passage'] = {'date': Q.horodatage(), 'faits': faits, 'prevus': len(choix)}
        ecrire_index(index, racine)
    Q.log(f'{faits} film(s) calculé(s) sur {len(choix)}')
    return 0


if __name__ == '__main__':
    sys.exit(principal(sys.argv[1:]))
