import json
import logging
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from .. import config
from ..database import (
    connect_db,
    get_document_row,
    read_document_fields,
    serialize_document,
    stored_file_path,
)
from ..extraction.llm import extract_document
from ..extraction.schemas import get_document_type, get_document_type_options
from ..file_validation import validate_file
from ..models import FieldsUpdate, ReextractionRequest


logger = logging.getLogger("seda")
router = APIRouter()


@router.post("/documents", status_code=201)
async def create_document(
    file: UploadFile = File(...),
    confirm_free_tier_privacy: bool = Form(False),
) -> dict:
    if not file.filename:
        raise HTTPException(status_code=400, detail="O arquivo não tem nome.")

    filename = Path(file.filename).name
    extension = Path(filename).suffix.lower()
    if extension not in config.ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=415,
            detail="Formato não permitido. Envie PDF, JPG ou PNG.",
        )

    content_type = file.content_type or "application/octet-stream"
    if (
        content_type not in config.ALLOWED_CONTENT_TYPES
        and content_type != "application/octet-stream"
    ):
        raise HTTPException(
            status_code=415,
            detail="O tipo do arquivo não corresponde aos formatos aceitos.",
        )

    doc_id = uuid.uuid4().hex
    file_path = config.UPLOAD_DIR / f"{doc_id}_{filename}"
    file_size = 0
    try:
        with file_path.open("wb") as destination:
            while chunk := await file.read(1024 * 1024):
                file_size += len(chunk)
                if file_size > config.MAX_FILE_SIZE:
                    raise HTTPException(
                        status_code=413,
                        detail="O arquivo ultrapassa o limite de 10 MB.",
                    )
                destination.write(chunk)
        if file_size == 0:
            raise HTTPException(status_code=400, detail="O arquivo está vazio.")
        validate_file(file_path)
    except HTTPException:
        file_path.unlink(missing_ok=True)
        raise
    except OSError as exc:
        file_path.unlink(missing_ok=True)
        logger.exception("Falha ao armazenar o arquivo enviado.")
        raise HTTPException(
            status_code=500,
            detail="Não foi possível armazenar o arquivo enviado.",
        ) from exc
    finally:
        await file.close()

    extraction_method = "classic"
    try:
        fields, extraction_method, ocr_error, document_type = await run_in_threadpool(
            extract_document,
            file_path,
            content_type,
            config.LLM_SETTINGS,
            confirm_free_tier_privacy,
            None,
        )
    except OSError as exc:
        file_path.unlink(missing_ok=True)
        logger.exception("Falha ao ler o documento %s", doc_id)
        raise HTTPException(
            status_code=500,
            detail="Não foi possível ler o arquivo enviado.",
        ) from exc

    uploaded_at = datetime.now().astimezone().isoformat()
    try:
        with connect_db() as conn:
            conn.execute(
                """
                INSERT INTO documents (
                    id, filename, status, uploaded_at, fields_json, file_path,
                    file_size, content_type, ocr_error, extraction_method,
                    document_type
                ) VALUES (?, ?, 'review', ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc_id,
                    filename,
                    uploaded_at,
                    json.dumps(fields, ensure_ascii=False),
                    str(file_path),
                    file_size,
                    content_type,
                    ocr_error,
                    extraction_method,
                    document_type,
                ),
            )
    except sqlite3.Error as exc:
        file_path.unlink(missing_ok=True)
        logger.exception("Falha ao salvar documento %s no banco de dados", doc_id)
        raise HTTPException(
            status_code=500,
            detail="Não foi possível salvar o documento.",
        ) from exc

    return {
        "id": doc_id,
        "filename": filename,
        "status": "review",
        "uploaded_at": uploaded_at,
        "size": file_size,
        "content_type": content_type,
        "ocr_error": ocr_error,
        "extraction_method": extraction_method,
        "document_type": document_type,
        "fields": fields,
    }


@router.get("/documents")
def list_documents(include_fields: bool = False) -> list[dict]:
    with connect_db() as conn:
        rows = conn.execute(
            """
            SELECT id, filename, status, uploaded_at, fields_json, file_size,
                   content_type, ocr_error, extraction_method, document_type,
                   file_path
            FROM documents
            ORDER BY uploaded_at DESC
            """
        ).fetchall()
    return [
        serialize_document(
            row,
            include_fields=include_fields,
            include_raw_text=False,
        )
        for row in rows
    ]


@router.get("/documents/{doc_id}")
def get_document(doc_id: str) -> dict:
    return serialize_document(get_document_row(doc_id), include_fields=True)


@router.get("/document-types")
def list_document_types() -> list[dict]:
    return get_document_type_options()


@router.post("/documents/{doc_id}/reextract")
async def reextract_document(
    doc_id: str,
    request: ReextractionRequest,
) -> dict:
    if get_document_type(request.document_type) is None:
        raise HTTPException(
            status_code=422,
            detail="Tipo de documento não reconhecido.",
        )

    row = get_document_row(doc_id)
    if row["status"] != "review":
        raise HTTPException(
            status_code=409,
            detail="Somente documentos pendentes podem ser reextraídos.",
        )
    file_path = stored_file_path(row["file_path"])
    if file_path is None or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Arquivo não encontrado.")
    try:
        file_path.resolve().relative_to(config.UPLOAD_DIR.resolve())
    except ValueError as exc:
        logger.error("Caminho de arquivo fora da pasta de uploads para %s", doc_id)
        raise HTTPException(
            status_code=500,
            detail="O arquivo associado ao documento está inválido.",
        ) from exc

    try:
        fields, extraction_method, ocr_error, document_type = await run_in_threadpool(
            extract_document,
            file_path,
            row["content_type"],
            config.LLM_SETTINGS,
            request.confirm_free_tier_privacy,
            request.document_type,
        )
    except OSError as exc:
        logger.exception("Falha ao ler o documento %s para reextração", doc_id)
        raise HTTPException(
            status_code=500,
            detail="Não foi possível ler o arquivo para reextração.",
        ) from exc

    try:
        with connect_db() as conn:
            conn.execute(
                """
                UPDATE documents
                SET fields_json = ?, extraction_method = ?, document_type = ?,
                    ocr_error = ?
                WHERE id = ?
                """,
                (
                    json.dumps(fields, ensure_ascii=False),
                    extraction_method,
                    document_type,
                    ocr_error,
                    doc_id,
                ),
            )
    except sqlite3.Error as exc:
        logger.exception("Falha ao salvar a reextração do documento %s", doc_id)
        raise HTTPException(
            status_code=500,
            detail="Não foi possível salvar a reextração do documento.",
        ) from exc

    return serialize_document(get_document_row(doc_id), include_fields=True)


@router.put("/documents/{doc_id}")
def update_document(doc_id: str, update: FieldsUpdate) -> dict:
    current = get_document_row(doc_id)
    existing_fields = read_document_fields(current)
    existing_by_key = {field["key"]: field for field in existing_fields}
    fields = []
    for field in update.fields:
        updated_field = field.model_dump(exclude_none=True)
        previous_field = existing_by_key.get(field.key, {})
        for metadata_key in ("confidence", "source_snippet"):
            if metadata_key not in updated_field and metadata_key in previous_field:
                updated_field[metadata_key] = previous_field[metadata_key]
        fields.append(updated_field)
    if not any(field["key"] == "texto_bruto" for field in fields):
        fields.extend(
            field for field in existing_fields if field.get("key") == "texto_bruto"
        )

    with connect_db() as conn:
        cursor = conn.execute(
            """
            UPDATE documents
            SET fields_json = ?, status = ?, ocr_error = NULL
            WHERE id = ?
            """,
            (
                json.dumps(fields, ensure_ascii=False),
                update.status,
                doc_id,
            ),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Documento não encontrado.")

    return {
        "message": "Documento atualizado com sucesso.",
        "id": doc_id,
        "status": update.status,
    }


@router.delete("/documents/{doc_id}")
def delete_document(doc_id: str) -> dict[str, str]:
    row = get_document_row(doc_id)
    file_path = stored_file_path(row["file_path"])
    if file_path is not None:
        try:
            file_path.resolve().relative_to(config.UPLOAD_DIR.resolve())
        except ValueError as exc:
            logger.error("Caminho de arquivo fora da pasta de uploads: %s", file_path)
            raise HTTPException(
                status_code=500,
                detail="O arquivo associado ao documento está inválido.",
            ) from exc

    with connect_db() as conn:
        conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))

    files_to_remove = [config.UPLOAD_DIR / f"export_{doc_id}.xlsx"]
    if file_path is not None:
        files_to_remove.insert(0, file_path)
    for path in files_to_remove:
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            logger.exception("Falha ao remover arquivo associado a %s", doc_id)
            raise HTTPException(
                status_code=500,
                detail=(
                    "O registro foi removido, mas não foi possível remover "
                    "um arquivo associado."
                ),
            ) from exc
    return {"message": "Documento excluído com sucesso.", "id": doc_id}


@router.get("/files/{doc_id}")
def get_file(doc_id: str) -> FileResponse:
    row = get_document_row(doc_id)
    file_path = stored_file_path(row["file_path"])
    if file_path is None or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Arquivo não encontrado.")
    try:
        file_path.resolve().relative_to(config.UPLOAD_DIR.resolve())
    except ValueError as exc:
        logger.error("Caminho de arquivo fora da pasta de uploads: %s", file_path)
        raise HTTPException(
            status_code=500,
            detail="O arquivo associado ao documento está inválido.",
        ) from exc
    return FileResponse(
        file_path,
        media_type=serialize_document(row)["content_type"],
        filename=row["filename"],
        content_disposition_type="inline",
    )
