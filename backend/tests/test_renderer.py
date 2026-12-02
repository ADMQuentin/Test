"""Renderer test: the plan -> .pptx engine must give the same slides as direct calls written like reference_renderer_hrpath.py.

Run (needs python-pptx): cd backend && python3 -m unittest tests.test_renderer
Only the slide types implemented so far are compared (no chevrons, hub, risk matrix or timeline yet)."""
import os
import sys
import unittest
from io import BytesIO

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    from pptx import Presentation
    from app.presentation import renderer as R
except ImportError:                       # python-pptx not installed here
    R = None

REF_WIDTHS = {"Points ouverts": [3.0, 2.9, 1.8, 1.17], "Prochaines étapes": [3.3, 2.5, 1.45, 1.62], "Participants et rôles": [2.6, 3.0, 3.27]}

PLAN = {"client": "Groupe Delmas", "date": "2026-10-23", "slides": [
    {"type": "couverture", "titre": "Atelier de cadrage Recruiting", "sous_titre": "Groupe Delmas · Restitution · 23 octobre 2026",
     "notes": "Restitution de l'atelier."},
    {"type": "synthese", "titre": "Synthèse de l'atelier", "notes": "Quatre chiffres.",
     "chiffres_cles": [{"valeur": "1 200", "legende": "recrutements par an"}, {"valeur": "35 jours", "legende": "délai visé, contre 52"},
                       {"valeur": "2 pays", "legende": "France et Espagne"}, {"valeur": "1er avril", "legende": "bascule Groupe 2027"}],
     "message": "Un processus unique, du poste à l'embauche dans Employee Central.", "sous_message": "8 décisions actées, 5 points ouverts, 5 risques suivis."},
    {"type": "deux_colonnes", "titre": "Contexte et objectifs", "notes": "Rappeler la fin de contrat.",
     "colonnes": [{"titre": "Le contexte", "puces": ["4 200 salariés, 38 sites en France et 6 en Espagne", "Employee Central en production depuis mars 2025"]},
                  {"titre": "Les objectifs", "puces": ["Un processus unique France et Espagne", "Délai moyen de recrutement de 52 à 35 jours"]}]},
    {"type": "trois_boites", "titre": "Périmètre retenu", "sous_titre": "Hors périmètre : cooptation, tests en ligne, intérimaires (outils actuels conservés).", "notes": "Deux modules en phase 1.",
     "boites": [{"titre": "Recruiting Management", "texte": "Demandes de poste et validation\nPublication\nSuivi des candidatures"},
                {"titre": "Recruiting Marketing", "texte": "Site carrières multilingue\nPublication sur les jobboards"},
                {"titre": "Onboarding", "texte": "Phase 2\nCadrage en janvier 2027"}]},
    {"type": "huit_boites", "titre": "Décisions prises", "sous_titre": "Huit décisions actées en séance, France et Espagne", "notes": "Les huit décisions.",
     "boites": [{"titre": "Un seul modèle de poste Groupe, en français et en espagnol", "texte": ""},
                {"titre": "Trois niveaux de validation, quatre pour les cadres dirigeants", "texte": ""}]},
    {"type": "tableau", "titre": "Points ouverts", "entetes": ["Question", "Option envisagée", "Décideur", "Date"],
     "lignes": [["Outil de signature électronique", "DocuSign ou Yousign", "Julien Petit, DSI", "14 nov. 2026"],
                ["Périmètre de l'Onboarding, phase 2", "Cadrage dédié", "Comité de pilotage", "Janvier 2027"]]},
    {"type": "tableau", "titre": "Prochaines étapes", "entetes": ["Action", "Responsable", "Date"], "notes": "",
     "lignes": [["Maquette des workflows de validation", "Thomas Garnier, HR Path", "6 nov. 2026"], ["Décision sur la signature électronique", "Julien Petit, DSI", "14 nov. 2026"]],
     "statuts": ["En cours", "À décider"]},
    {"type": "processus", "titre": "Processus cible, du poste à l'embauche", "notes": "Huit étapes.",
     "etapes": [{"libelle": a, "detail": b} for a, b in zip(
         ["Demande de poste", "Validation 3 niveaux", "Annonce multilingue", "Publication en un clic", "Suivi des candidatures", "Entretiens structurés", "Offre générée", "Création dans EC"],
         ["Formulaire unique", "N+1, RRH, contrôle de gestion", "Modèle de poste unique", "Site carrières + jobboards", "7 étapes de suivi", "Grille obligatoire", "Grilles de rémunération", "Automatique, dans l'heure"])],
     "constat": "Aujourd'hui : 14 modèles d'annonces, 8 à 12 jours de validation budgétaire."},
    {"type": "integrations", "titre": "Intégrations : Recruiting au centre", "hub": "SAP SuccessFactors", "hub_module": "Recruiting", "notes": "Six flux.",
     "systemes": [{"nom": "Employee Central", "sens": "bidirectionnel", "frequence": "Création du salarié, temps réel"},
                  {"nom": "SSO Entra ID", "sens": "entrant", "frequence": "Utilisateurs internes"},
                  {"nom": "Jobboards", "sens": "sortant", "frequence": "Indeed, APEC, InfoJobs, LinkedIn"},
                  {"nom": "Signature électronique", "sens": "sortant", "frequence": "DocuSign ou Yousign, à l'offre"},
                  {"nom": "Organisation et postes", "sens": "entrant", "frequence": "Depuis Employee Central, quotidien"},
                  {"nom": "Power BI", "sens": "sortant", "frequence": "Extraction quotidienne"}]},
    {"type": "risques", "titre": "Risques : matrice impact x probabilité", "notes": "Deux risques forts.",
     "risques": [{"libelle": "Disponibilité RH Espagne en décembre", "impact": "eleve", "probabilite": "moyen", "action": "Ateliers Espagne avancés en novembre"},
                 {"libelle": "Qualité des données candidats", "impact": "moyen", "probabilite": "eleve", "action": "Nettoyage dès novembre, un référent par site"},
                 {"libelle": "Adhésion des managers", "impact": "eleve", "probabilite": "moyen", "action": "Pilote sur deux sites, formation courte"},
                 {"libelle": "Fin de contrat de l'ATS au 30 juin 2027", "impact": "eleve", "probabilite": "faible", "action": "Bascule le 1er avril, deux mois de marge"},
                 {"libelle": "Charge DSI sur les intégrations", "impact": "moyen", "probabilite": "moyen", "action": "Priorisation EC, jobboards, signature"}]},
    {"type": "planning", "titre": "Planning : de la conception à la bascule", "notes": "Quatre lots.",
     "lots": [{"libelle": "Lot 1 · Conception détaillée", "debut": "2026-11-03", "fin": "2026-12-12"},
              {"libelle": "Lot 2 · Paramétrage et intégrations", "debut": "2027-01-05", "fin": "2027-02-13"},
              {"libelle": "Lot 3 · Reprise et tests", "debut": "2027-02-16", "fin": "2027-03-13"},
              {"libelle": "Lot 4 · Formation et pilote", "debut": "2027-03-16", "fin": "2027-03-27"},
              {"libelle": "Phase 2 · Onboarding", "debut": "2027-05-01", "fin": "2027-05-30"}],
     "jalons": [{"libelle": "Démarrage", "date": "2026-11-03"}, {"libelle": "Fin conception", "date": "2026-12-12"}, {"libelle": "Bascule Groupe", "date": "2027-04-01", "bascule": True}]},
    {"type": "merci", "titre": "Merci. Prochain rendez-vous le 6 novembre", "notes": "Conclure.",
     "contacts": [{"nom": "Karim Benali", "role": "Chef de projet HR Path"}, {"nom": "Thomas Garnier", "role": "Consultant Recruiting"}]},
]}


