"""Plan JSON of a presentation: what the model writes and what the renderer will draw.

The model only produces content (titles, bullets, figures). It never describes a layout: each `type` maps to a fixed layout of the
HR Path template. Density limits are part of the schema, so a plan that exceeds them is rejected and sent back to the model once."""
from __future__ import annotations

import json
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator

# ── Limits (HR_Path_template_layout_map.json › densite, plus the structural limits of each slide type) ──
TITLE_MAX = 48            # asked of the model and enforced by the renderer
TITLE_HARD = 60           # the schema tolerates a little more: the renderer cuts it
BULLETS_MAX = 7
BULLET_CHARS = 140
TABLE_ROWS_MAX = 8
BOXES_MAX = 8
STEPS_MAX = 8
SYSTEMS_MAX = 6
RISKS_MAX = 5
WORK_PACKAGES_MAX = 6
KPI_MAX = 4
PEOPLE_MAX = 8
CONTACTS_MAX = 3
SLIDES_MAX = 30

SHORT = 80          # labels, names, legends
TEXT = 200          # free sentence (message, box text, action)
NOTES = 600         # presenter notes: sentences to say aloud

Level = Literal["faible", "moyen", "eleve"]
Direction = Literal["entrant", "sortant", "bidirectionnel"]


class _Slide(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    titre: str = Field(max_length=TITLE_HARD)
    notes: str = Field(default="", max_length=NOTES, description="Notes du présentateur, rédigées comme des phrases à dire.")


def _bullets(v: list[str]) -> list[str]:
    for b in v:
        if len(b) > BULLET_CHARS:
            raise ValueError(f"une puce dépasse {BULLET_CHARS} caractères ({len(b)}) : « {b[:40]}… »")
    return v


class Kpi(BaseModel):
    model_config = ConfigDict(extra="forbid")
    valeur: str = Field(max_length=20)
    legende: str = Field(max_length=SHORT)


class Person(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nom: str = Field(max_length=SHORT)
    fonction: str = Field(default="", max_length=SHORT)
    role: str = Field(default="à compléter", max_length=SHORT)


class Box(BaseModel):
    model_config = ConfigDict(extra="forbid")
    titre: str = Field(max_length=SHORT)
    texte: str = Field(default="", max_length=TEXT)


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")
    libelle: str = Field(max_length=SHORT)
    validation: bool = Field(default=False, description="Étape qui demande une validation (client ou comité).")
    detail: str = Field(default="", max_length=SHORT, description="Précision courte affichée sous l'étape.")


class System(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nom: str = Field(max_length=SHORT)
    sens: Direction
    frequence: str = Field(default="à compléter", max_length=SHORT)


class Risk(BaseModel):
    model_config = ConfigDict(extra="forbid")
    libelle: str = Field(max_length=SHORT)
    impact: Level
    probabilite: Level
    action: str = Field(default="à compléter", max_length=TEXT)


class WorkPackage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    libelle: str = Field(max_length=SHORT)
    debut: str = Field(max_length=20, description="Date ou mois de début, ex. 2026-03 ou 15/03/2026.")
    fin: str = Field(default="", max_length=20, description="Date ou mois de fin ; vide si le document ne donne qu'un début (« à partir de mai 2027 »).")


class Milestone(BaseModel):
    model_config = ConfigDict(extra="forbid")
    libelle: str = Field(max_length=SHORT)
    date: str = Field(max_length=20)
    bascule: bool = Field(default=False, description="Jalon de bascule (mise en production).")


class Column(BaseModel):
    model_config = ConfigDict(extra="forbid")
    titre: str = Field(max_length=SHORT)
    puces: list[str] = Field(max_length=BULLETS_MAX)

    _chars = field_validator("puces")(_bullets)


class Contact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nom: str = Field(max_length=SHORT)
    role: str = Field(default="à compléter", max_length=SHORT)
    email: str = Field(default="", max_length=SHORT)


# ── The twelve slide types ──

class Couverture(_Slide):
    type: Literal["couverture"]
    sous_titre: str = Field(default="", max_length=TEXT)


class Synthese(_Slide):
    type: Literal["synthese"]
    chiffres_cles: list[Kpi] = Field(max_length=KPI_MAX)
    message: str = Field(default="", max_length=TEXT)
    sous_message: str = Field(default="", max_length=TEXT)


class DeuxColonnes(_Slide):
    type: Literal["deux_colonnes"]
    colonnes: list[Column] = Field(min_length=2, max_length=2)


class Participants(_Slide):
    type: Literal["participants"]
    personnes: list[Person] = Field(max_length=PEOPLE_MAX)


class TroisBoites(_Slide):
    type: Literal["trois_boites"]
    sous_titre: str = Field(default="", max_length=TEXT)
    boites: list[Box] = Field(min_length=3, max_length=3)


class Processus(_Slide):
    type: Literal["processus"]
    etapes: list[Step] = Field(min_length=1, max_length=STEPS_MAX)
    constat: str = Field(default="", max_length=TEXT, description="Situation actuelle (encadré en bas de la slide).")


class HuitBoites(_Slide):
    type: Literal["huit_boites"]
    sous_titre: str = Field(default="", max_length=TEXT)
    boites: list[Box] = Field(min_length=1, max_length=BOXES_MAX)


class Integrations(_Slide):
    type: Literal["integrations"]
    hub: str = Field(default="Système central", max_length=SHORT)
    hub_module: str = Field(default="", max_length=SHORT)
    systemes: list[System] = Field(min_length=1, max_length=SYSTEMS_MAX)


class Risques(_Slide):
    type: Literal["risques"]
    risques: list[Risk] = Field(min_length=1, max_length=RISKS_MAX)


class Planning(_Slide):
    type: Literal["planning"]
    lots: list[WorkPackage] = Field(min_length=1, max_length=WORK_PACKAGES_MAX)
    jalons: list[Milestone] = Field(default_factory=list, max_length=WORK_PACKAGES_MAX)


class Tableau(_Slide):
    type: Literal["tableau"]
    entetes: list[str] = Field(min_length=2, max_length=6)
    lignes: list[list[str]] = Field(min_length=1, max_length=TABLE_ROWS_MAX)
    statuts: list[str] = Field(default_factory=list, description="Optionnel. Un statut par ligne, SEULEMENT si le document en donne un explicitement (ex. Fait, En cours, À faire) ; sinon liste vide.")

    @field_validator("lignes")
    @classmethod
    def _widths(cls, rows: list[list[str]], info):
        n = len(info.data.get("entetes", []))
        for r in rows:
            if n and len(r) != n:
                raise ValueError(f"une ligne du tableau a {len(r)} cellules pour {n} en-têtes")
        return rows


class Merci(_Slide):
    type: Literal["merci"]
    contacts: list[Contact] = Field(default_factory=list, max_length=CONTACTS_MAX)


Slide = Annotated[
    Union[Couverture, Synthese, DeuxColonnes, Participants, TroisBoites, Processus, HuitBoites, Integrations, Risques, Planning, Tableau, Merci],
    Field(discriminator="type"),
]
SLIDE_TYPES = ["couverture", "synthese", "deux_colonnes", "participants", "trois_boites", "processus", "huit_boites",
               "integrations", "risques", "planning", "tableau", "merci"]


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    client: str = Field(max_length=SHORT, description="Nom du client, pour le nom du fichier.")
    date: str = Field(default="", max_length=20, description="Date de l'atelier, ex. 2026-10-25.")
    slides: list[Slide] = Field(min_length=1, max_length=SLIDES_MAX)


def item_count(s: BaseModel) -> int:
    """Number of items on a slide (for the plan list shown to the user)."""
    for field in ("chiffres_cles", "colonnes", "personnes", "boites", "etapes", "systemes", "risques", "lots", "lignes", "contacts"):
        if hasattr(s, field):
            return len(getattr(s, field))
    return 0


def json_schema() -> str:
    """The schema given to the model (compact JSON)."""
    return json.dumps(Plan.model_json_schema(), ensure_ascii=False, separators=(",", ":"))


def describe() -> str:
    """The plan format as a short field list plus one example (clearer for the model than the raw JSON Schema, whose keywords it tends to copy)."""
    return f"""Format du plan : {{"client": "...", "date": "AAAA-MM-JJ ou vide", "slides": [ ...slides... ]}}
Chaque slide a toujours : "type", "titre" (max {TITLE_MAX} car.), "notes" (phrases à dire à l'oral). Champs propres à chaque type :
- couverture : "sous_titre" (60 car. max)
- synthese : "chiffres_cles": [{{"valeur": "24", "legende": "..."}}] (1 à {KPI_MAX}), "message", "sous_message"
- deux_colonnes : "colonnes": [{{"titre": "...", "puces": ["..."]}}, {{"titre": "...", "puces": ["..."]}}] (exactement 2 colonnes, max {BULLETS_MAX} puces de {BULLET_CHARS} car.)
- participants : "personnes": [{{"nom": "...", "fonction": "...", "role": "rôle dans le projet"}}] (max {PEOPLE_MAX})
- trois_boites : "sous_titre", "boites": [{{"titre": "...", "texte": "..."}}] (exactement 3)
- processus : "etapes": [{{"libelle": "... (26 car. max)", "validation": true|false, "detail": "précision courte (40 car. max)"}}] (1 à {STEPS_MAX}), "constat" (situation actuelle, facultatif)
- huit_boites : "sous_titre", "boites": [{{"titre": "...", "texte": "..."}}] (1 à {BOXES_MAX})
- integrations : "hub": "système central", "hub_module": "module", "systemes": [{{"nom": "...", "sens": "entrant"|"sortant"|"bidirectionnel", "frequence": "..."}}] (1 à {SYSTEMS_MAX})
- risques : "risques": [{{"libelle": "...", "impact": "faible"|"moyen"|"eleve", "probabilite": "faible"|"moyen"|"eleve", "action": "..."}}] (1 à {RISKS_MAX})
- planning : "lots": [{{"libelle": "...", "debut": "2026-11", "fin": "2027-01"}}] (1 à {WORK_PACKAGES_MAX} ; "fin" vide si le document ne donne qu'un début, par exemple « à partir de mai 2027 » : écris "debut": "2027-05"), "jalons": [{{"libelle": "...", "date": "2027-03-02", "bascule": true|false}}]
- tableau : "entetes": ["...", "..."] (2 à 6), "lignes": [["...", "..."]] (max {TABLE_ROWS_MAX}, autant de cellules que d'en-têtes), "statuts": ["Fait", "En cours"] (optionnel : aucun statut si le document n'en donne pas, laisse la liste vide ou omets le champ) (un par ligne, ou [])
- merci : "contacts": [{{"nom": "...", "role": "...", "email": "..."}}] (max {CONTACTS_MAX})
Exemple minimal : {{"client": "Exemple", "date": "2026-10-25", "slides": [{{"type": "couverture", "titre": "Restitution de l'atelier", "sous_titre": "Cadrage", "notes": "Bonjour à tous."}}, {{"type": "merci", "titre": "Merci", "contacts": [{{"nom": "À compléter", "role": "à compléter", "email": ""}}], "notes": "Merci de votre attention."}}]}}"""
