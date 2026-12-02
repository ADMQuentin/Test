"""Pre-closing payroll check: compare this month's payroll journal with last month's.

No third-party spreadsheet library (air-gap friendly): a minimal .xlsx reader built on zipfile + xml.
Alerts come from deterministic rules; the AI only words the likely explanation.
"""
from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from datetime import date, datetime, timedelta
from xml.etree import ElementTree as ET

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"

# Thresholds (kept in one place)
NET_RISE_PCT = 40.0        # net up by at least 40 %
RATE_DELTA_PT = 0.05       # contribution rate change, in points

# Column aliases (normalised: lower case, no accents/spaces)
ALIASES = {
    "matricule": ["matricule", "mat", "id", "idsalarie"],
    "nom": ["nom", "nomsalarie"],
    "prenom": ["prenom"],
    "net": ["net", "netapayer", "netpaye", "netapayerensalaire"],
    "brut": ["brut", "salairebrut"],
    "prime": ["prime", "primes", "montantprime", "primebrute"],
    "type_prime": ["typeprime", "typedeprime", "naturedelaprime", "libelleprime", "natureprime"],
    "sortie": ["datesortie", "sortie", "datedesortie", "datedefincontrat"],
    "taux": ["tauxcotisation", "tauxdecotisation", "tauxcotisations", "taux", "tauxpatronal"],
    "arret": ["joursarret", "joursarretmaladie", "joursdarretmaladie", "arretmaladie", "absencemaladie", "joursdabsencemaladie"],
    "periode": ["periode", "moispaie"],
}


class PayrollError(ValueError):
    pass


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", s)


# ── .xlsx reader ───────────────────────────────────────────────────────────

