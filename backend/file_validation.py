from pathlib import Path

import pymupdf
from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError


def validate_file(file_path: Path) -> None:
    if file_path.suffix.lower() == ".pdf":
        try:
            with pymupdf.open(
                stream=file_path.read_bytes(),
                filetype="pdf",
            ) as document:
                if document.page_count == 0:
                    raise HTTPException(status_code=400, detail="O PDF está vazio.")
        except pymupdf.FileDataError as exc:
            raise HTTPException(
                status_code=400,
                detail="O arquivo PDF é inválido.",
            ) from exc
        return

    try:
        with Image.open(file_path) as image:
            image.verify()
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise HTTPException(
            status_code=400,
            detail="O arquivo de imagem é inválido.",
        ) from exc
