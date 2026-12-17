import logging
import os
import time
import uuid

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import config
from .auth.deps import get_current_user
from .database import connect_db, init_db
from .version import APP_VERSION
from .routes import (
    auth,
    dashboard,
    documents,
    exports,
    notifications,
    preview,
    templates,
    users,
)


logger = logging.getLogger("seda")
config.validate_jwt_configuration()
config.configure_tesseract()
config.retention_days()  # valida a configuração na inicialização
config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
config.DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
init_db()
try:
    from .retention import purge_expired_documents

    purge_expired_documents()
except Exception:
    logger.exception("Falha na limpeza de retenção na inicialização.")

app = FastAPI(
    title="S.E.D.A.",
    version=APP_VERSION,
    description=(
        "Extração de documentos com Gemini como motor principal, "
        "Tesseract/local como fallback e revisão humana antes da planilha."
    ),
)
allowed_origins = os.getenv(
    "SEDA_CORS_ORIGINS",
    "http://localhost:5500,http://127.0.0.1:5500,http://localhost:8000,http://127.0.0.1:8000",
)
origins = [origin.strip() for origin in allowed_origins.split(",") if origin.strip()]
if "*" in origins:
    raise RuntimeError("SEDA_CORS_ORIGINS não pode conter wildcard (*).")
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
    expose_headers=["X-Total-Count", "X-Limit", "X-Offset", "X-Request-ID"],
)
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.middleware("http")
async def security_and_request_id(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
    started = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault(
        "Permissions-Policy", "camera=(self), microphone=(), geolocation=()"
    )
    # A interface é própria e sem CDN; blobs são usados para preview/download.
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; img-src 'self' blob: data:; "
        "style-src 'self' 'unsafe-inline'; script-src 'self'; "
        "connect-src 'self' http://localhost:8000 http://127.0.0.1:8000; "
        "frame-src 'self' blob:; object-src 'none'; base-uri 'self'",
    )
    if request.url.path.startswith(("/documents", "/files", "/export", "/auth")):
        response.headers.setdefault("Cache-Control", "private, no-store")
    logger.info(
        "%s %s -> %s (%.0f ms) [%s]",
        request.method,
        request.url.path,
        response.status_code,
        (time.perf_counter() - started) * 1000,
        request_id,
    )
    return response


@app.get("/", include_in_schema=False)
def root():
    if (config.FRONTEND_DIR / "index.html").is_file():
        return RedirectResponse("/index.html")
    return {"status": "ok", "version": app.version}


@app.get("/health/live", tags=["system"])
def health_live() -> dict:
    return {"status": "ok", "version": app.version}


@app.get("/health/ready", tags=["system"])
def health_ready() -> JSONResponse:
    checks: dict[str, bool] = {}
    try:
        with connect_db() as conn:
            conn.execute("SELECT 1").fetchone()
        checks["database"] = True
    except Exception:
        logger.exception("Healthcheck: banco indisponível")
        checks["database"] = False
    checks["uploads_writable"] = config.UPLOAD_DIR.is_dir() and os.access(
        config.UPLOAD_DIR, os.W_OK
    )
    checks["gemini_configured"] = bool(
        config.LLM_SETTINGS.provider == "gemini" and config.LLM_SETTINGS.api_key
    )
    checks["tesseract_available"] = config.tesseract_available()
    ready = checks["database"] and checks["uploads_writable"]
    return JSONResponse(
        {
            "status": "ready" if ready else "not_ready",
            "version": app.version,
            "checks": checks,
        },
        status_code=200 if ready else 503,
    )


@app.get("/system/status", tags=["system"])
def system_status(user: dict = Depends(get_current_user)) -> dict:
    settings = config.LLM_SETTINGS
    languages = config.tesseract_languages()
    return {
        "version": app.version,
        "extraction": {
            "primary": ("gemini" if settings.provider == "gemini" else "tesseract_local"),
            "fallback": ("tesseract_local" if settings.provider == "gemini" else None),
            "provider_configured": settings.provider,
            "gemini_configured": bool(settings.provider == "gemini" and settings.api_key),
            "gemini_model": settings.model,
            "data_tier": settings.data_tier,
            "free_tier_confirmation_required": bool(
                settings.provider == "gemini" and settings.api_key and settings.data_tier == "free"
            ),
        },
        "tesseract": {
            "available": config.tesseract_available(),
            "languages": languages,
            "portuguese_available": "por" in languages,
        },
        "limits": {
            "max_file_size_mb": config.MAX_FILE_SIZE // (1024 * 1024),
            "max_pdf_pages": config.MAX_PDF_PAGES,
        },
        "user_role": user["role"],
    }


app.include_router(documents.router)
app.include_router(dashboard.router)
app.include_router(exports.router)
app.include_router(preview.router)
app.include_router(templates.router)
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(notifications.router)

# Frontend na mesma origem: um processo, uma porta, sem CORS no uso normal.
# Montado por último para nunca sombrear rotas da API.
if config.FRONTEND_DIR.is_dir():
    app.mount(
        "/",
        StaticFiles(directory=config.FRONTEND_DIR, html=True),
        name="frontend",
    )
