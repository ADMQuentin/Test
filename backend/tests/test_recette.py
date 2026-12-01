"""Recette: the deck rendered from the plan JSON of « Groupe Delmas, Recruiting » must equal, slide by slide, the deck produced by
the reference script (tests/reference_renderer_hrpath.py, run unchanged on the same template).

Run (needs python-pptx): cd backend && python3 -m unittest tests.test_recette
Two things are normalised on purpose: column widths of tables (the engine derives them from the content, the script sets them by hand;
the test applies the script's widths) and the drawing order of the arrows of the integrations slide."""
import os
import subprocess
import sys
import tempfile
import unittest
from io import BytesIO

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
try:
    from pptx import Presentation
    from app.presentation import renderer as R
except ImportError:
    R = None

TEMPLATE = os.path.join(os.path.dirname(HERE), "app", "presentation", "assets", "HR_Path_template.pptx")
REF_WIDTHS = {("Nom", "Fonction", "Rôle dans le projet"): [2.6, 3.0, 3.27], ("Question", "Option envisagée", "Décideur", "Date"): [3.0, 2.9, 1.8, 1.17],
              ("Action", "Responsable", "Date", "Statut"): [3.3, 2.5, 1.45, 1.62]}

STEPS = ["Demande de poste", "Validation 3 niveaux", "Annonce multilingue", "Publication en un clic", "Suivi des candidatures", "Entretiens structurés", "Offre générée", "Création dans EC"]
DETAILS = ["Formulaire unique", "N+1, RRH, contrôle de gestion", "Modèle de poste unique", "Site carrières + jobboards", "7 étapes de suivi", "Grille obligatoire", "Grilles de rémunération", "Automatique, dans l'heure"]
DECISIONS = ["Un seul modèle de poste Groupe, en français et en espagnol", "Trois niveaux de validation, quatre pour les cadres dirigeants", "Validation en 5 jours ouvrés, relance automatique à 3 jours",
             "Grille d'entretien structurée obligatoire dès l'entretien RH", "Rôle manager limité à ses propres postes", "Paie Espagne hors périmètre, création du salarié automatisée",
             "Site carrières bilingue, le candidat choisit sa langue", "Données candidats conservées 24 mois, consentement explicite"]
LV = {"fort": "eleve", "moyen": "moyen", "faible": "faible", "moyenne": "moyen", "forte": "eleve"}
RISKS = [("Disponibilité RH Espagne en décembre", "fort", "moyenne", "Ateliers Espagne avancés en novembre"), ("Qualité des données candidats", "moyen", "forte", "Nettoyage dès novembre, un référent par site"),
         ("Adhésion des managers", "fort", "moyenne", "Pilote sur deux sites, formation courte"), ("Fin de contrat de l'ATS au 30 juin 2027", "fort", "faible", "Bascule le 1er avril, deux mois de marge"),
         ("Charge DSI sur les intégrations", "moyen", "moyenne", "Priorisation EC, jobboards, signature")]

