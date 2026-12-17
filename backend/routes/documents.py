import json
import logging
import re
import sqlite3
import unicodedata
import uuid
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse

from .. import config
from ..auth.deps import audit, authorized_document_row, get_current_user
from ..database import (
    connect_db,
    get_document_row,
    read_document_fields,
    serialize_document,
    stored_file_path,
)
from ..extraction.llm import (
    ExtractionFailure,
    LLMSettings,
    extract_document,
    extract_local_fallback,
)
from ..extraction.schemas import get_document_type, get_document_type_options
from ..file_validation import validate_file
from ..models import FieldsUpdate, ReextractionRequest
from ..notifications import notify


logger = logging.getLogger("seda")
router = APIRouter(dependencies=[Depends(get_current_user)])
LOW_CONFIDENCE_THRESHOLD = 0.8


def _pending_low_rows(field: dict) -> list[int]:
    """Índices das linhas de tabela com baixa confiança sem confirmação."""
    pending = []
    for index, meta in enumerate(field.get("row_meta") or []):
        if not isinstance(meta, dict):
            continue
        confidence = meta.get("confidence")
        if (
            isinstance(confidence, (int, float))
            and confidence < LOW_CONFIDENCE_THRESHOLD
            and not meta.get("manual")
            and not meta.get("reviewed")
        ):
            pending.append(index)
    return pending


def _field_needs_confirmation(field: dict) -> bool:
    if _pending_low_rows(field):
        return True
    # Campos sem row_meta (documentos antigos) seguem a regra por campo.
    if field.get("row_meta"):
        return False
    confidence = field.get("confidence")
    return (
        isinstance(confidence, (int, float))
        and confidence < LOW_CONFIDENCE_THRESHOLD
        and not field.get("manual")
        and not field.get("reviewed")
    )


