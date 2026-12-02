import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient

from app import analytics, auth, error_tracker
from app.config import settings
from app.database import Document, get_session, init_db
from app import worker
from app.routes import documents as doc_router
from app.routes import dashboard as dash_router
from app.routes import admin as admin_router
from app.routes import sources as sources_router
from app.routes import settings as settings_router
from app.routes import export as export_router
from app.routes import reliability as reliability_router
from app.routes import assistant as assistant_router
from app.routes import successfactors as sf_router
from app.routes import payroll as payroll_router
from app.routes import recette as recette_router
from app.routes import boss as boss_router
from app.routes import tools as tools_router
from app.routes import securitylog as securitylog_router
from app.routes import presentation as presentation_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    # MongoDB — keeps analytics and error-tracker working
    client = AsyncIOMotorClient(settings.mongo_url)
    app.state.mongo = client
    app.state.db = client[settings.mongo_db]

    # Application data (documents, fields, actions, exports) — same Mongo database
    init_db()
    from app import demo

    # Demo seed: read what is available on persistent storage.
    import logging
    seed = await asyncio.to_thread(demo.seed_status)
    app.state.demo_seed = seed
    logging.getLogger("uvicorn.error").info(
        "demo_seed: %d scans, verite_terrain.csv %s (%s)",
        seed["scans"], "présent" if seed["has_truth"] else "absent", seed["dir"],
    )

    # Start async document-processing workers
    await worker.start_workers()

    # Crash recovery: a reload or restart kills in-flight readings. Put every
    # document left pending/processing back into the real extraction queue.
    def _stuck_ids() -> list[str]:
        with get_session() as session:
            rows = session.query(Document).filter(Document.status.in_(("pending", "processing"))).all()
            for d in rows:
                d.status = "pending"
                d.current_step = "En attente"
            session.commit()
            return sorted(d.id for d in rows)

    for stuck_id in await asyncio.to_thread(_stuck_ids):
        await worker.enqueue(stuck_id)

    try:
        yield
    finally:
        client.close()


app = FastAPI(
    title="Lecture automatique des arrêts de travail — POC HR Path",
    lifespan=lifespan,
    openapi_url="/api/openapi.json",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Builder-internal middleware (error tracking + analytics)
error_tracker.install(app)
analytics.install(app)

# Access protection: login route + guard on every other API route (installed last, so it runs first)
# Application routes
app.include_router(doc_router.router)
app.include_router(dash_router.router)
app.include_router(admin_router.router)
app.include_router(sources_router.router)
app.include_router(settings_router.router)
app.include_router(export_router.router)
app.include_router(reliability_router.router)
app.include_router(assistant_router.router)
app.include_router(sf_router.router)
app.include_router(payroll_router.router)
app.include_router(recette_router.router)
app.include_router(boss_router.router)
app.include_router(tools_router.router)
app.include_router(securitylog_router.router)
app.include_router(presentation_router.router)


auth.install(app)


@app.get("/api/health")
async def health():
    return {"status": "ok", "project": settings.project_name}
