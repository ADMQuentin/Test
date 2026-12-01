"""Simulated source connectors (mail / SharePoint / payroll API)."""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter

from app import demo, worker
from app.database import Action, Document, db_run, get_session

router = APIRouter(prefix="/api/sources", tags=["sources"])

# Last manual sync time per source (in memory — demo only)
_last_sync: dict[str, datetime] = {}

MAX_PER_SYNC = 3


def _floor(dt: datetime, minutes: int) -> datetime:
    total = dt.hour * 60 + dt.minute
    f = total - total % minutes
    return dt.replace(hour=f // 60, minute=f % 60, second=0, microsecond=0)


def _next_quarter(dt: datetime) -> datetime:
    return _floor(dt, 15) + timedelta(minutes=15)


@router.get("")
async def get_sources():
    def _compute():
        now = datetime.utcnow()
        start = demo.start_of_today_utc()
        with get_session() as session:
            def counts(src: str) -> tuple[int, int]:
                arrived = session.query(Document).filter(
                    Document.source == src,
                    Document.status != "en_boite",
                    Document.received_at >= start,
                ).count()
                in_box = session.query(Document).filter(
                    Document.source == src, Document.status == "en_boite"
                ).count()
                return arrived, in_box

            mail_a, mail_b = counts("mail")
            sp_a, sp_b = counts("sharepoint")

        def last_poll(src: str, step: int) -> datetime:
            auto = _floor(now, step)
            manual = _last_sync.get(src)
            return max(auto, manual) if manual else auto

        # Paris-local next automatic poll is a multiple of 15 min in any tz offset
        # that is a whole number of hours, so UTC flooring is equivalent.
        from app.settings_store import get_threshold

        return {
            "threshold": get_threshold(),
            "sources": [
                {
                    "id": "mail",
                    "name": "Boîte mail réservée",
                    "detail": demo.MAIL_ADDRESS,
                    "status": "connecte",
                    "last_poll_at": demo.iso_utc(last_poll("mail", 15)),
                    "next_poll_at": demo.iso_utc(_next_quarter(now)),
                    "arrived_today": mail_a,
                    "in_box": mail_b,
                },
                {
                    "id": "sharepoint",
                    "name": "SharePoint RH",
                    "detail": demo.SHAREPOINT_PATH,
                    "status": "connecte",
                    "last_poll_at": demo.iso_utc(last_poll("sharepoint", 60)),
                    "next_poll_at": demo.iso_utc(_floor(now, 60) + timedelta(hours=1)),
                    "arrived_today": sp_a,
                    "in_box": sp_b,
                },
                {
                    "id": "api",
                    "name": "API outil de paie",
                    "detail": "Portail salarié, SIRH, SFTP",
                    "status": "en_production",
                    "last_poll_at": None,
                    "next_poll_at": None,
                    "arrived_today": 0,
                    "in_box": 0,
                },
            ]
        }

    return await db_run(_compute)


@router.post("/sync")
async def sync_mail():
    """Bring up to 3 mailbox documents into the app and run the REAL extraction."""
    def _take():
        now = datetime.utcnow()
        out = []
        with get_session() as session:
            rows = (
                session.query(Document)
                .filter(Document.status == "en_boite", Document.source == "mail")
                .order_by(Document.filename)
                .limit(MAX_PER_SYNC)
                .all()
            )
            for d in rows:
                d.status = "pending"
                d.current_step = "En attente"
                d.received_at = now
                d.source = "mail"
                d.source_detail = demo.MAIL_ADDRESS
                session.add(Action(
                    document_id=d.id,
                    action_type="sync",
                    details=f"Reçu par mail ({demo.MAIL_ADDRESS})",
                    timestamp=now,
                ))
                out.append({
                    "id": d.id,
                    "filename": d.filename,
                    "source": "mail",
                    "source_detail": demo.MAIL_ADDRESS,
                    "received_at": demo.iso_utc(now),
                })
            session.commit()
        _last_sync["mail"] = now
        return out

    docs = await db_run(_take)
    for d in docs:
        await worker.enqueue(d["id"])
    return {"documents": docs, "count": len(docs), "synced_at": demo.iso_utc(datetime.utcnow())}
