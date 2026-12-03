"""Travel Buddy MVP - FastAPI Application Entry Point

Launch with: uvicorn main:app --reload --port 8000
Docs available at: http://localhost:8000/docs
"""

import logging
import sys
import os
import time
import traceback as tb_module
import uuid
from contextlib import asynccontextmanager

# Add project root to path for imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from config.settings import settings
from routers.trip_router import router as trip_router
from routers.ask_router import router as ask_router  # SPEC-25 trip-optional Ask

try:
    from routers.payment_router import router as payment_router
except ImportError:
    payment_router = None
from routers.signal_router import router as signal_router
from routers.alerts_router import router as alerts_router
from routers.notifications_router import router as notifications_router
from routers.debug_router import router as debug_router
from routers.me_router import router as me_router
from routers.consent_router import router as consent_router  # SPEC-43 Gap 7
from monitoring.error_log import error_log
from monitoring.redact import redact_secrets
from monitoring.validation_public import public_validation_errors
from monitoring.spend_circuit import SPEND_CAPPED, SpendCapped
from monitoring.payload_limits import PayloadLimitMiddleware
from monitoring.rate_limit import RateLimitMiddleware
from seed_data import seed_venues

# ==============================================================================
# Logging Configuration (SPEC-05: use logging, not print)
# ==============================================================================

# --- Logging (R12 compliant) --------------------------------------------------
# Root logger at WARNING: any new third-party dependency is silent by default.
# Only our own "travelbuddy" logger is raised. This eliminates the whack-a-mole
# of enumerating hpack/h2/httpcore/litellm/openai one by one.
#
# TB_LLM_DEBUG=true opts in verbose LLM payloads by raising LiteLLM + openai.
logging.basicConfig(
    level=logging.WARNING,
    format="%(asctime)s %(levelname)-8s %(name)s %(message)s",
)
logger = logging.getLogger("travelbuddy")
logger.setLevel(logging.DEBUG if settings.debug else logging.INFO)

# uvicorn's own loggers need INFO to show startup/request lines.
logging.getLogger("uvicorn").setLevel(logging.INFO)
logging.getLogger("uvicorn.access").setLevel(logging.INFO)
logging.getLogger("uvicorn.error").setLevel(logging.INFO)

# Opt-in: TB_LLM_DEBUG raises LLM loggers from WARNING to DEBUG.
if settings.llm_debug:
    for _llm_logger in ("LiteLLM", "litellm", "openai", "openai._base_client"):
        logging.getLogger(_llm_logger).setLevel(logging.DEBUG)

# Also suppress litellm's own verbose flag (separate from Python logging).
try:
    import litellm

    litellm.set_verbose = bool(settings.llm_debug)
    litellm.suppress_debug_info = not settings.llm_debug
except ImportError:
    pass

# ==============================================================================
# Lifespan (replaces deprecated @app.on_event("startup"))
# ==============================================================================


def assert_production_debug_off() -> None:
    """SPEC-43 Gap 10: refuse to start on Cloud Run with debug on.

    Cloud Run sets K_SERVICE. JWKS presence is not the signal: a local .env
    can carry JWKS together with TB_DEBUG.
    """
    if os.environ.get("K_SERVICE") and settings.debug:
        raise RuntimeError(
            "TB_DEBUG is not allowed on Cloud Run (K_SERVICE is set); refusing to start"
        )


@asynccontextmanager
async def _lifespan(app):
    """Application lifespan: startup logic runs before yield, shutdown after."""
    assert_production_debug_off()
    venue_count, venue_source = seed_venues()
    logger.info("=" * 60)
    logger.info("%s v%s", settings.app_name, settings.app_version)
    logger.info("Geo-fence: %s | Debug: %s", settings.geo_fence, settings.debug)
    logger.info("Venues loaded: %d (%s)", venue_count, venue_source)
    # Booleans only -- NEVER log key values.
    logger.info(
        "Config: llm_key_present=%s supabase_configured=%s jwt_auth=%s cors=%s",
        bool(settings.litellm_api_key),
        bool(getattr(settings, "supabase_url", None) and getattr(settings, "supabase_key", None)),
        bool(getattr(settings, "supabase_jwt_secret", None)),
        settings.cors_allowed_origins,
    )
    logger.info(
        "Guardrails: reroutes=%d/day cache=%.2f breaker=%d boost=%.2f",
        settings.max_daily_reroutes_free,
        settings.semantic_cache_threshold,
        settings.max_loop_depth,
        settings.sponsored_boost_multiplier,
    )
    logger.info("=" * 60)
    yield
    # Shutdown: nothing to clean up currently.


# ==============================================================================
# App Initialization
# ==============================================================================

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    lifespan=_lifespan,
    description=(
        "AI-powered travel companion backend. Dubai MVP.\n\n"
        "Features:\n"
        "- Continuous self-correcting itinerary state loop\n"
        "- Asymmetric model routing (light vs heavy)\n"
        "- Semantic caching to minimize LLM costs\n"
        "- Hybrid RAG search with sponsored boost\n"
        "- 5-reroute daily throttle for free users\n"
        "- Circuit breaker for runaway agent loops"
    ),
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS middleware for mobile app access
_origins = [o.strip() for o in settings.cors_allowed_origins.split(",") if o.strip()]
_allow_all = _origins == ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    # "*" + credentials is an invalid/unsafe combo. The API authenticates via
    # a Bearer header (not cookies), so credentials aren't needed for "*".
    allow_credentials=not _allow_all,
    allow_methods=["*"],
    allow_headers=["*"],
)

