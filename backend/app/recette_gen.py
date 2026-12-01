"""Test book (cahier de recette) generation.

Reading the workbook, classifying each parameter and computing every date / amount are done by code.
The AI only writes the wording (objective, preconditions, steps, expected result, priority, comment)
around the data the code hands it, so it can never invent a date or an amount.
"""
from __future__ import annotations

import calendar
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta

from app import xlsx_io

MAX_PARAMS = 150

# One fictitious data set, reused in every test case (same identifiers everywhere).
DATASET = "Salarié : Camille Durand (matricule 10001), CDI, entité HR Path Démo, manager Julien Moreau (matricule 10002)"

H_ALIASES = {
    "code": ["code", "codeparametre", "id", "reference", "ref", "rubrique", "codeobjet"],
    "param": ["parametre", "libelle", "designation", "nom", "intitule", "regle", "champ", "parametrage", "fonctionnalite", "objet"],
    "valeur": ["valeur", "valeurparametree", "valeurconfiguree", "value", "seuil", "configuration", "reglage", "valeurcible"],
    "unite": ["unite", "unit", "uom", "unites"],
    "commentaire": ["commentaire", "commentaires", "remarque", "remarques", "description", "observation", "observations", "note", "notes", "precision"],
}


def norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", s)


@dataclass
class Param:
    module: str
    parametre: str
    valeur: str
    unite: str
    commentaire: str


def _fmt_cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else f"{v:g}".replace(".", ",")
    return str(v).strip()


def parse_sheets(data: bytes) -> tuple[list[Param], list[str]]:
    """Every worksheet is a module. Returns (parameters, notes about what was skipped)."""
    notes: list[str] = []
    params: list[Param] = []
    for name, rows in xlsx_io.read_workbook(data):
        best, best_score, cols = None, 0, {}
        for i, row in enumerate(rows[:20]):
            found: dict[str, int] = {}
            for j, h in enumerate(row):
                if h is None or isinstance(h, float):
                    continue
                n = norm(h)
                for key, names in H_ALIASES.items():
                    if n in names and key not in found:
                        found[key] = j
                        break
            score = len(found) + (2 if ("param" in found or "code" in found) and "valeur" in found else 0)
            if score > best_score and ("param" in found or "code" in found):
                best, best_score, cols = i, score, found
        if best is None:
            notes.append(f"Onglet « {name} » ignoré : en-tête introuvable.")
            continue
        count = 0
        for row in rows[best + 1:]:
            def get(k):
                j = cols.get(k)
                return _fmt_cell(row[j]) if j is not None and j < len(row) else ""
            label, code = get("param"), get("code")
            if label and code and norm(label) != norm(code):
                label = f"{label} ({code})"
            label = label or code
            if not label:
                continue
            valeur = get("valeur")
            if "valeur" not in cols:      # fall back to the cell right after the label
                j = max(cols.get("param", -1), cols.get("code", -1)) + 1
                valeur = _fmt_cell(row[j]) if j < len(row) else ""
            params.append(Param(name, label, valeur, get("unite"), get("commentaire")))
            count += 1
        if count == 0:
            notes.append(f"Onglet « {name} » : aucun paramètre trouvé sous l'en-tête.")
    if not params:
        raise xlsx_io.XlsxError("Aucun paramètre n'a pu être lu dans ce classeur (en-têtes « Paramètre » / « Valeur » introuvables).")
    if len(params) > MAX_PARAMS:
        notes.append(f"Classeur volumineux : seuls les {MAX_PARAMS} premiers paramètres sur {len(params)} sont traités.")
        params = params[:MAX_PARAMS]
    return params, notes


# ── Classification and computed data ────────────────────────────────────────

BOOL = {"oui", "non", "true", "false", "vrai", "faux", "actif", "inactif", "active", "inactive", "activee", "desactivee", "desactive", "x"}
POS = {"oui", "true", "vrai", "actif", "active", "activee", "x"}
TIME_UNITS = {"jour", "jours", "j", "joursouvres", "joursouvrables", "joursca", "joursocalendaires", "joursocalendaire", "mois", "semaine", "semaines", "an", "ans", "annee", "annees"}
DATE_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
NUM_RE = re.compile(r"-?\d+(?:[  ]\d{3})*(?:[.,]\d+)?")


