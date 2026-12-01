import unittest

from app.presentation import normalize as N, plan_schema as ps


class Normalize(unittest.TestCase):
    def test_dates_fr(self):
        self.assertEqual(N.format_dates("Go-live le 2026-11-14"), "Go-live le 14 nov. 2026")
        self.assertEqual(N.format_dates("début 2027-04-01"), "début 1er avr. 2027")
        self.assertEqual(N.format_dates("phase 2 : 2027-05"), "phase 2 : mai 2027")
        self.assertEqual(N.format_dates("le 03/11/2026 puis 11/2026"), "le 3 nov. 2026 puis nov. 2026")
        self.assertEqual(N.format_dates("version 2026-13-45 et ref 12345-67"), "version 2026-13-45 et ref 12345-67")

    def test_dashes(self):
        self.assertEqual(N.dashes("Irritants – constats", title=True), "Irritants : constats")
        self.assertEqual(N.dashes("Saisie manuelle — risque d'erreur"), "Saisie manuelle, risque d'erreur")
        self.assertEqual(N.dashes("— puce"), "puce")
        self.assertEqual(N.dashes("texte sans tiret - simple"), "texte sans tiret - simple")

    def test_title_limit(self):
        t = N.fit_title("Restitution de l'atelier de cadrage du recrutement Groupe Delmas 2026")
        self.assertLessEqual(len(t), 48)
        self.assertTrue(t.endswith("…"))
        self.assertEqual(N.fit_title("Court"), "Court")

    def test_plan(self):
        plan = {"client": "X", "date": "2026-10-23", "slides": [
            {"type": "couverture", "titre": "Restitution – atelier de cadrage du recrutement Groupe Delmas", "sous_titre": "Le 2026-10-23 — Paris", "notes": ""},
            {"type": "planning", "titre": "Planning", "notes": "Fin 2027-03-02 — recette",
             "lots": [{"libelle": "Lot – A", "debut": "2026-11", "fin": "2027-01"}], "jalons": [{"libelle": "Go", "date": "2027-03-02"}]},
            {"type": "tableau", "titre": "T", "entetes": ["a", "b"], "lignes": [["1", "2"]], "statuts": ["", " "]},
        ]}
        out = N.normalize_plan(plan)
        s = out["slides"]
        self.assertLessEqual(len(s[0]["titre"]), 48)
        self.assertNotIn("–", s[0]["titre"])
        self.assertEqual(s[0]["sous_titre"], "Le 23 oct. 2026, Paris")
        self.assertEqual(out["date"], "23 oct. 2026")
        self.assertEqual(s[1]["lots"][0]["debut"], "2026-11")          # machine fields untouched
        self.assertEqual(s[1]["jalons"][0]["date"], "2027-03-02")
        self.assertEqual(s[1]["lots"][0]["libelle"], "Lot, A")
        self.assertEqual(s[2]["statuts"], [])
        self.assertEqual(plan["date"], "2026-10-23")                   # input not modified

    def test_schema(self):
        self.assertEqual(ps.TITLE_MAX, 48)
        self.assertIn("aucun statut", ps.describe())


if __name__ == "__main__":
    unittest.main()
