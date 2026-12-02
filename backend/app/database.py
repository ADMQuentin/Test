"""MongoDB models and DB helpers for the work-stoppage reader.

Studio provisions MongoDB only, so application data (documents, extracted
fields, actions, exports, settings) lives in the app's Mongo database.

To keep every route unchanged, this module exposes a small subset of the
SQLAlchemy ORM API on top of pymongo:

    with get_session() as session:
        doc = session.query(Document).filter_by(id=doc_id).first()
        doc.status = "done"
        session.add(Action(document_id=doc.id, action_type="extract"))
        session.commit()

Supported: query / filter / filter_by / join (on an equality condition) /
order_by (+ .desc()/.asc()) / limit / all / first / count / delete,
column operators == != < <= > >= in_ is_ isnot, session.add / commit /
rollback / close. Changes are written on commit (and flushed before each
query, like SQLAlchemy's autoflush).

Uploaded files stay on disk under DATA_DIR/uploads (not a datastore).
"""
from __future__ import annotations

import asyncio
import copy
import os as _os
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path as _Path
from typing import Any

from pymongo import ASCENDING, DESCENDING, MongoClient, ReturnDocument

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DATA_DIR = _Path(_os.environ.get("APP_DATA_DIR") or (_Path(__file__).resolve().parent / "data"))
UPLOAD_DIR = str(DATA_DIR / "uploads")
DEMO_SEED_DIR = DATA_DIR / "demo_seed"

_CLIENT: MongoClient | None = None
_DB = None
_LOCK = threading.Lock()


def get_db():
    """Synchronous pymongo database (the routes run DB work in threads)."""
    global _CLIENT, _DB
    if _DB is None:
        with _LOCK:
            if _DB is None:
                from app.config import settings
                _CLIENT = MongoClient(settings.mongo_url, tz_aware=False)
                _DB = _CLIENT[settings.mongo_db]
    return _DB


def set_db(db) -> None:
    """Swap the database (tests: a mongomock database)."""
    global _DB
    _DB = db


# ---------------------------------------------------------------------------
# Column / expression layer
# ---------------------------------------------------------------------------


class _Expr:
    def __init__(self, column: "Column", op: str, value: Any = None):
        self.column, self.op, self.value = column, op, value

    def to_mongo(self) -> dict:
        key, v = self.column.mongo_key, self.value
        if self.op == "eq":
            if isinstance(v, Column):
                raise TypeError("column == column is only supported as a join condition")
            return {key: v}
        if self.op == "ne":
            # SQL semantics: NULL != x is not true, so exclude missing/None.
            return {key: {"$ne": None}} if v is None else {key: {"$nin": [v, None]}}
        if self.op in ("lt", "lte", "gt", "gte"):
            return {key: {"$" + self.op: v}}
        if self.op == "in":
            return {key: {"$in": list(v)}}
        if self.op == "is":
            return {key: v}
        if self.op == "isnot":
            return {key: {"$ne": v}}
        raise ValueError(self.op)


class _Order:
    def __init__(self, column: "Column", direction: int):
        self.column, self.direction = column, direction


class Column:
    """Model attribute. On the class it builds query expressions, on an instance it holds a value."""

    def __init__(self, *_types, primary_key: bool = False, default: Any = None,
                 autoincrement: bool = False, nullable: bool = True, **_kw):
        self.primary_key = primary_key
        self.default = default
        self.autoincrement = autoincrement
        self.name: str = ""
        self.model: type | None = None

    def __set_name__(self, owner, name):
        self.name = name
        self.model = owner

    @property
    def mongo_key(self) -> str:
        return "_id" if self.primary_key else self.name

    def __get__(self, instance, owner):
        if instance is None:
            return self
        return instance.__dict__.get(self.name)

    def __set__(self, instance, value):
        instance.__dict__[self.name] = value

    # operators
    def __eq__(self, other):  # type: ignore[override]
        return _Expr(self, "eq", other)

    def __ne__(self, other):  # type: ignore[override]
        return _Expr(self, "ne", other)

    def __lt__(self, other):
        return _Expr(self, "lt", other)

    def __le__(self, other):
        return _Expr(self, "lte", other)

    def __gt__(self, other):
        return _Expr(self, "gt", other)

    def __ge__(self, other):
        return _Expr(self, "gte", other)

    def __hash__(self):
        return id(self)

    def in_(self, values):
        return _Expr(self, "in", values)

    def is_(self, value):
        return _Expr(self, "is", value)

    def isnot(self, value):
        return _Expr(self, "isnot", value)

    is_not = isnot

    def desc(self):
        return _Order(self, DESCENDING)

    def asc(self):
        return _Order(self, ASCENDING)


