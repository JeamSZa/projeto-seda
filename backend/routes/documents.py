import json
import logging
import sqlite3
import uuid
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from .. import config
<<<<<<< HEAD
from ..auth.deps import audit, authorized_document_row, get_current_user
=======
from ..auth.deps import audit, authorized_document_row, get_current_user, require_roles
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
from ..database import (
    connect_db,
    get_document_row,
    read_document_fields,
    serialize_document,
    stored_file_path,
)
from ..extraction.llm import ExtractionFailure, LLMSettings, extract_document
from ..extraction.schemas import (
    DEFAULT_DOCUMENT_TYPE,
    get_document_type,
    get_document_type_options,
)
from ..file_validation import validate_file
from ..models import FieldsUpdate, ReextractionRequest
from ..notifications import notify


logger = logging.getLogger("seda")
router = APIRouter(dependencies=[Depends(get_current_user)])
LOW_CONFIDENCE_THRESHOLD = 0.8
EXTRACTION_FAILURE_DETAILS = {
    "configuration_error": (
        "A configuração da Gemini API está incompleta ou inválida. "
        "Confira o provedor, a chave e o modelo configurados."
    ),
    "invalid_credentials": (
        "A chave da Gemini API foi rejeitada. Confira a configuração da API."
    ),
    "permission_denied": (
        "O Google não autorizou o projeto ou a chave Gemini. "
        "Confira as permissões e restrições da API."
    ),
    "rate_limited": (
        "A Gemini API limitou a solicitação. Aguarde e tente novamente."
    ),
    "model_unavailable": (
        "O modelo Gemini configurado não está disponível. Confira a configuração."
    ),
    "timeout": "A Gemini API excedeu o tempo limite. Tente novamente.",
    "provider_unavailable": (
        "A Gemini API está temporariamente indisponível. "
        "Aguarde alguns minutos e tente novamente."
    ),
    "invalid_response": (
        "A Gemini API retornou uma resposta inválida. Tente novamente."
    ),
    "request_failed": "A solicitação à Gemini API falhou. Tente novamente.",
}


def parse_requested_columns(serialized: str) -> list[str]:
    try:
        values = json.loads(serialized)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=422,
            detail="As colunas devem ser enviadas como uma lista JSON.",
        ) from exc
    if not isinstance(values, list) or any(not isinstance(item, str) for item in values):
        raise HTTPException(
            status_code=422,
            detail="As colunas devem ser uma lista de nomes de texto.",
        )
    columns = [item.strip() for item in values]
    if any(not item or len(item) > 100 for item in columns):
        raise HTTPException(
            status_code=422,
            detail="Cada coluna precisa ter entre 1 e 100 caracteres.",
        )
    if len(columns) > 20:
        raise HTTPException(
            status_code=422,
            detail="Informe no máximo 20 colunas.",
        )
    if len({item.casefold() for item in columns}) != len(columns):
        raise HTTPException(
            status_code=422,
            detail="Os nomes das colunas precisam ser únicos.",
        )
    return columns


def validate_extraction_request(
    extraction_mode: str,
    requested_columns: list[str],
    confirm_free_tier_privacy: bool,
    row_layout: str = "single",
) -> None:
    if row_layout == "multiple" and extraction_mode == "standard":
        raise HTTPException(
            status_code=422,
            detail=(
                "A extração de várias linhas exige colunas definidas por você "
                "ou sugeridas pela IA."
            ),
        )
    if len(requested_columns) > 20 or any(
        not column.strip() or len(column.strip()) > 100
        for column in requested_columns
    ):
        raise HTTPException(
            status_code=422,
            detail="Informe até 20 nomes de coluna com 1 a 100 caracteres cada.",
        )
    if len({column.strip().casefold() for column in requested_columns}) != len(
        requested_columns
    ):
        raise HTTPException(
            status_code=422,
            detail="Os nomes das colunas precisam ser únicos.",
        )
    if extraction_mode == "standard":
        if requested_columns:
            raise HTTPException(
                status_code=422,
                detail="O modo padrão não aceita colunas personalizadas.",
            )
        return
    if extraction_mode == "custom" and not requested_columns:
        raise HTTPException(
            status_code=422,
            detail="Informe ao menos uma coluna para a extração personalizada.",
        )
    if extraction_mode == "auto" and requested_columns:
        raise HTTPException(
            status_code=422,
            detail="O modo automático não aceita uma lista de colunas.",
        )
    if (
        config.LLM_SETTINGS.provider == "gemini"
        and config.LLM_SETTINGS.api_key
        and config.LLM_SETTINGS.data_tier == "free"
        and not confirm_free_tier_privacy
    ):
        raise HTTPException(
            status_code=428,
            detail=(
                "Confirme que o arquivo é sintético ou anonimizado antes de "
                "enviá-lo ao Gemini no tier gratuito."
            ),
        )


