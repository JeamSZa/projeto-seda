import json
import sqlite3
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from backend import config, database, main


class DocumentTypeApiTests(unittest.TestCase):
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

    def create_document(
        self,
        *,
        status: str = "review",
        fields: list[dict] | None = None,
        document_id: str = "document-test",
        document_type: str = "generico",
    ) -> tuple[str, Path]:
        filename = (
            "document.pdf" if document_id == "document-test"
            else f"{document_id}.pdf"
        )
        file_path = self.upload_dir / filename
        file_path.write_bytes(b"synthetic pdf fixture")
        with database.connect_db() as conn:
            conn.execute(
                """
                INSERT INTO documents (
                    id, filename, status, uploaded_at, fields_json, file_path,
                    file_size, content_type, document_type
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    document_id,
                    filename,
                    status,
                    "2026-01-01T00:00:00+00:00",
                    json.dumps(fields or [], ensure_ascii=False),
                    str(file_path),
                    file_path.stat().st_size,
                    "application/pdf",
                    document_type,
                ),
            )
        return document_id, file_path

    def test_document_types_endpoint_exposes_provisional_table_schema(self) -> None:
        response = self.client.get("/document-types")

        self.assertEqual(response.status_code, 200)
        types = {item["key"]: item for item in response.json()}
        self.assertEqual(
            set(types),
            {
                "generico",
                "extrato_bancario",
                "informe_rendimentos",
                "nota_corretagem",
            },
        )
        self.assertTrue(types["extrato_bancario"]["provisional"])
        fields = {
            field["key"]: field
            for field in types["extrato_bancario"]["fields"]
        }
        self.assertEqual(fields["lancamentos"]["type"], "table")
        self.assertEqual(
            [column["key"] for column in fields["lancamentos"]["columns"]],
            ["data", "descricao", "valor", "saldo"],
        )

    def test_reextract_persists_selected_type_and_table_values(self) -> None:
        document_id, file_path = self.create_document()
        extracted_fields = [
            {
                "key": "lancamentos",
                "label": "Lançamentos",
                "value": [
                    {
                        "data": "01/01/2026",
                        "descricao": "Depósito",
                        "valor": "100,00",
                        "saldo": "100,00",
                    }
                ],
            }
        ]
        with patch("backend.routes.documents.extract_document") as extract_document:
            extract_document.return_value = (
                extracted_fields,
                "llm",
                None,
                "extrato_bancario",
            )
            response = self.client.post(
                f"/documents/{document_id}/reextract",
                json={
                    "document_type": "extrato_bancario",
                    "confirm_free_tier_privacy": False,
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["document_type"], "extrato_bancario")
        self.assertEqual(response.json()["fields"], extracted_fields)
        extract_document.assert_called_once_with(
            file_path,
            "application/pdf",
            config.LLM_SETTINGS,
            False,
            "extrato_bancario",
        )
        with database.connect_db() as conn:
            stored = conn.execute(
                "SELECT document_type, fields_json FROM documents WHERE id = ?",
                (document_id,),
            ).fetchone()
        self.assertEqual(stored["document_type"], "extrato_bancario")
        self.assertEqual(json.loads(stored["fields_json"]), extracted_fields)

    def test_reextract_rejects_non_pending_documents(self) -> None:
        document_id, _ = self.create_document(status="approved")

        response = self.client.post(
            f"/documents/{document_id}/reextract",
            json={"document_type": "generico"},
        )

        self.assertEqual(response.status_code, 409)

    def test_update_from_old_client_preserves_optional_metadata(self) -> None:
        document_id, _ = self.create_document(
            fields=[
                {
                    "key": "cliente",
                    "label": "Cliente",
                    "value": "Anterior",
                    "confidence": 0.9,
                    "source_snippet": "Cliente: Anterior",
                }
            ]
        )

        response = self.client.put(
            f"/documents/{document_id}",
            json={
                "status": "review",
                "fields": [
                    {
                        "key": "cliente",
                        "label": "Cliente",
                        "value": "Atualizado",
                    }
                ],
            },
        )

        self.assertEqual(response.status_code, 200)
        with database.connect_db() as conn:
            stored_fields = json.loads(conn.execute(
                "SELECT fields_json FROM documents WHERE id = ?",
                (document_id,),
            ).fetchone()["fields_json"])
        self.assertEqual(stored_fields[0]["value"], "Atualizado")
        self.assertEqual(stored_fields[0]["confidence"], 0.9)
        self.assertEqual(stored_fields[0]["source_snippet"], "Cliente: Anterior")

    def test_empty_table_does_not_hide_ocr_text_in_export(self) -> None:
        document_id, _ = self.create_document(fields=[
            {"key": "lancamentos", "label": "Lançamentos", "value": []},
            {"key": "texto_bruto", "label": "Texto extraído", "value": "Texto OCR"},
        ])

        response = self.client.get(f"/documents/{document_id}/export")

        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(response.content), read_only=True)
        try:
            self.assertEqual(
                workbook.active["A1"].value,
                "Texto reconhecido pelo OCR",
            )
            self.assertEqual(workbook.active["A2"].value, "Texto OCR")
        finally:
            workbook.close()
        self.assertEqual(list(self.upload_dir.glob("export_*.xlsx")), [])

    def test_table_values_are_exported_as_json(self) -> None:
        document_id, _ = self.create_document(fields=[
            {
                "key": "lancamentos",
                "label": "Lançamentos",
                "value": [{"descricao": "Depósito", "valor": "100,00"}],
            }
        ])

        response = self.client.get(f"/documents/{document_id}/export")

        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(response.content), read_only=True)
        try:
            self.assertEqual(workbook.active["A1"].value, "Lançamentos")
            self.assertEqual(
                json.loads(workbook.active["A2"].value),
                [{"descricao": "Depósito", "valor": "100,00"}],
            )
        finally:
            workbook.close()
        self.assertEqual(list(self.upload_dir.glob("export_*.xlsx")), [])

    def test_batch_export_groups_types_and_defaults_to_approved(self) -> None:
        generic_id, _ = self.create_document(
            status="approved",
            fields=[{"key": "cliente", "label": "Nome do cliente", "value": "Cliente A"}],
        )
        statement_id, _ = self.create_document(
            status="approved",
            document_id="statement",
            document_type="extrato_bancario",
            fields=[
                {"key": "titular", "label": "Titular da conta", "value": "Cliente B"},
                {
                    "key": "lancamentos",
                    "label": "Lançamentos",
                    "value": [
                        {
                            "data": "01/01/2026",
                            "descricao": "Depósito",
                            "valor": "100,00",
                            "saldo": "100,00",
                        }
                    ],
                },
            ],
        )
        pending_id, _ = self.create_document(
            status="review",
            document_id="pending",
        )

        response = self.client.get("/export")

        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(response.content), read_only=True)
        try:
            self.assertEqual(
                set(workbook.sheetnames),
                {
                    "Documentos_generico",
                    "Documentos_extrato_bancario",
                    "extrato_bancario_lancamentos",
                },
            )
            exported_ids = {
                worksheet.cell(row=2, column=1).value
                for worksheet in workbook.worksheets
                if worksheet.title.startswith("Documentos_")
            }
            self.assertEqual(exported_ids, {generic_id, statement_id})
            table_sheet = workbook["extrato_bancario_lancamentos"]
            self.assertEqual(table_sheet["A1"].value, "documento_id")
            self.assertEqual(table_sheet["A2"].value, statement_id)
            self.assertEqual(table_sheet["C2"].value, "Depósito")
        finally:
            workbook.close()
        self.assertNotIn(pending_id, exported_ids)
        self.assertEqual(
            list(self.upload_dir.glob("export_*.xlsx")),
            [],
        )

    def test_batch_export_ids_must_match_requested_status(self) -> None:
        pending_id, _ = self.create_document(status="review")

        default_response = self.client.get("/export", params={"ids": pending_id})
        review_response = self.client.get(
            "/export",
            params={"status": "review", "ids": pending_id},
        )

        self.assertEqual(default_response.status_code, 409)
        self.assertEqual(review_response.status_code, 200)
        workbook = load_workbook(BytesIO(review_response.content), read_only=True)
        try:
            self.assertEqual(workbook.sheetnames, ["Documentos"])
        finally:
            workbook.close()

    def test_migration_adds_document_type_to_legacy_database(self) -> None:
        conn = sqlite3.connect(self.database_path)
        try:
            with conn:
                conn.execute("DROP TABLE documents")
                conn.execute(
                    """
                    CREATE TABLE documents (
                        id TEXT PRIMARY KEY,
                        filename TEXT NOT NULL,
                        status TEXT NOT NULL,
                        uploaded_at TEXT NOT NULL,
                        fields_json TEXT NOT NULL,
                        file_path TEXT
                    )
                    """
                )
                conn.execute(
                    """
                    INSERT INTO documents (id, filename, status, uploaded_at, fields_json)
                    VALUES ('legacy', 'legacy.pdf', 'review', '2026-01-01', '[]')
                    """
                )
        finally:
            conn.close()

        database.init_db()

        with database.connect_db() as conn:
            columns = {
                row["name"] for row in conn.execute("PRAGMA table_info(documents)")
            }
            document_type = conn.execute(
                "SELECT document_type FROM documents WHERE id = 'legacy'"
            ).fetchone()["document_type"]
        self.assertIn("document_type", columns)
        self.assertEqual(document_type, "generico")


if __name__ == "__main__":
    unittest.main()