# Type markers kept so model definitions read like before.
def _type(*_a, **_k):
    return None


String = Text = Integer = Float = Boolean = DateTime = _type


def ForeignKey(*_a, **_k):  # noqa: N802
    return None


class Base:
    __tablename__: str = ""

    def __init__(self, **kwargs):
        for name, col in self.columns().items():
            if name in kwargs:
                value = kwargs.pop(name)
            else:
                d = col.default
                value = d() if callable(d) else d
            self.__dict__[name] = value
        if kwargs:
            raise TypeError(f"{type(self).__name__}: unknown fields {sorted(kwargs)}")

    @classmethod
    def columns(cls) -> dict[str, Column]:
        cols: dict[str, Column] = {}
        for klass in reversed(cls.__mro__):
            for k, v in vars(klass).items():
                if isinstance(v, Column):
                    cols[k] = v
        return cols

    @classmethod
    def pk(cls) -> Column:
        return next(c for c in cls.columns().values() if c.primary_key)

    def _to_doc(self) -> dict:
        doc = {}
        for name, col in self.columns().items():
            doc[col.mongo_key] = self.__dict__.get(name)
        return doc

    @classmethod
    def _from_doc(cls, doc: dict) -> "Base":
        obj = cls.__new__(cls)
        for name, col in cls.columns().items():
            obj.__dict__[name] = doc.get(col.mongo_key)
        return obj

    def __repr__(self):
        pk = self.pk().name
        return f"<{type(self).__name__} {pk}={self.__dict__.get(pk)!r}>"


def _next_id(collection: str) -> int:
    row = get_db()["counters"].find_one_and_update(
        {"_id": collection}, {"$inc": {"seq": 1}},
        upsert=True, return_document=ReturnDocument.AFTER,
    )
    return int(row["seq"])


# ---------------------------------------------------------------------------
# Query / Session
# ---------------------------------------------------------------------------


class Query:
    def __init__(self, session: "Session", model: type[Base]):
        self.session, self.model = session, model
        self._filters: list[dict] = []
        self._joins: list[tuple[type[Base], Column, Column]] = []
        self._join_filters: dict[type, list[dict]] = {}
        self._order: list[tuple[str, int]] = []
        self._limit = 0

    def _clone(self) -> "Query":
        q = copy.copy(self)
        q._filters = list(self._filters)
        q._joins = list(self._joins)
        q._join_filters = {k: list(v) for k, v in self._join_filters.items()}
        q._order = list(self._order)
        return q

    def filter(self, *exprs: _Expr) -> "Query":
        q = self._clone()
        for e in exprs:
            target = e.column.model
            if target is self.model or (isinstance(target, type) and issubclass(self.model, target)):
                q._filters.append(e.to_mongo())
            elif any(j[0] is target for j in q._joins):
                q._join_filters.setdefault(target, []).append(e.to_mongo())
            else:
                raise ValueError(f"filter on {target.__name__} without a join")
        return q

    def filter_by(self, **kw) -> "Query":
        cols = self.model.columns()
        return self.filter(*(cols[k] == v for k, v in kw.items()))

    def join(self, target: type[Base], on: _Expr) -> "Query":
        a, b = on.column, on.value
        if on.op != "eq" or not isinstance(b, Column):
            raise ValueError("join needs an equality between two columns")
        local, remote = (a, b) if a.model is self.model else (b, a)
        q = self._clone()
        q._joins.append((target, local, remote))
        return q

    def order_by(self, *cols) -> "Query":
        q = self._clone()
        for c in cols:
            if isinstance(c, _Order):
                q._order.append((c.column.mongo_key, c.direction))
            else:
                q._order.append((c.mongo_key, ASCENDING))
        return q

    def limit(self, n: int) -> "Query":
        q = self._clone()
        q._limit = int(n)
        return q

    def _spec(self) -> dict:
        clauses = list(self._filters)
        for target, local, remote in self._joins:
            jf = self._join_filters.get(target, [])
            jspec = {"$and": jf} if jf else {}
            values = self.session._coll(target).distinct(remote.mongo_key, jspec)
            clauses.append({local.mongo_key: {"$in": values}})
        if not clauses:
            return {}
        return clauses[0] if len(clauses) == 1 else {"$and": clauses}

    def _cursor(self):
        self.session.flush()
        cur = self.session._coll(self.model).find(self._spec())
        if self._order:
            cur = cur.sort(self._order)
        if self._limit:
            cur = cur.limit(self._limit)
        return cur

    def all(self) -> list:
        return [self.session._attach(self.model, d) for d in self._cursor()]

    def first(self):
        rows = self.limit(1).all()
        return rows[0] if rows else None

    def count(self) -> int:
        self.session.flush()
        return self.session._coll(self.model).count_documents(self._spec())

    def delete(self, synchronize_session: Any = None) -> int:
        self.session.flush()
        spec = self._spec()
        res = self.session._coll(self.model).delete_many(spec)
        self.session._forget(self.model)
        return res.deleted_count

    def __iter__(self):
        return iter(self.all())