TRANSIENT_FAILURES = {"rate_limited", "timeout", "provider_unavailable"}
FAILURE_STATUS_CODES = {
    "configuration_error": 400,
<<<<<<< HEAD
    "invalid_credentials": 502,
=======
    "invalid_credentials": 401,
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
    "permission_denied": 403,
    "model_unavailable": 404,
    "invalid_response": 502,
    "request_failed": 400,
}


def extraction_failure_response(exc: ExtractionFailure) -> HTTPException:
    status_code = 503 if exc.reason in TRANSIENT_FAILURES else FAILURE_STATUS_CODES.get(
        exc.reason,
        400,
    )
    headers = None
    if status_code == 503:
        headers = {"Retry-After": str(exc.retry_after_seconds or 30)}
    return HTTPException(
        status_code=status_code,
        detail=EXTRACTION_FAILURE_DETAILS.get(
            exc.reason,
            "A extração não foi concluída. Confira a configuração e tente novamente.",
        ),
        headers=headers,
    )


def fallback_reason_message(reason: str) -> str:
    reason_messages = {
        "rate_limited": "A Gemini API limitou a solicitação.",
        "timeout": "A Gemini API excedeu o tempo limite.",
        "provider_unavailable": "A Gemini API está temporariamente indisponível.",
    }
    return (
        reason_messages.get(reason, "A Gemini API está temporariamente indisponível.")
        + " Resultado obtido pela extração local."
    )


def notify_extraction_result(
    owner_id: int | None,
    document_id: str,
    filename: str,
    status: str,
    fields: list[dict],
    extraction_source: str | None,
    is_new_document: bool = False,
) -> None:
    if status == "erro_extracao":
        if owner_id is not None:
            notify(
                owner_id,
                "extraction_failed",
                "Falha na extração",
                f"{filename} não pôde ser extraído (status: {status}).",
                document_id,
            )
        return

    if owner_id is not None:
        used_fallback = extraction_source == "local_fallback"
        notify(
            owner_id,
            "extraction_fallback" if used_fallback else "extraction_completed",
            "Extração concluída com modo local" if used_fallback else "Extração concluída",
            f"{filename} foi processado (status: {status}).",
            document_id,
        )
    if is_new_document:
        notify(
            "admin",
            "document_pending_review",
            "Novo documento aguardando revisão",
            f"{filename} está aguardando revisão (status: {status}).",
            document_id,
        )
    if any(
        isinstance(field.get("confidence"), (int, float))
        and field["confidence"] < LOW_CONFIDENCE_THRESHOLD
        for field in fields
    ):
        notify(
            "admin",
            "low_confidence",
            "Documento com campos de baixa confiança",
            f"{filename} está aguardando revisão de campos de baixa confiança "
            f"(status: {status}).",
            document_id,
        )


