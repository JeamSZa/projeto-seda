import csv
import json
import logging
import re
import sqlite3
from io import BytesIO, StringIO
from pathlib import Path
from typing import Literal

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, Request

<<<<<<< HEAD
from ..auth.deps import audit, authorized_document_row, get_current_user
from fastapi.responses import StreamingResponse

from ..database import connect_db, read_document_fields
=======
from ..auth.deps import audit, require_roles
from fastapi.responses import StreamingResponse

from ..database import connect_db, get_document_row, read_document_fields
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
from ..extraction.llm import TABLE_ROWS_KEY
from ..extraction.schemas import DEFAULT_DOCUMENT_TYPE, get_document_type
from ..standardize import csv_text, display_text, json_value, standardize_value


logger = logging.getLogger("seda")
<<<<<<< HEAD
router = APIRouter(dependencies=[Depends(get_current_user)])
=======
router = APIRouter(dependencies=[Depends(require_roles("admin", "super_admin"))])
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0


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


def has_value(value: object) -> bool:
    if isinstance(value, dict):
        return any(has_value(item) for item in value.values())
    if isinstance(value, list):
        return any(has_value(item) for item in value)
    return value is not None and str(value).strip() != ""


def unique_sheet_name(name: str, used_names: set[str]) -> str:
    for invalid_character in "[]:*?/\\":
        name = name.replace(invalid_character, "_")
    base_name = name.strip("'")[:31] or "Sheet"
    candidate = base_name
    suffix = 2
    while candidate.casefold() in used_names:
        suffix_text = f"_{suffix}"
        candidate = f"{base_name[:31 - len(suffix_text)]}{suffix_text}"
        suffix += 1
    used_names.add(candidate.casefold())
    return candidate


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


def dynamic_export_data(
    rows: list[sqlite3.Row],
) -> tuple[list[str], list[dict[str, object]]]:
    columns: list[str] = []
    documents: list[tuple[str, dict[str, object]]] = []
    for row in rows:
        try:
            fields = read_document_fields(row)
        except json.JSONDecodeError as exc:
            logger.exception(
                "Campos inválidos no documento %s durante exportação",
                row["id"],
            )
            raise HTTPException(
                status_code=500,
                detail="Os campos de um documento não puderam ser lidos.",
            ) from exc
        if not isinstance(fields, list):
            logger.error(
                "Formato de campos inválido no documento %s durante exportação",
                row["id"],
            )
            raise HTTPException(
                status_code=500,
                detail="Os campos de um documento estão em formato inválido.",
            )

        values: dict[str, object] = {}
        table_records: list[dict[str, object]] | None = None
        for field in fields:
            if not isinstance(field, dict):
                logger.error("Campo inválido no documento %s", row["id"])
                raise HTTPException(
                    status_code=500,
                    detail="Um campo de documento está em formato inválido.",
                )
            if field.get("key") == "texto_bruto":
                continue
            if field.get("key") == TABLE_ROWS_KEY and isinstance(
                field.get("value"), list
            ):
                table_records = [
                    item for item in field["value"] if isinstance(item, dict)
                ]
                for record in table_records:
                    for label in record:
                        if not isinstance(label, str) or not label.strip():
                            raise HTTPException(
                                status_code=500,
                                detail="Um cabeçalho de documento está em formato inválido.",
                            )
                        if label not in columns:
                            columns.append(label)
                continue
            label = field.get("label")
            if not isinstance(label, str) or not label.strip():
                logger.error("Cabeçalho inválido no documento %s", row["id"])
                raise HTTPException(
                    status_code=500,
                    detail="Um cabeçalho de documento está em formato inválido.",
                )
            if label not in columns:
                columns.append(label)
            values[label] = field.get("value", "")
        if table_records is None:
            documents.append((row["filename"], values))
        elif table_records:
            documents.extend((row["filename"], dict(record)) for record in table_records)
        else:
            # Mantém o arquivo visível na planilha mesmo sem linhas extraídas.
            documents.append((row["filename"], {}))

    source_column = "Arquivo"
    suffix = 2
    while source_column.casefold() in {column.casefold() for column in columns}:
        source_column = f"Arquivo de origem {suffix}"
        suffix += 1
    headers = [source_column, *columns]
    records = [
        {
            source_column: filename,
            **{column: values.get(column, "") for column in columns},
        }
        for filename, values in documents
    ]
    return headers, records


XML_INVALID_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
DOCX_MEDIA_TYPE = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)


