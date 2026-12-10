import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import config
from .database import init_db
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


config.validate_jwt_configuration()
config.configure_tesseract()
config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
init_db()

app = FastAPI(title="S.E.D.A. API", version="1.0.0")
allowed_origins = os.getenv(
    "SEDA_CORS_ORIGINS",
    "http://localhost:5500,http://127.0.0.1:5500",
)
if "*" in {origin.strip() for origin in allowed_origins.split(",")}:
    raise RuntimeError("SEDA_CORS_ORIGINS não pode conter wildcard (*).")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in allowed_origins.split(",")],
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.get("/")
def root() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(documents.router)
app.include_router(dashboard.router)
app.include_router(exports.router)
app.include_router(preview.router)
app.include_router(templates.router)
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(notifications.router)
