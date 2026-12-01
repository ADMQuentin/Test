"""reference_renderer_hrpath.py as provided by the user (validated rendering). Only the template path, the output path and the
last print line were changed so the script can run inside the test suite: python reference_renderer_hrpath.py <template.pptx> <out.pptx>"""
import sys
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.dml import MSO_THEME_COLOR
import copy

p = Presentation(sys.argv[1])
# remove template example slides
sldIdLst = p.slides._sldIdLst
for sldId in list(sldIdLst):
    p.part.drop_rel(sldId.rId); sldIdLst.remove(sldId)

L = {l.name + f"#{i}": l for i, l in enumerate(p.slide_layouts)}
LAY = lambda i: p.slide_layouts[i]

NAVY = RGBColor(0x14, 0x1A, 0x3A)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
GREY = RGBColor(0x5A, 0x5F, 0x75)
LIGHT = RGBColor(0xF2, 0xF0, 0xFA)
ACC = [MSO_THEME_COLOR.ACCENT_1, MSO_THEME_COLOR.ACCENT_2, MSO_THEME_COLOR.ACCENT_3,
       MSO_THEME_COLOR.ACCENT_4, MSO_THEME_COLOR.ACCENT_5, MSO_THEME_COLOR.ACCENT_6]
# hex equivalents (for cells needing explicit colors)
HEX = {1: "4609BB", 2: "8E18D1", 3: "B63EBD", 4: "154BC0", 5: "2486E5", 6: "33B8F3"}

def ph(slide, idx):
    for s in slide.placeholders:
        if s.placeholder_format.idx == idx:
            return s
    raise KeyError(idx)

def set_text(shape, text, size=None, bold=None, color=None, align=None):
    tf = shape.text_frame
    tf.text = ""  # clear
    para = tf.paragraphs[0]
    run = para.add_run(); run.text = text
    if size: run.font.size = Pt(size)
    if bold is not None: run.font.bold = bold
    if color is not None: run.font.color.rgb = color
    if align: para.alignment = align
    return run

def set_bullets(shape, items=None, size=None, color=None, bold_prefix=False):
    tf = shape.text_frame
    tf.text = ""
    first = True
    for it in items:
        para = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        if bold_prefix and " : " in it:
            a, b = it.split(" : ", 1)
            r1 = para.add_run(); r1.text = a + " : "; r1.font.bold = True
            r2 = para.add_run(); r2.text = b
            runs = [r1, r2]
        else:
            r = para.add_run(); r.text = it; runs = [r]
        for r in runs:
            if size: r.font.size = Pt(size)
            if color is not None: r.font.color.rgb = color
        para.space_after = Pt(4)

def box(slide, x, y, w, h, shape=MSO_SHAPE.ROUNDED_RECTANGLE, fill_theme=None, fill_rgb=None, line=False, text=None,
        size=10, bold=False, color=WHITE, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, name=None):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if fill_theme is not None:
        s.fill.solid(); s.fill.fore_color.theme_color = fill_theme
    elif fill_rgb is not None:
        s.fill.solid(); s.fill.fore_color.rgb = fill_rgb
    else:
        s.fill.background()
    if line:
        s.line.color.rgb = line if isinstance(line, RGBColor) else GREY; s.line.width = Pt(0.75)
    else:
        s.line.fill.background()
    s.shadow.inherit = False
    if name: s.name = name
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = 0.12
    if text is not None:
        tf = s.text_frame; tf.word_wrap = True
        tf.margin_left = tf.margin_right = Inches(0.06); tf.margin_top = tf.margin_bottom = Inches(0.03)
        tf.vertical_anchor = anchor
        lines = text if isinstance(text, list) else [text]
        for i, t in enumerate(lines):
            para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            para.alignment = align
            if isinstance(t, tuple):
                txt, sz, bd = t
            else:
                txt, sz, bd = t, size, bold
            r = para.add_run(); r.text = txt; r.font.size = Pt(sz); r.font.bold = bd; r.font.color.rgb = color
    return s

