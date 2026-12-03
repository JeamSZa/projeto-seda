import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import config
from .database import init_db
from .routes import dashboard, documents, exports


config.configure_tesseract()
config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
init_db()

app = FastAPI(title="S.E.D.A. API", version="1.0.0")
allowed_origins = os.getenv(
    "SEDA_CORS_ORIGINS",
    "http://localhost:5500,http://127.0.0.1:5500",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in allowed_origins.split(",")],
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type"],
)


@app.get("/")
def root() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(documents.router)
app.include_router(dashboard.router)
app.include_router(exports.router)