# SPEC-43 Gap 11: bound body size and JSON depth before any route runs.
# Added before the request_context middleware so that one stays outermost
# and the request_id is already set when this rejects.
app.add_middleware(PayloadLimitMiddleware)
# SPEC-43 Gap 11: per-identity and per-IP sliding window on mutating HTTP.
app.add_middleware(RateLimitMiddleware)

# Register routers
app.include_router(trip_router)
app.include_router(ask_router)
if payment_router:
    app.include_router(payment_router)
app.include_router(signal_router)
app.include_router(alerts_router)
app.include_router(notifications_router)
app.include_router(debug_router)
app.include_router(me_router)
app.include_router(consent_router)


# ==============================================================================
# Observability (SPEC-05)
# ==============================================================================


@app.middleware("http")
async def request_context_middleware(request: Request, call_next):
    """Attach a request_id and log method/path/status/duration for every request."""
    request_id = uuid.uuid4().hex[:12]
    request.state.request_id = request_id
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        # The exception handler below records details; log timing and re-raise.
        duration_ms = int((time.perf_counter() - started) * 1000)
        logger.error(
            "%s %s -> EXCEPTION in %dms request_id=%s",
            request.method,
            request.url.path,
            duration_ms,
            request_id,
        )
        raise
    duration_ms = int((time.perf_counter() - started) * 1000)
    logger.info(
        "%s %s -> %d in %dms request_id=%s",
        request.method,
        request.url.path,
        response.status_code,
        duration_ms,
        request_id,
    )
    response.headers["X-Request-ID"] = request_id
    return response


@app.exception_handler(SpendCapped)
async def spend_capped_handler(request: Request, exc: SpendCapped):
    """SPEC-43 Gap 11: provider-spend cap reached. Stable code only."""
    request_id = getattr(request.state, "request_id", "unknown")
    logger.warning(
        "Spend capped on %s %s request_id=%s", request.method, request.url.path, request_id
    )
    return JSONResponse(
        status_code=503,
        content={"detail": SPEND_CAPPED, "request_id": request_id},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Log the FULL traceback for any unhandled exception. No silent 500s."""
    request_id = getattr(request.state, "request_id", "unknown")
    tb = tb_module.format_exception(type(exc), exc, exc.__traceback__)
    # SPEC-43 Gap 10: never write keys or tokens to the log line.
    tb_str = redact_secrets("".join(tb))
    logger.error(
        "Unhandled %s on %s %s request_id=%s\n%s",
        type(exc).__name__,
        request.method,
        request.url.path,
        request_id,
        tb_str,
    )
    error_log.record(
        request_id=request_id,
        method=request.method,
        path=request.url.path,
        status=500,
        exc_type=type(exc).__name__,
        message=str(exc),
        traceback_str=tb_str,
    )
    # Response carries only the request_id -- never internal details.
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "request_id": request_id},
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Log validation failures -- this bug class (Pydantic extra field) cost hours.

    SPEC-40: When the error touches preferences.interest_ids, surface our
    typed invalid_interests error rather than Pydantic's generic list.
    """
    request_id = getattr(request.state, "request_id", "unknown")
    # SPEC-43 Gap 10: never echo, log, or ring-store request values. Only
    # type/loc/msg leave this handler.
    errors = exc.errors()
    public_errors = public_validation_errors(errors)
    logger.warning(
        "Validation error on %s %s request_id=%s: %s",
        request.method,
        request.url.path,
        request_id,
        public_errors,
    )
    error_log.record(
        request_id=request_id,
        method=request.method,
        path=request.url.path,
        status=422,
        exc_type="RequestValidationError",
        message=str(public_errors),
    )

    # Map typed field errors to domain-specific responses.
    # Scoped strictly to POST /api/v1/trip/create.
    _is_create = request.method == "POST" and request.url.path.endswith("/trip/create")
    if _is_create:
        _date_fields = frozenset({"start_date", "end_date"})
        for err in public_errors:
            loc = tuple(err.get("loc", ()))
            # Match (body, preferences, interest_ids, ...)
            if len(loc) >= 3 and loc[1] == "preferences" and loc[2] == "interest_ids":
                return JSONResponse(
                    status_code=422,
                    content={
                        "detail": {
                            "error": "invalid_interests",
                            "message": err.get("msg", ""),
                        },
                        "request_id": request_id,
                    },
                )
            # Match (body, start_date) or (body, end_date)
            if len(loc) >= 2 and loc[1] in _date_fields:
                return JSONResponse(
                    status_code=422,
                    content={
                        "detail": {
                            "error": "invalid_date",
                            "message": f"Malformed {loc[1]}: {err.get('msg', '')}",
                        },
                        "request_id": request_id,
                    },
                )

    return JSONResponse(
        status_code=422,
        content={"detail": public_errors, "request_id": request_id},
    )


@app.get("/")
async def root():
    """Root endpoint with API info."""
    return {
        "app": settings.app_name,
        "version": settings.app_version,
        "docs": "/docs",
        "health": "/api/v1/health",
        "geo_fence": settings.geo_fence,
    }


# ==============================================================================
# Run directly
# ==============================================================================

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
    )