async def run_extraction(
    file_path: Path,
    content_type: str,
    settings: LLMSettings,
    confirm_free_tier_privacy: bool,
    document_type: str | None,
    extraction_mode: str,
    requested_columns: list[str] | None,
    row_layout: str,
    use_local_fallback: bool = False,
) -> tuple[list[dict], str, str | None, str, str, str | None, str | None]:
    extraction_settings = (
        replace(settings, provider="classic")
        if use_local_fallback
        else settings
    )
    layout_options = {"row_layout": "multiple"} if row_layout == "multiple" else {}
    try:
        result = await run_in_threadpool(
            extract_document,
            file_path,
            content_type,
            extraction_settings,
            confirm_free_tier_privacy,
            document_type,
            extraction_mode,
            requested_columns if extraction_mode == "custom" else None,
            **layout_options,
        )
    except ExtractionFailure as exc:
        if extraction_mode != "standard" or exc.reason not in TRANSIENT_FAILURES:
            raise
        logger.warning(
            "Gemini indisponível (%s); usando extração local.",
            exc.reason,
        )
        result = await run_in_threadpool(
            extract_document,
            file_path,
            content_type,
            replace(settings, provider="classic"),
            confirm_free_tier_privacy,
            document_type,
            "standard",
        )
        return (
            *result,
            "local_fallback",
            fallback_reason_message(exc.reason),
            fallback_reason_message(exc.reason),
        )
    fields, extraction_method, ocr_error, resolved_type = result
    source = "local" if extraction_settings.provider == "classic" or extraction_method == "classic" else "gemini"
    return fields, extraction_method, ocr_error, resolved_type, source, None, None