def _number(txt: str) -> float | None:
    m = NUM_RE.search(txt or "")
    if not m:
        return None
    try:
        return float(m.group(0).replace(" ", "").replace(" ", "").replace(",", "."))
    except ValueError:
        return None


def fmt_num(x: float) -> str:
    s = f"{x:,.2f}".rstrip("0").rstrip(".") if not float(x).is_integer() else f"{int(x):,}"
    return s.replace(",", " ").replace(".", ",")


def fr(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def add_business_days(d: date, n: int) -> date:
    while n > 0:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def classify(p: Param) -> tuple[str, float | None, str, str]:
    """(kind, number, normalised unit, unit to display) with kind in bool / date / delai / seuil / texte."""
    v = norm(p.valeur)
    if v in BOOL:
        return "bool", None, "", ""
    if DATE_RE.match(p.valeur.strip()):
        return "date", None, "", ""
    n = _number(p.valeur)
    if n is None:
        return "texte", None, "", ""
    shown = (p.unite or NUM_RE.sub("", p.valeur, count=1)).strip()
    unit = norm(shown) or ("pct" if "%" in shown else "eur" if "€" in shown else "")
    label = norm(p.parametre)
    is_limit = re.search(r"seuil|solde|plafond|plancher|maximum|minimum|limite|taux|montant", label)
    time_unit = unit in TIME_UNITS or unit.startswith("jour")
    if n > 0 and float(n).is_integer() and not is_limit and (time_unit or (not unit and re.search(r"delai|preavis|echeance|anciennete", label))):
        return "delai", n, unit or "jours", shown or "jours"
    return "seuil", n, unit, shown


@dataclass
class Case:
    key: str
    param: Param
    variant: str          # what the case exercises (for the AI)
    donnees: str          # test data, computed by code
    attendu: str          # expected-behaviour hint, computed by code
    ambiguity: str | None = None
    priorite: str = "Moyenne"


BOUND_WORDS = re.compile(r"strictement|inclus|inferieur ou egal|superieur ou egal|minimum|maximum|au moins|au plus|a partir de|jusqu|plafond|plancher", re.I)


def build_cases(params: list[Param], today: date) -> list[Case]:
    cases: list[Case] = []

    def add(p: Param, variant: str, donnees: str, attendu: str, amb: str | None = None, prio: str = "Moyenne"):
        cases.append(Case(f"C{len(cases) + 1}", p, variant, f"{DATASET} ; {donnees}", attendu, amb, prio))

    for p in params:
        kind, n, unit, u = classify(p)
        label_ctx = f"{p.parametre} {p.commentaire}"
        if kind == "bool":
            positive = norm(p.valeur) in POS
            on, off = ("Oui", "Non") if norm(p.valeur) in {"oui", "non"} else ("Activé", "Désactivé")
            add(p, "cas positif : l'option est active", f"Option « {p.parametre} » = {on}",
                "Le comportement lié à l'option s'applique" + (" (valeur paramétrée)" if positive else " (valeur inverse de la paramétrée)"), prio="Haute")
            add(p, "cas négatif : l'option est inactive", f"Option « {p.parametre} » = {off}",
                "Le comportement lié à l'option ne s'applique pas" + ("" if positive else " (valeur paramétrée)"))
        elif kind == "date":
            m = DATE_RE.match(p.valeur.strip())
            d0 = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))  # type: ignore[union-attr]
            add(p, "veille de la date paramétrée", f"Date de test : {fr(d0 - timedelta(days=1))} (date paramétrée : {fr(d0)})",
                "La règle n'est pas encore applicable", prio="Haute")
            add(p, "jour de la date paramétrée", f"Date de test : {fr(d0)} (date paramétrée : {fr(d0)})",
                "La règle est applicable à cette date", prio="Haute")
        elif kind == "delai":
            q = int(n) if float(n).is_integer() else 0  # type: ignore[arg-type]
            business = "ouvr" in unit
            if unit in {"mois"}:
                due = add_months(today, q)
            elif unit.startswith("semaine"):
                due = today + timedelta(days=7 * q)
            elif unit.startswith("an"):
                due = add_months(today, 12 * q)
            elif business:
                due = add_business_days(today, q)
            else:
                due = today + timedelta(days=q)
            amb = None
            if unit in {"jour", "jours", "j"} and not re.search(r"ouvr|calendaire", norm(label_ctx)):
                amb = "Jours ouvrés ou calendaires non précisés : hypothèse jours calendaires, à confirmer avec le client."
            base = f"Date de l'événement déclencheur : {fr(today)} ; délai paramétré : {fmt_num(n)} {u or unit}"  # type: ignore[arg-type]
            add(p, "veille de l'échéance", f"{base} ; date de test : {fr(due - timedelta(days=1))} (échéance : {fr(due)})",
                "L'échéance n'est pas atteinte : aucune action déclenchée", amb, "Haute")
            add(p, "jour de l'échéance", f"{base} ; date de test : {fr(due)} (échéance : {fr(due)})",
                "L'échéance est atteinte : l'action liée au délai se déclenche", amb, "Haute")
        elif kind == "seuil":
            step = 1.0 if float(n).is_integer() else 0.01  # type: ignore[arg-type]
            unit_txt = f" {u}" if u else ""
            low, high = n - step, n + step  # type: ignore[operator]
            amb = None if BOUND_WORDS.search(label_ctx) else "Borne non précisée (inclusive ou exclusive) : cas exact ajouté, comportement à confirmer."
            add(p, "juste en dessous du seuil", f"Valeur testée : {fmt_num(low)}{unit_txt} (seuil : {fmt_num(n)}{unit_txt})",  # type: ignore[arg-type]
                "Le comportement côté « sous le seuil » s'applique", amb, "Haute")
            add(p, "juste au-dessus du seuil", f"Valeur testée : {fmt_num(high)}{unit_txt} (seuil : {fmt_num(n)}{unit_txt})",  # type: ignore[arg-type]
                "Le comportement côté « au-dessus du seuil » s'applique", amb, "Haute")
            if amb:
                add(p, "valeur exacte du seuil", f"Valeur testée : {fmt_num(n)}{unit_txt} (seuil : {fmt_num(n)}{unit_txt})",  # type: ignore[arg-type]
                    "À confirmer : borne inclusive ou exclusive", amb, "Moyenne")
        else:
            add(p, "valeur paramétrée appliquée", f"Valeur paramétrée : {p.valeur or '(vide)'}{(' ' + u) if u else ''}",
                "Le paramètre est pris en compte avec la valeur paramétrée",
                None if p.valeur else "Valeur absente dans le classeur : à compléter.")
    return cases


