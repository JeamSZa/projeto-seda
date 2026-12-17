import os

os.environ["SEDA_JWT_SECRET"] = "test-only-signing-secret-that-is-not-used-outside-tests"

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
from backend.extraction.llm import ExtractionFailure, LLMSettings
from auth_helpers import create_test_user, set_client_user


class DocumentUploadApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.database_path = root / "test.db"
        self.upload_dir = root / "uploads"
        self.upload_dir.mkdir()
        self.database_patcher = patch.object(config, "DATABASE_PATH", self.database_path)
        self.upload_patcher = patch.object(config, "UPLOAD_DIR", self.upload_dir)
        self.settings_patcher = patch.object(
            config,
            "LLM_SETTINGS",
            LLMSettings(
                provider="classic",
                api_key="",
                model="gemini-3.5-flash-lite",
                data_tier="free",
                timeout_seconds=5,
            ),
        )
        self.database_patcher.start()
        self.upload_patcher.start()
        self.settings_patcher.start()
        self.addCleanup(self.database_patcher.stop)
        self.addCleanup(self.upload_patcher.stop)
        self.addCleanup(self.settings_patcher.stop)
        self.addCleanup(self.temp_dir.cleanup)
        database.init_db()
        self.client = TestClient(main.app)
        self.test_user = create_test_user("admin")
        set_client_user(self.client, self.test_user)
        self.addCleanup(self.client.close)

    def make_pdf(self) -> bytes:
        with pymupdf.open() as document:
            page = document.new_page()
            page.insert_text((72, 72), "Nome: CLIENTE TESTE")
            return document.tobytes()

    def test_valid_pdf_is_saved_with_extracted_fields(self) -> None:
        fields = [{"key": "cliente", "label": "Nome do cliente", "value": "CLIENTE TESTE"}]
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
        self.assertEqual(row[2], stored_files[0].name)
        self.assertEqual(database.stored_file_path(row[2]), stored_files[0])

    def test_legacy_absolute_path_resolves_after_project_move(self) -> None:
        filename = "documento-legado.pdf"
        uploaded_file = self.upload_dir / filename
        uploaded_file.write_bytes(self.make_pdf())
        old_path = Path(self.temp_dir.name) / "old-project" / "backend" / "uploads" / filename

        self.assertEqual(
            database.stored_file_path(str(old_path)),
            uploaded_file,
        )

    def test_custom_columns_upload_persists_requested_schema(self) -> None:
        settings = LLMSettings(
            provider="gemini",
            api_key="test-key",
            model="gemini-3.5-flash-lite",
            data_tier="paid",
            timeout_seconds=5,
        )
        requested_columns = ["Cliente", "Valor total"]
        fields = [
            {"key": "column_1", "label": "Cliente", "value": "Cliente A"},
            {"key": "column_2", "label": "Valor total", "value": "1250,00"},
        ]
        with (
            patch.object(config, "LLM_SETTINGS", settings),
            patch("backend.routes.documents.extract_document") as extract_document,
        ):
            extract_document.return_value = (fields, "llm", None, "generico")
            response = self.client.post(
                "/documents",
                data={
                    "extraction_mode": "custom",
                    "requested_columns": json.dumps(requested_columns),
                },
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
        self.assertEqual(document["extraction_mode"], "custom")
        self.assertEqual(document["requested_columns"], requested_columns)
        self.assertEqual(document["fields"], fields)
        extract_document.assert_called_once_with(
            Path(next(iter(self.upload_dir.iterdir()))),
            "application/pdf",
            settings,
            False,
            None,
            "custom",
            requested_columns,
        )
        with database.connect_db() as conn:
            stored = conn.execute(
                """
                SELECT extraction_mode, requested_columns_json
                FROM documents WHERE id = ?
                """,
                (document["id"],),
            ).fetchone()
        self.assertEqual(stored["extraction_mode"], "custom")
        self.assertEqual(
            json.loads(stored["requested_columns_json"]),
            requested_columns,
        )

    def test_dynamic_modes_fall_back_to_local_without_gemini(self) -> None:
        settings = LLMSettings(
            provider="classic",
            api_key="",
            model="gemini-3.5-flash-lite",
            data_tier="free",
            timeout_seconds=5,
        )
        with patch.object(config, "LLM_SETTINGS", settings):
            response = self.client.post(
                "/documents",
                data={"extraction_mode": "auto"},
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
        # classic explícito é operação local deliberada, não fallback.
        self.assertEqual(document["extraction_source"], "local")
        self.assertIsNone(document["fallback_reason"])
        self.assertEqual(len(list(self.upload_dir.iterdir())), 1)
        with database.connect_db() as conn:
            row = conn.execute(
                "SELECT status FROM documents WHERE id = ?",
                (document["id"],),
            ).fetchone()
        self.assertEqual(row["status"], "review")

    def test_free_tier_without_confirmation_uses_local_not_gemini(self) -> None:
        settings = LLMSettings(
            provider="gemini",
            api_key="test-key",
            model="gemini-3.5-flash-lite",
            data_tier="free",
            timeout_seconds=5,
        )
        with (
            patch.object(config, "LLM_SETTINGS", settings),
            patch("backend.routes.documents.extract_document") as gemini,
        ):
            response = self.client.post(
                "/documents",
                data={
                    "extraction_mode": "custom",
                    "requested_columns": '["Cliente"]',
                },
                files={
                    "file": (
                        "documento.pdf",
                        self.make_pdf(),
                        "application/pdf",
                    )
                },
            )

        # Sem confirmação, o arquivo não vai ao Gemini gratuito: cai para local.
        gemini.assert_not_called()
        self.assertEqual(response.status_code, 201)
        document = response.json()
        self.assertEqual(document["extraction_source"], "local_fallback")
        self.assertIn("Gemini gratuito não foi usado", document["fallback_reason"])
        self.assertIn("Cliente", [field["label"] for field in document["fields"]])
        self.assertEqual(len(list(self.upload_dir.iterdir())), 1)

    def test_gemini_unavailable_falls_back_to_local_in_auto_mode(self) -> None:
        settings = LLMSettings(
            provider="gemini",
            api_key="test-key",
            model="gemini-3.5-flash-lite",
            data_tier="paid",
            timeout_seconds=5,
        )
        with (
            patch.object(config, "LLM_SETTINGS", settings),
            patch(
                "backend.routes.documents.extract_document",
                side_effect=ExtractionFailure(
                    "provider_unavailable",
                    diagnostic_detail="Invalid request field.",
                ),
            ) as extraction,
        ):
            response = self.client.post(
                "/documents",
                data={
                    "extraction_mode": "auto",
                    "confirm_free_tier_privacy": "true",
                },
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
        self.assertEqual(document["extraction_source"], "local_fallback")
        self.assertIn("temporariamente indisponível", document["fallback_reason"])
        self.assertIn("Invalid request field.", document["fallback_reason"])
        self.assertIn("extração local", document["warnings"][0])
        self.assertEqual(len(list(self.upload_dir.iterdir())), 1)
        self.assertEqual(extraction.call_count, 1)
        document_id = document["id"]
        with database.connect_db() as conn:
            row = conn.execute(
                """
                SELECT status, extraction_source, fallback_reason
                FROM documents WHERE id = ?
                """,
                (document_id,),
            ).fetchone()
        self.assertEqual(row["status"], "review")
        self.assertEqual(row["extraction_source"], "local_fallback")
        self.assertIsNotNone(row["fallback_reason"])

    def test_standard_mode_falls_back_to_local_after_transient_failure(self) -> None:
        settings = LLMSettings(
            provider="gemini",
            api_key="test-key",
            model="gemini-3.5-flash-lite",
            data_tier="paid",
            timeout_seconds=5,
        )
        with (
            patch.object(config, "LLM_SETTINGS", settings),
            patch(
                "backend.routes.documents.extract_document",
                side_effect=ExtractionFailure("provider_unavailable"),
            ) as extraction,
        ):
            response = self.client.post(
                "/documents",
                data={"confirm_free_tier_privacy": "true"},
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
        self.assertEqual(document["extraction_source"], "local_fallback")
        self.assertIn("extração local", document["warnings"][0])
        self.assertIn("indisponível", document["fallback_reason"])
        self.assertEqual(extraction.call_count, 1)

    def test_fallback_document_can_retry_gemini_or_use_local(self) -> None:
        settings = LLMSettings(
            provider="gemini",
            api_key="test-key",
            model="gemini-3.5-flash-lite",
            data_tier="paid",
            timeout_seconds=5,
        )
        with (
            patch.object(config, "LLM_SETTINGS", settings),
            patch(
                "backend.routes.documents.extract_document",
                side_effect=ExtractionFailure("provider_unavailable"),
            ),
        ):
            fallback_upload = self.client.post(
                "/documents",
                data={
                    "extraction_mode": "auto",
                    "confirm_free_tier_privacy": "true",
                },
                files={
                    "file": (
                        "documento.pdf",
                        self.make_pdf(),
                        "application/pdf",
                    )
                },
            )
        self.assertEqual(fallback_upload.status_code, 201)
        self.assertEqual(fallback_upload.json()["extraction_source"], "local_fallback")
        document_id = fallback_upload.json()["id"]

        with (
            patch.object(config, "LLM_SETTINGS", settings),
            patch(
                "backend.routes.documents.extract_document",
                return_value=(
                    [{"key": "cliente", "label": "Cliente", "value": "X"}],
                    "llm",
                    None,
                    "generico",
                ),
            ),
        ):
            retry = self.client.post(
                f"/documents/{document_id}/reextract",
                json={
                    "document_type": "generico",
                    "extraction_mode": "auto",
                    "confirm_free_tier_privacy": True,
                },
            )
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(retry.json()["status"], "review")
        self.assertEqual(retry.json()["extraction_source"], "gemini")

        with (
            patch.object(config, "LLM_SETTINGS", settings),
            patch("backend.routes.documents.extract_document") as extraction,
        ):
            extraction.return_value = (
                [{"key": "cliente", "label": "Cliente", "value": "Local"}],
                "classic",
                None,
                "generico",
            )
            local = self.client.post(
                f"/documents/{document_id}/reextract",
                json={
                    "document_type": "generico",
                    "use_local_fallback": True,
                },
            )
        self.assertEqual(local.status_code, 200)
        self.assertEqual(local.json()["extraction_source"], "local")
        self.assertEqual(extraction.call_args.args[2].provider, "classic")

    def test_gemini_permission_denied_falls_back_with_reason(self) -> None:
        settings = LLMSettings(
            provider="gemini",
            api_key="test-key",
            model="gemini-3.5-flash-lite",
            data_tier="paid",
            timeout_seconds=5,
        )
        with (
            patch.object(config, "LLM_SETTINGS", settings),
            patch(
                "backend.routes.documents.extract_document",
                side_effect=ExtractionFailure("permission_denied"),
            ),
        ):
            response = self.client.post(
                "/documents",
                data={
                    "extraction_mode": "auto",
                    "confirm_free_tier_privacy": "true",
                },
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
        self.assertEqual(document["extraction_source"], "local_fallback")
        self.assertIn("não autorizou o projeto", document["fallback_reason"])
        self.assertEqual(len(list(self.upload_dir.iterdir())), 1)

    def test_rejected_gemini_key_falls_back_without_session_error(self) -> None:
        settings = LLMSettings(
            provider="gemini",
            api_key="test-key",
            model="gemini-3.5-flash-lite",
            data_tier="paid",
            timeout_seconds=5,
        )
        with (
            patch.object(config, "LLM_SETTINGS", settings),
            patch(
                "backend.routes.documents.extract_document",
                side_effect=ExtractionFailure("invalid_credentials"),
            ),
        ):
            response = self.client.post(
                "/documents",
                data={
                    "extraction_mode": "auto",
                    "confirm_free_tier_privacy": "true",
                },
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
        self.assertEqual(document["extraction_source"], "local_fallback")
        self.assertIn("chave da Gemini API foi rejeitada", document["fallback_reason"])
        self.assertEqual(len(list(self.upload_dir.iterdir())), 1)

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
