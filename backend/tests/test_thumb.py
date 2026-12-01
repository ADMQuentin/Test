import unittest
from io import BytesIO

from pptx import Presentation

from app.presentation import renderer as R, thumb
from tests import test_delmas_recette as T


class Thumb(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data, _ = R.render_plan_report(T.PLAN)
        cls.models = thumb.deck_models(Presentation(BytesIO(data)))

    def test_one_model_per_slide_with_titles(self):
        self.assertEqual(len(self.models), 7)
        self.assertTrue(all(m["w"] == 10 and m["items"] for m in self.models))
        self.assertIn("irritants", self.models[1]["title"])

    def test_text_on_dark_panels_is_white(self):
        texts = [p for it in self.models[1]["items"] if it["k"] == "text" and it["y"] >= 1.5 for p in it["paras"]]
        self.assertGreaterEqual(len(texts), 12)
        self.assertTrue(all(p["c"] == "#FFFFFF" for p in texts), {p["c"] for p in texts})

    def test_shapes_are_inside_the_canvas_and_json_small(self):
        import json
        for m in self.models:
            for it in m["items"]:
                if it["k"] in ("line", "table"):
                    continue
                self.assertLessEqual(it["x"] + it["w"], 10.02)
                self.assertLessEqual(it["y"] + it["h"], 5.65)
        self.assertLess(len(json.dumps(self.models)), 120_000)

    def test_timeline_has_bars_lines_and_month_header(self):
        kinds = {it["k"] for it in self.models[5]["items"]}
        self.assertTrue({"round", "line", "diamond", "text"} <= kinds)

    def test_is_dark(self):
        self.assertTrue(thumb.is_dark("#4609BB"))
        self.assertTrue(thumb.is_dark("#2486E5"))
        self.assertFalse(thumb.is_dark("#F2F0FA"))
        self.assertFalse(thumb.is_dark(None))

    @unittest.skipUnless(__import__("importlib").util.find_spec("fitz"), "PyMuPDF not installed here")
    def test_pdf(self):
        self.assertEqual(thumb.models_to_pdf(self.models)[:5], b"%PDF-")


if __name__ == "__main__":
    unittest.main()