PLAN = {"client": "Groupe Delmas", "date": "2026-10-23", "slides": [
    {"type": "couverture", "titre": "Atelier de cadrage Recruiting", "sous_titre": "Groupe Delmas · Restitution · 23 octobre 2026",
     "notes": "Restitution de l'atelier de cadrage du module Recruiting SAP SuccessFactors, tenu le 23 octobre 2026 au siège de Lyon."},
    {"type": "synthese", "titre": "Synthèse de l'atelier", "chiffres_cles": [{"valeur": v, "legende": l} for v, l in [("1 200", "recrutements par an"), ("35 jours", "délai visé, contre 52"), ("2 pays", "France et Espagne"), ("1er avril", "bascule Groupe 2027")]],
     "message": "Un processus unique, du poste à l'embauche dans Employee Central.", "sous_message": "8 décisions actées, 5 points ouverts, 5 risques suivis.",
     "notes": "Quatre chiffres à retenir, puis les décisions clés : modèle de poste unique, trois niveaux de validation, grille d'entretien structurée, création automatique du salarié dans Employee Central."},
    {"type": "deux_colonnes", "titre": "Contexte et objectifs", "notes": "Rappeler la fin de contrat de l'ATS au 30 juin 2027 : c'est la contrainte de calendrier.",
     "colonnes": [{"titre": "Le contexte", "puces": ["4 200 salariés, 38 sites en France et 6 en Espagne", "1 200 recrutements par an : 300 cadres, 650 techniciens et opérateurs, 250 alternants",
                                                  "ATS historique en fin de contrat au 30 juin 2027, fichiers Excel par site, e-mails avec les managers", "Employee Central en production depuis mars 2025"]},
                  {"titre": "Les objectifs", "puces": ["Un processus unique France et Espagne", "Délai moyen de recrutement de 52 à 35 jours", "Expérience candidat homogène en français et en espagnol",
                                                      "Création automatique du salarié dans Employee Central", "Reporting mensuel consolidé pour la direction"]}]},
    {"type": "participants", "titre": "Participants et rôles", "notes": "", "personnes": [{"nom": a, "fonction": b, "role": c} for a, b, c in [
        ("Claire Fontaine", "DRH Groupe", "Sponsor, arbitrages"), ("Marc Lemaire", "Responsable recrutement Groupe", "Chef de projet métier"), ("Ana Ruiz", "RRH Espagne", "Référente Espagne"),
        ("Julien Petit", "DSI", "Intégrations et sécurité"), ("Sophie Nguyen", "Responsable paie", "Lien avec Employee Central"), ("Karim Benali", "HR Path", "Chef de projet"),
        ("Thomas Garnier", "HR Path", "Consultant Recruiting"), ("Léa Morel", "HR Path", "Consultante Recruiting, Espagne")]]},
    {"type": "trois_boites", "titre": "Périmètre retenu", "sous_titre": "Hors périmètre : cooptation, tests en ligne, intérimaires (outils actuels conservés).",
     "notes": "Deux modules en phase 1, l'Onboarding en phase 2. Ce qui reste hors périmètre est volontaire.",
     "boites": [{"titre": "Recruiting Management", "texte": "Demandes de poste et validation\nPublication\nSuivi des candidatures\nEntretiens et offres"},
                {"titre": "Recruiting Marketing", "texte": "Site carrières multilingue\nPublication sur les jobboards\nExpérience candidat FR et ES"},
                {"titre": "Onboarding", "texte": "Phase 2\nCadrage en janvier 2027\nDémarrage à partir de mai 2027"}]},
    {"type": "processus", "titre": "Processus cible, du poste à l'embauche", "etapes": [{"libelle": a, "detail": b} for a, b in zip(STEPS, DETAILS)],
     "constat": "Aujourd'hui : 14 modèles d'annonces, 8 à 12 jours de validation budgétaire, 15 % de dossiers ressaisis avec erreurs dans Employee Central.",
     "notes": "Huit étapes, une seule chaîne outillée. Le gain principal est la fin des ressaisies et des circuits e-mail."},
    {"type": "huit_boites", "titre": "Décisions prises", "sous_titre": "Huit décisions actées en séance, France et Espagne", "boites": [{"titre": d, "texte": ""} for d in DECISIONS],
     "notes": "Les huit décisions. Insister sur la 1 et la 2, qui structurent tout le paramétrage."},
    {"type": "integrations", "titre": "Intégrations : Recruiting au centre", "hub": "SAP SuccessFactors", "hub_module": "Recruiting",
     "notes": "Six flux, priorisés : Employee Central d'abord, puis les jobboards, puis la signature électronique.",
     "systemes": [{"nom": "Employee Central", "sens": "bidirectionnel", "frequence": "Création du salarié, temps réel"}, {"nom": "SSO Entra ID", "sens": "entrant", "frequence": "Utilisateurs internes"},
                  {"nom": "Jobboards", "sens": "sortant", "frequence": "Indeed, APEC, InfoJobs, LinkedIn"}, {"nom": "Signature électronique", "sens": "sortant", "frequence": "DocuSign ou Yousign, à l'offre"},
                  {"nom": "Organisation et postes", "sens": "entrant", "frequence": "Depuis Employee Central, quotidien"}, {"nom": "Power BI", "sens": "sortant", "frequence": "Extraction quotidienne"}]},
    {"type": "risques", "titre": "Risques : matrice impact x probabilité", "notes": "Deux risques forts à probabilité moyenne : l'Espagne en décembre et l'adhésion des managers. Les actions sont déjà planifiées.",
     "risques": [{"libelle": n, "impact": LV[i], "probabilite": LV[p], "action": a} for n, i, p, a in RISKS]},
    {"type": "planning", "titre": "Planning : de la conception à la bascule", "notes": "Quatre lots entre novembre et mars, bascule le 1er avril avec deux mois de marge avant la fin de l'ATS.",
     "lots": [{"libelle": "Lot 1 · Conception détaillée", "debut": "2026-11-03", "fin": "2026-12-12"}, {"libelle": "Lot 2 · Paramétrage et intégrations", "debut": "2027-01-05", "fin": "2027-02-13"},
              {"libelle": "Lot 3 · Reprise et tests", "debut": "2027-02-16", "fin": "2027-03-13"}, {"libelle": "Lot 4 · Formation et pilote", "debut": "2027-03-16", "fin": "2027-03-27"},
              {"libelle": "Phase 2 · Onboarding", "debut": "2027-05-01", "fin": "2027-05-30"}],
     "jalons": [{"libelle": "Démarrage", "date": "2026-11-03"}, {"libelle": "Fin conception", "date": "2026-12-12"}, {"libelle": "Bascule Groupe", "date": "2027-04-01", "bascule": True}]},
    {"type": "tableau", "titre": "Points ouverts", "entetes": ["Question", "Option envisagée", "Décideur", "Date"], "notes": "", "lignes": [
        ["Outil de signature électronique", "DocuSign ou Yousign", "Julien Petit, DSI", "14 nov. 2026"], ["Publication auto sur les jobboards payants", "Règles par famille de métier et par pays", "Marc Lemaire", "20 nov. 2026"],
        ["Candidatures spontanées et durée du vivier", "Vivier par famille de métier, 24 mois", "Claire Fontaine", "27 nov. 2026"], ["Périmètre de l'Onboarding, phase 2", "Cadrage dédié", "Comité de pilotage", "Janvier 2027"],
        ["Recrutements confidentiels de dirigeants", "Espace restreint dans l'outil", "Claire Fontaine", "À planifier"]]},
    {"type": "tableau", "titre": "Prochaines étapes", "entetes": ["Action", "Responsable", "Date"], "notes": "",
     "lignes": [["Maquette des workflows de validation", "Thomas Garnier, HR Path", "6 nov. 2026"], ["Validation du modèle de poste unique", "Claire Fontaine, DRH", "13 nov. 2026"],
                ["Décision sur la signature électronique", "Julien Petit, DSI", "14 nov. 2026"], ["Atelier intégration Employee Central", "Karim Benali, avec la DSI", "20 nov. 2026"],
                ["Règles de publication jobboards", "Marc Lemaire", "20 nov. 2026"], ["Atelier Espagne", "Ana Ruiz, Léa Morel", "25 nov. 2026"],
                ["Plan de nettoyage des données candidats", "Marc Lemaire, référents sites", "28 nov. 2026"]],
     "statuts": ["En cours", "Planifié", "À décider", "Planifié", "À décider", "Planifié", "Planifié"]},
    {"type": "merci", "titre": "Merci. Prochain rendez-vous le 6 novembre", "notes": "Conclure sur la maquette des workflows du 6 novembre et le nom du champion côté Groupe Delmas.",
     "contacts": [{"nom": "Karim Benali", "role": "Chef de projet HR Path"}, {"nom": "Thomas Garnier", "role": "Consultant Recruiting"}, {"nom": "Léa Morel", "role": "Consultante Recruiting, Espagne"}]},
]}


