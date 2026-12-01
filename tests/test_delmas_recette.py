"""Recette « Restitution Groupe Delmas » (phase 4): a plan written the way the model writes it, with the defects found on the first generation
(long cover subtitle, ISO dates, em dashes, six irritants, long chevron labels, tables without status, phase 2 with a start date only),
rendered through the whole engine, then checked point by point on the .pptx."""
import re
import unittest
from io import BytesIO

from pptx import Presentation

from app.presentation import qa, renderer as R

IN = 914400
PLAN = {"client": "Groupe Delmas", "date": "2026-10-23", "slides": [
    {"type": "couverture", "titre": "Restitution de l'atelier Recruiting — Groupe Delmas, France et Espagne",
     "sous_titre": "Groupe Delmas — Restitution de l'atelier de cadrage Recruiting — 2026-10-23 — France et Espagne", "notes": "Atelier du 2026-10-23 — rappel du contexte."},
    {"type": "huit_boites", "titre": "Les six irritants constatés aujourd'hui", "sous_titre": "Constats de l'atelier du 2026-10-23", "notes": "Six irritants — un par boîte.",
     "boites": [{"titre": "Saisie multiple", "texte": "Les demandes sont ressaisies trois fois — risque d'erreur"},
                {"titre": "Validation lente", "texte": "8 à 12 jours de validation budgétaire"},
                {"titre": "Annonces hétérogènes", "texte": "14 modèles d'annonces selon les sites"},
                {"titre": "Pas de suivi", "texte": "Aucun tableau de bord des candidatures"},
                {"titre": "Entretiens libres", "texte": "Pas de grille d'entretien structurée"},
                {"titre": "Création salarié manuelle", "texte": "Ressaisie dans Employee Central à l'embauche"}]},
    {"type": "tableau", "titre": "Points ouverts — décisions attendues", "entetes": ["Question", "Option envisagée", "Décideur", "Échéance"],
     "lignes": [["Outil de signature électronique", "DocuSign ou Yousign", "Julien Petit, DSI", "2026-11-14"],
                ["Périmètre de l'Onboarding en phase 2", "Cadrage dédié", "Comité de pilotage", "2027-01"]], "statuts": ["", ""], "notes": ""},
    {"type": "processus", "titre": "Processus cible — du poste à l'embauche", "notes": "Huit étapes.",
     "etapes": [{"libelle": a, "detail": b} for a, b in zip(
         ["Demande de poste", "Validation budgétaire à trois niveaux", "Annonce multilingue", "Publication en un clic",
          "Suivi des candidatures", "Entretiens structurés avec grille", "Offre générée", "Création automatique salarié"],
         ["Formulaire unique", "N+1, responsable RH et contrôle de gestion", "Modèle de poste unique", "Site carrières et jobboards",
          "Sept étapes de suivi", "Grille obligatoire", "Grilles de rémunération", "Automatique, dans l'heure"])],
     "constat": "Aujourd'hui : 14 modèles d'annonces — 8 à 12 jours de validation."},
    {"type": "risques", "titre": "Risques — impact et probabilité", "notes": "",
     "risques": [{"libelle": "Disponibilité RH Espagne", "impact": "eleve", "probabilite": "moyen", "action": "Ateliers avancés en novembre"},
                 {"libelle": "Qualité des données", "impact": "moyen", "probabilite": "eleve", "action": "Nettoyage dès novembre"}]},
    {"type": "planning", "titre": "Planning — de la conception à la bascule", "notes": "Bascule le 2027-04-01.",
     "lots": [{"libelle": "Lot 1 · Conception détaillée", "debut": "2026-11-03", "fin": "2026-12-12"},
              {"libelle": "Lot 2 · Paramétrage et intégrations", "debut": "2027-01-05", "fin": "2027-02-13"},
              {"libelle": "Lot 3 · Reprise de données et tests", "debut": "2027-02-16", "fin": "2027-03-13"},
              {"libelle": "Phase 2 · Onboarding", "debut": "2027-05", "fin": ""}],
     "jalons": [{"libelle": "Démarrage", "date": "2026-11-03"}, {"libelle": "Fin conception", "date": "2026-12-12"},
                {"libelle": "Bascule Groupe", "date": "2027-04-01", "bascule": True}]},
    {"type": "merci", "titre": "Merci", "notes": "", "contacts": [{"nom": "Karim Benali", "role": "Chef de projet HR Path"}]},
]}