def build_docx(headers: list[str], records: list[dict[str, object]]) -> bytes:
    from docx import Document
    from docx.enum.section import WD_ORIENT
    from docx.shared import Cm

    document = Document()
    if len(headers) > 5:
        section = document.sections[0]
        section.orientation = WD_ORIENT.LANDSCAPE
        section.page_width, section.page_height = (
            section.page_height,
            section.page_width,
        )
        section.left_margin = section.right_margin = Cm(1.5)
    document.add_heading("Dados extraídos", level=1)
    table = document.add_table(rows=1, cols=len(headers))
    table.style = "Light Grid Accent 1"

    def clean(value: object) -> str:
        return XML_INVALID_CHARACTERS.sub("", display_text(value))

    for index, header in enumerate(headers):
        cell = table.rows[0].cells[index]
        cell.text = clean(header)
        for run in cell.paragraphs[0].runs:
            run.bold = True
    for record in records:
        cells = table.add_row().cells
        for index, header in enumerate(headers):
            cells[index].text = clean(record.get(header, ""))
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def export_dynamic_documents(
    rows: list[sqlite3.Row],
    file_format: Literal["xlsx", "csv", "json", "docx"],
    status: str,
    normalize: bool = False,
) -> StreamingResponse:
    headers, records = dynamic_export_data(rows)
    filename = f"documentos_{status}.{file_format}"
    source_column = headers[0]
    if normalize:
        records = [
            {
                header: (
                    record[header]
                    if header == source_column
                    else standardize_value(record[header])
                )
                for header in headers
            }
            for record in records
        ]

    if file_format == "docx":
        try:
            content = build_docx(headers, records)
        except (OSError, ValueError) as exc:
            logger.exception("Falha ao gerar exportação em Word.")
            raise HTTPException(
                status_code=500,
                detail="Não foi possível gerar o documento Word.",
            ) from exc
        return StreamingResponse(
            iter([content]),
            media_type=DOCX_MEDIA_TYPE,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    if file_format == "csv":
        output = StringIO(newline="")
        writer = csv.writer(output, delimiter=";")
        writer.writerow(headers)
        for record in records:
            writer.writerow(
                [excel_value(csv_text(record[header])) for header in headers]
            )
        content = ("\ufeff" + output.getvalue()).encode("utf-8")
        output.close()
        return StreamingResponse(
            iter([content]),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    if file_format == "json":
        content = json.dumps(
            [
                {header: json_value(record[header]) for header in headers}
                for record in records
            ],
            ensure_ascii=False,
            indent=2,
        ).encode("utf-8")
        return StreamingResponse(
            iter([content]),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    output = BytesIO()
    try:
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            safe_records = [
                {header: excel_value(record[header]) for header in headers}
                for record in records
            ]
            pd.DataFrame(safe_records, columns=headers).to_excel(
                writer,
                sheet_name="Dados",
                index=False,
            )
    except (OSError, ValueError) as exc:
        logger.exception("Falha ao gerar exportação dinâmica em lote.")
        raise HTTPException(
            status_code=500,
            detail="Não foi possível gerar a planilha em lote.",
        ) from exc
    return stream_excel(output, filename)


@router.get("/documents/{doc_id}/export")
def export_document(
    doc_id: str,
    request: Request,
<<<<<<< HEAD
    user: dict = Depends(get_current_user),
) -> StreamingResponse:
    row = authorized_document_row(doc_id, user)
=======
    user: dict = Depends(require_roles("admin", "super_admin")),
) -> StreamingResponse:
    row = get_document_row(doc_id)
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
    fields = read_document_fields(row)
    structured_fields = [
        field for field in fields
        if field["key"] != "texto_bruto"
    ]
    has_structured_data = any(
        has_value(field["value"])
        for field in structured_fields
    )
    scalar_fields = [
        field for field in structured_fields
        if not isinstance(field["value"], (list, dict))
    ]
    table_fields = [
        field for field in structured_fields
        if isinstance(field["value"], list) and field["value"]
    ]
    raw_text = ""
    if not has_structured_data:
        raw_text = next(
            (
                str(field["value"]).strip()
                for field in fields
                if field["key"] == "texto_bruto"
            ),
            "",
        )
        if not raw_text:
            raise HTTPException(
                status_code=422,
                detail=(
                    "O OCR não identificou dados para exportar. Confira os campos "
                    "manualmente ou verifique a qualidade da imagem."
                ),
            )

    output = BytesIO()
    used_sheet_names: set[str] = set()
    try:
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            if scalar_fields:
                data = {
                    field["label"]: [excel_value(field["value"])]
                    for field in scalar_fields
                }
                pd.DataFrame(data).to_excel(
                    writer,
                    sheet_name=unique_sheet_name("Dados", used_sheet_names),
                    index=False,
                )
            elif raw_text:
                pd.DataFrame(
                    {"Texto reconhecido pelo OCR": [excel_value(raw_text)]}
                ).to_excel(
                    writer,
                    sheet_name=unique_sheet_name("Dados", used_sheet_names),
                    index=False,
                )

            schema = get_document_type(
                row["document_type"] or DEFAULT_DOCUMENT_TYPE
            )
            table_definitions = {
                field["key"]: field
                for field in (schema or {}).get("fields", [])
                if field["type"] == "table"
            }
            for field in table_fields:
                values = field["value"]
                if not all(isinstance(item, dict) for item in values):
                    raise ValueError("A table field contains invalid rows.")
                definition = table_definitions.get(field["key"], {})
                columns = definition.get("columns") or [
                    {"key": key, "label": key}
                    for key in values[0].keys()
                ]
                records = [
                    {
                        column["label"]: excel_value(
                            item.get(column["key"], "")
                        )
                        for column in columns
                    }
                    for item in values
                ]
                pd.DataFrame(
                    records,
                    columns=[column["label"] for column in columns],
                ).to_excel(
                    writer,
                    sheet_name=unique_sheet_name(
                        field["label"],
                        used_sheet_names,
                    ),
                    index=False,
                )
    except (OSError, ValueError) as exc:
        logger.exception("Falha ao gerar exportação do documento %s", doc_id)
        raise HTTPException(
            status_code=500,
            detail="Não foi possível gerar a planilha.",
        ) from exc
    response = stream_excel(
        output,
        f"Dados_{Path(row['filename']).stem}.xlsx",
    )
    audit("document_exported", user["id"], request, doc_id)
    return response


@router.get("/export")
def export_documents(
    request: Request,
    status: Literal["approved", "rejected", "review", "error"] = "approved",
    ids: str | None = None,
    output_format: Literal["xlsx", "csv", "json", "docx"] = Query(
        default="xlsx",
        alias="format",
    ),
    normalize: bool = False,
<<<<<<< HEAD
    user: dict = Depends(get_current_user),
) -> StreamingResponse:
    if ids is None:
        owner_filter = " AND owner_id = ?" if user["role"] == "user" else ""
        parameters = (status, user["id"]) if user["role"] == "user" else (status,)
        with connect_db() as conn:
            rows = conn.execute(
                f"""
                SELECT id, filename, status, uploaded_at, fields_json,
                       document_type, extraction_mode, row_layout
                FROM documents
                WHERE status = ?{owner_filter}
                ORDER BY uploaded_at DESC
                """,
                parameters,
=======
    user: dict = Depends(require_roles("admin", "super_admin")),
) -> StreamingResponse:
    if ids is None:
        with connect_db() as conn:
            rows = conn.execute(
                """
                SELECT id, filename, status, uploaded_at, fields_json,
                       document_type, extraction_mode, row_layout
                FROM documents
                WHERE status = ?
                ORDER BY uploaded_at DESC
                """,
                (status,),
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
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
<<<<<<< HEAD
        owner_filter = " AND owner_id = ?" if user["role"] == "user" else ""
=======
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
        with connect_db() as conn:
            for offset in range(0, len(requested_ids), 900):
                batch_ids = requested_ids[offset:offset + 900]
                placeholders = ",".join("?" for _ in batch_ids)
<<<<<<< HEAD
                parameters = (
                    [*batch_ids, user["id"]]
                    if user["role"] == "user"
                    else batch_ids
                )
=======
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
                batch_rows = conn.execute(
                    f"""
                    SELECT id, filename, status, uploaded_at, fields_json,
                           document_type, extraction_mode, row_layout
                    FROM documents
<<<<<<< HEAD
                    WHERE id IN ({placeholders}){owner_filter}
                    """,
                    parameters,
=======
                    WHERE id IN ({placeholders})
                    """,
                    batch_ids,
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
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

    all_dynamic = all(
        row["extraction_mode"] in ("custom", "auto")
        for row in rows
    )
    if output_format != "xlsx" and not all_dynamic:
        raise HTTPException(
            status_code=422,
            detail=(
                "CSV, JSON e Word estão disponíveis para documentos com colunas "
                "definidas ou sugeridas pela IA. Tipos padrão com tabelas "
                "precisam ser exportados em Excel."
            ),
        )
    if not all_dynamic and any(row["row_layout"] == "multiple" for row in rows):
        raise HTTPException(
            status_code=422,
            detail=(
                "Documentos com várias linhas por arquivo precisam ser "
                "exportados separadamente dos tipos padrão."
            ),
        )
    if all_dynamic:
        response = export_dynamic_documents(rows, output_format, status, normalize)
        audit("documents_exported", user["id"], request)
        return response

    groups: dict[str, list[tuple[sqlite3.Row, list[dict]]]] = {}
    schemas: dict[str, dict] = {}
    dynamic_groups: set[str] = set()
    for row in rows:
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

        if row["extraction_mode"] in ("custom", "auto"):
            fields_schema = [
                {
                    "key": field["key"],
                    "label": field["label"],
                    "type": "text",
                }
                for field in fields
                if isinstance(field, dict) and field.get("key") != "texto_bruto"
            ]
            profile = json.dumps(
                [(field["key"], field["label"]) for field in fields_schema],
                ensure_ascii=False,
                separators=(",", ":"),
            )
            group_key = f"dynamic:{row['extraction_mode']}:{profile}"
            schema = {
                "label": (
                    "Colunas definidas"
                    if row["extraction_mode"] == "custom"
                    else "Colunas sugeridas pela IA"
                ),
                "fields": fields_schema,
            }
            dynamic_groups.add(group_key)
        else:
            group_key = row["document_type"] or DEFAULT_DOCUMENT_TYPE
            schema = get_document_type(group_key)
            if schema is None:
                group_key = DEFAULT_DOCUMENT_TYPE
                schema = get_document_type(group_key)
            if schema is None:
                logger.error(
                    "Schema padrão não encontrado durante a exportação em lote."
                )
                raise HTTPException(
                    status_code=500,
                    detail="O schema padrão não está disponível para exportação.",
                )
        groups.setdefault(group_key, []).append((row, fields))
        schemas[group_key] = schema

    output = BytesIO()
    try:
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            used_sheet_names: set[str] = set()
            dynamic_metadata = []
            dynamic_sheet_number = 0
            multiple_types = len(groups) > 1
            for group_key, type_documents in groups.items():
                schema = schemas[group_key]
                fields_schema = schema["fields"]
                if group_key in dynamic_groups:
                    dynamic_sheet_number += 1
                    data_sheet = unique_sheet_name(
                        "Dados" if len(groups) == 1 else f"Dados_{dynamic_sheet_number}",
                        used_sheet_names,
                    )
                    data_columns = [field["label"] for field in fields_schema]
                    data_records = []
                    for row, fields in type_documents:
                        fields_by_key = {
                            field["key"]: field
                            for field in fields
                            if isinstance(field, dict)
                            and isinstance(field.get("key"), str)
                        }
                        data_records.append({
                            field_schema["label"]: excel_value(
                                fields_by_key.get(field_schema["key"], {}).get(
                                    "value",
                                    "",
                                )
                            )
                            for field_schema in fields_schema
                        })
                        dynamic_metadata.append({
                            "linha_dados": len(data_records) + 1,
                            "documento_id": excel_value(row["id"]),
                            "arquivo": excel_value(row["filename"]),
                            "data_envio": excel_value(row["uploaded_at"]),
                            "aba_dados": data_sheet,
                        })
                    pd.DataFrame(
                        data_records,
                        columns=data_columns,
                    ).to_excel(writer, sheet_name=data_sheet, index=False)
                    continue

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
                        if isinstance(field, dict)
                        and isinstance(field.get("key"), str)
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
                    f"Documentos_{group_key}" if multiple_types else "Documentos"
                )
                pd.DataFrame(
                    document_records,
                    columns=document_columns,
                ).to_excel(
                    writer,
                    sheet_name=unique_sheet_name(
                        document_sheet,
                        used_sheet_names,
                    ),
                    index=False,
                )

                for field_schema in fields_schema:
                    if field_schema["type"] != "table":
                        continue
                    table_columns = [
                        "documento_id",
                        *[
                            column["label"]
                            for column in field_schema.get("columns", [])
                        ],
                    ]
                    table_sheet = (
                        f"{group_key}_{field_schema['key']}"
                        if multiple_types
                        else field_schema["key"]
                    )
                    pd.DataFrame(
                        table_records[field_schema["key"]],
                        columns=table_columns,
                    ).to_excel(
                        writer,
                        sheet_name=unique_sheet_name(
                            table_sheet,
                            used_sheet_names,
                        ),
                        index=False,
                    )
            if dynamic_metadata:
                pd.DataFrame(
                    dynamic_metadata,
                    columns=[
                        "linha_dados",
                        "documento_id",
                        "arquivo",
                        "data_envio",
                        "aba_dados",
                    ],
                ).to_excel(
                    writer,
                    sheet_name=unique_sheet_name("Metadados", used_sheet_names),
                    index=False,
                )
    except (OSError, ValueError) as exc:
        logger.exception("Falha ao gerar exportação em lote.")
        raise HTTPException(
            status_code=500,
            detail="Não foi possível gerar a planilha em lote.",
        ) from exc

    response = stream_excel(output, f"documentos_{status}.xlsx")
    audit("documents_exported", user["id"], request)
    return response
