"""Application settings routes (verification threshold)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app import settings_store
from app.database import db_run

router = APIRouter(prefix="/api/settings", tags=["settings"])


class ThresholdIn(BaseModel):
    threshold: float


@router.get("")
async def get_settings():
    return {
        "threshold": await db_run(settings_store.get_threshold),
        "zones_enabled": await db_run(settings_store.get_zones_enabled),
        "min": settings_store.THRESHOLD_MIN,
        "max": settings_store.THRESHOLD_MAX,
    }


class ZonesIn(BaseModel):
    enabled: bool


@router.put("/zones")
async def put_zones(body: ZonesIn):
    """Show or hide the « Zones lues » switch on the review screen."""
    return {"zones_enabled": await db_run(lambda: settings_store.set_zones_enabled(body.enabled))}


@router.put("/threshold")
async def put_threshold(body: ThresholdIn):
    if not (settings_store.THRESHOLD_MIN - 1e-9 <= body.threshold <= settings_store.THRESHOLD_MAX + 1e-9):
        raise HTTPException(status_code=422, detail="Le seuil doit être compris entre 80 % et 99 %")

    def _apply():
        value = settings_store.set_threshold(body.threshold)
        return {"threshold": value, **settings_store.recompute_all(value)}

    return await db_run(_apply)
