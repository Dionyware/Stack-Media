#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""st_controle_langue.py (st-qualite-20261228) : fautes de langue probables dans un sous-titre français traduit localement.

Complète controle_qualite() (st-traduire-nuit.py), qui ne voit que la structure. SIGNALE seulement : rien n'est supprimé ni corrigé.
  - mot inexistant : absent du dictionnaire hunspell français (/usr/share/hunspell/fr.dic, déjà sur la station), ni nom propre, ni
    interjection ;
  - mot anglais resté : absent du dictionnaire français, présent dans l'anglais (en_US), qu'il soit ou non dans la réplique source ;
    un mot repris tel quel de la source et inconnu des deux dictionnaires (jutsu, udon, ceftriaxone) n'est pas compté ;
  - formes toujours fausses (« va-y »).
Ne voit PAS les fautes faites de mots corrects (« je vraiment », accord, contresens, tu/vous).
Bibliothèque libhunspell par ctypes, aucun paquet en plus. Bibliothèque ou dictionnaire absent : None (contrôle non fait), jamais d'erreur.

usage : st_controle_langue.py fichier.fr.srt [source.en.srt]      (lecture seule)"""
import ctypes, os, re, sys

LIB, DICOS = "libhunspell-1.7.so.0", "/usr/share/hunspell"
ELISION = re.compile(r"^(?:l|d|j|n|s|m|t|c|ç|qu|jusqu|lorsqu|puisqu|quoiqu|presqu|quelqu|entr)'", re.I)
SUFFIXE = re.compile(r"-(?:t-)?(?:je|tu|ils?|elles?|on|nous|vous|le|la|les|lui|leur|moi|toi|ce|y|en|là|ci|même|mêmes)$", re.I)
MOT = re.compile(r"[^\W\d_]+(?:['’\-][^\W\d_]+)*")
INTERJECTIONS = set("""ouais euh hein ok okay waouh wow ouah hé hey hmm mmh mm hum pff pfff argh aargh grr brr psst chut youpi ouf aïe ouille oups ah
oh eh ha ho hop hou houla oula ouh beurk bah ben bof ouaf hihi haha hahaha héhé hourra yep nan ouaip tss tsk mouais tadam
ème ado exam restau dispo appart perso kiné psy labo dodo plait connait parait entrainement entrainer aout huh""".split())
PREFIXES = re.compile(r"^(?:auto|hyper|super|intra|extra|anti|ultra|micro|mini|inter|multi|post|pré|ré|re|dé|sous|télé|bio|neuro|cardio)-?(?=\w{4})", re.I)
TOUJOURS_FAUX = (re.compile(r"\bva-y\b", re.I),)


class Dico:
    def __init__(self, langue):
        self.l = ctypes.CDLL(LIB)
        self.l.Hunspell_create.restype = ctypes.c_void_p
        self.l.Hunspell_create.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
        self.l.Hunspell_spell.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        aff, dic = ("%s/%s.%s" % (DICOS, langue, x) for x in ("aff", "dic"))
        if not (os.path.exists(aff) and os.path.exists(dic)):
            raise OSError("dictionnaire %s absent" % langue)
        with open(aff, encoding="utf-8", errors="replace") as f:
            g = re.search(r"^SET\s+(\S+)", f.read(4000), re.M)
        self.enc = g.group(1) if g else "iso-8859-1"
        self.h = self.l.Hunspell_create(aff.encode(), dic.encode())
        self.vu = {}

    def __call__(self, mot):
        if mot not in self.vu:
            try:
                self.vu[mot] = bool(self.l.Hunspell_spell(self.h, mot.encode(self.enc)))
            except UnicodeEncodeError:
                self.vu[mot] = True
        return self.vu[mot]


_DICOS = []


def dicos():
    """(français, anglais) ou None si la bibliothèque ou un dictionnaire manque."""
    if not _DICOS:
        try:
            _DICOS.append((Dico("fr"), Dico("en_US")))
        except (OSError, AttributeError):
            _DICOS.append(None)
    return _DICOS[0]


def nu(t):
    return re.sub(r"<[^>]*>|\{[^}]*\}|\[[^\]]*\]|https?://\S+|\b[\w.-]+\.(?:com|net|org|fr|tv)\b", " ", t).replace("’", "'").replace("\\N", "\n")


def connu(m, d):
    """Mot admis en français : tel quel, en minuscules, sans élision, sans pronom accroché, ou composé de mots admis."""
    if len(m) < 3 or re.search("[āēīōū]", m.lower()) or m.lower() in INTERJECTIONS or d(m) or d(m.lower()) or d(m.capitalize()):
        return True
    if re.search(r"(.)\1\1", m):                       # « Nooon », « aaah »
        return True
    e = ELISION.sub("", m)
    if e != m:
        return connu(e, d)
    s = SUFFIXE.sub("", m)
    if s != m:
        return connu(s, d)
    if "-" in m:
        return all(connu(x, d) for x in m.split("-"))  # bégaiement « B-Bonjour », composés
    p = PREFIXES.sub("", m)
    if p != m:
        return d(p.lower())
    # ligature et accents absents des capitales : pas une faute de traduction
    return "oe" in m.lower() and d(m.lower().replace("oe", "œ"))


def fautes(dst, src=None):
    """dst, src : listes de textes de répliques. -> {"inexistants": [(rang, mot)], "anglais": [...]} ou None."""
    ds = dicos()
    if ds is None:
        return None
    fr, en = ds
    # noms propres : mots vus avec une capitale ailleurs qu'en début de phrase, dans la traduction, ou n'importe où dans la source
    noms = set()
    for t in dst:
        for g in MOT.finditer(nu(t)):
            m, avant = g.group(), nu(t)[:g.start()].rstrip(" \"«\u00a0\u202f")
            if ELISION.sub("", m)[:1].isupper() and avant and avant[-1] not in ".!?…:-–—\n":
                noms.update(x.lower() for x in ELISION.sub("", m).split("-"))
    minuscules_src = set()
    for t in src or []:
        for m in MOT.findall(nu(t)):
            if m[:1].isupper() and not en(m.lower()):
                noms.update(x.lower() for x in re.split(r"['-]", m))
            elif m.islower():
                minuscules_src.add(m)
    out = {"inexistants": [], "anglais": []}
    for i, t in enumerate(dst):
        if re.search(r"[♪♫#]", t):                     # chansons
            continue
        t = nu(t)
        for r in TOUJOURS_FAUX:
            out["inexistants"] += [(i, m) for m in r.findall(t)]
        for m in MOT.findall(t):
            base = ELISION.sub("", m)
            if connu(m, fr) or base.lower() in noms or SUFFIXE.sub("", base).lower() in noms:
                continue
            if base.isupper() and len(base) <= 5:      # sigles
                continue
            if en(base.lower()):
                out["anglais"].append((i, base))
            elif base.lower() in minuscules_src:       # terme repris de la source, inconnu aussi de l'anglais courant
                continue
            elif base[:1].isupper():                   # capitale en début de phrase, inconnue : nom propre le plus souvent
                continue
            else:
                out["inexistants"].append((i, base))
    return out


def distincts(r):
    """Mots douteux distincts (un terme répété ne compte qu'une fois) : anglais d'abord."""
    return list(dict.fromkeys(m.lower() for k in ("anglais", "inexistants") for _, m in r[k]))


# Seuil mesuré le 28/12 sur 373 vrais sous-titres français de la bibliothèque (177 avec leur source anglaise) : 14 % signalés à tort
# (hors House, plein de termes médicaux : 11 %). Un simple signalement, donc pas de retrait automatique sur ce critère.
SEUIL = (4, 15.0)       # à relire : au moins 4 mots douteux distincts ET plus de 15 pour 1000 répliques


def a_relire(dst, src=None):
    """-> (à relire, mots douteux distincts) ; (False, None) si le contrôle est impossible."""
    r = fautes(dst, src)
    if r is None:
        return False, None
    m = distincts(r)
    return len(m) >= SEUIL[0] and len(m) * 1000.0 / max(1, len(dst)) > SEUIL[1], m


def lire(chemin):
    with open(chemin, encoding="utf-8", errors="replace") as f:
        blocs = re.split(r"\n\s*\n", f.read().replace("\r\n", "\n").lstrip("\ufeff"))
    return [b.split("-->", 1)[1].split("\n", 1)[1] for b in blocs if "-->" in b and "\n" in b.split("-->", 1)[1]
            and "translated with Lingarr" not in b]


if __name__ == "__main__":
    if not 2 <= len(sys.argv) <= 3 or sys.argv[1].startswith("-"):
        sys.exit(__doc__.split("usage : ")[1])
    r = fautes(*[lire(x) for x in sys.argv[1:]])
    print("contrôle impossible (libhunspell ou dictionnaire absent)" if r is None else
          "\n".join("%s : %s" % (k, ", ".join("%s (réplique %d)" % (m, i + 1) for i, m in v) or "aucun") for k, v in r.items()))