def _col_index(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref).group(0)  # type: ignore[union-attr]
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def read_xlsx(data: bytes) -> list[list]:
    """Rows of the first worksheet as lists of python values (str / float / None)."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise PayrollError("Ce fichier n'est pas un classeur Excel (.xlsx).") from exc
    names = set(z.namelist())
    shared: list[str] = []
    if "xl/sharedStrings.xml" in names:
        root = ET.fromstring(z.read("xl/sharedStrings.xml"))
        for si in root.findall("m:si", NS):
            shared.append("".join(t.text or "" for t in si.iter("{%s}t" % NS["m"])))
    sheet_path = "xl/worksheets/sheet1.xml"
    if "xl/workbook.xml" in names and "xl/_rels/workbook.xml.rels" in names:
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        first = wb.find("m:sheets/m:sheet", NS)
        if first is not None:
            rid = first.get(REL)
            rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
            for r in rels:
                if r.get("Id") == rid:
                    target = r.get("Target", "").lstrip("/")
                    sheet_path = target if target.startswith("xl/") else f"xl/{target}"
    if sheet_path not in names:
        raise PayrollError("Le classeur ne contient aucune feuille lisible.")
    root = ET.fromstring(z.read(sheet_path))
    rows: list[list] = []
    for row in root.iter("{%s}row" % NS["m"]):
        cells: dict[int, object] = {}
        for c in row.findall("m:c", NS):
            idx = _col_index(c.get("r", "A1"))
            t = c.get("t")
            if t == "inlineStr":
                val: object = "".join(x.text or "" for x in c.iter("{%s}t" % NS["m"]))
            else:
                v = c.find("m:v", NS)
                if v is None or v.text is None:
                    continue
                if t == "s":
                    val = shared[int(v.text)]
                elif t in ("str", "e"):
                    val = v.text
                elif t == "b":
                    val = v.text == "1"
                else:
                    try:
                        val = float(v.text)
                    except ValueError:
                        val = v.text
            cells[idx] = val
        if cells:
            width = max(cells) + 1
            rows.append([cells.get(i) for i in range(width)])
    return rows


# ── Parsing ────────────────────────────────────────────────────────────────

def _num(v) -> float | None:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    s = re.sub(r"[^\d,.\-]", "", str(v).replace(" ", "").replace(" ", ""))
    if s.count(",") == 1 and s.count(".") == 0:
        s = s.replace(",", ".")
    elif s.count(",") >= 1 and s.count(".") >= 1:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _date(v) -> date | None:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if 20000 < v < 80000:   # Excel serial date
            return (datetime(1899, 12, 30) + timedelta(days=float(v))).date()
        return None
    s = str(v).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            continue
    return None


def parse_journal(data: bytes, label: str) -> dict[str, dict]:
    rows = read_xlsx(data)
    if len(rows) < 2:
        raise PayrollError(f"Le journal « {label} » est vide.")
    # header = first row that contains a matricule-like and a net-like column
    header_idx, cols = None, {}
    for i, row in enumerate(rows[:10]):
        found = {}
        for j, h in enumerate(row):
            if h is None:
                continue
            n = _norm(h)
            for key, names in ALIASES.items():
                if n in names and key not in found:
                    found[key] = j
        if "matricule" in found and "net" in found:
            header_idx, cols = i, found
            break
    if header_idx is None:
        raise PayrollError(f"Journal « {label} » : colonnes « Matricule » et « Net à payer » introuvables.")
    out: dict[str, dict] = {}
    for row in rows[header_idx + 1:]:
        def get(key):
            j = cols.get(key)
            return row[j] if j is not None and j < len(row) else None
        mat = get("matricule")
        if mat is None or str(mat).strip() == "":
            continue
        mat = str(int(mat)) if isinstance(mat, float) and mat.is_integer() else str(mat).strip()
        out[mat] = {
            "matricule": mat,
            "nom": str(get("nom") or "").strip(),
            "prenom": str(get("prenom") or "").strip(),
            "net": _num(get("net")),
            "brut": _num(get("brut")),
            "prime": _num(get("prime")) or 0.0,
            "type_prime": _norm(get("type_prime") or ""),
            "sortie": _date(get("sortie")),
            "taux": _num(get("taux")),
            "arret": _num(get("arret")) or 0.0,
            "periode": get("periode"),
        }
    if not out:
        raise PayrollError(f"Le journal « {label} » ne contient aucun salarié.")
    return out


# ── Rules ──────────────────────────────────────────────────────────────────

# Severity of each gap: bloquant (red) = must be fixed before closing, a_verifier (orange) = to check
SEVERITY = {"net_hausse": "a_verifier", "taux_modifie": "a_verifier", "prime_doublee": "bloquant", "sortie_payee": "bloquant"}

TYPES = {
    "net_hausse": "Net en forte hausse",
    "prime_doublee": "Prime versée deux fois",
    "sortie_payee": "Salarié sorti encore payé",
    "taux_modifie": "Taux de cotisation modifié",
}


def _pct(x: float) -> str:
    return f"{x:g} %".replace(".", ",")


def _eur(x: float | None) -> str:
    return "—" if x is None else f"{x:,.2f} €".replace(",", " ").replace(".", ",")


def detect(current: dict[str, dict], previous: dict[str, dict], period_start: date) -> list[dict]:
    alerts: list[dict] = []

    def add(kind: str, cur: dict, detail: str, figures: dict):
        alerts.append({
            "id": f"{kind}-{cur['matricule']}",
            "type": kind,
            "label": TYPES[kind],
            "severity": SEVERITY[kind],
            "matricule": cur["matricule"],
            "salarie": (f"{cur['prenom']} {cur['nom']}").strip() or f"Matricule {cur['matricule']}",
            "detail": detail,
            "figures": figures,
        })

    for mat, cur in current.items():
        prev = previous.get(mat)

        # 1. Exit date before the period but still paid
        if cur["sortie"] and cur["sortie"] < period_start and (cur["net"] or 0) > 0:
            add("sortie_payee", cur,
                f"Sortie le {cur['sortie'].strftime('%d/%m/%Y')}, net de {_eur(cur['net'])} payé sur la période.",
                {"Date de sortie": cur["sortie"].strftime("%d/%m/%Y"), "Net payé": _eur(cur["net"])})

        if not prev:
            continue

        # 2. Net up by 40 % or more
        if prev["net"] and cur["net"] is not None and prev["net"] > 0:
            pct = (cur["net"] - prev["net"]) / prev["net"] * 100
            if pct >= NET_RISE_PCT:
                add("net_hausse", cur,
                    f"Net passé de {_eur(prev['net'])} à {_eur(cur['net'])} (+{pct:.0f} %).",
                    {"Mois précédent": _eur(prev["net"]), "Mois en cours": _eur(cur["net"]), "Écart": f"+{pct:.0f} %"})

        # 3. One-off bonus paid twice, or bonus doubled
        one_off = any(k in (cur["type_prime"] or "") for k in ("exceptionnel", "ponctuel", "unique"))
        if cur["prime"] > 0 and prev["prime"] > 0:
            if one_off and abs(cur["prime"] - prev["prime"]) < 0.01:
                add("prime_doublee", cur,
                    f"Prime ponctuelle de {_eur(cur['prime'])} versée en {period_start.strftime('%m/%Y')} et déjà versée le mois précédent.",
                    {"Prime précédente": _eur(prev["prime"]), "Prime en cours": _eur(cur["prime"])})
            elif cur["prime"] >= 2 * prev["prime"] - 0.01:
                add("prime_doublee", cur,
                    f"Prime de {_eur(prev['prime'])} à {_eur(cur['prime'])}, soit le double ou plus.",
                    {"Prime précédente": _eur(prev["prime"]), "Prime en cours": _eur(cur["prime"])})

        # 4. Contribution rate changed
        if cur["taux"] is not None and prev["taux"] is not None and abs(cur["taux"] - prev["taux"]) >= RATE_DELTA_PT:
            add("taux_modifie", cur,
                f"Taux de cotisation passé de {_pct(prev['taux'])} à {_pct(cur['taux'])}.",
                {"Taux précédent": _pct(prev['taux']), "Taux en cours": _pct(cur['taux'])})
    return alerts


def fallback_explanation(a: dict) -> str:
    return {
        "net_hausse": "Cause probable : régularisation, rappel de salaire ou prime exceptionnelle non récurrente. Vérifier les éléments variables saisis ce mois-ci.",
        "prime_doublee": "Cause probable : prime saisie deux mois de suite, ou import en double du fichier d'éléments variables. Vérifier le paramétrage de la rubrique.",
        "sortie_payee": "Cause probable : date de sortie saisie après la clôture précédente, ou solde de tout compte non traité. Vérifier le dossier de sortie.",
        "taux_modifie": "Cause probable : changement de tranche ou de régime sans décision associée, ou erreur de paramétrage. Vérifier le motif de la modification.",
    }[a["type"]]


def build_prompt(alerts: list[dict]) -> str:
    # No names or matricules leave the platform: alerts are referred to by id only.
    items = [{"id": a["id"], "type": a["label"], "constat": a["detail"]} for a in alerts]
    import json
    return (
        "Tu es un contrôleur de paie expert (France). Pour chaque alerte ci-dessous, issue de la comparaison du journal de paie "
        "du mois avec celui du mois précédent, donne l'explication la plus probable et l'action de vérification à faire, "
        "en une ou deux phrases claires en français, sans inventer de chiffres.\n"
        'Réponds UNIQUEMENT par un tableau JSON : [{"id": "...", "explication": "..."}], un élément par alerte.\n\n'
        f"{json.dumps(items, ensure_ascii=False)}"
    )


def parse_explanations(text: str) -> dict[str, str]:
    import json
    m = re.search(r"\[.*\]", text, re.S)
    if not m:
        return {}
    try:
        arr = json.loads(m.group(0))
    except json.JSONDecodeError:
        return {}
    return {str(x["id"]): str(x["explication"]).strip() for x in arr if isinstance(x, dict) and x.get("id") and x.get("explication")}


# ── Closing summary figures ───────────────────────────────────────────────

def month_end(start: date) -> date:
    nxt = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    return nxt - timedelta(days=1)


def closing_stats(current: dict[str, dict], previous: dict[str, dict], start: date) -> dict:
    end = month_end(start)
    entrees = [m for m in current if m not in previous]
    leaving = [m for m, e in current.items() if e["sortie"] and start <= e["sortie"] <= end]
    gone = [m for m in previous if m not in current]
    sorties = sorted(set(leaving) | set(gone))
    sick = [m for m, e in current.items() if e["arret"] > 0]
    return {
        "effectif_precedent": len(previous),
        "effectif": len(current),
        "entrees": len(entrees),
        "sorties": len(sorties),
        "arrets": len(sick),
        "jours_arret": round(sum(current[m]["arret"] for m in sick), 1),
    }
