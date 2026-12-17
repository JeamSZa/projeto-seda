import os

os.environ["SEDA_JWT_SECRET"] = "test-only-signing-secret-that-is-not-used-outside-tests"

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient

from backend import config, database, main
from backend.extraction import llm
from backend.extraction.schemas import TableCell, TableExtraction, TableRow
from auth_helpers import create_test_user, set_client_user


def table_field(reviewed_rows=()):
    rows = [
        {"Data": "01/01/2026", "Valor": "100,00"},
        {"Data": "02/01/2026", "Valor": "-35,00"},
        {"Data": "03/01/2026", "Valor": "50,00"},
    ]
    confidences = [0.98, 0.35, 0.99]
    return {
        "key": "table_rows",
        "label": "Linhas extraídas",
        "value": rows,
        "confidence": min(confidences),
        "row_meta": [
            {
                "confidence": confidence,
                "source_snippet": f"linha {index + 1}",
                "reviewed": index in reviewed_rows,
            }
            for index, confidence in enumerate(confidences)
        ],
    }


class RowConfidenceExtractionTests(unittest.TestCase):
    def test_low_row_is_not_hidden_by_average(self) -> None:
        extraction = TableExtraction(
            rows=[
                TableRow(
                    cells=[TableCell(label="Valor", value="100,00")],
                    confidence=0.98,
                    source_snippet="100,00",
                ),
                TableRow(
                    cells=[TableCell(label="Valor", value="-35,00")],
                    confidence=0.35,
                    source_snippet="-35,00",
                ),
            ]
        )
        fields, _ = llm._table_fields(extraction, ["Valor"])
        self.assertEqual(fields[0]["confidence"], 0.35)
        self.assertEqual(
            [meta["confidence"] for meta in fields[0]["row_meta"]],
            [0.98, 0.35],
        )
        self.assertEqual(fields[0]["row_meta"][1]["source_snippet"], "-35,00")


class RowConfidenceApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.upload_dir = root / "uploads"
        self.upload_dir.mkdir()
        for target, value in (
            ("DATABASE_PATH", root / "test.db"),
            ("UPLOAD_DIR", self.upload_dir),
        ):
            patcher = patch.object(config, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.temp_dir.cleanup)
        database.init_db()
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        set_client_user(self.client, create_test_user("admin"))
        file_path = self.upload_dir / "doc.pdf"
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
                ) VALUES (?, ?, 'review', ?, ?, ?, ?, 'application/pdf',
                          'generico', 'custom', '[]')
                """,
                (
                    "doc-rows",
                    "doc.pdf",
                    "2026-01-01T00:00:00+00:00",
                    json.dumps([table_field()]),
                    str(file_path),
                    file_path.stat().st_size,
                ),
            )

    def put(self, field, status="approved"):
        return self.client.put(
            "/documents/doc-rows",
            json={"fields": [field], "status": status},
        )

    def test_approval_blocked_by_unconfirmed_low_row(self) -> None:
        response = self.put(table_field())
        self.assertEqual(response.status_code, 422)
        self.assertIn("linha(s) 2", response.json()["detail"])

    def test_confirming_only_low_row_allows_approval(self) -> None:
        response = self.put(table_field(reviewed_rows={1}))
        self.assertEqual(response.status_code, 200)
        saved = response.json()["fields"][0]
        self.assertEqual(saved["status"] if "status" in saved else "approved", "approved")
        self.assertTrue(saved["row_meta"][1]["reviewed"])
        self.assertEqual(saved["row_meta"][0]["confidence"], 0.98)
        self.assertEqual(response.json()["low_confidence_count"], 0)

    def test_editing_low_row_marks_only_that_row_manual(self) -> None:
        field = table_field()
        field["value"][1]["Valor"] = "-36,00"
        response = self.put(field)
        self.assertEqual(response.status_code, 200)
        saved = response.json()["fields"][0]
        self.assertTrue(saved["row_meta"][1]["manual"])
        self.assertNotIn("confidence", saved["row_meta"][1])
        self.assertEqual(saved["row_meta"][0]["confidence"], 0.98)
        self.assertEqual(saved["row_meta"][2]["confidence"], 0.99)

    def test_row_meta_length_must_match_rows(self) -> None:
        field = table_field()
        field["row_meta"] = field["row_meta"][:1]
        response = self.put(field, status="review")
        self.assertEqual(response.status_code, 422)

    def test_corrupt_fields_are_explicit_in_document_list(self) -> None:
        with database.connect_db() as conn:
            conn.execute(
                "UPDATE documents SET fields_json = ? WHERE id = ?",
                ("{invalid", "doc-rows"),
            )

        response = self.client.get("/documents")
        self.assertEqual(response.status_code, 200)
        document = next(item for item in response.json() if item["id"] == "doc-rows")
        self.assertEqual(
            document["fields_error"],
            "Os campos deste documento estão corrompidos.",
        )
        self.assertIsNone(document["field_count"])
        self.assertIsNone(document["row_count"])
        self.assertIsNone(document["low_confidence_count"])

        detail_response = self.client.get("/documents/doc-rows")
        self.assertEqual(detail_response.status_code, 500)
        self.assertEqual(
            detail_response.json()["detail"],
            "Os campos deste documento estão corrompidos.",
        )


if __name__ == "__main__":
    unittest.main()
