import logging
import traceback
import time
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import text, inspect

from app.core.api_errors import http_exception_handler, validation_exception_handler, build_error_response
from app.api.v1.api import api_router
from app.core.config import settings
from app.core.database import engine
from app.core.logging import configure_logging
from app.core.context import get_trace_id
from app.core.middleware import limit_request_size_middleware, security_headers_middleware

configure_logging()
logger = logging.getLogger("bugmind.http")


REQUIRED_TABLES = ["users", "audit_logs", "jira_connections"]
REQUIRED_COLUMNS = {
    "users": {"google_subject", "email_verified_at"},
    "password_reset_codes": {"email", "code_hash", "expires_at", "used_at"},
}
APP_STARTED_AT = time.time()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await _run_startup_checks()
    yield


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    lifespan=lifespan,
    openapi_url=f"{settings.API_V1_STR}/openapi.json" if settings.docs_enabled else None,
    docs_url="/docs" if settings.docs_enabled else None,
    redoc_url="/redoc" if settings.docs_enabled else None,
)

app.add_exception_handler(HTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    tb = traceback.format_exc()
    trace_id = get_trace_id() or str(uuid4())
    logger.error("INTERNAL SERVER ERROR (UNCAUGHT EXCEPTION): %s\n%s [trace_id=%s]", str(exc), tb, trace_id)
    
    error_body = build_error_response(500, {
        "code": "INTERNAL_ERROR",
        "message": str(exc) if not settings.is_production else "An unexpected error occurred",
        "user_action": "An internal error occurred. Please contact support and provide the trace ID."
    })
    
    return JSONResponse(
        status_code=500,
        content=error_body.model_dump(),
        headers={"X-Request-ID": trace_id}
    )

# Standard CORS behavior for Chrome Extension
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list or (["*"] if not settings.is_production else []),
    allow_credentials=bool(settings.cors_origins_list) or not settings.is_production,
    allow_methods=["*"],
    allow_headers=["*"],
)
if settings.allowed_hosts_list:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts_list)


@app.middleware("http")
async def limit_request_size(request: Request, call_next):
    return await limit_request_size_middleware(request, call_next)

@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    return await security_headers_middleware(request, call_next)

async def _run_startup_checks():
    logger.info("ENVIRONMENT: %s", settings.ENVIRONMENT)
    logger.info("DATABASE_URL: %s", settings.DATABASE_URL.split("@")[-1] if "@" in settings.DATABASE_URL else "masked")
    # 1. Verify Security Keys
    _placeholders = [
        "32-byte-base64-encryption-key-for-jira-tokens",
        "CHANGE_THIS_IN_PRODUCTION_MUST_BE_32_BYTES_!",
        "CHANGE_THIS_IN_PRODUCTION_b8m9k2n3m4n5b6g7v8a9c0d1e2f3a4b"
    ]
    if not settings.SECRET_KEY or settings.SECRET_KEY in _placeholders:
        logger.error("CRITICAL: SECRET_KEY is missing or using a default value. Deployment aborted for safety.")
        import sys
        sys.exit(1)
        
    if not settings.ENCRYPTION_KEY or settings.ENCRYPTION_KEY in _placeholders:
        logger.error("CRITICAL: ENCRYPTION_KEY is missing or using a default value. Cannot protect Jira credentials.")
        import sys
        sys.exit(1)

    # 2. Perform mandatory connection check with retries
    from sqlalchemy.exc import OperationalError
    max_retries = 5
    retry_delay = 3
    connected = False
    
    for attempt in range(1, max_retries + 1):
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            connected = True
            break
        except (OperationalError, Exception) as e:
            if attempt == max_retries:
                logger.error("CRITICAL DATABASE CONNECTION FAILURE: %s", str(e))
                logger.error("The application cannot start without a valid database connection.")
                import sys
                sys.exit(1)
            logger.warning("Database connection attempt %d failed. Retrying in %ds... Error: %s", attempt, retry_delay, str(e))
            time.sleep(retry_delay)

    try:
        inspector = inspect(engine)
        tables = inspector.get_table_names()
        logger.info("DATABASE TABLES FOUND: %s", ", ".join(tables) if tables else "NONE")
        
        missing_tables = [t for t in REQUIRED_TABLES if t not in tables]
        if missing_tables:
            logger.error("CRITICAL: Missing core tables: %s. Migrations did not run successfully.", ", ".join(missing_tables))
            import sys
            sys.exit(1)

        for table_name, required_columns in REQUIRED_COLUMNS.items():
            if table_name not in tables:
                logger.error("CRITICAL: Missing required table: %s. Latest migrations are not applied.", table_name)
                import sys
                sys.exit(1)
            existing_columns = {column["name"] for column in inspector.get_columns(table_name)}
            missing_columns = sorted(required_columns - existing_columns)
            if missing_columns:
                logger.error(
                    "CRITICAL: Missing required columns on %s: %s. Latest migrations are not applied.",
                    table_name,
                    ", ".join(missing_columns),
                )
                import sys
                sys.exit(1)
    except Exception as e:
        logger.error("CRITICAL DATABASE INSPECTION FAILURE: %s", str(e))
        import sys
        sys.exit(1)

@app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
def root_redirect():
    return RedirectResponse(url="/docs" if settings.docs_enabled else "/health")

@app.get("/health", tags=["System"])
def health_check():
    from datetime import datetime, timezone
    payload = {
        "status": "ok",
        "version": settings.VERSION,
        "uptime_seconds": round(time.time() - APP_STARTED_AT, 3),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "trace_id": get_trace_id(),
    }
    # Avoid advertising environment name publicly in production.
    if not settings.is_production:
        payload["environment"] = settings.ENVIRONMENT
    return payload

@app.get("/health/db", tags=["System"])
def health_db():
    try:
        start_time = time.perf_counter()
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
        return {
            "status": "ok", 
            "service": "database", 
            "latency_ms": latency_ms,
            "trace_id": get_trace_id()
        }
    except Exception as e:
        logger.error("DB Health Check Failed: %s", str(e))
        raise HTTPException(status_code=503, detail="Database connection failed")

@app.get("/health/ai", tags=["System"])
async def health_ai():
    if not settings.OPENROUTER_API_KEY:
        return {"status": "degraded", "service": "ai", "message": "API key missing", "trace_id": get_trace_id()}

    payload = {
        "status": "ok",
        "service": "ai",
        "provider": "openrouter",
        "trace_id": get_trace_id(),
    }
    if not settings.is_production:
        payload["model"] = settings.OPENROUTER_MODEL
    return payload

@app.get("/health/jira", tags=["System"])
def health_jira():
    # Jira health is usually per-user connection, so we just report if the service logic is ready
    return {"status": "ok", "service": "jira_integration", "trace_id": get_trace_id()}

@app.get("/metrics", tags=["System"])
def metrics():
    # Keep a minimal public liveness signal; detailed ops metrics live under /api/v1/monitoring/*.
    return {
        "status": "ok",
        "uptime_seconds": round(time.time() - APP_STARTED_AT, 3),
    }

app.include_router(api_router, prefix=settings.API_V1_STR)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
