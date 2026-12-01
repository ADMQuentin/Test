"""Local sensitivity analysis for « Demander à l'IA »: personal data, payroll data and payroll documents.

Everything here is plain rules running on the server: no model, internal or external, is ever called to analyse a question.
The result decides which model may receive the text (Sensible / Interne -> internal model only, Public -> external allowed)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

LEVELS = ("sensible", "confidentiel", "interne", "public")

# kind: "personal" (red) | "paie" (orange)
LABELS = {
    "nir": "Numéro de sécurité sociale", "iban": "IBAN", "email": "Adresse e-mail", "phone": "Téléphone",
    "naissance": "Date de naissance", "adresse": "Adresse", "matricule": "Matricule", "nom": "Nom de personne",
    "montant": "Montant de rémunération", "salaire": "Donnée de salaire", "absence": "Absence ou arrêt maladie",
    "sanction": "Sanction", "licenciement": "Licenciement",
    "client": "Nom de client", "commercial": "Information commerciale ou projet", "code": "Code source client",
    "doc_bulletin": "Bulletin de paie joint", "doc_journal": "Journal de paie joint", "doc_dsn": "DSN jointe", "doc_arret": "Arrêt de travail joint",
}
CLIENT_TYPES = {"client", "commercial", "code"}
KIND = {k: ("client" if k in CLIENT_TYPES else "paie" if k in ("montant", "salaire", "absence", "sanction", "licenciement") or k.startswith("doc_") else "personal") for k in LABELS}

MONTH = r"(?:janv(?:ier)?\.?|f[ée]vr(?:ier)?\.?|mars|avr(?:il)?\.?|mai|juin|juil(?:let)?\.?|ao[uû]t|sept(?:embre)?\.?|oct(?:obre)?\.?|nov(?:embre)?\.?|d[ée]c(?:embre)?\.?)"
DATE_ANY = r"\d{1,2}(?:er)?\s+" + MONTH + r"\s+\d{2,4}|\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{4}-\d{2}-\d{2}"

CAP = r"[A-ZÉÈÀÂÎÔÛÇ][a-zéèêëàâîïôöûüç'’-]+"
NAME_UP = r"[A-ZÉÈÀÂÎÔÛÇ]{2,}(?:-[A-ZÉÈÀÂÎÔÛÇ]{2,})?"

PATTERNS: list[tuple[str, re.Pattern]] = [
    ("nir", re.compile(r"(?<!\d)[12](?:[ .-]?\d){12}(?:[ .-]?\d{2})?(?!\d)")),
    ("iban", re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,3})?\b")),
    ("email", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("phone", re.compile(r"(?<!\d)(?:\+33|0033|0)[ .]?[1-9](?:[ .-]?\d{2}){4}(?!\d)")),
    ("naissance", re.compile(r"(?:\b(?:ma|sa|votre|leur|la)\s+)?(?:date\s+de\s+naissance|né(?:e)?\s+(?:le|en)|naissance|dob)\s*(?:est|était|:|=)?\s*(?:le\s+)?(?:" + DATE_ANY + r")", re.I)),
    # a full date in plain words that can only be a birth date (plausible birth year), even without a trigger phrase
    ("naissance", re.compile(r"\b(?:le\s+)?\d{1,2}(?:er)?\s+" + MONTH + r"\s+(?:19[3-9]\d|200[0-8])\b", re.I)),
    ("adresse", re.compile(r"\b\d{1,3}\s*(?:bis|ter)?,?\s+(?:rue|avenue|av\.|boulevard|bd|chemin|impasse|allée|place|route|quai)\s+[\wÀ-ÿ'’ -]{3,40}", re.I)),
    ("matricule", re.compile(r"\b(?:matricule|mat\.)\s*:?\s*[A-Z]{0,3}\d{3,}", re.I)),
    # People: after a role / civility word, "Prénom NOM" or "NOM Prénom"
    ("nom", re.compile(r"(?:(?:\b[Ll]e|\b[Ll]a)\s+)?(?:\b(?:salarié(?:e)?|employé(?:e)?|collaborateur|collaboratrice|agent|M\.|Mme|Madame|Monsieur|Mlle)\s+)(" + CAP + r"(?:\s+(?:" + CAP + "|" + NAME_UP + r"))*)")),
    ("nom", re.compile(r"\b" + CAP + r"\s+" + NAME_UP + r"\b")),
    ("nom", re.compile(r"\b" + NAME_UP + r"\s+" + CAP + r"\b")),
]

AMOUNT = re.compile(r"\d[\d  .,]*\s?(?:€|euros?\b|EUR\b)", re.I)
PAY_WORDS = re.compile(r"\b(?:salaire|rémunération|net(?:\s+à\s+payer)?|brut|prime|indemnité|treizième\s+mois|acompte|avantage\s+en\s+nature)\b", re.I)
NOMINATIVE_ONLY = [
    ("absence", re.compile(r"\b(?:arrêt\s+(?:maladie|de\s+travail)|motif\s+d['’]absence|congé\s+maladie|accident\s+du\s+travail)\b", re.I)),
    ("sanction", re.compile(r"\b(?:sanction|avertissement|mise\s+à\s+pied|blâme)\b", re.I)),
    ("licenciement", re.compile(r"\b(?:licenci\w+|rupture\s+conventionnelle|démission)\b", re.I)),
]
# Words that look like names but are not (sentence starts, products, places): never reported as a person
NOT_NAMES = {"hr path", "employee central", "success factors", "successfactors", "understand ai", "understand tech", "code du travail", "sécurité sociale", "time off", "time sheet", "time management", "employee profile", "sap successfactors"}

CLIENT_NAME = re.compile(r"\b(?:Groupe|Société|Entreprise|Cabinet|Banque|Assurance|Mutuelle|Laboratoires?)\s+" + CAP + r"(?:\s+" + CAP + r")?")
COMMERCIAL = re.compile(r"\b(?:budget|prix|tarifs?|devis|contrat|retards?|litige|pénalités?|facturation|marge|chiffre\s+d['’]affaires|organisation\s+interne|réorganisation|plan\s+social)\b|\d[\d  .,]*\s?[kKM]\s?€", re.I)
CODE = re.compile(r"```|\bSELECT\b[\s\S]{0,200}\bFROM\b|\bdef\s+\w+\(|\bfunction\s+\w*\(|\bclass\s+\w+\s*[:{]|;\s*\n.*;\s*\n|\bcode\s+source\b", re.I)
ID_CODE = re.compile(r"(?<![\w-])[A-Z]{1,3}-\d{2,6}(?![\w-])")

INTERNAL = re.compile(r"HR\s?Path|\b(?:notre|nos)\s+(?:méthode|offre|client|projet|équipe|process|processus|consultant)s?\b|\bméthode\s+projet\b|\ben\s+interne\b|\bconfidentiel\b", re.I)

DOC_PATTERNS = {
    "doc_bulletin": re.compile(r"bulletin\s+de\s+(?:paie|salaire)|net\s+à\s+payer|salaire\s+brut|cotisations\s+salariales", re.I),
    "doc_journal": re.compile(r"journal\s+de\s+paie|livre\s+de\s+paie", re.I),
    "doc_dsn": re.compile(r"S21\.G00|déclaration\s+sociale\s+nominative|\bDSN\b", re.I),
    "doc_arret": re.compile(r"avis\s+d['’]arrêt|arrêt\s+de\s+travail|arrêt\s+maladie|cerfa\s*10170|certificat\s+médical", re.I),
}


@dataclass
class Span:
    start: int
    end: int
    type: str

    @property
    def kind(self) -> str:
        return KIND[self.type]


@dataclass
class Analysis:
    level: str
    types: list[str] = field(default_factory=list)     # detected types (never the values)
    spans: list[Span] = field(default_factory=list)    # in the question text
    docs: list[str] = field(default_factory=list)
    has_secret: bool = False                           # NIR or IBAN present: never leaves for an external model
    internal_marker: bool = False

    def to_json(self) -> dict:
        return {
            "level": self.level, "types": self.types, "labels": [LABELS[t] for t in self.types],
            "docs": self.docs, "has_secret": self.has_secret,
            "spans": [{"start": s.start, "end": s.end, "type": s.type, "kind": s.kind, "label": LABELS[s.type]} for s in self.spans],
        }


def _digits_only(s: str) -> str:
    return re.sub(r"\D", "", s)


def detect(text: str) -> list[Span]:
    """Detected spans in `text`, sorted, without overlaps (the first, most specific pattern wins)."""
    found: list[Span] = []
    taken: list[tuple[int, int]] = []

    def free(a: int, b: int) -> bool:
        return all(b <= x or a >= y for x, y in taken)

    for typ, rx in PATTERNS:
        for m in rx.finditer(text):
            a, b = (m.start(1), m.end(1)) if (typ == "nom" and m.lastindex) else (m.start(), m.end())
            frag = text[a:b]
            if typ == "nir" and len(_digits_only(frag)) not in (13, 15):
                continue
            if typ == "nom" and (any(n in frag.lower() for n in NOT_NAMES) or re.search(r"\b(?:IBAN|NIR|DSN|RH|SIRH|TVA|CDI|CDD|URSSAF|BOSS|SMIC|IDCC)\b", frag)):
                continue
            if free(a, b):
                found.append(Span(a, b, typ)); taken.append((a, b))

    # Extract of an employee file (id code or birth date): the people in it are personal data too
    if ID_CODE.search(text) or any(f.type == "naissance" for f in found):
        for m in ID_CODE.finditer(text):
            if free(m.start(), m.end()):
                found.append(Span(m.start(), m.end(), "matricule")); taken.append((m.start(), m.end()))
        for m in re.finditer(r"\b" + CAP + r"\s+" + CAP + r"\b", text):
            frag = m.group(0)
            if not any(n in frag.lower() for n in NOT_NAMES) and free(m.start(), m.end()):
                found.append(Span(m.start(), m.end(), "nom")); taken.append((m.start(), m.end()))

    has_amount = bool(AMOUNT.search(text))
    if has_amount:
        for m in AMOUNT.finditer(text):
            if free(m.start(), m.end()):
                found.append(Span(m.start(), m.end(), "montant")); taken.append((m.start(), m.end()))
        for m in PAY_WORDS.finditer(text):
            if free(m.start(), m.end()):
                found.append(Span(m.start(), m.end(), "salaire")); taken.append((m.start(), m.end()))
    if any(s.kind == "personal" for s in found) or has_amount:
        for typ, rx in NOMINATIVE_ONLY:
            for m in rx.finditer(text):
                if free(m.start(), m.end()):
                    found.append(Span(m.start(), m.end(), typ)); taken.append((m.start(), m.end()))
    # Client confidentiality: a client name together with commercial / project information, or a client's source code
    cname = [m for m in CLIENT_NAME.finditer(text) if "hr path" not in m.group(0).lower() and free(m.start(), m.end())]
    commercial = [m for m in COMMERCIAL.finditer(text)]
    if cname and commercial:
        for m in cname:
            found.append(Span(m.start(), m.end(), "client")); taken.append((m.start(), m.end()))
        for m in commercial:
            if free(m.start(), m.end()):
                found.append(Span(m.start(), m.end(), "commercial")); taken.append((m.start(), m.end()))
    return sorted(found, key=lambda s: s.start)


def doc_types(name: str, text: str) -> list[str]:
    hay = f"{name}\n{text[:6000]}"
    return [k for k, rx in DOC_PATTERNS.items() if rx.search(hay)]


def analyze(message: str, history: list[str] | None = None, attachments: list[tuple[str, str]] | None = None) -> Analysis:
    """Classify the question (and the conversation and documents that travel with it).

    The spans only refer to `message`; the level also looks at earlier user messages and attached documents,
    so a conversation that once held personal data stays on the internal model."""
    spans = detect(message)
    types = {s.type for s in spans}
    secret = any(t in ("nir", "iban") for t in types)
    for h in history or []:
        for s in detect(h):
            types.add(s.type)
            secret = secret or s.type in ("nir", "iban")
    docs: list[str] = []
    for name, text in attachments or []:
        for d in doc_types(name, text):
            if d not in docs:
                docs.append(d)
        for s in detect(text):
            types.add(s.type)
            secret = secret or s.type in ("nir", "iban")
    types |= set(docs)
    internal = bool(INTERNAL.search(message))
    # client source code: code in the conversation that talks about a client
    if CODE.search(message) and re.search(r"\bclients?\b|\bGroupe\s+[A-Z]|\bSociété\s+[A-Z]", message):
        types.add("code")
    if types - CLIENT_TYPES:
        level = "sensible"
    elif types & CLIENT_TYPES:
        level = "confidentiel"
    elif internal:
        level = "interne"
    else:
        level = "public"
    order = list(LABELS)
    return Analysis(level=level, types=sorted(types, key=order.index), spans=spans, docs=docs, has_secret=secret, internal_marker=internal)


def contains_secret(text: str) -> bool:
    """True when the text holds a NIR or an IBAN (last line of defence before any external call)."""
    return any(s.type in ("nir", "iban") for s in detect(text))


def reason(a: Analysis, model_label: str, internal: bool, overridden_model: str | None = None) -> str:
    if a.level == "sensible":
        names = []
        for t in a.types:
            lab = LABELS[t]
            lab = lab if lab.split()[0] in ("IBAN", "DSN") else lab[:1].lower() + lab[1:]
            if lab not in names:
                names.append(lab)
        names = names[:3]
        what = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " et " + names[-1]
        txt = f"{what[:1].upper()}{what[1:]} détecté{'s' if len(names) > 1 else ''} : traitement sur le modèle interne uniquement."
    elif a.level == "confidentiel":
        txt = "Information confidentielle client détectée (nom de client associé à une information commerciale, de projet ou de code) : traitement sur le modèle interne uniquement."
    elif a.level == "interne":
        txt = "Contenu propre à HR Path sans donnée personnelle : modèle interne par défaut."
    else:
        txt = "Question générale sans donnée personnelle ni information interne : modèle externe autorisé."
    if overridden_model:
        txt += f" Le modèle demandé ({overridden_model}) n'a pas été utilisé."
    return txt
