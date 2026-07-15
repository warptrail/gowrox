import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from db import Base, engine
from imports.schema_bootstrap import apply_schema_bootstrap

# New router import paths (after moving routers into api/routers)
from api.routers.snapshots import router as snapshots_router
from api.routers.transactions import router as transactions_router
from api.routers.taxonomy import router as taxonomy_router
from api.routers.notes import router as notes_router
from api.routers.analytics import router as analytics_router, legacy_router as analytics_legacy_router
from api.routers.health import router as health_router
from api.routers.reports import router as reports_router
from api.routers.tags import router as tags_router
from routers.analytics_tags import router as analytics_tags_router
from routers.analytics_net_worth import router as analytics_net_worth_router



app = FastAPI(title="Gowrox Finance API")
logger = logging.getLogger(__name__)

app.include_router(snapshots_router)
app.include_router(transactions_router)
app.include_router(taxonomy_router)
app.include_router(analytics_router)
app.include_router(analytics_legacy_router)
app.include_router(notes_router)
app.include_router(health_router)
app.include_router(reports_router)
app.include_router(tags_router)
app.include_router(analytics_tags_router)
app.include_router(analytics_net_worth_router)

# Allow the frontend to talk to this backend (adjust later if needed)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
        "http://localhost:5175",
        "http://127.0.0.1:5175",
        "http://localhost:7713",
        "http://127.0.0.1:7713",
        "http://localhost:7689",
        "http://127.0.0.1:7689",
    ],
    
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def startup() -> None:
    # Create database tables if they don't exist yet
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        orphan_splits_deleted = (
            await conn.execute(
                text(
                    "DELETE FROM transaction_splits "
                    "WHERE transaction_id NOT IN (SELECT id FROM transactions)"
                )
            )
        ).rowcount
        orphan_groups_deleted = (
            await conn.execute(
                text(
                    "DELETE FROM transaction_split_groups "
                    "WHERE transaction_id NOT IN (SELECT id FROM transactions)"
                )
            )
        ).rowcount

    logger.info(
        "startup cleanup complete: orphan transaction_splits=%s, transaction_split_groups=%s",
        orphan_splits_deleted if orphan_splits_deleted is not None else 0,
        orphan_groups_deleted if orphan_groups_deleted is not None else 0,
    )
    await apply_schema_bootstrap(engine)


# Temporary sanity endpoint (can be removed later)
@app.get("/")
async def root():
    return {"status": "ok"}
