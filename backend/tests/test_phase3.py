import unittest
from io import BytesIO

from pptx import Presentation

from app.presentation import renderer as R

IN = 914400


def deck(slide):
    return Presentation(BytesIO(R.render_plan({"client": "X", "date": "", "slides": [slide]}))).slides[0]


def texts(sl):
    return [s for s in sl.shapes if s.has_text_frame and s.text_frame.text.strip()]


class Risks(unittest.TestCase):
    def test_positions(self):
        sl = deck({"type": "risques", "titre": "R", "risques": [
            {"libelle": "Données", "action": "Nettoyer", "probabilite": "moyen", "impact": "eleve"},
            {"libelle": "Délais", "action": "Planifier", "probabilite": "faible", "impact": "moyen"}]})
        by = {s.text_frame.text: s for s in texts(sl)}
        self.assertAlmostEqual(by["Impact"].top / IN, 1.82, places=2)
        self.assertAlmostEqual(by["Risques et actions de maîtrise"].top / IN, 2.05, places=2)
        grid = [s for s in sl.shapes if not s.has_text_frame or not s.text_frame.text.strip()]
        self.assertAlmostEqual(min(s.top for s in grid if s.shape_type == 1 and s.width / IN > 0.8) / IN, 2.1, places=2)
        # the title band (placeholder) ends at 1.78: « Impact » sits right below it
        self.assertGreaterEqual(by["Impact"].top / IN, 1.78)
        for s in sl.shapes:
            if s.shape_type == 1 or s.has_text_frame:
                self.assertLessEqual((s.top + s.height) / IN, 5.4)


class Timeline(unittest.TestCase):
    LOTS = [{"libelle": "Cadrage", "debut": "2026-11", "fin": "2026-12"},
            {"libelle": "Conception et paramétrage du recrutement", "debut": "2026-12", "fin": "2027-03"},
            {"libelle": "Onboarding", "debut": "2027-05", "fin": ""}]

    def test_ymd_french(self):
        self.assertEqual(R._ymd("à partir de mai 2027"), (2027, 5, 1))
        self.assertEqual(R._ymd("1er avr. 2027"), (2027, 4, 1))
        self.assertEqual(R._ymd("14 nov. 2026"), (2026, 11, 14))
        self.assertEqual(R._ymd("Février 2027", True), (2027, 2, 30))

    def test_phase2_visible_in_may(self):
        sl = deck({"type": "planning", "titre": "P", "lots": self.LOTS, "jalons": [{"libelle": "Bascule", "date": "2027-03-02"}]})
        t = [s.text_frame.text for s in texts(sl)]
        self.assertIn("Mai", t)
        self.assertTrue(any("Onboarding" in x and "à partir de mai 2027" in x for x in t), t)
        may = [s for s in texts(sl) if s.text_frame.text == "Mai"][0]
        bar = [s for s in sl.shapes if s.shape_type == 1 and not (s.has_text_frame and s.text_frame.text) and s.fill.type == 1
               and abs(s.left - may.left) < 0.05 * IN and s.height / IN > 0.2 and s.width / IN > 0.3 and s.top / IN > 2.4]
        self.assertEqual(len(bar), 1)
        self.assertAlmostEqual(bar[0].width / IN, may.width / IN, delta=0.1)           # one month

    def test_no_text_in_short_bars_and_no_collision(self):
        for lots in (self.LOTS, [{"libelle": f"Lot numéro {i} avec un nom plutôt long", "debut": f"2026-{i + 1:02d}", "fin": f"2026-{i + 2:02d}"} for i in range(1, 7)]):
            sl = deck({"type": "planning", "titre": "P", "lots": lots, "jalons": []})
            bars = [s for s in sl.shapes if s.shape_type == 1 and s.top / IN >= 2.4 and s.fill.type == 1]
            for b in bars:
                if b.width / IN < 1.2:
                    self.assertEqual(b.text_frame.text, "")
            labs = [s for s in sl.shapes if s.shape_type == 17 and s.top / IN >= 2.2 and s.top / IN < 4.55]
            for l in labs:
                self.assertFalse(l.text_frame.word_wrap)
                for b in bars:
                    inter = l.left < b.left + b.width and l.left + l.width > b.left and l.top < b.top + b.height and l.top + l.height > b.top
                    self.assertFalse(inter, (l.text_frame.text, b.top / IN))
                self.assertLessEqual((l.left + l.width) / IN, 9.65)
                self.assertGreaterEqual(l.left / IN, 0.45)

    def test_place_label_order(self):
        bar = (3.0, 2.5, 1.0, 0.3)
        self.assertEqual(R.place_label("Court", 8.5, bar, [bar], [])[0], "right")
        far = (8.6, 2.5, 0.5, 0.3)
        self.assertEqual(R.place_label("Un libellé assez long", 8.5, far, [far], [])[0], "left")
        edge = (0.6, 2.5, 8.8, 0.3)
        self.assertEqual(R.place_label("Libellé qui ne tient nulle part", 8.5, edge, [edge], [])[0], "above")
        blocker = (4.1, 2.45, 2.0, 0.4)
        bar = (3.0, 2.5, 1.0, 0.3)
        self.assertEqual(R.place_label("Libellé", 8.5, bar, [bar, blocker], [])[0], "left")


if __name__ == "__main__":
    unittest.main()