def label(slide, x, y, w, h, text, size=9, bold=False, color=NAVY, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame; tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0.02); tf.margin_top = tf.margin_bottom = Inches(0.01)
    tf.vertical_anchor = anchor
    lines = text if isinstance(text, list) else [text]
    for i, t in enumerate(lines):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.alignment = align
        if isinstance(t, tuple):
            txt, sz, bd = t
        else:
            txt, sz, bd = t, size, bold
        r = para.add_run(); r.text = txt; r.font.size = Pt(sz); r.font.bold = bd; r.font.color.rgb = color
    return tb

def arrow(slide, x1, y1, x2, y2, theme=MSO_THEME_COLOR.ACCENT_1, width=1.5, head=True):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.theme_color = theme; c.line.width = Pt(width)
    if head:
        ln = c.line._get_or_add_ln()
        from pptx.oxml.ns import qn
        from lxml import etree
        tail = etree.SubElement(ln, qn('a:tailEnd')); tail.set('type', 'triangle'); tail.set('w', 'med'); tail.set('len', 'med')
    return c

def notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text

def table_slide(title, headers, rows, widths, status_col=None, font=10):
    s = p.slides.add_slide(LAY(29))
    set_text(ph(s, 0), title)
    tph = ph(s, 10)
    gf = tph.insert_table(len(rows) + 1, len(headers))
    t = gf.table
    total = sum(widths)
    for i, w in enumerate(widths):
        t.columns[i].width = Inches(w)
    for j, h in enumerate(headers):
        c = t.cell(0, j); c.text = ""
        r = c.text_frame.paragraphs[0].add_run(); r.text = h; r.font.bold = True; r.font.size = Pt(font); r.font.color.rgb = WHITE
        c.fill.solid(); c.fill.fore_color.theme_color = MSO_THEME_COLOR.ACCENT_1
        c.margin_top = c.margin_bottom = Inches(0.04)
    for i, row in enumerate(rows, start=1):
        for j, val in enumerate(row):
            c = t.cell(i, j); c.text = ""
            para = c.text_frame.paragraphs[0]
            r = para.add_run(); r.text = val; r.font.size = Pt(font); r.font.color.rgb = NAVY
            if j == 0 or (status_col is not None and j == status_col): r.font.bold = (j == 0)
            c.fill.solid(); c.fill.fore_color.rgb = LIGHT if i % 2 == 0 else WHITE
            c.margin_top = c.margin_bottom = Inches(0.04)
            if status_col is not None and j == status_col:
                col = {"À décider": "B63EBD", "Planifié": "154BC0", "En cours": "2486E5", "Fait": "33B8F3"}.get(val, "4609BB")
                c.fill.solid(); c.fill.fore_color.rgb = RGBColor.from_string(col); r.font.color.rgb = WHITE; r.font.bold = True
    return s

# ---------------------------------------------------------------- 1. Couverture
s = p.slides.add_slide(LAY(7))
set_text(ph(s, 0), "Atelier de cadrage Recruiting", size=34)
set_text(ph(s, 11), "Groupe Delmas · Restitution · 23 octobre 2026", size=12)
notes(s, "Restitution de l'atelier de cadrage du module Recruiting SAP SuccessFactors, tenu le 23 octobre 2026 au siège de Lyon.")

# ---------------------------------------------------------------- 2. Synthèse (KPI)
s = p.slides.add_slide(LAY(27))
set_text(ph(s, 0), "Synthèse de l'atelier")
kpis = [("1 200", "recrutements par an"), ("35 jours", "délai visé, contre 52"), ("2 pays", "France et Espagne"), ("1er avril", "bascule Groupe 2027")]
for (n, l), (ni, li) in zip(kpis, [(11, 12), (14, 15), (17, 18), (20, 21)]):
    set_text(ph(s, ni), n, size=26)
    set_text(ph(s, li), l, size=9)
set_text(ph(s, 23), "Un processus unique, du poste à l'embauche dans Employee Central.", size=11)
set_text(ph(s, 24), "8 décisions actées, 5 points ouverts, 5 risques suivis.", size=9)
notes(s, "Quatre chiffres à retenir, puis les décisions clés : modèle de poste unique, trois niveaux de validation, grille d'entretien structurée, création automatique du salarié dans Employee Central.")