@router.post("/documents", status_code=201)
async def create_document(
    request: Request,
    file: UploadFile = File(...),
    confirm_free_tier_privacy: bool = Form(False),
    extraction_mode: Literal["standard", "custom", "auto"] = Form("standard"),
    requested_columns: str = Form("[]"),
    row_layout: Literal["single", "multiple"] = Form("single"),
    pdf_password: str = Form(""),
    user: dict = Depends(get_current_user),
) -> dict:
    columns = parse_requested_columns(requested_columns)
    validate_extraction_request(
        extraction_mode,
        columns,
        confirm_free_tier_privacy,
        row_layout,
    )
    if not file.filename:
        raise HTTPException(status_code=400, detail="O arquivo não tem nome.")

    filename = Path(file.filename).name
    extension = Path(filename).suffix.lower()
    if extension not in config.ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=415,
            detail="Formato não permitido. Envie PDF, JPG, PNG ou WebP.",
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
        validate_file(file_path, pdf_password or None)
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
    extraction_source: str | None = None
    fallback_reason: str | None = None
    warnings: list[str] = []
    deferred_failure: ExtractionFailure | None = None
    status = "review"
    extraction_completed = False
    try:
        (
            fields,
            extraction_method,
            ocr_error,
            document_type,
            extraction_source,
            fallback_reason,
            warning,
        ) = await run_extraction(
            file_path,
            content_type,
            config.LLM_SETTINGS,
            confirm_free_tier_privacy,
            None,
            extraction_mode,
            columns if extraction_mode == "custom" else None,
            row_layout,
        )
        extraction_completed = True
        if warning:
            warnings.append(warning)
    except ExtractionFailure as exc:
        logger.warning(
            "Extração Gemini não concluída (%s) para o documento %s.",
            exc.reason,
            doc_id,
        )
        if extraction_mode not in ("custom", "auto"):
            raise extraction_failure_response(exc) from None
        fields = []
        ocr_error = None
        document_type = DEFAULT_DOCUMENT_TYPE
        status = "erro_extracao"
        deferred_failure = exc
        extraction_completed = True
    except OSError as exc:
        logger.exception("Falha ao ler o documento %s", doc_id)
        raise HTTPException(
            status_code=500,
            detail="Não foi possível ler o arquivo enviado.",
        ) from exc
    finally:
        if not extraction_completed:
            file_path.unlink(missing_ok=True)

    uploaded_at = datetime.now().astimezone().isoformat()
    try:
        with connect_db() as conn:
            conn.execute(
                """
                INSERT INTO documents (
                    id, filename, status, uploaded_at, fields_json, file_path,
                    file_size, content_type, ocr_error, extraction_method,
                    document_type, extraction_mode, requested_columns_json,
                    row_layout, owner_id, extraction_source, fallback_reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc_id,
                    filename,
                    status,
                    uploaded_at,
                    json.dumps(fields, ensure_ascii=False),
                    file_path.name,
                    file_size,
                    content_type,
                    ocr_error,
                    extraction_method,
                    document_type,
                    extraction_mode,
                    json.dumps(
                        columns if extraction_mode == "custom" else [],
                        ensure_ascii=False,
                    ),
                    row_layout,
                    user["id"],
                    extraction_source,
                    fallback_reason,
                ),
            )
    except sqlite3.Error as exc:
        file_path.unlink(missing_ok=True)
        logger.exception("Falha ao salvar documento %s no banco de dados", doc_id)
        raise HTTPException(
            status_code=500,
            detail="Não foi possível salvar o documento.",
        ) from exc

    audit("document_uploaded", user["id"], request, doc_id)
    notify_extraction_result(
        user["id"],
        doc_id,
        filename,
        status,
        fields,
        extraction_source,
        is_new_document=True,
    )
    response = {
        "id": doc_id,
        "filename": filename,
        "status": status,
        "uploaded_at": uploaded_at,
        "size": file_size,
        "content_type": content_type,
        "ocr_error": ocr_error,
        "extraction_method": extraction_method,
        "document_type": document_type,
        "extraction_mode": extraction_mode,
        "requested_columns": columns if extraction_mode == "custom" else [],
        "row_layout": row_layout,
        "fields": fields,
        "extraction_source": extraction_source,
        "fallback_reason": fallback_reason,
        "warnings": warnings,
    }
    if deferred_failure is not None:
        response = extraction_failure_response(deferred_failure)
        response.detail = {
            "message": response.detail,
            "document_id": doc_id,
            "status": status,
        }
        raise response
    return response


@router.get("/documents")
def list_documents(
    include_fields: bool = False,
    user: dict = Depends(get_current_user),
) -> list[dict]:
    owner_filter = " WHERE owner_id = ?" if user["role"] == "user" else ""
    with connect_db() as conn:
        rows = conn.execute(
            f"""
            SELECT id, filename, status, uploaded_at, fields_json, file_size,
                   content_type, ocr_error, extraction_method, document_type,
                   file_path, extraction_mode, requested_columns_json, row_layout,
                   extraction_source, fallback_reason
            FROM documents
            {owner_filter}
            ORDER BY uploaded_at DESC
            """,
            (user["id"],) if owner_filter else (),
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
def get_document(
    doc_id: str,
    user: dict = Depends(get_current_user),
) -> dict:
    return serialize_document(
        authorized_document_row(doc_id, user), include_fields=True
    )


@router.get("/document-types")
def list_document_types() -> list[dict]:
    return get_document_type_options()


<<<<<<< HEAD
@router.post("/documents/{doc_id}/reextract")
=======
@router.post(
    "/documents/{doc_id}/reextract",
    dependencies=[Depends(require_roles("admin", "super_admin"))],
)
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
async def reextract_document(
    doc_id: str,
    payload: ReextractionRequest,
    request: Request,
    user: dict = Depends(get_current_user),
) -> dict:
    if get_document_type(payload.document_type) is None:
        raise HTTPException(
            status_code=422,
            detail="Tipo de documento não reconhecido.",
        )

    row = authorized_document_row(doc_id, user)
    if row["status"] not in ("review", "erro_extracao"):
        raise HTTPException(
            status_code=409,
            detail="Somente documentos pendentes ou com erro podem ser reextraídos.",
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
        requested_columns = payload.requested_columns
        if payload.use_local_fallback and payload.extraction_mode != "standard":
            raise HTTPException(
                status_code=422,
                detail="A extração local explícita só pode usar o modo padrão.",
            )
        validate_extraction_request(
            payload.extraction_mode,
            requested_columns,
            payload.confirm_free_tier_privacy,
            payload.row_layout,
        )
        (
            fields,
            extraction_method,
            ocr_error,
            document_type,
            extraction_source,
            fallback_reason,
            warning,
        ) = await run_extraction(
            file_path,
            row["content_type"],
            config.LLM_SETTINGS,
            payload.confirm_free_tier_privacy,
            payload.document_type,
            payload.extraction_mode,
            requested_columns if payload.extraction_mode == "custom" else None,
            payload.row_layout,
            payload.use_local_fallback,
        )
    except ExtractionFailure as exc:
        logger.warning(
            "Reextração Gemini não concluída (%s) para o documento %s.",
            exc.reason,
            doc_id,
        )
        if payload.extraction_mode in ("custom", "auto"):
            with connect_db() as conn:
                conn.execute(
                    """
                    UPDATE documents
                    SET status = 'erro_extracao', extraction_source = NULL,
                        fallback_reason = NULL
                    WHERE id = ?
                    """,
                    (doc_id,),
                )
            notify_extraction_result(
                row["owner_id"],
                doc_id,
                row["filename"],
                "erro_extracao",
                [],
                None,
            )
        raise extraction_failure_response(exc) from None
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
                    ocr_error = ?, extraction_mode = ?, requested_columns_json = ?,
                    row_layout = ?, status = 'review', extraction_source = ?,
                    fallback_reason = ?
                WHERE id = ?
                """,
                (
                    json.dumps(fields, ensure_ascii=False),
                    extraction_method,
                    document_type,
                    ocr_error,
                    payload.extraction_mode,
                    json.dumps(
                        requested_columns
                        if payload.extraction_mode == "custom"
                        else [],
                        ensure_ascii=False,
                    ),
                    payload.row_layout,
                    extraction_source,
                    fallback_reason,
                    doc_id,
                ),
            )
    except sqlite3.Error as exc:
        logger.exception("Falha ao salvar a reextração do documento %s", doc_id)
        raise HTTPException(
            status_code=500,
            detail="Não foi possível salvar a reextração do documento.",
        ) from exc

    audit("document_reextracted", user["id"], request, doc_id)
    notify_extraction_result(
        row["owner_id"],
        doc_id,
        row["filename"],
        "review",
        fields,
        extraction_source,
    )
    response = serialize_document(get_document_row(doc_id), include_fields=True)
    response["warnings"] = [warning] if warning else []
    return response


