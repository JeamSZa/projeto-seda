import os

os.environ["SEDA_JWT_SECRET"] = "test-only-signing-secret-that-is-not-used-outside-tests"

import json
import tempfile
import unittest
import uuid
from datetime import datetime
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient
from PIL import Image

from backend import config, database, main
from backend.extraction.llm import LLMSettings, extract_local_fallback
from auth_helpers import create_test_user, set_client_user


class RevisaoV2Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.upload_dir = root / "uploads"
        self.upload_dir.mkdir()
        for name, value in (
            ("DATABASE_PATH", root / "test.db"),
            ("UPLOAD_DIR", self.upload_dir),
        ):
            patcher = patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.temp_dir.cleanup)
        database.init_db()
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        self.admin = create_test_user("admin")
        set_client_user(self.client, self.admin)

    def insert_document(
        self,
        filename: str = "documento.pdf",
        status: str = "review",
        batch_id: str | None = None,
        fields: list[dict] | None = None,
    ) -> str:
        doc_id = uuid.uuid4().hex
        path = self.upload_dir / f"{doc_id}.pdf"
        with pymupdf.open() as document:
            page = document.new_page()
            page.insert_text((72, 72), "Cliente: Sintético")
            path.write_bytes(document.tobytes())
        with database.connect_db() as conn:
            conn.execute(
                """
                INSERT INTO documents
                    (id, filename, status, uploaded_at, fields_json, file_path,
                     file_size, content_type, extraction_mode,
                     requested_columns_json, owner_id, batch_id, page_count,
                     version, updated_at, updated_by)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'application/pdf', 'custom',
                        '["Cliente"]', ?, ?, 1, 1, ?, ?)
                """,
                (
                    doc_id,
                    filename,
                    status,
                    datetime.now().astimezone().isoformat(),
                    json.dumps(fields or [{"key": "cliente", "label": "Cliente", "value": "X"}]),
                    path.name,
                    path.stat().st_size,
                    self.admin["id"],
                    batch_id,
                    datetime.now().astimezone().isoformat(),
                    self.admin["id"],
                ),
            )
        return doc_id

    def test_gemini_is_default_provider(self) -> None:
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SEDA_LLM_PROVIDER", None)
            settings = LLMSettings.from_environment()
        self.assertEqual(settings.provider, "gemini")

    def test_health_and_system_status_do_not_leak_key(self) -> None:
        settings = LLMSettings(
            provider="gemini",
            api_key="chave-ficticia-que-nao-deve-vazar",
            model="gemini-3.5-flash-lite",
            data_tier="free",
            timeout_seconds=5,
        )
        self.assertEqual(self.client.get("/health/live").status_code, 200)
        ready = self.client.get("/health/ready")
        self.assertEqual(ready.status_code, 200)
        self.assertTrue(ready.json()["checks"]["database"])

        anonymous = TestClient(main.app)
        self.addCleanup(anonymous.close)
        self.assertEqual(anonymous.get("/system/status").status_code, 401)

        with patch.object(config, "LLM_SETTINGS", settings):
            response = self.client.get("/system/status")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["extraction"]["primary"], "gemini")
        self.assertEqual(payload["extraction"]["fallback"], "tesseract_local")
        self.assertTrue(payload["extraction"]["free_tier_confirmation_required"])
        self.assertNotIn("chave-ficticia", response.text)

    def test_document_list_pagination_search_and_filters(self) -> None:
        self.insert_document("nota-a.pdf", batch_id="lote-1")
        self.insert_document("nota-b.pdf", batch_id="lote-1")
        self.insert_document("extrato.pdf", status="erro_extracao")

        page = self.client.get("/documents", params={"limit": 2, "offset": 0})
        self.assertEqual(page.status_code, 200)
        self.assertEqual(len(page.json()), 2)
        self.assertEqual(page.headers["x-total-count"], "3")

        batch = self.client.get("/documents", params={"batch_id": "lote-1"})
        self.assertEqual(len(batch.json()), 2)
        self.assertTrue(all(item["batch_id"] == "lote-1" for item in batch.json()))

        errors = self.client.get("/documents", params={"status": "error"})
        self.assertEqual([item["filename"] for item in errors.json()], ["extrato.pdf"])

        search = self.client.get("/documents", params={"search": "nota-a"})
        self.assertEqual([item["filename"] for item in search.json()], ["nota-a.pdf"])

        summary = self.client.get("/dashboard/summary").json()
        self.assertEqual(summary["counts"]["error"], 1)
        self.assertIn("sources", summary)

    def test_version_conflict_blocks_stale_review(self) -> None:
        doc_id = self.insert_document()
        payload = {
            "status": "review",
            "expected_version": 99,
            "fields": [{"key": "cliente", "label": "Cliente", "value": "Novo"}],
        }
        self.assertEqual(self.client.put(f"/documents/{doc_id}", json=payload).status_code, 409)

        payload["expected_version"] = 1
        updated = self.client.put(f"/documents/{doc_id}", json=payload)
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["version"], 2)
        self.assertTrue(updated.json()["fields"][0]["manual"])

    def test_approval_requires_populated_field(self) -> None:
        doc_id = self.insert_document(fields=[{"key": "cliente", "label": "Cliente", "value": ""}])
        response = self.client.put(
            f"/documents/{doc_id}",
            json={
                "status": "approved",
                "fields": [{"key": "cliente", "label": "Cliente", "value": ""}],
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_magic_bytes_reject_renamed_image(self) -> None:
        buffer = BytesIO()
        Image.new("RGB", (10, 10), "white").save(buffer, format="JPEG")
        response = self.client.post(
            "/documents",
            files={"file": ("foto.png", buffer.getvalue(), "image/png")},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(list(self.upload_dir.iterdir()), [])

    def test_delete_user_preserves_audit_history(self) -> None:
        super_admin = create_test_user("super_admin", "root@example.test")
        target = create_test_user("user", "alvo@example.test")
        with database.connect_db() as conn:
            conn.execute(
                "INSERT INTO audit_log (user_id, action, created_at) VALUES (?, ?, ?)",
                (target["id"], "login_succeeded", datetime.now().astimezone().isoformat()),
            )
        headers = {"Authorization": f"Bearer {super_admin['access_token']}"}
        response = self.client.delete(f"/users/{target['id']}", headers=headers)
        self.assertEqual(response.status_code, 200)
        with database.connect_db() as conn:
            row = conn.execute(
                "SELECT user_id, action FROM audit_log WHERE action = 'login_succeeded'"
            ).fetchone()
        self.assertIsNone(row["user_id"])

    def test_local_fallback_parses_bank_statement_rows(self) -> None:
        path = self.upload_dir / "extrato.pdf"
        with pymupdf.open() as document:
            page = document.new_page()
            page.insert_text(
                (72, 72),
                "Data de emissão: 09/09/2013\n"
                "10/06\nSALDO ANTERIOR\n1.000,00\n"
                "11/06\nSAQUE\n100,00-\n"
                "11/06\nS A L D O\n900,00\n"
                "12/06\nDEPOSITO\n50,00\n"
                "12/06\nS A L D O\n950,00",
            )
            path.write_bytes(document.tobytes())
        fields, method, warning, _ = extract_local_fallback(
            path,
            extraction_mode="custom",
            requested_columns=["Data", "Lançamento", "Valor (R$)", "Saldo (R$)"],
            row_layout="multiple",
        )
        self.assertEqual(method, "classic")
        rows = fields[0]["value"]
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[1]["Data"], "11/06/2013")
        self.assertEqual(rows[1]["Valor (R$)"], "-100,00")
        self.assertEqual(rows[-1]["Saldo (R$)"], "950,00")
        self.assertIn("extrato", warning)

    def test_frontend_is_served_same_origin(self) -> None:
        response = self.client.get("/app.html")
        self.assertEqual(response.status_code, 200)
        self.assertIn("S.E.D.A.", response.text)
        self.assertNotIn("cdn", response.text.lower())


if __name__ == "__main__":
    unittest.main()