def all_text(prs):
    out = []
    for sl in prs.slides:
        for sh in sl.shapes:
            if sh.has_text_frame:
                out.append(sh.text_frame.text)
            if getattr(sh, "has_table", False) and sh.has_table:
                out += [c.text for r in sh.table.rows for c in r.cells]
        if sl.has_notes_slide:
            out.append(sl.notes_slide.notes_text_frame.text)
    return out


class DelmasRecette(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data, cls.report = R.render_plan_report(PLAN)
        cls.prs = Presentation(BytesIO(data))
        cls.s = list(cls.prs.slides)

    def test_cover_subtitle_one_line(self):
        sl = self.s[0]
        sub = [p for p in sl.placeholders if p.placeholder_format.idx == 11][0]
        text = sub.text_frame.text
        self.assertLessEqual(len(text), 60)
        size = sub.text_frame.paragraphs[0].runs[0].font.size.pt
        self.assertLessEqual(qa.width_in(text, size), (sub.width - 2 * 91440) / IN + 0.01, (text, size))
        self.assertLessEqual(len(sl.shapes.title.text_frame.text), 48)

    def test_six_full_boxes(self):
        sl = self.s[1]
        self.assertEqual(sl.slide_layout.name, "Title slide")
        boxes = [p for p in sl.placeholders if p.placeholder_format.idx not in (0, 20)]
        self.assertEqual(len(boxes), 12)                                    # six pairs, all filled
        self.assertTrue(all(p.text_frame.text.strip() for p in sl.placeholders))
        self.assertFalse([x for x in sl.shapes if x.name == "Emplacement inutilisé"])

    def test_chevrons_not_truncated(self):
        sl = self.s[3]
        chev = [x for x in sl.shapes if x.shape_type == 1 and re.match(r"\d\. ", x.text_frame.text if x.has_text_frame else "")]
        self.assertEqual(len(chev), 8)
        for c in chev:
            self.assertNotIn("…", c.text_frame.text)
            self.assertTrue(c.text_frame.word_wrap)
        caps = [x for x in sl.shapes if x.shape_type == 17 and abs(x.height / IN - 0.5) < 0.01]
        self.assertEqual(len(caps), 8)
        self.assertFalse([c for c in caps if "…" in c.text_frame.text])

    def test_french_dates_and_no_dashes(self):
        texts = all_text(self.prs)
        joined = "\n".join(texts)
        self.assertFalse(re.findall(r"\b\d{4}-\d{1,2}(?:-\d{1,2})?\b", joined), re.findall(r"\b\d{4}-\d{1,2}(?:-\d{1,2})?\b", joined))
        self.assertFalse(re.search("[–—]", joined))
        self.assertIn("14 nov. 2026", joined)
        self.assertIn("1er avr. 2027", joined)

    def test_tables_full_width_no_status(self):
        sl = self.s[2]
        tbl = [x for x in sl.shapes if getattr(x, "has_table", False) and x.has_table][0].table
        self.assertAlmostEqual(sum(c.width for c in tbl.columns) / IN, 8.87, places=2)
        self.assertEqual(len(tbl.columns), 4)
        self.assertNotIn("Statut", [c.text for c in tbl.rows[0].cells])

    def test_impact_below_title_band(self):
        sl = self.s[4]
        impact = [x for x in sl.shapes if x.has_text_frame and x.text_frame.text == "Impact"][0]
        title = sl.shapes.title
        self.assertGreaterEqual(impact.top, title.top + title.height - int(0.05 * IN))

    def test_timeline(self):
        sl = self.s[5]
        t = [x.text_frame.text for x in sl.shapes if x.has_text_frame]
        self.assertIn("Mai", t)
        self.assertTrue(any("Onboarding" in x and "à partir de mai 2027" in x for x in t))
        bars = [x for x in sl.shapes if x.shape_type == 1 and x.top / IN >= 2.4 and x.fill.type == 1 and x.height / IN < 0.4]
        labels = [x for x in sl.shapes if x.shape_type == 17 and 2.2 <= x.top / IN < 4.55]
        for lab in labels:
            for b in bars:
                self.assertFalse(lab.left < b.left + b.width and lab.left + lab.width > b.left and lab.top < b.top + b.height and lab.top + lab.height > b.top)
        for b in bars:
            if b.width / IN < 1.2:
                self.assertEqual(b.text_frame.text, "")
        mil = sorted([x for x in sl.shapes if x.shape_type == 17 and x.top / IN >= 4.85 and x.top / IN < 5.25], key=lambda x: (x.top, x.left))
        for i, a in enumerate(mil):
            for b in mil[i + 1:]:
                self.assertFalse(a.left < b.left + b.width and a.left + a.width > b.left and a.top < b.top + b.height and a.top + a.height > b.top,
                                 (a.text_frame.text, b.text_frame.text))

    def test_quality_control_passes(self):
        self.assertTrue(self.report["ok"])
        self.assertEqual(qa.verify(self.prs), [])
        print("\nRapport de génération Delmas :", self.report["counts"], f"({self.report['total']} correction(s) sur {self.report['slides']} slides)")


class Quality(unittest.TestCase):
    def _deck(self):
        from pptx.util import Inches, Pt
        prs, lm = R.load_template()
        s = prs.slides.add_slide(prs.slide_layouts[lm["layouts"]["titre_seul_schemas"]["index"]])
        R.set_text(R.ph(s, 0), "T")
        return prs, s, Inches, Pt

    def test_reduce_then_truncate(self):
        prs, s, Inches, Pt = self._deck()
        tb = s.shapes.add_textbox(Inches(1), Inches(2), Inches(1.5), Inches(0.3))
        tb.text_frame.word_wrap = False
        R.set_text(tb, "Une ligne beaucoup trop longue pour tenir dans la forme", size=10)
        rep = qa.check_and_fix(prs)
        self.assertEqual(rep.counts(), {"ligne_trop_large": 1})
        run = tb.text_frame.paragraphs[0].runs[0]
        self.assertEqual(run.font.size.pt, 8)
        self.assertTrue(run.text.endswith("…"))
        self.assertEqual(qa.verify(prs), [])

    def test_reduce_only(self):
        prs, s, Inches, Pt = self._deck()
        tb = s.shapes.add_textbox(Inches(1), Inches(2), Inches(1.7), Inches(0.3))
        tb.text_frame.word_wrap = False
        R.set_text(tb, "Texte un peu long ici", size=10)
        rep = qa.check_and_fix(prs)
        self.assertEqual(len(rep.incidents), 1)
        self.assertNotIn("…", tb.text_frame.text)
        self.assertLess(tb.text_frame.paragraphs[0].runs[0].font.size.pt, 10)

    def test_long_word_in_wrapping_box(self):
        prs, s, Inches, Pt = self._deck()
        tb = s.shapes.add_textbox(Inches(1), Inches(2), Inches(1.0), Inches(0.5))
        tb.text_frame.word_wrap = True
        R.set_text(tb, "Intercontinentalisation", size=10)
        rep = qa.check_and_fix(prs)
        self.assertEqual(rep.counts(), {"mot_trop_long": 1})
        self.assertEqual(qa.verify(prs), [])

    def test_off_canvas_and_empty_placeholder(self):
        prs, s, Inches, Pt = self._deck()
        box = s.shapes.add_shape(1, Inches(9.2), Inches(5.3), Inches(1.5), Inches(0.6))
        rep = qa.check_and_fix(prs)
        self.assertIn("hors_canevas", rep.counts())
        self.assertLessEqual((box.left + box.width) / IN, 10.01)
        self.assertLessEqual((box.top + box.height) / IN, 5.626)

    def test_unfixable_raises(self):
        prs, s, Inches, Pt = self._deck()
        orig = qa._canvas_pass
        qa._canvas_pass = lambda rep, p: None                  # a correction that does nothing: the check must refuse the file
        try:
            s.shapes.add_shape(1, Inches(9.5), Inches(5.0), Inches(1.5), Inches(0.5))
            with self.assertRaises(qa.QualityError):
                qa.check_and_fix(prs)
        finally:
            qa._canvas_pass = orig


if __name__ == "__main__":
    unittest.main()