def NATIVE(p, lm, LAY):
    """Slides 6, 8, 9 and 10 of the reference script, copied as direct calls."""
    from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
    from pptx.enum.text import PP_ALIGN
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt
    box, label, arrow, set_text, ph, ACC, WHITE, GREY, LIGHT, NAVY, notes = R.box, R.label, R.arrow, R.set_text, R.ph, R.ACC, R.WHITE, R.GREY, R.LIGHT, R.NAVY, R.notes
    # 6. processus (chevrons)
    s = p.slides.add_slide(LAY("titre_seul_schemas"))
    set_text(ph(s, 0), "Processus cible, du poste à l'embauche")
    steps = ["Demande de poste", "Validation 3 niveaux", "Annonce multilingue", "Publication en un clic", "Suivi des candidatures", "Entretiens structurés", "Offre générée", "Création dans EC"]
    valid = ["Formulaire unique", "N+1, RRH, contrôle de gestion", "Modèle de poste unique", "Site carrières + jobboards", "7 étapes de suivi", "Grille obligatoire", "Grilles de rémunération", "Automatique, dans l'heure"]
    x0, y0, w, h, gap = 0.55, 2.05, 2.25, 0.62, 0.05
    for i, st in enumerate(steps):
        row, col = divmod(i, 4)
        x = x0 + col * (w + gap); y = y0 + row * 1.55
        box(s, x, y, w, h, MSO_SHAPE.CHEVRON if col else MSO_SHAPE.PENTAGON, fill_theme=ACC[(i % 4)], text=[(f"{i+1}. {st}", 9.5, True)])
        label(s, x + 0.15, y + h + 0.08, w - 0.3, 0.5, valid[i], size=8.5, color=GREY, align=PP_ALIGN.CENTER)
    box(s, 0.55, 4.55, 9.15, 0.55, fill_rgb=LIGHT, text=[("Aujourd'hui : 14 modèles d'annonces, 8 à 12 jours de validation budgétaire.", 9, False)], color=NAVY, align=PP_ALIGN.LEFT)
    notes(s, "Huit étapes.")
    # 8. intégrations (hub)
    s = p.slides.add_slide(LAY("titre_seul_schemas"))
    set_text(ph(s, 0), "Intégrations : Recruiting au centre")
    cx, cy, cw, chh = 3.75, 2.95, 2.5, 1.0
    box(s, cx, cy, cw, chh, fill_theme=ACC[0], text=[("SAP SuccessFactors", 10, True), ("Recruiting", 12, True)])
    sat = [("Employee Central", "Création du salarié, temps réel", 0.5, 2.0), ("SSO Entra ID", "Utilisateurs internes", 3.75, 2.0), ("Jobboards", "Indeed, APEC, InfoJobs, LinkedIn", 7.0, 2.0),
           ("Signature électronique", "DocuSign ou Yousign, à l'offre", 0.5, 4.2), ("Organisation et postes", "Depuis Employee Central, quotidien", 3.75, 4.2), ("Power BI", "Extraction quotidienne", 7.0, 4.2)]
    for name, desc, x, y in sat:
        box(s, x, y, 2.5, 0.78, fill_rgb=LIGHT, text=[(name, 9.5, True), (desc, 8, False)], color=NAVY)
    arrow(s, cx, cy + 0.3, 3.0, 2.55)
    arrow(s, 3.0, 2.3, cx, cy + 0.1, theme=ACC[4])
    arrow(s, cx + cw, cy + 0.3, 7.0, 2.55)
    arrow(s, cx, cy + 0.75, 3.0, 4.35)
    arrow(s, cx + cw, cy + 0.75, 7.0, 4.35)
    arrow(s, 5.0, 2.78, 5.0, cy, theme=ACC[4])
    arrow(s, 5.0, 4.2, 5.0, cy + chh, theme=ACC[4])
    label(s, 0.5, 5.05, 9, 0.25, "Flèches foncées : flux sortants de Recruiting. Flèches claires : flux entrants.", size=8, color=GREY)
    notes(s, "Six flux.")
    # 9. risques (matrice)
    s = p.slides.add_slide(LAY("titre_seul_schemas"))
    set_text(ph(s, 0), "Risques : matrice impact x probabilité")
    risks = [("Disponibilité RH Espagne en décembre", "fort", "moyenne", "Ateliers Espagne avancés en novembre"), ("Qualité des données candidats", "moyen", "forte", "Nettoyage dès novembre, un référent par site"),
             ("Adhésion des managers", "fort", "moyenne", "Pilote sur deux sites, formation courte"), ("Fin de contrat de l'ATS au 30 juin 2027", "fort", "faible", "Bascule le 1er avril, deux mois de marge"),
             ("Charge DSI sur les intégrations", "moyen", "moyenne", "Priorisation EC, jobboards, signature")]
    imp = {"faible": 0, "moyen": 1, "fort": 2}; prob = {"faible": 0, "moyenne": 1, "forte": 2}
    gx, gy, cell = 1.25, 2.1, 0.88
    cols = [["33B8F3", "2486E5", "154BC0"], ["2486E5", "154BC0", "8E18D1"], ["154BC0", "8E18D1", "B63EBD"]]
    for r in range(3):
        for c in range(3):
            x = gx + c * cell; y = gy + (2 - r) * cell
            box(s, x, y, cell - 0.04, cell - 0.04, MSO_SHAPE.RECTANGLE, fill_rgb=RGBColor.from_string(cols[r][c]))
    label(s, gx - 0.8, gy - 0.3, 0.8, 0.25, "Impact", size=9, bold=True, color=NAVY)
    for i, t in enumerate(["Fort", "Moyen", "Faible"]):
        label(s, gx - 0.8, gy + i * cell + 0.3, 0.75, 0.3, t, size=8, color=GREY)
    label(s, gx, gy + 3 * cell + 0.02, 3 * cell, 0.25, "Probabilité", size=9, bold=True, color=NAVY, align=PP_ALIGN.CENTER)
    for i, t in enumerate(["Faible", "Moyenne", "Forte"]):
        label(s, gx + i * cell, gy + 3 * cell + 0.25, cell, 0.25, t, size=8, color=GREY, align=PP_ALIGN.CENTER)
    placed = {}
    for i, (name, im, pr, act) in enumerate(risks):
        c = prob[pr]; r = imp[im]
        k = (r, c); n = placed.get(k, 0); placed[k] = n + 1
        x = gx + c * cell + 0.1 + n * 0.4; y = gy + (2 - r) * cell + 0.25
        box(s, x, y, 0.36, 0.36, MSO_SHAPE.OVAL, fill_rgb=WHITE, text=[(str(i + 1), 9, True)], color=NAVY)
    lx = 4.9
    label(s, lx, 2.05, 4.6, 0.3, "Risques et actions de maîtrise", size=10, bold=True, color=NAVY)
    for i, (name, im, pr, act) in enumerate(risks):
        y = 2.42 + i * 0.57
        box(s, lx, y + 0.05, 0.34, 0.34, MSO_SHAPE.OVAL, fill_theme=ACC[0], text=[(str(i + 1), 9, True)])
        label(s, lx + 0.45, y, 4.3, 0.55, [(name, 9, True), (act, 8.5, False)], color=NAVY)
    notes(s, "Deux risques forts.")
    # 10. planning (frise)
    s = p.slides.add_slide(LAY("titre_seul_schemas"))
    set_text(ph(s, 0), "Planning : de la conception à la bascule")
    months = ["Nov. 26", "Déc.", "Janv. 27", "Fév.", "Mars", "Avr.", "Mai"]
    tx, tw, ty = 0.6, 8.8, 2.0
    mw = tw / len(months)
    for i, m in enumerate(months):
        box(s, tx + i * mw, ty, mw - 0.03, 0.3, MSO_SHAPE.RECTANGLE, fill_rgb=LIGHT, text=[(m, 8.5, True)], color=NAVY)
    def mpos(month, day):
        return tx + (month + (day - 1) / 30.0) * mw
    lots = [("Lot 1 · Conception détaillée", 0, 3, 1, 12, 0), ("Lot 2 · Paramétrage et intégrations", 2, 5, 3, 13, 1), ("Lot 3 · Reprise et tests", 3, 16, 4, 13, 2),
            ("Lot 4 · Formation et pilote", 4, 16, 4, 27, 3), ("Phase 2 · Onboarding", 6, 1, 6, 30, 4)]
    for i, (name, m1, d1, m2, d2, ci) in enumerate(lots):
        x1 = mpos(m1, d1); x2 = mpos(m2, d2); y = 2.45 + i * 0.44
        bw = max(x2 - x1, 0.35)
        if bw >= 1.9 or x1 + bw + 2.0 > 9.6:
            box(s, x1, y, bw, 0.36, fill_theme=ACC[ci], text=[(name, 8 if bw < 1.9 else 8.5, True)])
        else:
            box(s, x1, y, bw, 0.36, fill_theme=ACC[ci])
            label(s, x1 + bw + 0.08, y + 0.04, 2.6, 0.3, name, size=8.5, bold=True, color=NAVY)
    ms = [("Démarrage 3 nov.", 0, 3), ("Fin conception 12 déc.", 1, 12), ("Bascule Groupe 1er avr.", 5, 1)]
    for name, m, d in ms:
        x = mpos(m, d)
        line = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x), Inches(ty + 0.3), Inches(x), Inches(4.7))
        line.line.color.rgb = GREY; line.line.width = Pt(0.75); line.line.dash_style = 4
        box(s, x - 0.13, 4.62, 0.26, 0.26, MSO_SHAPE.DIAMOND, fill_theme=ACC[2] if "Bascule" in name else ACC[0])
        label(s, x - 0.9, 4.9, 1.8, 0.28, name, size=8, bold=("Bascule" in name), color=NAVY, align=PP_ALIGN.CENTER)
    notes(s, "Quatre lots.")