# ── Wording by the AI ──────────────────────────────────────────────────────

def batch_prompt(batch: list[Case], precisions: str) -> str:
    import json
    items = [{
        "key": c.key, "module": c.param.module, "parametre": c.param.parametre, "valeur_parametree": c.param.valeur,
        "unite": c.param.unite, "commentaire_source": c.param.commentaire, "scenario": c.variant,
        "donnees_de_test": c.donnees, "resultat_attendu_indice": c.attendu, "ambiguite": c.ambiguity,
    } for c in batch]
    return (
        "Tu es consultant SIRH expert en recette de paramétrage. Pour chaque cas ci-dessous, rédige le test en français.\n"
        + (f"Précisions du consultant (éditeur, périmètre, priorités) : {precisions}\n" if precisions else "")
        + "RÈGLES STRICTES : n'invente AUCUNE date, aucun montant, aucun identifiant : reprends exactement ceux de « donnees_de_test » "
        "et utilise le même salarié partout. Écris des étapes courtes, actionnables, à l'impératif.\n"
        'Réponds UNIQUEMENT par un tableau JSON, un élément par cas : [{"key": "...", "objectif": "...", "preconditions": "...", '
        '"etapes": ["étape 1", "étape 2", "..."], "resultat_attendu": "...", "priorite": "Haute|Moyenne|Basse", "commentaire": "..."}].\n'
        "« commentaire » : vide, sauf pour signaler une règle ambiguë (reprends « ambiguite » en la précisant si utile).\n\n"
        f"{json.dumps(items, ensure_ascii=False)}"
    )


def fallback(c: Case) -> dict:
    return {
        "objectif": f"Vérifier le paramètre « {c.param.parametre} » : {c.variant}.",
        "preconditions": f"Le paramètre « {c.param.parametre} » est configuré avec la valeur « {c.param.valeur} ». Jeu de données de recette disponible.",
        "etapes": ["Se connecter avec un profil habilité.", "Se placer dans le contexte décrit dans les données de test.", "Exécuter l'opération concernée par le paramètre.", "Relever le résultat."],
        "resultat_attendu": c.attendu + ".",
        "priorite": c.priorite,
        "commentaire": (c.ambiguity or "") + (" " if c.ambiguity else "") + "Rédaction générique (la rédaction par l'IA n'a pas abouti pour ce cas).",
    }