# ---------------------------------------------------------------- 3. Contexte et objectifs
s = p.slides.add_slide(LAY(55))
set_text(ph(s, 0), "Contexte et objectifs")
set_text(ph(s, 11), "Le contexte")
set_bullets(ph(s, 12), size=10, items=[
    "4 200 salariés, 38 sites en France et 6 en Espagne",
    "1 200 recrutements par an : 300 cadres, 650 techniciens et opérateurs, 250 alternants",
    "ATS historique en fin de contrat au 30 juin 2027, fichiers Excel par site, e-mails avec les managers",
    "Employee Central en production depuis mars 2025"])
set_text(ph(s, 13), "Les objectifs")
set_bullets(ph(s, 14), size=10, items=[
    "Un processus unique France et Espagne",
    "Délai moyen de recrutement de 52 à 35 jours",
    "Expérience candidat homogène en français et en espagnol",
    "Création automatique du salarié dans Employee Central",
    "Reporting mensuel consolidé pour la direction"])
notes(s, "Rappeler la fin de contrat de l'ATS au 30 juin 2027 : c'est la contrainte de calendrier.")

# ---------------------------------------------------------------- 4. Participants (table)
table_slide("Participants et rôles", ["Nom", "Fonction", "Rôle dans le projet"], [
    ["Claire Fontaine", "DRH Groupe", "Sponsor, arbitrages"],
    ["Marc Lemaire", "Responsable recrutement Groupe", "Chef de projet métier"],
    ["Ana Ruiz", "RRH Espagne", "Référente Espagne"],
    ["Julien Petit", "DSI", "Intégrations et sécurité"],
    ["Sophie Nguyen", "Responsable paie", "Lien avec Employee Central"],
    ["Karim Benali", "HR Path", "Chef de projet"],
    ["Thomas Garnier", "HR Path", "Consultant Recruiting"],
    ["Léa Morel", "HR Path", "Consultante Recruiting, Espagne"]], [2.6, 3.0, 3.27])

# ---------------------------------------------------------------- 5. Périmètre (3 box)
s = p.slides.add_slide(LAY(35))
set_text(ph(s, 0), "Périmètre retenu")
set_text(ph(s, 20), "Hors périmètre : cooptation, tests en ligne, intérimaires (outils actuels conservés).", size=11)
for ti, bi, t, items in [(21, 25, "Recruiting Management", ["Demandes de poste et validation", "Publication", "Suivi des candidatures", "Entretiens et offres"]),
                         (22, 26, "Recruiting Marketing", ["Site carrières multilingue", "Publication sur les jobboards", "Expérience candidat FR et ES"]),
                         (23, 27, "Onboarding", ["Phase 2", "Cadrage en janvier 2027", "Démarrage à partir de mai 2027"])]:
    set_text(ph(s, ti), t)
    set_bullets(ph(s, bi), items, size=10)
notes(s, "Deux modules en phase 1, l'Onboarding en phase 2. Ce qui reste hors périmètre est volontaire.")

# ---------------------------------------------------------------- 6. Processus cible (chevrons)
s = p.slides.add_slide(LAY(54))
set_text(ph(s, 0), "Processus cible, du poste à l'embauche")
steps = ["Demande de poste", "Validation 3 niveaux", "Annonce multilingue", "Publication en un clic",
         "Suivi des candidatures", "Entretiens structurés", "Offre générée", "Création dans EC"]
valid = ["Formulaire unique", "N+1, RRH, contrôle de gestion", "Modèle de poste unique", "Site carrières + jobboards",
         "7 étapes de suivi", "Grille obligatoire", "Grilles de rémunération", "Automatique, dans l'heure"]