<<<<<<< HEAD
@router.put("/documents/{doc_id}")
=======
@router.put(
    "/documents/{doc_id}",
    dependencies=[Depends(require_roles("admin", "super_admin"))],
)
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
def update_document(
    doc_id: str,
    update: FieldsUpdate,
    request: Request,
    user: dict = Depends(get_current_user),
) -> dict:
    current = authorized_document_row(doc_id, user)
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

    audit(f"document_{update.status}", user["id"], request, doc_id)
    if update.status in ("approved", "rejected") and current["owner_id"] is not None:
        filename = current["filename"]
        status_label = "aprovado" if update.status == "approved" else "rejeitado"
        notify(
            current["owner_id"],
            f"document_{update.status}",
            f"Documento {status_label}",
            f"{filename} foi {status_label} (status: {update.status}).",
            doc_id,
        )
    return {
        "message": "Documento atualizado com sucesso.",
        "id": doc_id,
        "status": update.status,
    }


<<<<<<< HEAD
@router.delete("/documents/{doc_id}")
=======
@router.delete(
    "/documents/{doc_id}",
    dependencies=[Depends(require_roles("admin", "super_admin"))],
)
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
def delete_document(
    doc_id: str,
    request: Request,
    user: dict = Depends(get_current_user),
) -> dict[str, str]:
    row = authorized_document_row(doc_id, user)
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
    audit("document_deleted", user["id"], request, doc_id)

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
def get_file(
    doc_id: str,
    user: dict = Depends(get_current_user),
) -> FileResponse:
    row = authorized_document_row(doc_id, user)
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
