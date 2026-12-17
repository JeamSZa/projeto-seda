import os

os.environ["SEDA_JWT_SECRET"] = "test-only-signing-secret-that-is-not-used-outside-tests"

import csv
import json
import sqlite3
import tempfile
import unittest
from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pymupdf
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from backend import config, database, main
from backend.extraction.llm import LLMSettings
from auth_helpers import create_test_user, set_client_user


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
        self.test_user = create_test_user("admin")
        set_client_user(self.client, self.test_user)
        self.addCleanup(self.client.close)

    def create_document(
        self,
        *,
        status: str = "review",
        fields: list[dict] | None = None,
        document_id: str = "document-test",
        document_type: str = "generico",
        extraction_mode: str = "standard",
        requested_columns: list[str] | None = None,
    ) -> tuple[str, Path]:
        filename = "document.pdf" if document_id == "document-test" else f"{document_id}.pdf"
        file_path = self.upload_dir / filename
        with pymupdf.open() as document:
            document.new_page()
            file_path.write_bytes(document.tobytes())
        with database.connect_db() as conn:
            conn.execute(
                """
                INSERT INTO documents (
                    id, filename, status, uploaded_at, fields_json, file_path,
                    file_size, content_type, document_type, extraction_mode,
                    requested_columns_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    extraction_mode,
                    json.dumps(requested_columns or [], ensure_ascii=False),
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
        fields = {field["key"]: field for field in types["extrato_bancario"]["fields"]}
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
        settings = LLMSettings(
            provider="classic",
            api_key="",
            model="gemini-3.5-flash-lite",
            data_tier="free",
            timeout_seconds=5,
        )
        with (
            patch.object(config, "LLM_SETTINGS", settings),
            patch("backend.routes.documents.extract_document") as extract_document,
        ):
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
            settings,
            False,
            "extrato_bancario",
            "standard",
            None,
        )
        with database.connect_db() as conn:
            stored = conn.execute(
                "SELECT document_type, fields_json FROM documents WHERE id = ?",
                (document_id,),
            ).fetchone()
        self.assertEqual(stored["document_type"], "extrato_bancario")
        self.assertEqual(json.loads(stored["fields_json"]), extracted_fields)

    def test_reextract_reopens_approved_document_for_review(self) -> None:
        document_id, _ = self.create_document(status="approved")
        completed = AsyncMock(
            return_value=(
                [{"key": "cliente", "label": "Cliente", "value": "Novo"}],
                "llm",
                None,
                "generico",
                "gemini",
                None,
                None,
            )
        )
        with patch("backend.routes.documents.run_extraction", completed):
            response = self.client.post(
                f"/documents/{document_id}/reextract",
                json={"document_type": "generico"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "review")

    def test_manual_edit_clears_ai_confidence_and_source(self) -> None:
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
            stored_fields = json.loads(
                conn.execute(
                    "SELECT fields_json FROM documents WHERE id = ?",
                    (document_id,),
                ).fetchone()["fields_json"]
            )
        self.assertEqual(stored_fields[0]["value"], "Atualizado")
        # Valor editado manualmente não herda confiança/origem da IA.
        self.assertTrue(stored_fields[0]["manual"])
        self.assertNotIn("confidence", stored_fields[0])
        self.assertNotIn("source_snippet", stored_fields[0])

    def test_empty_table_does_not_hide_ocr_text_in_export(self) -> None:
        document_id, _ = self.create_document(
            fields=[
                {"key": "lancamentos", "label": "Lançamentos", "value": []},
                {"key": "texto_bruto", "label": "Texto extraído", "value": "Texto OCR"},
            ]
        )

        response = self.client.get(f"/documents/{document_id}/export?allow_draft=true")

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

    def test_table_values_are_exported_as_a_separate_tabular_sheet(self) -> None:
        document_id, _ = self.create_document(
            fields=[
                {
                    "key": "lancamentos",
                    "label": "Lançamentos",
                    "value": [{"descricao": "Depósito", "valor": "100,00"}],
                }
            ]
        )

        response = self.client.get(f"/documents/{document_id}/export?allow_draft=true")

        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(response.content), read_only=True)
        try:
            self.assertEqual(workbook.sheetnames, ["Lançamentos"])
            self.assertEqual(workbook.active["A1"].value, "descricao")
            self.assertEqual(workbook.active["B1"].value, "valor")
            self.assertEqual(
                (workbook.active["A2"].value, workbook.active["B2"].value),
                ("Depósito", "100,00"),
            )
        finally:
            workbook.close()
        self.assertEqual(list(self.upload_dir.glob("export_*.xlsx")), [])

    def test_individual_export_escapes_formula_like_values(self) -> None:
        document_id, _ = self.create_document(
            fields=[
                {
                    "key": "observacoes",
                    "label": "Observações",
                    "value": "=1+1",
                }
            ]
        )

        response = self.client.get(f"/documents/{document_id}/export?allow_draft=true")

        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(response.content), read_only=True)
        try:
            self.assertEqual(workbook["Dados"]["A2"].value, "'=1+1")
        finally:
            workbook.close()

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

    def test_custom_columns_batch_export_is_one_table_with_source_file(self) -> None:
        self.create_document(
            status="approved",
            fields=[
                {"key": "column_1", "label": "Cliente", "value": "Cliente A"},
                {"key": "column_2", "label": "Valor", "value": "1250,00"},
            ],
            extraction_mode="custom",
            requested_columns=["Cliente", "Valor"],
        )
        self.create_document(
            status="approved",
            document_id="custom-second",
            fields=[
                {"key": "column_1", "label": "Cliente", "value": "Cliente B"},
                {"key": "column_2", "label": "Valor", "value": "980,00"},
            ],
            extraction_mode="custom",
            requested_columns=["Cliente", "Valor"],
        )

        response = self.client.get("/export")

        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(response.content), read_only=True)
        try:
            self.assertEqual(workbook.sheetnames, ["Dados"])
            data_sheet = workbook["Dados"]
            self.assertEqual(
                [data_sheet.cell(1, column).value for column in range(1, 4)],
                ["Arquivo", "Cliente", "Valor"],
            )
            exported = {
                (
                    data_sheet.cell(row, 1).value,
                    data_sheet.cell(row, 2).value,
                    data_sheet.cell(row, 3).value,
                )
                for row in (2, 3)
            }
            self.assertEqual(
                exported,
                {
                    ("document.pdf", "Cliente A", "1250,00"),
                    ("custom-second.pdf", "Cliente B", "980,00"),
                },
            )
        finally:
            workbook.close()

    def test_dynamic_batch_export_supports_csv_and_escapes_formulas(self) -> None:
        self.create_document(
            status="approved",
            fields=[
                {"key": "column_1", "label": "Cliente", "value": "Cliente A"},
                {"key": "column_2", "label": "Valor", "value": "=1+1"},
            ],
            extraction_mode="custom",
            requested_columns=["Cliente", "Valor"],
        )

        response = self.client.get("/export", params={"format": "csv"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "text/csv; charset=utf-8")
        rows = list(
            csv.DictReader(
                StringIO(response.content.decode("utf-8-sig")),
                delimiter=";",
            )
        )
        self.assertEqual(
            rows,
            [
                {
                    "Arquivo": "document.pdf",
                    "Cliente": "Cliente A",
                    "Valor": "'=1+1",
                }
            ],
        )

    def test_dynamic_batch_export_supports_json(self) -> None:
        self.create_document(
            status="approved",
            fields=[
                {"key": "column_1", "label": "Cliente", "value": "Cliente A"},
                {"key": "column_2", "label": "Valor", "value": 1250},
            ],
            extraction_mode="auto",
        )

        response = self.client.get("/export", params={"format": "json"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            [{"Arquivo": "document.pdf", "Cliente": "Cliente A", "Valor": 1250}],
        )

    def test_dynamic_batch_export_aligns_different_column_sets(self) -> None:
        self.create_document(
            status="approved",
            fields=[{"key": "column_1", "label": "Cliente", "value": "Cliente A"}],
            extraction_mode="custom",
            requested_columns=["Cliente"],
        )
        self.create_document(
            status="approved",
            document_id="auto-second",
            fields=[{"key": "column_1", "label": "Categoria", "value": "Despesa"}],
            extraction_mode="auto",
        )

        response = self.client.get("/export")

        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(response.content), read_only=True)
        try:
            self.assertEqual(workbook.sheetnames, ["Dados"])
            sheet = workbook["Dados"]
            headers = [sheet.cell(1, column).value for column in range(1, 4)]
            self.assertEqual(headers[0], "Arquivo")
            self.assertEqual(set(headers[1:]), {"Cliente", "Categoria"})
            positions = {header: index + 1 for index, header in enumerate(headers)}
            rows_by_file = {
                sheet.cell(row, positions["Arquivo"]).value: {
                    header: sheet.cell(row, position).value
                    for header, position in positions.items()
                    if header != "Arquivo"
                }
                for row in (2, 3)
            }
            self.assertEqual(
                rows_by_file,
                {
                    "document.pdf": {"Cliente": "Cliente A", "Categoria": None},
                    "auto-second.pdf": {"Cliente": None, "Categoria": "Despesa"},
                },
            )
        finally:
            workbook.close()

    def test_non_dynamic_batch_export_rejects_csv_and_json(self) -> None:
        self.create_document(
            status="approved",
            fields=[{"key": "cliente", "label": "Cliente", "value": "Cliente A"}],
        )

        for file_format in ("csv", "json"):
            with self.subTest(format=file_format):
                response = self.client.get(
                    "/export",
                    params={"format": file_format},
                )
                self.assertEqual(response.status_code, 422)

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
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(documents)")}
            document_type = conn.execute(
                "SELECT document_type FROM documents WHERE id = 'legacy'"
            ).fetchone()["document_type"]
        self.assertIn("document_type", columns)
        self.assertIn("extraction_mode", columns)
        self.assertIn("requested_columns_json", columns)
        self.assertEqual(document_type, "generico")


if __name__ == "__main__":
    unittest.main()
