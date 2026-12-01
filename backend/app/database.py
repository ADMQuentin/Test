"""SQLAlchemy models and DB helpers for the work-stoppage reader (SQLite)."""
from __future__ import annotations

import asyncio
import uuid
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean, Column, DateTime, Float, ForeignKey,
    Integer, String, Text, create_engine,
)
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# Persistent storage. Only ./backend/app is bind-mounted from the workspace
# into the container (docker-compose.yml), so everything that must survive a
# container recreation lives under backend/app/data. Git-ignored.
import os as _os
from pathlib import Path as _Path

DATA_DIR = _Path(_os.environ.get("APP_DATA_DIR") or (_Path(__file__).resolve().parent / "data"))
UPLOAD_DIR = str(DATA_DIR / "uploads")
DB_PATH = str(DATA_DIR / "work_stoppage.db")
DEMO_SEED_DIR = DATA_DIR / "demo_seed"

_ENGINE = None
_SESSION_FACTORY = None


def _get_engine():
    global _ENGINE
    if _ENGINE is None:
        import os
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        os.makedirs(DEMO_SEED_DIR, exist_ok=True)
        _ENGINE = create_engine(
            f"sqlite:///{DB_PATH}",
            connect_args={"check_same_thread": False},
        )
    return _ENGINE


def _get_session_factory():
    global _SESSION_FACTORY
    if _SESSION_FACTORY is None:
        _SESSION_FACTORY = sessionmaker(bind=_get_engine(), autocommit=False)
    return _SESSION_FACTORY


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


class Base(DeclarativeBase):
    pass


class Document(Base):
    __tablename__ = "documents"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    filename = Column(String(255), nullable=False)
    file_size = Column(Integer)
    mime_type = Column(String(64))
    file_path = Column(String(512))
    page_count = Column(Integer, default=1)

    # Processing pipeline state
    status = Column(String(32), default="pending")
    # en_boite / pending / processing / done / error
    current_step = Column(String(64), default="En attente")
    error_message = Column(Text)

    # Timestamps
    uploaded_at = Column(DateTime, default=datetime.utcnow)
    processed_at = Column(DateTime)

    # Document metadata from extraction
    mode_saisie = Column(String(16))  # imprime / manuscrit

    # Business validation status (set after extraction + controls)
    doc_status = Column(String(32))  # valide / a_verifier / bloquant
    doc_status_reason = Column(Text)
    min_confidence = Column(Float)

    # Arrival (simulated IS connection)
    source = Column(String(16))          # mail / sharepoint / manuel
    source_detail = Column(String(255))  # adresse mail ou chemin
    received_at = Column(DateTime)       # date/heure d'arrivée (UTC naïf)
    processing_started_at = Column(DateTime)  # début réel de la lecture (UTC naïf)
    validated_at = Column(DateTime)      # validé par le gestionnaire (revue)
    auto_status = Column(String(32))     # statut calculé par les contrôles, avant toute décision humaine
    sent_at = Column(DateTime)           # date du dernier envoi en paie
    sent_export = Column(String(255))    # nom du fichier d'export correspondant
    # status == "en_boite" : présent dans la boîte simulée, pas encore arrivé
    # dans l'app (invisible partout, non compté).


class ExtractedField(Base):
    __tablename__ = "extracted_fields"

    id = Column(Integer, primary_key=True, autoincrement=True)
    document_id = Column(String(36), ForeignKey("documents.id"), nullable=False)
    field_name = Column(String(64), nullable=False)
    value = Column(Text)
    raw_value = Column(Text)
    confidence = Column(Float)
    is_corrected = Column(Boolean, default=False)
    corrected_value = Column(Text)
    confirmed = Column(Boolean, default=False)   # confirmé par le gestionnaire
    verified_at = Column(DateTime)               # case « vérifié » cochée par le gestionnaire (None = décochée)
    verified_by = Column(String(64))
    bbox = Column(Text)                          # JSON [x, y, w, h], 0..1 de l'image


class Action(Base):
    __tablename__ = "actions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    document_id = Column(String(36), ForeignKey("documents.id"))
    user = Column(String(128), default="système")
    timestamp = Column(DateTime, default=datetime.utcnow)
    action_type = Column(String(64))  # upload / extract / review / validate / reject / nir_reveal
    field_name = Column(String(64))
    old_value = Column(Text)
    new_value = Column(Text)
    details = Column(Text)


class Setting(Base):
    """Key/value application settings (e.g. the verification threshold)."""
    __tablename__ = "settings"

    key = Column(String(64), primary_key=True)
    value = Column(Text)


class Export(Base):
    __tablename__ = "exports"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    created_at = Column(DateTime, default=datetime.utcnow)
    document_ids = Column(Text)  # JSON-encoded list of document IDs
    filename = Column(String(255))
    document_count = Column(Integer)


# ---------------------------------------------------------------------------
# Session helpers
# ---------------------------------------------------------------------------


@contextmanager
def get_session():
    """Context manager that yields a DB session and auto-commits / rolls back."""
    session: Session = _get_session_factory()()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


_NEW_DOC_COLUMNS = {
    "source": "VARCHAR(16)",
    "source_detail": "VARCHAR(255)",
    "received_at": "DATETIME",
    "processing_started_at": "DATETIME",
    "validated_at": "DATETIME",
    "auto_status": "VARCHAR(32)",
    "sent_at": "DATETIME",
    "sent_export": "VARCHAR(255)",
}

_NEW_FIELD_COLUMNS = {
    "confirmed": "BOOLEAN DEFAULT 0",
    "bbox": "TEXT",
    "verified_at": "DATETIME",
    "verified_by": "VARCHAR(64)",
}


def init_db():
    """Create all tables (idempotent) and add columns missing from older DBs."""
    from sqlalchemy import inspect, text

    engine = _get_engine()
    Base.metadata.create_all(engine)
    insp = inspect(engine)
    doc_cols = {c["name"] for c in insp.get_columns("documents")}
    field_cols = {c["name"] for c in insp.get_columns("extracted_fields")}
    with engine.begin() as conn:
        for name, ddl in _NEW_DOC_COLUMNS.items():
            if name not in doc_cols:
                conn.execute(text(f"ALTER TABLE documents ADD COLUMN {name} {ddl}"))
        for name, ddl in _NEW_FIELD_COLUMNS.items():
            if name not in field_cols:
                conn.execute(text(f"ALTER TABLE extracted_fields ADD COLUMN {name} {ddl}"))


async def db_run(fn) -> Any:
    """Run a synchronous callable in the default thread pool executor."""
    return await asyncio.to_thread(fn)