x0, y0, w, h, gap = 0.55, 2.05, 2.25, 0.62, 0.05
for i, st in enumerate(steps):
    row, col = divmod(i, 4)
    x = x0 + col * (w + gap); y = y0 + row * 1.55
    sh = box(s, x, y, w, h, MSO_SHAPE.CHEVRON if col else MSO_SHAPE.PENTAGON, fill_theme=ACC[(i % 4)], text=[(f"{i+1}. {st}", 9.5, True)])
    label(s, x + 0.15, y + h + 0.08, w - 0.3, 0.5, valid[i], size=8.5, color=GREY, align=PP_ALIGN.CENTER)
# irritants aujourd'hui
box(s, 0.55, 4.55, 9.15, 0.55, fill_rgb=LIGHT, text=[("Aujourd'hui : 14 modèles d'annonces, 8 à 12 jours de validation budgétaire, 15 % de dossiers ressaisis avec erreurs dans Employee Central.", 9, False)], color=NAVY, align=PP_ALIGN.LEFT)
notes(s, "Huit étapes, une seule chaîne outillée. Le gain principal est la fin des ressaisies et des circuits e-mail.")

# ---------------------------------------------------------------- 7. Décisions (8 boxes)
s = p.slides.add_slide(LAY(41))
set_text(ph(s, 0), "Décisions prises")
set_text(ph(s, 20), "Huit décisions actées en séance, France et Espagne", size=11)
decisions = ["Un seul modèle de poste Groupe, en français et en espagnol",
             "Trois niveaux de validation, quatre pour les cadres dirigeants",
             "Validation en 5 jours ouvrés, relance automatique à 3 jours",
             "Grille d'entretien structurée obligatoire dès l'entretien RH",
             "Rôle manager limité à ses propres postes",
             "Paie Espagne hors périmètre, création du salarié automatisée",
             "Site carrières bilingue, le candidat choisit sa langue",
             "Données candidats conservées 24 mois, consentement explicite"]
slots = [(21, 25), (26, 27), (28, 29), (36, 37), (30, 31), (32, 33), (34, 35), (38, 39)]
for i, ((li, bi), d) in enumerate(zip(slots, decisions)):
    set_text(ph(s, li), f"0{i+1}")
    set_text(ph(s, bi), d, size=9)
notes(s, "Les huit décisions. Insister sur la 1 et la 2, qui structurent tout le paramétrage.")

# ---------------------------------------------------------------- 8. Intégrations (hub)
s = p.slides.add_slide(LAY(54))
set_text(ph(s, 0), "Intégrations : Recruiting au centre")
cx, cy, cw, chh = 3.75, 2.95, 2.5, 1.0
box(s, cx, cy, cw, chh, fill_theme=ACC[0], text=[("SAP SuccessFactors", 10, True), ("Recruiting", 12, True)])
sat = [("Employee Central", "Création du salarié, temps réel", 0.5, 2.0),
       ("SSO Entra ID", "Utilisateurs internes", 3.75, 2.0),
       ("Jobboards", "Indeed, APEC, InfoJobs, LinkedIn", 7.0, 2.0),
       ("Signature électronique", "DocuSign ou Yousign, à l'offre", 0.5, 4.2),
       ("Organisation et postes", "Depuis Employee Central, quotidien", 3.75, 4.2),
       ("Power BI", "Extraction quotidienne", 7.0, 4.2)]
for name, desc, x, y in sat:
    box(s, x, y, 2.5, 0.78, fill_rgb=LIGHT, text=[(name, 9.5, True), (desc, 8, False)], color=NAVY)
arrow(s, cx, cy + 0.3, 3.0, 2.55)                        # vers EC (sortant)
arrow(s, 3.0, 2.3, cx, cy + 0.1, theme=ACC[4])            # depuis EC (entrant)
arrow(s, cx + cw, cy + 0.3, 7.0, 2.55)                   # jobboards
arrow(s, cx, cy + 0.75, 3.0, 4.35)                       # signature
arrow(s, cx + cw, cy + 0.75, 7.0, 4.35)                  # power bi
arrow(s, 5.0, 2.78, 5.0, cy, theme=ACC[4])                 # SSO entrant
arrow(s, 5.0, 4.2, 5.0, cy + chh, theme=ACC[4])            # org entrant
label(s, 0.5, 5.05, 9, 0.25, "Flèches foncées : flux sortants de Recruiting. Flèches claires : flux entrants.", size=8, color=GREY)
notes(s, "Six flux, priorisés : Employee Central d'abord, puis les jobboards, puis la signature électronique.")

