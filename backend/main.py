import os
import time
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from backend.config import settings
from backend.database import (
    SessionLocal,
    engine,
    Base,
    ensure_schema_compatibility,
)
import backend.models
from backend.services.expiry_worker import check_and_expire_permits
from backend.services.escalation_service import check_and_escalate_overdue_tasks
from backend.routers import (
    auth_router,
    fields_router,
    conditions_router,
    workflows_router,
    entities_router,
    system_router,
    forms_router,
    reports_router,
    actions_router,
    lists_router,
    entity_types_router,
    persons_router,
    groups_router,
    roles_router,
    tasks_router,
    notifications_router,
    escalations_router,
    organizations_router,
    asset_hierarchy_router,
    classifications_router,
    meters_router,
    documents_router,
    safety_router,
    failures_router,
    stock_router,
    bulk_io_router,
    record_search_router,
)
import logging

logger = logging.getLogger("compassx.watchdogs")

async def periodic_expiry_checker():
    """Background task to automatically expire permits past their expiry_date (Section 7.4)"""
    while True:
        try:
            db = SessionLocal()
            try:
                check_and_expire_permits(db)
            finally:
                db.close()
        except Exception as exc:
            logger.error(f"[CompassX Expiry Watchdog] Error during check: {exc}", exc_info=True)
        await asyncio.sleep(settings.EXPIRY_CHECK_INTERVAL_SECONDS)


async def periodic_escalation_checker():
    """Background task to automatically escalate overdue task assignments"""
    while True:
        try:
            db = SessionLocal()
            try:
                check_and_escalate_overdue_tasks(db)
            finally:
                db.close()
        except Exception as exc:
            logger.error(f"[CompassX Escalation Watchdog] Error during check: {exc}", exc_info=True)
        await asyncio.sleep(settings.EXPIRY_CHECK_INTERVAL_SECONDS)

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Ensure database schema tables exist non-destructively without altering or deleting existing data
    try:
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        try:
            ensure_schema_compatibility(db)
        finally:
            db.close()
    except Exception as exc:
        print(f"[CompassX] Database startup initialization notice: {exc}")


    # Start background expiry and escalation tasks
    expiry_task = asyncio.create_task(periodic_expiry_checker())
    escalation_task = asyncio.create_task(periodic_escalation_checker())
    yield
    # Shutdown
    expiry_task.cancel()
    escalation_task.cancel()

app = FastAPI(
    title="CompassX Workflow Engine & Manager",
    description="Event-Sourced Generic Workflow Engine with Centralized Reusable Conditions",
    version=settings.APP_VERSION,
    lifespan=lifespan,
)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount Routers under API prefix
app.include_router(auth_router, prefix=settings.API_PREFIX)
app.include_router(fields_router, prefix=settings.API_PREFIX)
app.include_router(conditions_router, prefix=settings.API_PREFIX)
app.include_router(workflows_router, prefix=settings.API_PREFIX)
app.include_router(forms_router, prefix=settings.API_PREFIX)
app.include_router(reports_router, prefix=settings.API_PREFIX)
app.include_router(actions_router, prefix=settings.API_PREFIX)
app.include_router(lists_router, prefix=settings.API_PREFIX)
app.include_router(entity_types_router, prefix=settings.API_PREFIX)
app.include_router(persons_router, prefix=settings.API_PREFIX)
app.include_router(groups_router, prefix=settings.API_PREFIX)
app.include_router(roles_router, prefix=settings.API_PREFIX)
app.include_router(tasks_router, prefix=settings.API_PREFIX)
app.include_router(notifications_router, prefix=settings.API_PREFIX)
app.include_router(escalations_router, prefix=settings.API_PREFIX)
app.include_router(documents_router, prefix=settings.API_PREFIX)
app.include_router(system_router, prefix=settings.API_PREFIX)
app.include_router(organizations_router)  # Includes /api/company-sets, /api/organizations, etc.
app.include_router(asset_hierarchy_router)  # /api/locations, /api/assets, /api/hierarchy/drilldown
app.include_router(classifications_router)  # /api/classifications, /api/classifications/tree, specs
app.include_router(meters_router)  # /api/meters, /api/meter-groups, /api/measure-points, readings
app.include_router(safety_router)  # /api/hazards, /api/safety-plans, /api/applied-safety
app.include_router(failures_router)  # /api/failure-nodes, /api/failure-codes
app.include_router(stock_router)  # /api/stock — before the entity wildcard
app.include_router(bulk_io_router)  # /api/bulk CSV import and export, before the entity wildcard
app.include_router(record_search_router)  # /api/record-search, before the entity wildcard
app.include_router(entities_router)  # Wildcard /api/{entity_type}/... MUST be last

# Mount MCP Server (SSE & HTTP transport) directly into FastAPI
try:
    from backend.mcp_server.server import mcp
    mcp.settings.transport_security.enable_dns_rebinding_protection = False
    app.mount("/mcp", mcp.sse_app())
except Exception as mcp_err:
    print(f"[CompassX] MCP SSE mount notice: {mcp_err}")

# Static file serving for React frontend (App Module container support)
static_dirs = [
    os.path.join(os.path.dirname(__file__), "static"),
    os.path.join(os.path.dirname(__file__), "dist"),
    os.path.join(os.path.dirname(__file__), "../frontend/dist"),
]
dist_path = None
for s_dir in static_dirs:
    if os.path.exists(s_dir) and os.path.exists(os.path.join(s_dir, "index.html")):
        dist_path = s_dir
        break

if dist_path:
    assets_dir = os.path.join(dist_path, "assets")
    if os.path.exists(assets_dir):
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}", tags=["Frontend"])
    def serve_frontend(full_path: str):
        file_path = os.path.join(dist_path, full_path)
        if full_path and os.path.exists(file_path) and os.path.isfile(file_path):
            return FileResponse(file_path)
        return FileResponse(os.path.join(dist_path, "index.html"))
else:
    @app.get("/", tags=["Root"])
    def root():
        return {
            "message": "CompassX Workflow Engine & Manager API is running",
            "docs": "/docs",
            "health": f"{settings.API_PREFIX}/system/health",
            "spec": "CompassX Workflow Engine v1 Spec",
        }

if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("backend.main:app", host="0.0.0.0", port=port, reload=False)
