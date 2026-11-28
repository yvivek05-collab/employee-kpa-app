import json
import logging
import time
import uuid
from fastapi import FastAPI, Request, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError
from app.core.config import settings
from app.db.session import engine
from app.api.v1 import auth, foundation, employee_import, performance, structure
from app.api.v1 import workflow

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("kpa")
docs = settings().api_docs
app = FastAPI(
    title="KPA Evidence Management API",
    version="0.1.0",
    docs_url="/docs" if docs else None,
    redoc_url="/redoc" if docs else None,
    openapi_url="/openapi.json" if docs else None,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings().cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "X-Import-Preview"],
)
app.include_router(auth.router, prefix="/api/v1")
# Registered before the generic /performance routes so their fixed paths win.
from app.api.v1 import people as people_api, targets as targets_api
app.include_router(people_api.router, prefix="/api/v1")
app.include_router(targets_api.router, prefix="/api/v1")
from app.api.v1 import role_targets as role_targets_api  # noqa: E402  Role-Based Target Management
app.include_router(role_targets_api.router, prefix="/api/v1")
app.include_router(foundation.router, prefix="/api/v1")
app.include_router(employee_import.router, prefix="/api/v1")
app.include_router(performance.router, prefix="/api/v1")
app.include_router(structure.router, prefix="/api/v1")
app.include_router(workflow.router, prefix="/api/v1")
from app.api.v1 import branding  # noqa: E402

app.include_router(branding.router, prefix="/api/v1")


def error(request, code, message, errors=None):
    return JSONResponse(
        status_code=code,
        content={
            "success": False,
            "message": message,
            "errors": errors or {},
            "request_id": getattr(request.state, "request_id", ""),
        },
    )


@app.exception_handler(HTTPException)
async def http_error(request, exc):
    return error(request, exc.status_code, exc.detail)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    # Do not echo input values: they may include passwords or reset tokens.
    errors = {".".join(map(str, e["loc"])): [e["msg"]] for e in exc.errors()}
    return error(request, 422, "Validation failed", errors)


@app.exception_handler(IntegrityError)
async def integrity_error(request, exc):
    return error(
        request, 409, "Duplicate record or invalid reference. Check the entered values"
    )


@app.exception_handler(StaleDataError)
async def stale_error(request, exc):
    return error(request, 409, "This record changed. Refresh before editing")


@app.middleware("http")
async def request_context(request: Request, call_next):
    request.state.request_id = str(uuid.uuid4())
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception as exc:
        # Exception messages can contain SQL values; record the error type and the
        # database error code (for example 42501 = permission denied), never the message.
        origin = getattr(exc, "orig", None)
        logger.error(
            json.dumps(
                {
                    "event": "unhandled_error",
                    "request_id": request.state.request_id,
                    "endpoint": request.url.path,
                    "error": type(origin or exc).__name__,
                    "sqlstate": getattr(origin, "sqlstate", None),
                }
            )
        )
        response = error(
            request,
            500,
            "An unexpected error occurred. Contact support with the request ID",
        )
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    logger.info(
        json.dumps(
            {
                "request_id": request.state.request_id,
                "method": request.method,
                "endpoint": request.url.path,
                "status": response.status_code,
                "user_id": getattr(request.state, "user_id", None),
                "elapsed_ms": round((time.perf_counter() - started) * 1000),
            }
        )
    )
    return response


@app.get("/health")
@app.get("/health/live")
def live():
    return {"status": "ok"}


@app.get("/health/ready")
def ready():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1 FROM alembic_version"))
        return {"status": "ready"}
    except Exception:
        raise HTTPException(503, "Database unavailable or migrations missing")

from app.api.v1 import kpa_library
app.include_router(kpa_library.router, prefix="/api/v1")


from app.api.v1 import project_contract
app.include_router(project_contract.router, prefix="/api/v1")


from app.api.v1 import platform
app.include_router(platform.router, prefix="/api/v1")
app.include_router(platform.company_router, prefix="/api/v1")
app.include_router(platform.storage_router, prefix="/api/v1")
app.include_router(platform.support_router, prefix="/api/v1")

from app.api.v1 import backups as backup_api
app.include_router(backup_api.router, prefix="/api/v1")

from app.api.v1 import monitoring, monitoring_execution, monitoring_planning
app.include_router(monitoring.router, prefix="/api/v1")
app.include_router(monitoring_execution.router, prefix="/api/v1")
app.include_router(monitoring_planning.router, prefix="/api/v1")
from app.api.v1 import monitoring_capex, monitoring_comms
app.include_router(monitoring_capex.router, prefix="/api/v1")
app.include_router(monitoring_comms.router, prefix="/api/v1")

from app.api.v1 import mm, home, mm_indents, mm_chain
app.include_router(mm_chain.router, prefix="/api/v1")  # Project MM revised structure (2026-11-28)
app.include_router(mm_indents.router, prefix="/api/v1")  # before mm.router: /mm/indents/export must not hit a {rid} route
app.include_router(mm.router, prefix="/api/v1")
app.include_router(home.router, prefix="/api/v1")

from app.api.v1 import monitoring_reports  # noqa: E402  Monitoring / PPM reports (before the PPM register router: /ppm/reports/*)
app.include_router(monitoring_reports.router, prefix="/api/v1")
from app.api.v1 import registers as registers_api, kpa_targets as kpa_targets_api  # noqa: E402  Safety, Project PPM, KPA target sheet
app.include_router(registers_api.safety_router, prefix="/api/v1")
app.include_router(registers_api.ppm_router, prefix="/api/v1")
app.include_router(kpa_targets_api.router, prefix="/api/v1")
from app.api.v1 import uploads as uploads_api, project_kpa as project_kpa_api  # noqa: E402  upload reconciliation, Project-Manager KPAs
app.include_router(uploads_api.router, prefix="/api/v1")
app.include_router(project_kpa_api.router, prefix="/api/v1")
from app.api.v1 import custom_tables  # noqa: E402
app.include_router(custom_tables.router, prefix="/api/v1")
from app.api.v1 import finance as finance_api  # noqa: E402  Project Finance (2026-11-20)
app.include_router(finance_api.router, prefix="/api/v1")