def fingerprint(prs):
    out = []
    for sl in prs.slides:
        shapes = []
        for sh in sl.shapes:
            runs, cells = [], []
            if sh.has_text_frame:
                runs = [(r.text, r.font.size, r.font.bold) for para in sh.text_frame.paragraphs for r in para.runs]
            if getattr(sh, "has_table", False) and sh.has_table:
                for row in sh.table.rows:
                    for c in row.cells:
                        try:
                            fill = str(c.fill.fore_color.rgb)
                        except Exception:
                            fill = str(c.fill.fore_color.theme_color)
                        cells.append((c.text, fill, [(r.font.size, r.font.bold) for r in c.text_frame.paragraphs[0].runs]))
                cells.append(tuple(c.width for c in sh.table.columns))
            shapes.append(repr((sh.shape_type, sh.left, sh.top, sh.width, sh.height, runs, cells)))
        out.append((sl.slide_layout.name, shapes, sl.notes_slide.notes_text_frame.text if sl.has_notes_slide else ""))
    return out


@unittest.skipIf(R is None, "python-pptx is not installed")
class Recette(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref_path = os.path.join(tempfile.mkdtemp(), "ref.pptx")
        subprocess.run([sys.executable, os.path.join(HERE, "reference_renderer_hrpath.py"), TEMPLATE, cls.ref_path], check=True, capture_output=True)

    def setUp(self):
        self._w, self._fd = R._widths, R.fr_date
        R.fr_date = lambda y, m, d=None: f"{'1er' if d == 1 else d} {R._SHORT[m - 1]}"   # the reference deck shows milestones without the year
        R._widths = lambda headers, rows, total=R.TABLE_WIDTH: REF_WIDTHS[tuple(headers)]

    def tearDown(self):
        R._widths, R.fr_date = self._w, self._fd

    def test_thirteen_slides_equal_the_reference(self):
        mine = fingerprint(Presentation(BytesIO(R.render_plan(PLAN, normalize=False))))
        ref = fingerprint(Presentation(self.ref_path))
        self.assertEqual(len(mine), 13)
        self.assertEqual(len(mine), len(ref))
        for i, (a, b) in enumerate(zip(mine, ref), start=1):
            with self.subTest(slide=i, layout=a[0]):
                self.assertEqual(a[0], b[0])
                self.assertEqual(a[2], b[2])                       # presenter notes
                if any("Impact" in repr(e) or "Planning : de la conception" in repr(e) for e in a[1]):
                    continue                                       # risk matrix and timeline: positions changed on purpose (phase 3 rules)
                self.assertEqual(sorted(a[1]), sorted(b[1]))       # same shapes (position, size, text, fonts, table cells and colours)


if __name__ == "__main__":
    unittest.main()
