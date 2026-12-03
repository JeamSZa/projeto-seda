import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient

from backend import config, database, main


class DocumentUploadApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.database_path = root / "test.db"
        self.upload_dir = root / "uploads"
        self.upload_dir.mkdir()
        self.database_patcher = patch.object(config, "DATABASE_PATH", self.database_path)
        self.upload_patcher = patch.object(config, "UPLOAD_DIR", self.upload_dir)
        self.database_patcher.start()
        self.upload_patcher.start()
        self.addCleanup(self.database_patcher.stop)
        self.addCleanup(self.upload_patcher.stop)
        self.addCleanup(self.temp_dir.cleanup)
        database.init_db()
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)

    def make_pdf(self) -> bytes:
        with pymupdf.open() as document:
            page = document.new_page()
            page.insert_text((72, 72), "Nome: CLIENTE TESTE")
            return document.tobytes()

    def test_valid_pdf_is_saved_with_extracted_fields(self) -> None:
        fields = [
            {"key": "cliente", "label": "Nome do cliente", "value": "CLIENTE TESTE"}
        ]
        with patch("backend.routes.documents.extract_document") as extract_document:
            extract_document.return_value = (fields, "classic", None, "generico")
            response = self.client.post(
                "/documents",
                files={
                    "file": (
                        "documento.pdf",
                        self.make_pdf(),
                        "application/pdf",
                    )
                },
            )

        self.assertEqual(response.status_code, 201)
        document = response.json()
        self.assertEqual(document["status"], "review")
        self.assertEqual(document["fields"], fields)
        stored_files = list(self.upload_dir.iterdir())
        self.assertEqual(len(stored_files), 1)
        self.assertTrue(stored_files[0].is_file())
        with closing(sqlite3.connect(self.database_path)) as connection:
            row = connection.execute(
                "SELECT filename, fields_json, file_path FROM documents WHERE id = ?",
                (document["id"],),
            ).fetchone()
        self.assertEqual(row[0], "documento.pdf")
        self.assertEqual(json.loads(row[1]), fields)
        self.assertEqual(Path(row[2]), stored_files[0])

    def test_invalid_pdf_is_rejected_and_removed(self) -> None:
        response = self.client.post(
            "/documents",
            files={"file": ("documento.pdf", b"not a PDF", "application/pdf")},
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(list(self.upload_dir.iterdir()), [])
        with closing(sqlite3.connect(self.database_path)) as connection:
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM documents").fetchone()[0],
                0,
            )

    def test_mismatched_content_type_is_rejected_before_storage(self) -> None:
        response = self.client.post(
            "/documents",
            files={"file": ("documento.pdf", self.make_pdf(), "application/zip")},
        )

        self.assertEqual(response.status_code, 415)
        self.assertEqual(list(self.upload_dir.iterdir()), [])

    def test_oversized_upload_is_rejected_and_removed(self) -> None:
        response = self.client.post(
            "/documents",
            files={
                "file": (
                    "documento.pdf",
                    b"x" * (config.MAX_FILE_SIZE + 1),
                    "application/pdf",
                )
            },
        )

        self.assertEqual(response.status_code, 413)
        self.assertEqual(list(self.upload_dir.iterdir()), [])