def merge(c: Case, ai: dict | None) -> dict:
    base = fallback(c)
    if not ai:
        return base
    etapes = ai.get("etapes")
    steps = [str(s).strip() for s in etapes if str(s).strip()] if isinstance(etapes, list) else []
    prio = str(ai.get("priorite", "")).strip().capitalize()
    comment = str(ai.get("commentaire") or "").strip()
    if c.ambiguity and not comment:
        comment = c.ambiguity
    return {
        "objectif": str(ai.get("objectif") or "").strip() or base["objectif"],
        "preconditions": str(ai.get("preconditions") or "").strip() or base["preconditions"],
        "etapes": steps or base["etapes"],
        "resultat_attendu": str(ai.get("resultat_attendu") or "").strip() or base["resultat_attendu"],
        "priorite": prio if prio in ("Haute", "Moyenne", "Basse") else c.priorite,
        "commentaire": comment,
    }


HEADERS = ["ID", "Module", "Paramètre", "Valeur paramétrée", "Objectif du test", "Préconditions", "Étapes",
           "Données de test", "Résultat attendu", "Priorité", "Statut", "Commentaire"]
WIDTHS = [10, 20, 28, 18, 38, 34, 46, 44, 38, 12, 12, 38]


PRIORITES = ["Haute", "Moyenne", "Basse"]
STATUTS = ["À tester", "OK", "KO", "Bloqué"]
SHEET = "Cahier de recette"


def counts(cases: list[Case], wording: dict[str, dict]) -> dict:
    modules: dict[str, int] = {}
    prios = {p: 0 for p in PRIORITES}
    for c in cases:
        modules[c.param.module] = modules.get(c.param.module, 0) + 1
        prios[wording[c.key]["priorite"]] += 1
    return {"modules": modules, "priorities": prios}


def _synthese(cases: list[Case], wording: dict[str, dict]) -> dict:
    """« Synthèse » sheet: every figure is a COUNTIF formula over the test book (shown as NB.SI in French Excel)."""
    n = len(cases) + 1                    # last data row of the test book
    rng = lambda col: f"'{SHEET}'!${col}$2:${col}${n}"
    c = counts(cases, wording)
    rows: list[list] = []
    header_rows: list[int] = []

    def block(title: str, col: str, labels: list[str], cached: dict[str, int]):
        header_rows.append(len(rows) + 1)
        rows.append([title, "Nombre de cas"])
        first = len(rows) + 1
        for lab in labels:
            r = len(rows) + 1
            rows.append([lab, (f"COUNTIF({rng(col)},A{r})", cached.get(lab, 0))])
        rows.append(["Total", (f"SUM(B{first}:B{len(rows)})", sum(cached.get(l, 0) for l in labels))])
        rows.append([])

    block("Par module", "B", list(c["modules"]), c["modules"])
    block("Par priorité", "J", PRIORITES, c["priorities"])
    block("Par statut", "K", STATUTS, {"À tester": len(cases)})
    return {"name": "Synthèse", "rows": rows, "widths": [34, 18], "header": False, "body_style": True, "header_rows": header_rows}


def build_workbook(cases: list[Case], wording: dict[str, dict]) -> bytes:
    rows: list[list] = [HEADERS]
    for i, c in enumerate(cases, start=1):
        w = wording[c.key]
        rows.append([
            f"TC-{i:03d}", c.param.module, c.param.parametre,
            (c.param.valeur + (f" {c.param.unite}" if c.param.unite and c.param.unite not in c.param.valeur else "")).strip(),
            w["objectif"], w["preconditions"], "\n".join(f"{n}. {s}" if not re.match(r"^\d+[.)]", s) else s for n, s in enumerate(w["etapes"], 1)),
            c.donnees, w["resultat_attendu"], w["priorite"], "À tester", w["commentaire"],
        ])
    return xlsx_io.write_workbook([
        {"name": SHEET, "rows": rows, "widths": WIDTHS, "header": True, "freeze": True, "filter": True,
         "validations": [(9, PRIORITES), (10, STATUTS)]},
        _synthese(cases, wording),
    ])