EXTRACTION_FAILURE_DETAILS = {
    "configuration_error": "A configuração do Gemini está incompleta ou inválida.",
    "invalid_credentials": "A chave da Gemini API foi rejeitada.",
    "permission_denied": "O Google não autorizou o projeto ou a chave Gemini.",
    "rate_limited": "A Gemini API limitou a solicitação.",
    "model_unavailable": "O modelo Gemini configurado não está disponível.",
    "timeout": "A Gemini API excedeu o tempo limite.",
    "provider_unavailable": "A Gemini API está temporariamente indisponível.",
    "invalid_response": "A Gemini API retornou uma resposta inválida.",
    "request_failed": "A solicitação à Gemini API falhou.",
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
        raise HTTPException(status_code=422, detail="Informe no máximo 20 colunas.")
    if len({item.casefold() for item in columns}) != len(columns):
        raise HTTPException(status_code=422, detail="Os nomes das colunas precisam ser únicos.")
    return columns


def validate_extraction_request(
    extraction_mode: str,
    requested_columns: list[str],
    confirm_free_tier_privacy: bool,
    row_layout: str = "single",
) -> None:
    # A confirmação de privacidade não bloqueia mais o upload: sem ela, o
    # Gemini simplesmente não é chamado e o fallback local assume.
    _ = confirm_free_tier_privacy
    if row_layout == "multiple" and extraction_mode == "standard":
        raise HTTPException(
            status_code=422,
            detail=(
                "A extração de várias linhas exige colunas definidas por você ou sugeridas pela IA."
            ),
        )
    if len(requested_columns) > 20 or any(
        not column.strip() or len(column.strip()) > 100 for column in requested_columns
    ):
        raise HTTPException(
            status_code=422,
            detail="Informe até 20 nomes de coluna com 1 a 100 caracteres cada.",
        )
    if len({column.strip().casefold() for column in requested_columns}) != len(requested_columns):
        raise HTTPException(status_code=422, detail="Os nomes das colunas precisam ser únicos.")
    if extraction_mode == "standard" and requested_columns:
        raise HTTPException(
            status_code=422,
            detail="O modo padrão não aceita colunas personalizadas.",
        )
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


def fallback_reason_message(
    reason: str,
    diagnostic_detail: str | None = None,
) -> str:
    base = EXTRACTION_FAILURE_DETAILS.get(reason, "O Gemini não concluiu a extração.")
    message = (
        f"{base} Resultado obtido pela extração local (Tesseract/texto do PDF); "
        "revise os campos com atenção."
    )
    if diagnostic_detail:
        message = f"{message} Detalhe retornado pela API: {diagnostic_detail}"
    return message


def notify_extraction_result(
    owner_id: int | None,
    document_id: str,
    filename: str,
    status: str,
    fields: list[dict],
    extraction_source: str | None,
    is_new_document: bool = False,
) -> None:
    try:
        if owner_id is not None:
            used_fallback = extraction_source == "local_fallback"
            notify(
                owner_id,
                "extraction_fallback" if used_fallback else "extraction_completed",
                ("Extração concluída com modo local" if used_fallback else "Extração concluída"),
                f"{filename} está aguardando revisão.",
                document_id,
            )
        if is_new_document:
            notify(
                "admin",
                "document_pending_review",
                "Novo documento aguardando revisão",
                f"{filename} está aguardando revisão.",
                document_id,
            )
        if any(_field_needs_confirmation(field) for field in fields):
            notify(
                "admin",
                "low_confidence",
                "Documento com campos de baixa confiança",
                f"{filename} precisa de conferência dos campos destacados.",
                document_id,
            )
    except Exception:
        logger.exception("Falha ao criar notificação de extração.")


def notify_extraction_failure(owner_id: int | None, document_id: str, filename: str) -> None:
    try:
        if owner_id is not None:
            notify(
                owner_id,
                "extraction_failed",
                "Extração não concluída",
                f"{filename} ficou com status erro_extracao e pode ser reexecutado.",
                document_id,
            )
    except Exception:
        logger.exception("Falha ao criar notificação de erro de extração.")


def _empty_fields_for_failure(
    extraction_mode: str, columns: list[str], row_layout: str
) -> list[dict]:
    fields: list[dict] = []
    if extraction_mode == "custom" and row_layout == "multiple":
        fields.append(
            {
                "key": "table_rows",
                "label": "Linhas extraídas",
                "value": [{column: "" for column in columns}],
                "confidence": 0.0,
                "row_meta": [{"confidence": 0.0, "source_snippet": ""}],
            }
        )
    elif extraction_mode == "custom":
        fields.extend(
            {
                "key": re.sub(r"[^a-z0-9]+", "_", column.casefold()).strip("_")
                or f"coluna_{index}",
                "label": column,
                "value": "",
                "confidence": 0.0,
            }
            for index, column in enumerate(columns, start=1)
        )
    fields.append({"key": "texto_bruto", "label": "Texto extraído", "value": ""})
    return fields


async def _local_result(
    file_path: Path,
    document_type: str | None,
    extraction_mode: str,
    requested_columns: list[str] | None,
    row_layout: str,
):
    return await run_in_threadpool(
        extract_local_fallback,
        file_path,
        document_type,
        extraction_mode,
        requested_columns if extraction_mode == "custom" else None,
        row_layout,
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
    """Gemini primeiro; qualquer falha dele cai para Tesseract/texto local."""
    if use_local_fallback:
        if extraction_mode == "standard":
            result = await run_in_threadpool(
                extract_document,
                file_path,
                content_type,
                replace(settings, provider="classic"),
                confirm_free_tier_privacy,
                document_type,
                "standard",
                None,
            )
        else:
            result = await _local_result(
                file_path,
                document_type,
                extraction_mode,
                requested_columns,
                row_layout,
            )
        return (*result, "local", None, result[2])

    # Sem confirmação no tier gratuito, não envia ao Gemini. Isso é uma
    # decisão de privacidade, não uma falha: usa o local e avisa.
    if (
        settings.provider == "gemini"
        and settings.api_key
        and settings.data_tier == "free"
        and not confirm_free_tier_privacy
    ):
        result = await _local_result(
            file_path, document_type, extraction_mode, requested_columns, row_layout
        )
        reason = (
            "Sem confirmação de que o arquivo é sintético ou anonimizado, o "
            "Gemini gratuito não foi usado. Resultado obtido pela extração local."
        )
        return (*result, "local_fallback", reason, reason)

    # Operação somente local escolhida na configuração: não é fallback.
    if settings.provider == "classic":
        if extraction_mode == "standard":
            result = await run_in_threadpool(
                extract_document,
                file_path,
                content_type,
                settings,
                confirm_free_tier_privacy,
                document_type,
                "standard",
                None,
            )
        else:
            result = await _local_result(
                file_path, document_type, extraction_mode, requested_columns, row_layout
            )
        return (*result, "local", None, result[2])

    layout_options = {"row_layout": "multiple"} if row_layout == "multiple" else {}
    try:
        result = await run_in_threadpool(
            extract_document,
            file_path,
            content_type,
            settings,
            confirm_free_tier_privacy,
            document_type,
            extraction_mode,
            requested_columns if extraction_mode == "custom" else None,
            **layout_options,
        )
    except ExtractionFailure as exc:
        logger.warning(
            "Gemini não concluiu a extração (%s); usando Tesseract/local.",
            exc.reason,
        )
        try:
            result = await _local_result(
                file_path, document_type, extraction_mode, requested_columns, row_layout
            )
        except Exception as local_exc:
            logger.exception("Fallback local também falhou após falha do Gemini.")
            raise ExtractionFailure("request_failed") from local_exc
        reason = fallback_reason_message(exc.reason, exc.diagnostic_detail)
        warning = reason
        if result[2]:
            warning = f"{reason} {result[2]}"
        return (*result, "local_fallback", reason, warning)

    fields, extraction_method, ocr_error, resolved_type = result
    source = "local" if extraction_method == "classic" else "gemini"
    return fields, extraction_method, ocr_error, resolved_type, source, None, ocr_error


def _safe_display_filename(filename: str) -> str:
    name = Path(filename).name.strip() or "documento"
    name = re.sub(r"[\x00-\x1f\x7f]", "", name)
    if len(name) <= 180:
        return name
    suffix = Path(name).suffix[:10]
    return f"{Path(name).stem[: 180 - len(suffix)]}{suffix}"


def _validate_batch_id(batch_id: str) -> str | None:
    batch_id = batch_id.strip()
    if not batch_id:
        return None
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", batch_id):
        raise HTTPException(status_code=422, detail="Identificador de lote inválido.")
    return batch_id


@router.post("/documents", status_code=201)
async def create_document(
    request: Request,
    file: UploadFile = File(...),
    confirm_free_tier_privacy: bool = Form(False),
    extraction_mode: Literal["standard", "custom", "auto"] = Form("standard"),
    requested_columns: str = Form("[]"),
    row_layout: Literal["single", "multiple"] = Form("single"),
    pdf_password: str = Form(""),
    batch_id: str = Form(""),
    user: dict = Depends(get_current_user),
) -> dict:
    columns = parse_requested_columns(requested_columns)
    validate_extraction_request(extraction_mode, columns, confirm_free_tier_privacy, row_layout)
    clean_batch_id = _validate_batch_id(batch_id)
    if not file.filename:
        raise HTTPException(status_code=400, detail="O arquivo não tem nome.")

    filename = _safe_display_filename(file.filename)
    extension = Path(filename).suffix.lower()
    if extension not in config.ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=415,
            detail="Formato não permitido. Envie PDF, JPG, PNG ou WebP.",
        )
    declared_content_type = file.content_type or "application/octet-stream"
    if (
        declared_content_type not in config.ALLOWED_CONTENT_TYPES
        and declared_content_type != "application/octet-stream"
    ):
        raise HTTPException(
            status_code=415,
            detail="O tipo do arquivo não corresponde aos formatos aceitos.",
        )

    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    doc_id = uuid.uuid4().hex
    # Nome físico previsível e seguro; o nome original fica só no banco.
    file_path = config.UPLOAD_DIR / f"{doc_id}{extension}"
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
        metadata = validate_file(file_path, pdf_password or None)
        content_type = metadata["content_type"]
        page_count = metadata["page_count"]
        if (
            declared_content_type != "application/octet-stream"
            and declared_content_type != content_type
        ):
            raise HTTPException(
                status_code=415,
                detail="O tipo declarado não corresponde ao conteúdo do arquivo.",
            )
        # PDF descriptografado pode mudar de tamanho.
        file_size = file_path.stat().st_size
    except HTTPException:
        file_path.unlink(missing_ok=True)
        raise
    except OSError as exc:
        file_path.unlink(missing_ok=True)
        logger.exception("Falha ao armazenar o arquivo enviado.")
        raise HTTPException(
            status_code=500, detail="Não foi possível armazenar o arquivo enviado."
        ) from exc
    finally:
        await file.close()

    warnings: list[str] = []
    extraction_failed_reason: str | None = None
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
        if warning:
            warnings.append(warning)
    except ExtractionFailure as exc:
        # Gemini falhou e o fallback local também: salva o documento como
        # erro reexecutável em vez de perder o upload num 500 genérico.
        extraction_failed_reason = exc.reason
        fields = _empty_fields_for_failure(extraction_mode, columns, row_layout)
        extraction_method = "classic"
        ocr_error = fallback_reason_message(exc.reason, exc.diagnostic_detail)
        document_type = "generico"
        extraction_source = None
        fallback_reason = ocr_error
        warnings.append(ocr_error)
    except OSError as exc:
        file_path.unlink(missing_ok=True)
        logger.exception("Falha ao ler o documento %s", doc_id)
        raise HTTPException(
            status_code=500, detail="Não foi possível ler o arquivo enviado."
        ) from exc

    uploaded_at = datetime.now().astimezone().isoformat()
    status = "erro_extracao" if extraction_failed_reason else "review"
    try:
        with connect_db() as conn:
            conn.execute(
                """
                INSERT INTO documents (
                    id, filename, status, uploaded_at, fields_json, file_path,
                    file_size, content_type, ocr_error, extraction_method,
                    document_type, extraction_mode, requested_columns_json,
                    row_layout, owner_id, extraction_source, fallback_reason,
                    batch_id, page_count, version, updated_at, updated_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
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
                    clean_batch_id,
                    page_count,
                    uploaded_at,
                    user["id"],
                ),
            )
    except sqlite3.Error as exc:
        file_path.unlink(missing_ok=True)
        logger.exception("Falha ao salvar documento %s", doc_id)
        raise HTTPException(status_code=500, detail="Não foi possível salvar o documento.") from exc

    audit("document_uploaded", user["id"], request, doc_id)
    if extraction_failed_reason:
        notify_extraction_failure(user["id"], doc_id, filename)
        raise HTTPException(
            status_code=503,
            detail={
                "message": (
                    "O Gemini e a extração local não concluíram a leitura. "
                    "O documento foi salvo e pode ser reexecutado."
                ),
                "document_id": doc_id,
                "status": "erro_extracao",
            },
            headers={"Retry-After": "30"},
        )
    notify_extraction_result(
        user["id"],
        doc_id,
        filename,
        status,
        fields,
        extraction_source,
        is_new_document=True,
    )
    response = serialize_document(get_document_row(doc_id), include_fields=True)
    response["warnings"] = warnings
    return response


@router.get("/documents")
def list_documents(
    include_fields: bool = False,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    search: str = Query(default="", max_length=200),
    status: str = Query(default="", max_length=40),
    document_type: str = Query(default="", max_length=80),
    extraction_source: str = Query(default="", max_length=40),
    batch_id: str = Query(default="", max_length=80),
    user: dict = Depends(get_current_user),
) -> JSONResponse:
    clauses: list[str] = []
    params: list[object] = []
    if user["role"] == "user":
        clauses.append("documents.owner_id = ?")
        params.append(user["id"])
    if search.strip():
        clauses.append("(documents.filename LIKE ? ESCAPE '\\' OR users.name LIKE ? ESCAPE '\\')")
        escaped = search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        params.extend([f"%{escaped}%", f"%{escaped}%"])
    if status:
        clauses.append("documents.status = ?")
        params.append("erro_extracao" if status == "error" else status)
    if document_type:
        clauses.append("documents.document_type = ?")
        params.append(document_type)
    if extraction_source:
        clauses.append("documents.extraction_source = ?")
        params.append(extraction_source)
    if batch_id:
        clauses.append("documents.batch_id = ?")
        params.append(batch_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with connect_db() as conn:
        total = conn.execute(
            f"""
            SELECT COUNT(*) AS total
            FROM documents
            LEFT JOIN users ON users.id = documents.owner_id
            {where}
            """,
            params,
        ).fetchone()["total"]
        rows = conn.execute(
            f"""
            SELECT documents.*, users.name AS owner_name
            FROM documents
            LEFT JOIN users ON users.id = documents.owner_id
            {where}
            ORDER BY documents.uploaded_at DESC, documents.id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        ).fetchall()
    payload = [
        serialize_document(row, include_fields=include_fields, include_raw_text=False)
        for row in rows
    ]
    return JSONResponse(
        payload,
        headers={
            "X-Total-Count": str(total),
            "X-Limit": str(limit),
            "X-Offset": str(offset),
        },
    )


def _ensure_page_count(row) -> None:
    if row["page_count"]:
        return
    file_path = stored_file_path(row["file_path"])
    if file_path is None or not file_path.is_file():
        return
    try:
        from ..extraction.locate import page_count

        count = page_count(file_path)
    except Exception:
        return
    with connect_db() as conn:
        conn.execute("UPDATE documents SET page_count = ? WHERE id = ?", (count, row["id"]))


@router.get("/documents/{doc_id}")
def get_document(doc_id: str, user: dict = Depends(get_current_user)) -> dict:
    row = authorized_document_row(doc_id, user)
    _ensure_page_count(row)
    return serialize_document(get_document_row(doc_id), include_fields=True)


@router.get("/document-types")
def list_document_types() -> list[dict]:
    return get_document_type_options()


def _field_identity(field: dict) -> str:
    label = unicodedata.normalize("NFKD", str(field.get("label", "")).casefold())
    label = "".join(ch for ch in label if not unicodedata.combining(ch))
    return f"{field.get('key', '')}|{label.strip()}"


def _merge_manual_corrections(
    new_fields: list[dict], old_fields: list[dict]
) -> tuple[list[dict], int]:
    manual = [
        field
        for field in old_fields
        if field.get("key") != "texto_bruto"
        and (
            field.get("manual")
            or field.get("reviewed")
            or any(
                isinstance(meta, dict) and (meta.get("manual") or meta.get("reviewed"))
                for meta in field.get("row_meta") or []
            )
        )
    ]
    if not manual:
        return new_fields, 0
    by_identity = {_field_identity(field): field for field in manual}
    by_key = {str(field.get("key")): field for field in manual}
    merged: list[dict] = []
    used: set[int] = set()
    preserved = 0
    for field in new_fields:
        old = by_identity.get(_field_identity(field)) or by_key.get(str(field.get("key")))
        if old is not None and id(old) not in used:
            merged.append(old)
            used.add(id(old))
            preserved += 1
        else:
            merged.append(field)
    # Campos criados manualmente e ausentes na nova extração não somem.
    for old in manual:
        if id(old) not in used:
            raw_index = next(
                (index for index, field in enumerate(merged) if field.get("key") == "texto_bruto"),
                len(merged),
            )
            merged.insert(raw_index, old)
            preserved += 1
    return merged, preserved


@router.post("/documents/{doc_id}/reextract")
async def reextract_document(
    doc_id: str,
    payload: ReextractionRequest,
    request: Request,
    user: dict = Depends(get_current_user),
) -> dict:
    if get_document_type(payload.document_type) is None:
        raise HTTPException(status_code=422, detail="Tipo de documento não reconhecido.")
    row = authorized_document_row(doc_id, user)
    current_version = int(row["version"] or 1)
    if payload.expected_version is not None and payload.expected_version != current_version:
        raise HTTPException(
            status_code=409,
            detail="O documento foi alterado por outra pessoa. Recarregue e tente novamente.",
        )
    file_path = stored_file_path(row["file_path"])
    if file_path is None or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Arquivo não encontrado.")
    try:
        file_path.resolve().relative_to(config.UPLOAD_DIR.resolve())
    except ValueError as exc:
        logger.error("Caminho fora da pasta de uploads para %s", doc_id)
        raise HTTPException(
            status_code=500,
            detail="O arquivo associado ao documento está inválido.",
        ) from exc

    requested_columns = [column.strip() for column in payload.requested_columns]
    validate_extraction_request(
        payload.extraction_mode,
        requested_columns,
        payload.confirm_free_tier_privacy,
        payload.row_layout,
    )
    old_fields = read_document_fields(row)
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
        notify_extraction_failure(row["owner_id"], doc_id, row["filename"])
        raise HTTPException(
            status_code=503,
            detail={
                "message": (
                    "O Gemini e a extração local não concluíram a leitura. "
                    "Os dados anteriores foram preservados."
                    + (
                        f" Detalhe retornado pela API: {exc.diagnostic_detail}"
                        if exc.diagnostic_detail
                        else ""
                    )
                ),
                "document_id": doc_id,
                "status": row["status"],
            },
            headers={"Retry-After": "30"},
        ) from exc
    except OSError as exc:
        logger.exception("Falha ao ler o documento %s para reextração", doc_id)
        raise HTTPException(
            status_code=500,
            detail="Não foi possível ler o arquivo para reextração.",
        ) from exc

    warnings = [warning] if warning else []
    if payload.preserve_manual_corrections:
        fields, preserved = _merge_manual_corrections(fields, old_fields)
        if preserved:
            warnings.append(f"{preserved} campo(s) corrigido(s) manualmente foram preservados.")

    now = datetime.now().astimezone().isoformat()
    try:
        with connect_db() as conn:
            cursor = conn.execute(
                """
                UPDATE documents
                SET fields_json = ?, extraction_method = ?, document_type = ?,
                    ocr_error = ?, extraction_mode = ?, requested_columns_json = ?,
                    row_layout = ?, status = 'review', extraction_source = ?,
                    fallback_reason = ?, version = version + 1,
                    updated_at = ?, updated_by = ?,
                    reviewed_at = NULL, reviewed_by = NULL
                WHERE id = ? AND version = ?
                """,
                (
                    json.dumps(fields, ensure_ascii=False),
                    extraction_method,
                    document_type,
                    ocr_error,
                    payload.extraction_mode,
                    json.dumps(
                        requested_columns if payload.extraction_mode == "custom" else [],
                        ensure_ascii=False,
                    ),
                    payload.row_layout,
                    extraction_source,
                    fallback_reason,
                    now,
                    user["id"],
                    doc_id,
                    current_version,
                ),
            )
            if cursor.rowcount == 0:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "O documento foi alterado durante a reextração. "
                        "Recarregue antes de tentar novamente."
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
        row["owner_id"], doc_id, row["filename"], "review", fields, extraction_source
    )
    response = serialize_document(get_document_row(doc_id), include_fields=True)
    response["warnings"] = warnings
    return response


