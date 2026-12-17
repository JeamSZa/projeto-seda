from pathlib import Path

import pymupdf
from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError

from . import config


def _detect_content_type(header: bytes) -> str | None:
    if header.startswith(b"%PDF-"):
        return "application/pdf"
    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "image/webp"
    return None


def validate_file(file_path: Path, password: str | None = None) -> dict:
    """Valida conteúdo real e devolve MIME canônico e número de páginas."""
    with file_path.open("rb") as source:
        detected = _detect_content_type(source.read(32))
    extension = file_path.suffix.lower()
    expected = {
        ".pdf": "application/pdf",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
    }.get(extension)
    if detected is None or detected != expected:
        raise HTTPException(
            status_code=400,
            detail="O conteúdo do arquivo não corresponde ao formato informado.",
        )

    if detected == "application/pdf":
        try:
            document = pymupdf.open(stream=file_path.read_bytes(), filetype="pdf")
        except pymupdf.FileDataError as exc:
            raise HTTPException(status_code=400, detail="O arquivo PDF é inválido.") from exc
        with document:
            if document.needs_pass:
                if not password:
                    raise HTTPException(
                        status_code=422,
                        detail=(
                            "O PDF é protegido por senha. Informe a senha do PDF e tente novamente."
                        ),
                    )
                if not document.authenticate(password):
                    raise HTTPException(
                        status_code=422,
                        detail="A senha informada para o PDF está incorreta.",
                    )
                # A senha não é armazenada. A cópia local fica sem a proteção
                # original para visualização, OCR e Gemini; proteja o disco.
                file_path.write_bytes(document.tobytes(encryption=pymupdf.PDF_ENCRYPT_NONE))
            if document.page_count == 0:
                raise HTTPException(status_code=400, detail="O PDF está vazio.")
            if document.page_count > config.MAX_PDF_PAGES:
                raise HTTPException(
                    status_code=413,
                    detail=(
                        f"O PDF tem {document.page_count} páginas; o limite é "
                        f"{config.MAX_PDF_PAGES} por arquivo."
                    ),
                )
            for page in document:
                # Evita páginas gigantes que explodem ao renderizar/OCRizar.
                width = page.rect.width / 72 * 200
                height = page.rect.height / 72 * 200
                if width * height > config.MAX_IMAGE_PIXELS:
                    raise HTTPException(
                        status_code=413,
                        detail="Uma página do PDF é grande demais para processamento.",
                    )
            return {"content_type": detected, "page_count": document.page_count}

    try:
        with Image.open(file_path) as image:
            image_format = (image.format or "").upper()
            width, height = image.size
            image.verify()
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise HTTPException(status_code=400, detail="O arquivo de imagem é inválido.") from exc
    expected_format = {
        "image/jpeg": "JPEG",
        "image/png": "PNG",
        "image/webp": "WEBP",
    }[detected]
    if image_format != expected_format:
        raise HTTPException(
            status_code=400,
            detail="O conteúdo da imagem não corresponde ao formato informado.",
        )
    if (
        width <= 0
        or height <= 0
        or max(width, height) > config.MAX_IMAGE_SIDE
        or width * height > config.MAX_IMAGE_PIXELS
    ):
        raise HTTPException(
            status_code=413,
            detail="A imagem tem dimensões grandes demais para processamento.",
        )
    return {"content_type": detected, "page_count": 1}
