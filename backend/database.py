import json
import logging
import mimetypes
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Generator

from fastapi import HTTPException

from . import config


logger = logging.getLogger("seda")


@contextmanager
def connect_db() -> Generator[sqlite3.Connection, None, None]:
    conn = sqlite3.connect(config.DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db() -> None:
    with connect_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                status TEXT NOT NULL,
                uploaded_at TEXT NOT NULL,
                fields_json TEXT NOT NULL,
                file_path TEXT,
                file_size INTEGER NOT NULL DEFAULT 0,
                content_type TEXT NOT NULL DEFAULT 'application/octet-stream',
                ocr_error TEXT,
                extraction_method TEXT NOT NULL DEFAULT 'classic',
                document_type TEXT NOT NULL DEFAULT 'generico'
            )
            """
        )
        columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(documents)")
        }
        migrations = {
            "file_size": "ALTER TABLE documents ADD COLUMN file_size INTEGER NOT NULL DEFAULT 0",
            "content_type": (
                "ALTER TABLE documents ADD COLUMN content_type TEXT "
                "NOT NULL DEFAULT 'application/octet-stream'"
            ),
            "ocr_error": "ALTER TABLE documents ADD COLUMN ocr_error TEXT",
            "extraction_method": (
                "ALTER TABLE documents ADD COLUMN extraction_method TEXT "
                "NOT NULL DEFAULT 'classic'"
            ),
            "document_type": (
                "ALTER TABLE documents ADD COLUMN document_type TEXT "
                "NOT NULL DEFAULT 'generico'"
            ),
        }
        for column, statement in migrations.items():
            if column not in columns:
                try:
                    conn.execute(statement)
                except sqlite3.OperationalError:
                    current_columns = {
                        row["name"] for row in conn.execute(
                            "PRAGMA table_info(documents)"
                        )
                    }
                    if column not in current_columns:
                        raise
                    columns = current_columns
                else:
                    columns.add(column)


def read_document_fields(row: sqlite3.Row) -> list[dict]:
    return json.loads(row["fields_json"])


def stored_file_path(path_value: str | None) -> Path | None:
    if not path_value:
        return None
    path = Path(path_value)
    if not path.is_absolute():
        path = config.BASE_DIR / path
    return path


def serialize_document(
    row: sqlite3.Row,
    include_fields: bool = False,
    include_raw_text: bool = True,
) -> dict:
    file_path = stored_file_path(row["file_path"])
    size = row["file_size"]
    if not size and file_path is not None and file_path.is_file():
        size = file_path.stat().st_size
    content_type = row["content_type"]
    if content_type == "application/octet-stream":
        content_type = mimetypes.guess_type(row["filename"])[0] or content_type
    document = {
        "id": row["id"],
        "filename": row["filename"],
        "status": row["status"],
        "uploaded_at": row["uploaded_at"],
        "size": size,
        "content_type": content_type,
        "ocr_error": row["ocr_error"],
        "extraction_method": row["extraction_method"],
        "document_type": row["document_type"],
    }
    if include_fields:
        fields = read_document_fields(row)
        document["fields"] = fields if include_raw_text else [
            field for field in fields if field.get("key") != "texto_bruto"
        ]
    return document


def get_document_row(doc_id: str) -> sqlite3.Row:
    with connect_db() as conn:
        row = conn.execute(
            "SELECT * FROM documents WHERE id = ?",
            (doc_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Documento não encontrado.")
    return row