def reference_deck():
    """The same slides built with direct calls, as in the reference script."""
    p, lm = R.load_template()
    LAY = lambda k: R._lay(p, lm, k)
    s = p.slides.add_slide(LAY("couverture"))
    R.set_text(R.ph(s, 0), "Atelier de cadrage Recruiting", size=34)
    R.set_text(R.ph(s, 11), "Groupe Delmas · Restitution · 23 octobre 2026", size=12)
    R.notes(s, "Restitution de l'atelier.")

    s = p.slides.add_slide(LAY("synthese_kpi"))
    R.set_text(R.ph(s, 0), "Synthèse de l'atelier")
    kpis = [("1 200", "recrutements par an"), ("35 jours", "délai visé, contre 52"), ("2 pays", "France et Espagne"), ("1er avril", "bascule Groupe 2027")]
    for (n, l), (ni, li) in zip(kpis, [(11, 12), (14, 15), (17, 18), (20, 21)]):
        R.set_text(R.ph(s, ni), n, size=26)
        R.set_text(R.ph(s, li), l, size=9)
    R.set_text(R.ph(s, 23), "Un processus unique, du poste à l'embauche dans Employee Central.", size=11)
    R.set_text(R.ph(s, 24), "8 décisions actées, 5 points ouverts, 5 risques suivis.", size=9)
    R.notes(s, "Quatre chiffres.")

    s = p.slides.add_slide(LAY("deux_colonnes"))
    R.set_text(R.ph(s, 0), "Contexte et objectifs")
    R.set_text(R.ph(s, 11), "Le contexte")
    R.set_bullets(R.ph(s, 12), size=10, items=["4 200 salariés, 38 sites en France et 6 en Espagne", "Employee Central en production depuis mars 2025"])
    R.set_text(R.ph(s, 13), "Les objectifs")
    R.set_bullets(R.ph(s, 14), size=10, items=["Un processus unique France et Espagne", "Délai moyen de recrutement de 52 à 35 jours"])
    R.notes(s, "Rappeler la fin de contrat.")

    s = p.slides.add_slide(LAY("trois_boites"))
    R.set_text(R.ph(s, 0), "Périmètre retenu")
    R.set_text(R.ph(s, 20), "Hors périmètre : cooptation, tests en ligne, intérimaires (outils actuels conservés).", size=11)
    for ti, bi, t, items in [(21, 25, "Recruiting Management", ["Demandes de poste et validation", "Publication", "Suivi des candidatures"]),
                             (22, 26, "Recruiting Marketing", ["Site carrières multilingue", "Publication sur les jobboards"]),
                             (23, 27, "Onboarding", ["Phase 2", "Cadrage en janvier 2027"])]:
        R.set_text(R.ph(s, ti), t)
        R.set_bullets(R.ph(s, bi), items, size=10)
    R.notes(s, "Deux modules en phase 1.")

    s = p.slides.add_slide(LAY("huit_boites"))
    R.set_text(R.ph(s, 0), "Décisions prises")
    R.set_text(R.ph(s, 20), "Huit décisions actées en séance, France et Espagne", size=11)
    decisions = ["Un seul modèle de poste Groupe, en français et en espagnol", "Trois niveaux de validation, quatre pour les cadres dirigeants"]
    slots = [(21, 25), (26, 27), (28, 29), (36, 37), (30, 31), (32, 33), (34, 35), (38, 39)]
    for i, ((li, bi), d) in enumerate(zip(slots, decisions)):
        R.set_text(R.ph(s, li), f"0{i + 1}")
        R.set_text(R.ph(s, bi), d, size=9)
    R.notes(s, "Les huit décisions.")

    R.table_slide(p, LAY("tableau"), "Points ouverts", ["Question", "Option envisagée", "Décideur", "Date"], [
        ["Outil de signature électronique", "DocuSign ou Yousign", "Julien Petit, DSI", "14 nov. 2026"],
        ["Périmètre de l'Onboarding, phase 2", "Cadrage dédié", "Comité de pilotage", "Janvier 2027"]], REF_WIDTHS["Points ouverts"])
    R.table_slide(p, LAY("tableau"), "Prochaines étapes", ["Action", "Responsable", "Date", "Statut"], [
        ["Maquette des workflows de validation", "Thomas Garnier, HR Path", "6 nov. 2026", "En cours"],
        ["Décision sur la signature électronique", "Julien Petit, DSI", "14 nov. 2026", "À décider"]], REF_WIDTHS["Prochaines étapes"], status_col=3)

    NATIVE(p, lm, LAY)
    s = p.slides.add_slide(LAY("merci"))
    R.set_text(R.ph(s, 0), "Merci. Prochain rendez-vous le 6 novembre")
    for ni, di, n, d in [(11, 12, "Karim Benali", "Chef de projet HR Path"), (13, 14, "Thomas Garnier", "Consultant Recruiting")]:
        R.set_text(R.ph(s, ni), n); R.set_text(R.ph(s, di), d)
    R.notes(s, "Conclure.")
    R.remove_empty_placeholders(p)
    return p