# ---------------------------------------------------------------- 9. Risques (matrice)
s = p.slides.add_slide(LAY(54))
set_text(ph(s, 0), "Risques : matrice impact x probabilité")
risks = [("Disponibilité RH Espagne en décembre", "fort", "moyenne", "Ateliers Espagne avancés en novembre"),
         ("Qualité des données candidats", "moyen", "forte", "Nettoyage dès novembre, un référent par site"),
         ("Adhésion des managers", "fort", "moyenne", "Pilote sur deux sites, formation courte"),
         ("Fin de contrat de l'ATS au 30 juin 2027", "fort", "faible", "Bascule le 1er avril, deux mois de marge"),
         ("Charge DSI sur les intégrations", "moyen", "moyenne", "Priorisation EC, jobboards, signature")]
imp = {"faible": 0, "moyen": 1, "fort": 2}; prob = {"faible": 0, "moyenne": 1, "forte": 2}
gx, gy, cell = 1.25, 2.1, 0.88
cols = [["33B8F3", "2486E5", "154BC0"], ["2486E5", "154BC0", "8E18D1"], ["154BC0", "8E18D1", "B63EBD"]]
for r in range(3):          # r = impact level, bottom to top
    for c in range(3):      # c = probability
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
# legend
lx = 4.9
label(s, lx, 2.05, 4.6, 0.3, "Risques et actions de maîtrise", size=10, bold=True, color=NAVY)
for i, (name, im, pr, act) in enumerate(risks):
    y = 2.42 + i * 0.57
    box(s, lx, y + 0.05, 0.34, 0.34, MSO_SHAPE.OVAL, fill_theme=ACC[0], text=[(str(i + 1), 9, True)])
    label(s, lx + 0.45, y, 4.3, 0.55, [(name, 9, True), (act, 8.5, False)], color=NAVY)
notes(s, "Deux risques forts à probabilité moyenne : l'Espagne en décembre et l'adhésion des managers. Les actions sont déjà planifiées.")

# ---------------------------------------------------------------- 10. Planning (frise)
s = p.slides.add_slide(LAY(54))
set_text(ph(s, 0), "Planning : de la conception à la bascule")
months = ["Nov. 26", "Déc.", "Janv. 27", "Fév.", "Mars", "Avr.", "Mai"]
tx, tw, ty = 0.6, 8.8, 2.0
mw = tw / len(months)
for i, m in enumerate(months):
    box(s, tx + i * mw, ty, mw - 0.03, 0.3, MSO_SHAPE.RECTANGLE, fill_rgb=LIGHT, text=[(m, 8.5, True)], color=NAVY)
def mpos(month, day):  # month index from Nov=0, day 1..31
    return tx + (month + (day - 1) / 30.0) * mw
lots = [("Lot 1 · Conception détaillée", 0, 3, 1, 12, 0), ("Lot 2 · Paramétrage et intégrations", 2, 5, 3, 13, 1),
        ("Lot 3 · Reprise et tests", 3, 16, 4, 13, 2), ("Lot 4 · Formation et pilote", 4, 16, 4, 27, 3), ("Phase 2 · Onboarding", 6, 1, 6, 30, 4)]
for i, (name, m1, d1, m2, d2, ci) in enumerate(lots):
    x1 = mpos(m1, d1); x2 = mpos(m2, d2); y = 2.45 + i * 0.44
    bw = max(x2 - x1, 0.35)
    if bw >= 1.9 or x1 + bw + 2.0 > 9.6:
        box(s, x1, y, bw, 0.36, fill_theme=ACC[ci], text=[(name, 8 if bw < 1.9 else 8.5, True)])
    else:
        box(s, x1, y, bw, 0.36, fill_theme=ACC[ci])
        label(s, x1 + bw + 0.08, y + 0.04, 2.6, 0.3, name, size=8.5, bold=True, color=NAVY)
