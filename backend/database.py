import json
import logging
import mimetypes
import re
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
                document_type TEXT NOT NULL DEFAULT 'generico',
                extraction_mode TEXT NOT NULL DEFAULT 'standard',
                requested_columns_json TEXT NOT NULL DEFAULT '[]',
                row_layout TEXT NOT NULL DEFAULT 'single',
                extraction_source TEXT,
                fallback_reason TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS column_templates (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                columns_json TEXT NOT NULL,
                row_layout TEXT NOT NULL DEFAULT 'single',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('super_admin', 'admin', 'user')),
                is_active INTEGER NOT NULL DEFAULT 1,
                must_change_password INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                last_login_at TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                action TEXT NOT NULL,
                document_id TEXT,
                ip TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                type TEXT NOT NULL,
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                document_id TEXT,
                created_at TEXT NOT NULL,
                read_at TEXT,
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_notifications_user_read_created
            ON notifications (user_id, read_at, created_at)
            """
        )
        conn.execute(
            """
            DELETE FROM notifications
            WHERE read_at IS NOT NULL
              AND datetime(read_at) < datetime('now', '-90 days')
            """
        )
        migrations = {
            "documents": {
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
                "extraction_mode": (
                    "ALTER TABLE documents ADD COLUMN extraction_mode TEXT "
                    "NOT NULL DEFAULT 'standard'"
                ),
                "requested_columns_json": (
                    "ALTER TABLE documents ADD COLUMN requested_columns_json TEXT "
                    "NOT NULL DEFAULT '[]'"
                ),
                "row_layout": (
                    "ALTER TABLE documents ADD COLUMN row_layout TEXT "
                    "NOT NULL DEFAULT 'single'"
                ),
                "owner_id": "ALTER TABLE documents ADD COLUMN owner_id INTEGER",
                "extraction_source": (
                    "ALTER TABLE documents ADD COLUMN extraction_source TEXT"
                ),
                "fallback_reason": (
                    "ALTER TABLE documents ADD COLUMN fallback_reason TEXT"
                ),
            },
            "column_templates": {
                "owner_id": "ALTER TABLE column_templates ADD COLUMN owner_id INTEGER",
            },
        }
        for table, table_migrations in migrations.items():
            columns = {
                row["name"] for row in conn.execute(f"PRAGMA table_info({table})")
            }
            for column, statement in table_migrations.items():
                if column in columns:
                    continue
                try:
                    conn.execute(statement)
                except sqlite3.OperationalError:
                    current_columns = {
                        row["name"]
                        for row in conn.execute(f"PRAGMA table_info({table})")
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
    if path.is_absolute():
        if path.is_file():
            return path
        relocated_path = config.UPLOAD_DIR / path.name
        return relocated_path if relocated_path.is_file() else path

    if len(path.parts) == 1:
        return config.UPLOAD_DIR / path.name

    legacy_path = config.BASE_DIR / path
    if legacy_path.is_file():
        return legacy_path
    relocated_path = config.UPLOAD_DIR / path.name
    return relocated_path if relocated_path.is_file() else legacy_path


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
        "extraction_mode": row["extraction_mode"],
        "requested_columns": json.loads(row["requested_columns_json"]),
        "row_layout": (
            row["row_layout"] if "row_layout" in row.keys() else "single"
        ),
        "extraction_source": (
            row["extraction_source"] if "extraction_source" in row.keys() else None
        ),
        "fallback_reason": (
            row["fallback_reason"] if "fallback_reason" in row.keys() else None
        ),
    }
    if include_fields:
        fields = read_document_fields(row)
        document["fields"] = fields if include_raw_text else [
            field for field in fields if field.get("key") != "texto_bruto"
        ]
    return document


def get_document_row(doc_id: str) -> sqlite3.Row:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", doc_id):
        raise HTTPException(status_code=404, detail="Documento não encontrado.")
    with connect_db() as conn:
        row = conn.execute(
            "SELECT * FROM documents WHERE id = ?",
            (doc_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Documento não encontrado.")
    return row
