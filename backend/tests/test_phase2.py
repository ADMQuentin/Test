import unittest
from io import BytesIO

from pptx import Presentation

from app.presentation import renderer as R


def boxes(n):
    return [{"titre": f"Irritant {i}", "texte": f"Texte {i}"} for i in range(1, n + 1)]


def deck(slides):
    return Presentation(BytesIO(R.render_plan({"client": "X", "date": "", "slides": slides})))


class Cover(unittest.TestCase):
    def test_short(self):
        self.assertEqual(R.fit_subtitle("Groupe Delmas · Restitution"), ("Groupe Delmas · Restitution", 12))

    def test_long_cut_at_separator(self):
        t, sz = R.fit_subtitle("Groupe Delmas · Restitution de l'atelier de cadrage · Recrutement et intégration")
        self.assertEqual(sz, 11)
        self.assertLessEqual(len(t), 60)
        self.assertEqual(t, "Groupe Delmas · Restitution de l'atelier de cadrage")

    def test_long_no_separator(self):
        t, sz = R.fit_subtitle("mot " * 30)
        self.assertLessEqual(len(t), 60)
        self.assertTrue(t.endswith("…"))


class Grids(unittest.TestCase):
    def test_layout_choice(self):
        names = {3: "3 box 2", 4: "Title information 4 box", 5: "5 box 1", 6: "Title slide", 7: "1_Title slide", 8: "1_Title slide"}
        for n, name in names.items():
            prs = deck([{"type": "huit_boites", "titre": "T", "boites": boxes(n)}])
            self.assertEqual(prs.slides[0].slide_layout.name, name, n)

    def test_no_empty_placeholder_and_unused_panel_hidden(self):
        for n in (3, 5, 6, 7):
            sl = deck([{"type": "huit_boites", "titre": "T", "boites": boxes(n)}]).slides[0]
            for p in sl.placeholders:
                self.assertTrue(p.text_frame.text.strip(), f"placeholder vide {p.placeholder_format.idx} pour {n} boîtes")
        sl = deck([{"type": "huit_boites", "titre": "T", "boites": boxes(7)}]).slides[0]
        self.assertEqual(len([s for s in sl.shapes if s.name == "Emplacement inutilisé"]), 1)    # the 8th panel
        sl = deck([{"type": "huit_boites", "titre": "T", "boites": boxes(6)}]).slides[0]
        self.assertEqual(len([s for s in sl.shapes if s.name == "Emplacement inutilisé"]), 0)
        sl = deck([{"type": "huit_boites", "titre": "T", "boites": boxes(1)}]).slides[0]
        self.assertEqual(len([s for s in sl.shapes if s.name == "Emplacement inutilisé"]), 2)


class Chevrons(unittest.TestCase):
    def test_fit_text(self):
        t, sz, cut = R.fit_text("1. Court", 9.5, 1.5, 2)
        self.assertEqual((t, sz, cut), ("1. Court", 9.5, False))
        t, sz, cut = R.fit_text("2. Validation par le comité de pilotage du client", 9.5, 1.5, 2)
        self.assertLess(sz, 9.5)
        self.assertGreaterEqual(sz, 8)
        t, sz, cut = R.fit_text("3. " + "mot " * 20, 9.5, 1.5, 2)
        self.assertTrue(cut and t.endswith("…") and sz == 8)

    def test_no_word_split(self):
        self.assertIsNone(R._wrap_lines("Intercontinentalisation", 9.5, 1.0))
        t, sz, cut = R.fit_text("Anticonstitutionnellement", 9.5, 1.0, 2)
        self.assertTrue(cut)

    def test_caption_box(self):
        sl = deck([{"type": "processus", "titre": "P", "etapes": [{"libelle": "Étape", "detail": "Une précision assez longue pour dépasser les quarante caractères"}]}]).slides[0]
        caps = [s for s in sl.shapes if s.has_text_frame and "précision" in s.text_frame.text]
        self.assertEqual(len(caps), 1)
        self.assertAlmostEqual(caps[0].height / 914400, 0.5, places=2)
        self.assertEqual(caps[0].text_frame.auto_size, R.MSO_AUTO_SIZE.NONE)


class Tables(unittest.TestCase):
    def test_widths_sum_and_floor(self):
        w = R._widths(["Sujet", "Décision", "Responsable", "Commentaire"], [["a" * 80, "ok", "Paul", "x" * 120], ["b" * 70, "non", "Léa", "y" * 90]])
        self.assertAlmostEqual(sum(w), 8.87, places=2)
        self.assertTrue(all(x >= 1.1 for x in w), w)
        self.assertGreater(w[3], w[1])

    def test_widths_equal_content(self):
        w = R._widths(["A", "B"], [["abcd", "abcd"]])
        self.assertAlmostEqual(sum(w), 8.87, places=2)
        self.assertAlmostEqual(w[0], w[1], delta=0.02)

    def test_table_full_width(self):
        sl = deck([{"type": "tableau", "titre": "T", "entetes": ["Point", "Détail"], "lignes": [["a", "b" * 50]]}]).slides[0]
        tbl = [s for s in sl.shapes if s.has_table][0].table
        self.assertAlmostEqual(sum(c.width for c in tbl.columns) / 914400, 8.87, places=2)


if __name__ == "__main__":
    unittest.main()
