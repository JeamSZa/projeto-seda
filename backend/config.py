import logging
import os
import shutil
from pathlib import Path

import pytesseract
from dotenv import load_dotenv

from .extraction.llm import LLMSettings


BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR.parent / ".env")

LLM_SETTINGS = LLMSettings.from_environment()
JWT_SECRET = os.getenv("SEDA_JWT_SECRET", "")
JWT_EXPIRE_MINUTES = int(os.getenv("SEDA_JWT_EXPIRE_MINUTES", "60"))


def validate_jwt_configuration() -> None:
    if len(JWT_SECRET) < 32:
        raise RuntimeError(
            "SEDA_JWT_SECRET é obrigatório e deve ter pelo menos 32 caracteres."
        )
    if JWT_EXPIRE_MINUTES <= 0:
        raise RuntimeError("SEDA_JWT_EXPIRE_MINUTES deve ser maior que zero.")


def configured_path(variable: str, default: Path) -> Path:
    value = os.getenv(variable)
    path = Path(value) if value else default
    return path if path.is_absolute() else BASE_DIR / path


DATABASE_PATH = configured_path("SEDA_DATABASE_PATH", BASE_DIR / "app.db")
UPLOAD_DIR = configured_path("SEDA_UPLOAD_DIR", BASE_DIR / "uploads")
MAX_FILE_SIZE = 10 * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_CONTENT_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/webp",
}

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("seda")


def configure_tesseract() -> None:
    tesseract_cmd = os.getenv("TESSERACT_CMD") or shutil.which("tesseract")
    if not tesseract_cmd:
        install_directories = [
            Path(os.getenv("ProgramFiles", r"C:\Program Files")),
            Path(os.getenv("ProgramFiles(x86)", r"C:\Program Files (x86)")),
            Path(os.getenv("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
            / "Programs",
        ]
        tesseract_cmd = next(
            (
                str(candidate)
                for directory in install_directories
                if (
                    candidate := directory / "Tesseract-OCR" / "tesseract.exe"
                ).is_file()
            ),
            None,
        )

    if not tesseract_cmd:
        logger.warning(
            "Tesseract was not found on PATH or in common Windows install "
            "locations; OCR for images and scanned PDFs is unavailable."
        )
        return

    pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
    try:
        languages = pytesseract.get_languages(config="")
    except (pytesseract.TesseractNotFoundError, pytesseract.TesseractError) as exc:
        logger.warning(
            "Tesseract could not be initialized at %s: %s",
            tesseract_cmd,
            exc,
        )
        return

    logger.info(
        "Tesseract initialized at %s; available languages: %s",
        tesseract_cmd,
        languages,
    )
    if "por" not in languages:
        logger.warning(
            "Portuguese language data ('por') is missing from the Tesseract "
            "installation; OCR of Portuguese documents may fail."
        )


def tesseract_available() -> bool:
    try:
        pytesseract.get_tesseract_version()
    except Exception:
        return False
    return True