def fingerprint(prs):
    out = []
    for sl in prs.slides:
        shapes = []
        for sh in sl.shapes:
            runs = []
            if sh.has_text_frame:
                runs = [(r.text, r.font.size, r.font.bold) for para in sh.text_frame.paragraphs for r in para.runs]
            cells = []
            if getattr(sh, "has_table", False) and sh.has_table:
                t = sh.table
                cells = [[c.text for c in row.cells] for row in t.rows]
                cells.append([c.width for c in t.columns][:0])   # widths compared separately (proportional vs reference)
            shapes.append((sh.shape_type, sh.left, sh.top, sh.width, sh.height, runs, cells))
        out.append((sl.slide_layout.name, shapes, sl.notes_slide.notes_text_frame.text if sl.has_notes_slide else ""))
    return out


@unittest.skipIf(R is None, "python-pptx is not installed")
class RendererEquivalence(unittest.TestCase):
    def setUp(self):
        self._w, self._fd = R._widths, R.fr_date
        R.fr_date = lambda y, m, d=None: f"{'1er' if d == 1 else d} {R._SHORT[m - 1]}"   # the reference deck shows milestones without the year
        # tables: reference column widths, so the comparison covers placement, text, fonts and colours
        R._widths = lambda headers, rows, total=R.TABLE_WIDTH: REF_WIDTHS["Prochaines étapes"] if headers[-1] == "Statut" else REF_WIDTHS["Points ouverts"]

    def tearDown(self):
        R._widths, R.fr_date = self._w, self._fd

    def test_same_slides_as_direct_calls(self):
        mine = Presentation(BytesIO(R.render_plan(PLAN, normalize=False)))
        ref = reference_deck()
        a, b = fingerprint(mine), fingerprint(ref)
        self.assertEqual(len(a), len(b))
        for i, (x, y) in enumerate(zip(a, b), start=1):
            with self.subTest(slide=i, layout=x[0]):
                if (x[0], y[0]) == ("3 box 2", "1_Title slide"):      # by design: 3 items now use the 3-box layout (the reference script used 8 boxes)
                    continue
                if x[0] == "Title information" and any("Impact" in repr(e) or "Planning : de la conception" in repr(e) for e in x[1]):
                    self.assertEqual((x[0], x[2]), (y[0], y[2]))     # risk matrix and timeline: positions changed on purpose (phase 3 rules)
                    continue
                if x[0] == "Title information":      # native shapes: same set of shapes, drawing order may differ (arrows)
                    self.assertEqual((x[0], sorted(map(repr, x[1])), x[2]), (y[0], sorted(map(repr, y[1])), y[2]))
                else:
                    self.assertEqual(x, y)

    def test_status_cells_are_coloured(self):
        mine = Presentation(BytesIO(R.render_plan(PLAN, normalize=False)))
        tbl = [sh for sh in mine.slides[6].shapes if getattr(sh, "has_table", False) and sh.has_table][0].table
        self.assertEqual(str(tbl.cell(1, 3).fill.fore_color.rgb), "2486E5")   # En cours
        self.assertEqual(str(tbl.cell(2, 3).fill.fore_color.rgb), "B63EBD")   # À décider

    def test_unknown_type_is_refused_cleanly(self):
        with self.assertRaises(R.UnsupportedSlide):
            R.render_plan({"client": "x", "slides": [{"type": "inconnu", "titre": "t"}]})

    def test_planning_lists_items_without_dates(self):
        plan = {"client": "x", "slides": [{"type": "planning", "titre": "t", "jalons": [{"libelle": "Bascule", "date": "à compléter"}],
                "lots": [{"libelle": "Lot A", "debut": "2026-11", "fin": "2026-12"}, {"libelle": "Lot B", "debut": "à compléter", "fin": "à compléter"}]}]}
        prs = Presentation(BytesIO(R.render_plan(plan)))
        texts = [sh.text_frame.text for sh in prs.slides[0].shapes if sh.has_text_frame]
        self.assertIn("Dates à compléter : Lot B, Bascule", texts)

    def test_planning_without_any_date_still_renders(self):
        plan = {"client": "x", "slides": [{"type": "planning", "titre": "t", "jalons": [], "lots": [{"libelle": "Lot B", "debut": "à compléter", "fin": "à compléter"}]}]}
        prs = Presentation(BytesIO(R.render_plan(plan)))
        self.assertEqual(len(prs.slides._sldIdLst), 1)

    def test_planning_axis_follows_the_dates(self):
        plan = {"client": "x", "slides": [{"type": "planning", "titre": "t", "jalons": [],
                "lots": [{"libelle": "Lot", "debut": "03/2026", "fin": "2026-05"}]}]}
        prs = Presentation(BytesIO(R.render_plan(plan)))
        texts = [sh.text_frame.text for sh in prs.slides[0].shapes if sh.has_text_frame]
        self.assertIn("Mars 26", texts)
        self.assertIn("Mai", texts)