class Session:
    def __init__(self, db):
        self.db = db
        self._new: list[Base] = []
        self._identity: dict[tuple[type, Any], tuple[Base, dict]] = {}

    def _coll(self, model: type[Base]):
        return self.db[model.__tablename__]

    def _attach(self, model: type[Base], doc: dict) -> Base:
        key = (model, doc.get("_id"))
        if key in self._identity:
            return self._identity[key][0]
        obj = model._from_doc(doc)
        self._identity[key] = (obj, obj._to_doc())
        return obj

    def _forget(self, model: type[Base]):
        for key in [k for k in self._identity if k[0] is model]:
            del self._identity[key]

    def query(self, model: type[Base]) -> Query:
        return Query(self, model)

    def add(self, obj: Base) -> None:
        if obj not in self._new and not any(o is obj for o, _ in self._identity.values()):
            self._new.append(obj)

    def add_all(self, objs) -> None:
        for o in objs:
            self.add(o)

    def flush(self) -> None:
        new, self._new = self._new, []
        for obj in new:
            model = type(obj)
            pk = model.pk()
            if obj.__dict__.get(pk.name) is None and pk.autoincrement:
                obj.__dict__[pk.name] = _next_id(model.__tablename__)
            doc = obj._to_doc()
            self._coll(model).replace_one({"_id": doc["_id"]}, doc, upsert=True)
            self._identity[(model, doc["_id"])] = (obj, doc)
        for key, (obj, snap) in list(self._identity.items()):
            doc = obj._to_doc()
            changes = {k: v for k, v in doc.items() if k != "_id" and snap.get(k) != v}
            if changes:
                self._coll(type(obj)).update_one({"_id": doc["_id"]}, {"$set": changes})
                self._identity[key] = (obj, doc)

    def commit(self) -> None:
        self.flush()

    def rollback(self) -> None:
        # MongoDB standalone has no multi-document transactions: drop what
        # was not flushed yet and restore in-memory objects to their snapshot.
        self._new = []
        for obj, snap in self._identity.values():
            for name, col in type(obj).columns().items():
                obj.__dict__[name] = snap.get(col.mongo_key)

    def close(self) -> None:
        self._new = []
        self._identity = {}


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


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
    """Context manager that yields a DB session (writes happen on commit)."""
    session = Session(get_db())
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_db():
    """Create folders and indexes (idempotent)."""
    _os.makedirs(UPLOAD_DIR, exist_ok=True)
    _os.makedirs(DEMO_SEED_DIR, exist_ok=True)
    db = get_db()
    db["documents"].create_index("status")
    db["documents"].create_index("doc_status")
    db["documents"].create_index([("source", ASCENDING), ("status", ASCENDING)])
    db["extracted_fields"].create_index([("document_id", ASCENDING), ("field_name", ASCENDING)])
    db["actions"].create_index([("document_id", ASCENDING), ("timestamp", DESCENDING)])
    db["actions"].create_index("action_type")


async def db_run(fn) -> Any:
    """Run a synchronous callable in the default thread pool executor."""
    return await asyncio.to_thread(fn)
