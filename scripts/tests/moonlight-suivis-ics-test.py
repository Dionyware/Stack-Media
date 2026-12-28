#!/usr/bin/env python3
"""moonlight-suivis-20261228 : alarme VALARM la veille à 10 h et flux « Mes suivis » de l'agenda des sorties.
Alarme et idée reprises de Moonlight (Skolven). usage : python3 -I scripts/tests/moonlight-suivis-ics-test.py"""
import datetime, os, sys, unittest
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(ICI), "fonctions"))
sys.dont_write_bytecode = True
import calendrier


def cal():
    ev = [{"id": 0, "cle": "film-1", "type": "numerique", "libelle": "En vidéo", "date": "2027-01-10", "phrase": "Une version peut paraître."},
          {"id": 1, "cle": "film-2", "type": "salle", "libelle": "En salle", "date": "2027-01-12", "phrase": "En salle."},
          {"id": 2, "cle": "serie-3", "type": "episode", "libelle": "S01E02", "date": "2027-01-13", "phrase": "Diffusion d'origine."},
          {"id": 3, "cle": "film-1", "type": "salle", "libelle": "En salle", "date": "2026-12-01", "phrase": "Passé."}]
    sec = lambda sid, ids: {"id": sid, "libelle": sid, "nb": len(ids), "jours": [{"date": "x", "libelle": "x", "evenements": [i]} for i in ids]}
    return {"maj": 1798000000, "evenements": ev,
            "titres": {"film-1": {"titre": "Film, un"}, "film-2": {"titre": "Film deux"}, "serie-3": {"titre": "Série trois"}},
            "suivis": {"parent": ["film-1", "serie-3"]},
            "vues": {"pour_toi_parent": {"sections": [sec("passe", [3]), sec("ce_mois_ci", [0, 1, 2])]},
                     "pour_toi_enfants": {"sections": [sec("ce_mois_ci", [1])]}}}


class T(unittest.TestCase):
    def test_alarme_seulement_sur_les_suivis(self):
        t = calendrier.ics(cal(), "parent")
        self.assertEqual(t.count("BEGIN:VALARM"), 2)           # film-1 et serie-3, pas film-2
        self.assertEqual(t.count("BEGIN:VEVENT"), 3)           # le passé reste exclu
        self.assertEqual(t.count("TRIGGER:-PT14H"), 2)
        self.assertEqual(t.count("ACTION:DISPLAY"), 2)
        self.assertEqual(t.count("END:VALARM"), 2)

    def test_alarme_dans_l_evenement(self):
        t = calendrier.ics(cal(), "parent").split("\r\n")
        for i, l in enumerate(t):
            if l == "BEGIN:VALARM":
                avant = max(j for j in range(i) if t[j] == "BEGIN:VEVENT")
                apres = min(j for j in range(i, len(t)) if t[j] == "END:VEVENT")
                self.assertTrue(all(x != "END:VEVENT" for x in t[avant:i]))
                self.assertTrue(i < apres and "DTSTART;VALUE=DATE:" in "".join(t[avant:i]))

    def test_veille_a_10h(self):
        # événement d'une journée : début à 00:00 locale ; -14 h = la veille à 10:00
        d = datetime.datetime(2027, 1, 10, 0, 0) - datetime.timedelta(hours=14)
        self.assertEqual((d.day, d.hour), (9, 10))

    def test_flux_mes_suivis(self):
        t = calendrier.ics(cal(), "parent", True)
        self.assertIn("X-WR-CALNAME:Mes suivis", t)
        self.assertEqual(t.count("BEGIN:VEVENT"), 2)
        self.assertNotIn("Film deux", t)
        self.assertEqual(t.count("BEGIN:VALARM"), 2)
        self.assertIn("X-WR-CALNAME:Sorties", calendrier.ics(cal(), "parent"))

    def test_format_inchange(self):
        for t in (calendrier.ics(cal(), "parent"), calendrier.ics(cal(), "parent", True)):
            self.assertTrue(t.startswith("BEGIN:VCALENDAR\r\n") and t.endswith("END:VCALENDAR\r\n"))
            self.assertTrue(all(len(l.encode()) <= 75 for l in t.split("\r\n")))
            self.assertIn("SUMMARY:Film\\, un : En vidéo", t.replace("\r\n ", ""))

    def test_profil_sans_suivi_ou_enfants(self):
        c = cal()
        t = calendrier.ics(c, "enfants")                          # Enfants : aucun suivi, donc aucune alarme ; la route refuse déjà l'agenda aux Enfants
        self.assertEqual(t.count("VALARM"), 0)
        self.assertEqual(calendrier.ics(c, "enfants", True).count("BEGIN:VEVENT"), 0)
        del c["suivis"]                                           # ancien calendrier.json sans la clé
        self.assertEqual(calendrier.ics(c, "parent").count("VALARM"), 0)


if __name__ == "__main__":
    unittest.main(verbosity=1)