# milestones
ms = [("Démarrage 3 nov.", 0, 3), ("Fin conception 12 déc.", 1, 12), ("Bascule Groupe 1er avr.", 5, 1)]
for name, m, d in ms:
    x = mpos(m, d)
    line = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x), Inches(ty + 0.3), Inches(x), Inches(4.7))
    line.line.color.rgb = GREY; line.line.width = Pt(0.75); line.line.dash_style = 4
    box(s, x - 0.13, 4.62, 0.26, 0.26, MSO_SHAPE.DIAMOND, fill_theme=ACC[2] if "Bascule" in name else ACC[0])
    label(s, x - 0.9, 4.9, 1.8, 0.28, name, size=8, bold=("Bascule" in name), color=NAVY, align=PP_ALIGN.CENTER)
notes(s, "Quatre lots entre novembre et mars, bascule le 1er avril avec deux mois de marge avant la fin de l'ATS.")

# ---------------------------------------------------------------- 11. Points ouverts (table)
table_slide("Points ouverts", ["Question", "Option envisagée", "Décideur", "Date"], [
    ["Outil de signature électronique", "DocuSign ou Yousign", "Julien Petit, DSI", "14 nov. 2026"],
    ["Publication auto sur les jobboards payants", "Règles par famille de métier et par pays", "Marc Lemaire", "20 nov. 2026"],
    ["Candidatures spontanées et durée du vivier", "Vivier par famille de métier, 24 mois", "Claire Fontaine", "27 nov. 2026"],
    ["Périmètre de l'Onboarding, phase 2", "Cadrage dédié", "Comité de pilotage", "Janvier 2027"],
    ["Recrutements confidentiels de dirigeants", "Espace restreint dans l'outil", "Claire Fontaine", "À planifier"]], [3.0, 2.9, 1.8, 1.17])

# ---------------------------------------------------------------- 12. Prochaines étapes (table + statut)
table_slide("Prochaines étapes", ["Action", "Responsable", "Date", "Statut"], [
    ["Maquette des workflows de validation", "Thomas Garnier, HR Path", "6 nov. 2026", "En cours"],
    ["Validation du modèle de poste unique", "Claire Fontaine, DRH", "13 nov. 2026", "Planifié"],
    ["Décision sur la signature électronique", "Julien Petit, DSI", "14 nov. 2026", "À décider"],
    ["Atelier intégration Employee Central", "Karim Benali, avec la DSI", "20 nov. 2026", "Planifié"],
    ["Règles de publication jobboards", "Marc Lemaire", "20 nov. 2026", "À décider"],
    ["Atelier Espagne", "Ana Ruiz, Léa Morel", "25 nov. 2026", "Planifié"],
    ["Plan de nettoyage des données candidats", "Marc Lemaire, référents sites", "28 nov. 2026", "Planifié"]], [3.3, 2.5, 1.45, 1.62], status_col=3)

# ---------------------------------------------------------------- 13. Merci
s = p.slides.add_slide(LAY(61))
set_text(ph(s, 0), "Merci. Prochain rendez-vous le 6 novembre")
for ni, di, n, d in [(11, 12, "Karim Benali", "Chef de projet HR Path"), (13, 14, "Thomas Garnier", "Consultant Recruiting"), (15, 16, "Léa Morel", "Consultante Recruiting, Espagne")]:
    set_text(ph(s, ni), n); set_text(ph(s, di), d)
notes(s, "Conclure sur la maquette des workflows du 6 novembre et le nom du champion côté Groupe Delmas.")


# remove empty placeholders so no prompt text remains in edit mode
for sl in p.slides:
    for shp in list(sl.placeholders):
        if shp.placeholder_format.type not in (None,) and not shp.has_text_frame:
            continue
        if shp.has_text_frame and shp.text_frame.text.strip() == "":
            shp._element.getparent().remove(shp._element)
p.save(sys.argv[2])
print("saved", len(p.slides._sldIdLst))
