import json
import logging
import sqlite3
from io import BytesIO
from pathlib import Path
from typing import Literal

import pandas as pd
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from ..database import connect_db, get_document_row, read_document_fields
from ..extraction.schemas import DEFAULT_DOCUMENT_TYPE, get_document_type


logger = logging.getLogger("seda")
router = APIRouter()


def stream_excel(output: BytesIO, filename: str) -> StreamingResponse:
    content = output.getvalue()
    output.close()
    return StreamingResponse(
        iter([content]),
        media_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/documents/{doc_id}/export")
def export_document(doc_id: str) -> StreamingResponse:
    row = get_document_row(doc_id)
    fields = read_document_fields(row)

    def has_value(value: object) -> bool:
        if isinstance(value, dict):
            return any(has_value(item) for item in value.values())
        if isinstance(value, list):
            return any(has_value(item) for item in value)
        return value is not None and str(value).strip() != ""

    data = {
        field["label"]: [
            json.dumps(field["value"], ensure_ascii=False)
            if isinstance(field["value"], (list, dict))
            else field["value"]
        ]
        for field in fields
        if field["key"] != "texto_bruto"
    }
    has_structured_data = any(
        has_value(field["value"])
        for field in fields
        if field["key"] != "texto_bruto"
    )
    if not has_structured_data:
        raw_text = next(
            (
                str(field["value"]).strip()
                for field in fields
                if field["key"] == "texto_bruto"
            ),
            "",
        )
        if raw_text:
            data = {"Texto reconhecido pelo OCR": [raw_text]}
        else:
            raise HTTPException(
                status_code=422,
                detail=(
                    "O OCR não identificou dados para exportar. Confira os campos "
                    "manualmente ou verifique a qualidade da imagem."
                ),
            )

    output = BytesIO()
    try:
        pd.DataFrame(data).to_excel(output, index=False, engine="openpyxl")
    except (OSError, ValueError) as exc:
        logger.exception("Falha ao gerar exportação do documento %s", doc_id)
        raise HTTPException(
            status_code=500,
            detail="Não foi possível gerar a planilha.",
        ) from exc
    return stream_excel(
        output,
        f"Dados_{Path(row['filename']).stem}.xlsx",
    )


@router.get("/export")
def export_documents(
    status: Literal["approved", "rejected", "review", "error"] = "approved",
    ids: str | None = None,
) -> StreamingResponse:
    if ids is None:
        with connect_db() as conn:
            rows = conn.execute(
                """
                SELECT id, filename, status, uploaded_at, fields_json, document_type
                FROM documents
                WHERE status = ?
                ORDER BY uploaded_at DESC
                """,
                (status,),
            ).fetchall()
    else:
        requested_ids = [item.strip() for item in ids.split(",")]
        if not requested_ids or any(not item for item in requested_ids):
            raise HTTPException(
                status_code=422,
                detail="Informe ao menos um ID de documento válido.",
            )
        requested_ids = list(dict.fromkeys(requested_ids))
        found_rows: dict[str, sqlite3.Row] = {}
        with connect_db() as conn:
            for offset in range(0, len(requested_ids), 900):
                batch_ids = requested_ids[offset:offset + 900]
                placeholders = ",".join("?" for _ in batch_ids)
                batch_rows = conn.execute(
                    f"""
                    SELECT id, filename, status, uploaded_at, fields_json, document_type
                    FROM documents
                    WHERE id IN ({placeholders})
                    """,
                    batch_ids,
                ).fetchall()
                found_rows.update({row["id"]: row for row in batch_rows})

        missing_ids = [doc_id for doc_id in requested_ids if doc_id not in found_rows]
        if missing_ids:
            raise HTTPException(
                status_code=404,
                detail="Um ou mais documentos selecionados não foram encontrados.",
            )
        if any(row["status"] != status for row in found_rows.values()):
            raise HTTPException(
                status_code=409,
                detail=(
                    "Todos os documentos selecionados precisam estar no status "
                    f"'{status}'."
                ),
            )
        rows = sorted(
            found_rows.values(),
            key=lambda row: row["uploaded_at"],
            reverse=True,
        )

    if not rows:
        raise HTTPException(
            status_code=404,
            detail=f"Nenhum documento com status '{status}' para exportar.",
        )

    groups: dict[str, list[tuple[sqlite3.Row, list[dict]]]] = {}
    schemas = {}
    for row in rows:
        document_type = row["document_type"] or DEFAULT_DOCUMENT_TYPE
        schema = get_document_type(document_type)
        if schema is None:
            document_type = DEFAULT_DOCUMENT_TYPE
            schema = get_document_type(document_type)
        if schema is None:
            logger.error("Schema padrão não encontrado durante a exportação em lote.")
            raise HTTPException(
                status_code=500,
                detail="O schema padrão não está disponível para exportação.",
            )
        try:
            fields = read_document_fields(row)
        except json.JSONDecodeError as exc:
            logger.exception(
                "Campos inválidos no documento %s durante exportação em lote",
                row["id"],
            )
            raise HTTPException(
                status_code=500,
                detail="Os campos de um documento não puderam ser lidos.",
            ) from exc
        if not isinstance(fields, list):
            logger.error(
                "Formato de campos inválido no documento %s durante exportação em lote",
                row["id"],
            )
            raise HTTPException(
                status_code=500,
                detail="Os campos de um documento estão em formato inválido.",
            )
        groups.setdefault(document_type, []).append((row, fields))
        schemas[document_type] = schema

    def excel_value(value: object) -> object:
        if isinstance(value, (list, dict)):
            value = json.dumps(value, ensure_ascii=False)
        if value is None:
            return ""
        if isinstance(value, str) and value.lstrip(" \t\r\n")[:1] in (
            "=",
            "+",
            "-",
            "@",
        ):
            return f"'{value}"
        return value

    used_sheet_names: set[str] = set()

    def unique_sheet_name(name: str) -> str:
        for invalid_character in "[]:*?/\\":
            name = name.replace(invalid_character, "_")
        base_name = name.strip("'")[:31] or "Sheet"
        candidate = base_name
        suffix = 2
        while candidate.casefold() in used_sheet_names:
            suffix_text = f"_{suffix}"
            candidate = f"{base_name[:31 - len(suffix_text)]}{suffix_text}"
            suffix += 1
        used_sheet_names.add(candidate.casefold())
        return candidate

    output = BytesIO()
    try:
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            multiple_types = len(groups) > 1
            for document_type, type_documents in groups.items():
                schema = schemas[document_type]
                fields_schema = schema["fields"]
                document_columns = [
                    "documento_id",
                    "arquivo",
                    "data_envio",
                    "tipo_documento",
                    *[field["label"] for field in fields_schema],
                ]
                document_records = []
                table_records = {
                    field["key"]: []
                    for field in fields_schema
                    if field["type"] == "table"
                }

                for row, fields in type_documents:
                    fields_by_key = {
                        field["key"]: field
                        for field in fields
                        if isinstance(field, dict) and isinstance(field.get("key"), str)
                    }
                    record = {
                        "documento_id": excel_value(row["id"]),
                        "arquivo": excel_value(row["filename"]),
                        "data_envio": excel_value(row["uploaded_at"]),
                        "tipo_documento": excel_value(schema["label"]),
                    }
                    for field_schema in fields_schema:
                        field = fields_by_key.get(field_schema["key"], {})
                        value = field.get("value", "")
                        record[field_schema["label"]] = excel_value(value)
                        if field_schema["type"] != "table":
                            continue
                        if value is None:
                            table_rows = []
                        elif isinstance(value, list) and all(
                            isinstance(table_row, dict) for table_row in value
                        ):
                            table_rows = value
                        else:
                            logger.error(
                                "Tabela inválida no documento %s, campo %s",
                                row["id"],
                                field_schema["key"],
                            )
                            raise HTTPException(
                                status_code=500,
                                detail="Uma tabela de documento está em formato inválido.",
                            )
                        for table_row in table_rows:
                            table_record = {
                                "documento_id": excel_value(row["id"]),
                            }
                            for column in field_schema.get("columns", []):
                                table_record[column["label"]] = excel_value(
                                    table_row.get(column["key"], "")
                                )
                            table_records[field_schema["key"]].append(table_record)
                    document_records.append(record)

                document_sheet = (
                    f"Documentos_{document_type}"
                    if multiple_types
                    else "Documentos"
                )
                pd.DataFrame(
                    document_records,
                    columns=document_columns,
                ).to_excel(
                    writer,
                    sheet_name=unique_sheet_name(document_sheet),
                    index=False,
                )

                for field_schema in fields_schema:
                    if field_schema["type"] != "table":
                        continue
                    table_columns = [
                        "documento_id",
                        *[column["label"] for column in field_schema.get("columns", [])],
                    ]
                    table_sheet = (
                        f"{document_type}_{field_schema['key']}"
                        if multiple_types
                        else field_schema["key"]
                    )
                    pd.DataFrame(
                        table_records[field_schema["key"]],
                        columns=table_columns,
                    ).to_excel(
                        writer,
                        sheet_name=unique_sheet_name(table_sheet),
                        index=False,
                    )
    except (OSError, ValueError) as exc:
        logger.exception("Falha ao gerar exportação em lote.")
        raise HTTPException(
            status_code=500,
            detail="Não foi possível gerar a planilha em lote.",
        ) from exc

    return stream_excel(output, f"documentos_{status}.xlsx")
