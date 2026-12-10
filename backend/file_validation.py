from pathlib import Path

import pymupdf
from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError


def validate_file(file_path: Path, password: str | None = None) -> None:
    if file_path.suffix.lower() == ".pdf":
        try:
            document = pymupdf.open(
                stream=file_path.read_bytes(),
                filetype="pdf",
            )
        except pymupdf.FileDataError as exc:
            raise HTTPException(
                status_code=400,
                detail="O arquivo PDF é inválido.",
            ) from exc
        with document:
            if document.needs_pass:
                if not password:
                    raise HTTPException(
                        status_code=422,
                        detail=(
                            "O PDF é protegido por senha. Informe a senha "
                            "do PDF e tente novamente."
                        ),
                    )
                if not document.authenticate(password):
                    raise HTTPException(
                        status_code=422,
                        detail="A senha informada para o PDF está incorreta.",
                    )
                # Guarda uma cópia sem senha para a visualização, o OCR e a IA.
                # A senha em si nunca é armazenada.
                file_path.write_bytes(
                    document.tobytes(encryption=pymupdf.PDF_ENCRYPT_NONE)
                )
            if document.page_count == 0:
                raise HTTPException(status_code=400, detail="O PDF está vazio.")
        return

    try:
        with Image.open(file_path) as image:
            image.verify()
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise HTTPException(
            status_code=400,
            detail="O arquivo de imagem é inválido.",
        ) from exc