def _has_populated_value(value: object) -> bool:
    if isinstance(value, list):
        return any(
            isinstance(row, dict) and any(str(cell).strip() for cell in row.values())
            for row in value
        )
    return value is not None and str(value).strip() != ""


@router.put("/documents/{doc_id}")
def update_document(
    doc_id: str,
    update: FieldsUpdate,
    request: Request,
    user: dict = Depends(get_current_user),
) -> dict:
    current = authorized_document_row(doc_id, user)
    current_version = int(current["version"] or 1)
    if update.expected_version is not None and update.expected_version != current_version:
        raise HTTPException(
            status_code=409,
            detail="O documento foi alterado por outra pessoa. Recarregue a revisão.",
        )
    existing_fields = read_document_fields(current)
    existing_by_key = {field.get("key"): field for field in existing_fields}
    fields: list[dict] = []
    for field in update.fields:
        updated = field.model_dump(exclude_none=True)
        previous = existing_by_key.get(field.key, {})
        value_changed = previous.get("value") != updated.get("value")
        if isinstance(updated.get("value"), list) and (
            updated.get("row_meta") is not None or previous.get("row_meta")
        ):
            # Tabela com metadados por linha: a confiança da IA só vale
            # para a linha idêntica à extraída; linha editada/nova vira
            # manual, e a confirmação do cliente é respeitada por linha.
            previous_rows = previous.get("value") or []
            previous_meta = previous.get("row_meta") or []
            client_meta = updated.get("row_meta") or []
            merged_meta: list[dict] = []
            for index, row in enumerate(updated["value"]):
                client = client_meta[index] if index < len(client_meta) else {}
                same_row = index < len(previous_rows) and previous_rows[index] == row
                if same_row and index < len(previous_meta):
                    meta = dict(previous_meta[index])
                    if client.get("reviewed"):
                        meta["reviewed"] = True
                    if client.get("manual"):
                        meta["manual"] = True
                        meta["reviewed"] = True
                elif same_row and not previous_meta:
                    meta = dict(client)
                else:
                    meta = {"manual": True, "reviewed": True}
                merged_meta.append(meta)
            updated["row_meta"] = merged_meta
            confidences = [
                meta["confidence"]
                for meta in merged_meta
                if isinstance(meta.get("confidence"), (int, float))
            ]
            if confidences:
                updated["confidence"] = min(confidences)
            else:
                updated.pop("confidence", None)
            if merged_meta and all(
                meta.get("manual") or meta.get("reviewed")
                for meta in merged_meta
                if isinstance(meta.get("confidence"), (int, float))
                and meta["confidence"] < LOW_CONFIDENCE_THRESHOLD
            ):
                updated["reviewed"] = True
            if previous.get("manual"):
                updated["manual"] = True
        elif value_changed:
            # Confiança/origem da IA não descrevem mais o valor manual.
            updated["manual"] = True
            updated["reviewed"] = True
            updated.pop("confidence", None)
            updated.pop("source_snippet", None)
            updated.pop("row_meta", None)
        else:
            for metadata_key in ("confidence", "source_snippet", "row_meta"):
                if metadata_key not in updated and metadata_key in previous:
                    updated[metadata_key] = previous[metadata_key]
            if previous.get("manual"):
                updated["manual"] = True
            if previous.get("reviewed") or updated.get("reviewed"):
                updated["reviewed"] = True
        fields.append(updated)
    if not any(field["key"] == "texto_bruto" for field in fields):
        fields.extend(field for field in existing_fields if field.get("key") == "texto_bruto")

    structured = [field for field in fields if field.get("key") != "texto_bruto"]
    if update.status == "approved":
        if not any(_has_populated_value(field.get("value")) for field in structured):
            raise HTTPException(
                status_code=422,
                detail="Preencha ao menos um campo antes de aprovar.",
            )
        pending_low = [field for field in structured if _field_needs_confirmation(field)]
        if pending_low:
            labels = []
            for field in pending_low[:5]:
                rows = _pending_low_rows(field)
                if rows:
                    shown = ", ".join(str(index + 1) for index in rows[:5])
                    extra = f" e mais {len(rows) - 5}" if len(rows) > 5 else ""
                    labels.append(f"{field.get('label')} (linha(s) {shown}{extra})")
                else:
                    labels.append(str(field.get("label")))
            raise HTTPException(
                status_code=422,
                detail=(
                    "Confirme os campos/linhas de baixa confiança antes de "
                    f"aprovar: {', '.join(labels)}."
                ),
            )

    now = datetime.now().astimezone().isoformat()
    reviewed_at = now if update.status in ("approved", "rejected") else None
    reviewed_by = user["id"] if reviewed_at else None
    with connect_db() as conn:
        cursor = conn.execute(
            """
            UPDATE documents
            SET fields_json = ?, status = ?, ocr_error = NULL,
                version = version + 1, updated_at = ?, updated_by = ?,
                reviewed_at = ?, reviewed_by = ?
            WHERE id = ? AND version = ?
            """,
            (
                json.dumps(fields, ensure_ascii=False),
                update.status,
                now,
                user["id"],
                reviewed_at,
                reviewed_by,
                doc_id,
                current_version,
            ),
        )
        if cursor.rowcount == 0:
            raise HTTPException(
                status_code=409,
                detail="O documento foi alterado por outra pessoa. Recarregue a revisão.",
            )

    audit(f"document_{update.status}", user["id"], request, doc_id)
    if update.status in ("approved", "rejected") and current["owner_id"] is not None:
        status_label = "aprovado" if update.status == "approved" else "rejeitado"
        try:
            notify(
                current["owner_id"],
                f"document_{update.status}",
                f"Documento {status_label}",
                f"{current['filename']} foi {status_label}.",
                doc_id,
            )
        except Exception:
            logger.exception("Falha ao notificar revisão do documento %s", doc_id)
    response = serialize_document(get_document_row(doc_id), include_fields=True)
    response["message"] = "Documento atualizado com sucesso."
    return response