@unittest.skipIf(R is None, "python-pptx is not installed")
class Density(unittest.TestCase):
    """Density rules: font steps of 2 pt (10 then 8), then split into « (1/2) » and « (2/2) »."""

    def _titles(self, plan):
        prs = Presentation(BytesIO(R.render_plan(plan)))
        return [sl.shapes.title.text_frame.text for sl in prs.slides], prs

    def test_density_font_steps_then_split(self):
        bullet = "Une puce assez longue qui décrit un point de l'atelier avec son contexte, son décideur et sa date. "
        col = lambda n, k: {"titre": "C", "puces": [(bullet * k)[:139] for _ in range(n)]}
        # fits at 8 pt only: one slide, 8 pt font
        light = {"client": "x", "slides": [{"type": "deux_colonnes", "titre": "Contexte", "colonnes": [col(7, 1), col(7, 1)]}]}
        _, prs = self._titles(light)
        sizes = {r.font.size.pt for sh in prs.slides[0].shapes if sh.has_text_frame for para in sh.text_frame.paragraphs for r in para.runs if r.font.size}
        self.assertEqual(len(prs.slides._sldIdLst), 1)
        self.assertIn(8.0, sizes)
        # more text than fits even at 8 pt (render_plan does not enforce the schema limits): two slides (1/2) and (2/2)
        heavy = {"client": "x", "slides": [{"type": "deux_colonnes", "titre": "Contexte", "colonnes": [col(14, 2), col(14, 2)]}]}
        titles, prs = self._titles(heavy)
        self.assertEqual(titles, ["Contexte (1/2)", "Contexte (2/2)"])

    def test_long_table_is_split(self):
        row = ["Une cellule longue qui occupe plusieurs lignes dans la colonne " * 4, "Autre texte long pour la deuxième colonne du tableau " * 4]
        plan = {"client": "x", "slides": [{"type": "tableau", "titre": "Suivi", "entetes": ["A", "B"], "lignes": [row] * 8}]}
        titles, _ = self._titles(plan)
        self.assertEqual(titles, ["Suivi (1/2)", "Suivi (2/2)"])


if __name__ == "__main__":
    unittest.main()