@router.delete("/documents/{doc_id}")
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
            logger.error("Caminho fora da pasta de uploads: %s", file_path)
            raise HTTPException(
                status_code=500,
                detail="O arquivo associado ao documento está inválido.",
            ) from exc
    with connect_db() as conn:
        conn.execute("DELETE FROM notifications WHERE document_id = ?", (doc_id,))
        conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
    audit("document_deleted", user["id"], request, doc_id)
    files_to_remove = [config.UPLOAD_DIR / f"export_{doc_id}.xlsx"]
    if file_path is not None:
        files_to_remove.insert(0, file_path)
    for path in files_to_remove:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.exception("Falha ao remover arquivo associado a %s", doc_id)
    return {"message": "Documento excluído com sucesso.", "id": doc_id}


@router.get("/files/{doc_id}")
def get_file(doc_id: str, user: dict = Depends(get_current_user)) -> FileResponse:
    row = authorized_document_row(doc_id, user)
    file_path = stored_file_path(row["file_path"])
    if file_path is None or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Arquivo não encontrado.")
    try:
        file_path.resolve().relative_to(config.UPLOAD_DIR.resolve())
    except ValueError as exc:
        logger.error("Caminho fora da pasta de uploads: %s", file_path)
        raise HTTPException(
            status_code=500,
            detail="O arquivo associado ao documento está inválido.",
        ) from exc
    return FileResponse(
        file_path,
        media_type=serialize_document(row)["content_type"],
        filename=row["filename"],
        content_disposition_type="inline",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox",
        },
    )
