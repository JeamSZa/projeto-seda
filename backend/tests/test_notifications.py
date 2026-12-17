import os

os.environ["SEDA_JWT_SECRET"] = "test-only-signing-secret-that-is-not-used-outside-tests"

import tempfile
import unittest
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pymupdf
from fastapi.testclient import TestClient

from backend import config, database, main
from backend.extraction.llm import ExtractionFailure, LLMSettings
from backend.notifications import notify
from auth_helpers import create_test_user


class NotificationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.upload_dir = root / "uploads"
        self.upload_dir.mkdir()
        self.database_patcher = patch.object(
            config,
            "DATABASE_PATH",
            root / "test.db",
        )
        self.upload_patcher = patch.object(config, "UPLOAD_DIR", self.upload_dir)
        self.database_patcher.start()
        self.upload_patcher.start()
        self.addCleanup(self.database_patcher.stop)
        self.addCleanup(self.upload_patcher.stop)
        self.addCleanup(self.temp_dir.cleanup)
        database.init_db()
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        self.super_admin = create_test_user(
            "super_admin",
            "super-admin@example.test",
        )
        self.admin = create_test_user("admin", "admin@example.test")
        self.user_a = create_test_user("user", "user-a@example.test")
        self.user_b = create_test_user("user", "user-b@example.test")

    def request_as(self, user: dict, method: str, path: str, **kwargs):
        headers = kwargs.pop("headers", {})
        headers["Authorization"] = f"Bearer {user['access_token']}"
        return self.client.request(method, path, headers=headers, **kwargs)

    def pdf(self) -> bytes:
        with pymupdf.open() as document:
            page = document.new_page()
            page.insert_text((72, 72), "Documento sintetico")
            return document.tobytes()

    def upload_as_user(
        self,
        user: dict,
        *,
        extraction_mode: str = "standard",
    ):
        return self.request_as(
            user,
            "POST",
            "/documents",
            data={"extraction_mode": extraction_mode},
            files={
                "file": (
                    "documento-sintetico.pdf",
                    self.pdf(),
                    "application/pdf",
                )
            },
        )

    def notification_rows(self, user_id: int) -> list[dict]:
        with database.connect_db() as conn:
            rows = conn.execute(
                """
                SELECT id, type, title, message, document_id, created_at, read_at
                FROM notifications WHERE user_id = ?
                ORDER BY id
                """,
                (user_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def insert_document(self, owner_id: int) -> str:
        doc_id = uuid.uuid4().hex
        with database.connect_db() as conn:
            conn.execute(
                """
                INSERT INTO documents
                    (id, filename, status, uploaded_at, fields_json,
                     file_size, content_type, owner_id)
                VALUES (?, ?, 'review', ?, '[]', 0, 'application/pdf', ?)
                """,
                (
                    doc_id,
                    "documento-sintetico.pdf",
                    datetime.now().astimezone().isoformat(),
                    owner_id,
                ),
            )
        return doc_id

    def test_authentication_isolation_listing_and_unread_count(self) -> None:
        notify(
            self.user_a["id"],
            "extraction_completed",
            "Extração concluída",
            "documento-sintetico.pdf foi processado (status: review).",
        )
        notify(
            self.user_b["id"],
            "document_approved",
            "Documento aprovado",
            "outro-documento.pdf foi aprovado (status: approved).",
        )

        self.assertEqual(self.client.get("/notifications").status_code, 401)
        listed = self.request_as(self.user_a, "GET", "/notifications").json()
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["items"][0]["type"], "extraction_completed")
        self.assertEqual(
            self.request_as(self.user_a, "GET", "/notifications/unread-count").json(),
            {"count": 1},
        )
        self.assertEqual(
            self.request_as(self.user_b, "GET", "/notifications").json()["total"],
            1,
        )
        self.assertEqual(
            self.request_as(self.admin, "GET", "/notifications").json()["total"],
            0,
        )
        self.assertEqual(
            self.request_as(self.super_admin, "GET", "/notifications").status_code,
            200,
        )

        with database.connect_db() as conn:
            notification_id = conn.execute(
                "SELECT id FROM notifications WHERE user_id = ?",
                (self.user_a["id"],),
            ).fetchone()["id"]
        hidden = self.request_as(
            self.user_b,
            "POST",
            f"/notifications/{notification_id}/read",
        )
        self.assertEqual(hidden.status_code, 404)

    def test_mark_single_and_all_read_updates_only_current_user(self) -> None:
        for index in range(3):
            notify(
                self.user_a["id"],
                "document_pending_review",
                "Revisão pendente",
                f"documento-{index}.pdf está aguardando revisão.",
            )
        notify(
            self.user_b["id"],
            "document_pending_review",
            "Revisão pendente",
            "outro.pdf está aguardando revisão.",
        )
        page = self.request_as(
            self.user_a,
            "GET",
            "/notifications?unread_only=true&limit=2&offset=0",
        ).json()
        self.assertEqual((page["total"], len(page["items"])), (3, 2))
        notification_id = page["items"][0]["id"]

        marked = self.request_as(
            self.user_a,
            "POST",
            f"/notifications/{notification_id}/read",
        )
        self.assertEqual(marked.status_code, 200)
        self.assertIsNotNone(marked.json()["notification"]["read_at"])
        self.assertEqual(
            self.request_as(self.user_a, "GET", "/notifications/unread-count").json(),
            {"count": 2},
        )
        all_read = self.request_as(self.user_a, "POST", "/notifications/read-all")
        self.assertEqual(all_read.json(), {"updated_count": 2})
        self.assertEqual(
            self.request_as(self.user_a, "GET", "/notifications/unread-count").json(),
            {"count": 0},
        )
        self.assertEqual(
            self.request_as(self.user_b, "GET", "/notifications/unread-count").json(),
            {"count": 1},
        )

    def test_admin_role_target_and_read_retention(self) -> None:
        notify(
            "admin",
            "document_pending_review",
            "Novo documento",
            "documento-sintetico.pdf aguarda revisão.",
        )
        self.assertEqual(len(self.notification_rows(self.admin["id"])), 1)
        self.assertEqual(len(self.notification_rows(self.super_admin["id"])), 1)
        self.assertEqual(len(self.notification_rows(self.user_a["id"])), 0)

        old_date = (datetime.now().astimezone() - timedelta(days=91)).isoformat()
        recent_date = datetime.now().astimezone().isoformat()
        with database.connect_db() as conn:
            conn.execute(
                """
                INSERT INTO notifications
                    (user_id, type, title, message, created_at, read_at)
                VALUES (?, 'old', 'Lida antiga', 'Sem dados', ?, ?)
                """,
                (self.user_a["id"], old_date, old_date),
            )
            conn.execute(
                """
                INSERT INTO notifications
                    (user_id, type, title, message, created_at, read_at)
                VALUES (?, 'recent', 'Lida recente', 'Sem dados', ?, ?)
                """,
                (self.user_a["id"], recent_date, recent_date),
            )
        database.init_db()
        with database.connect_db() as conn:
            remaining = conn.execute(
                "SELECT type FROM notifications WHERE user_id = ?",
                (self.user_a["id"],),
            ).fetchall()
            indexes = conn.execute("PRAGMA index_list(notifications)").fetchall()
        self.assertEqual([row["type"] for row in remaining], ["recent"])
        self.assertIn(
            "idx_notifications_user_read_created",
            {row["name"] for row in indexes},
        )

    def test_upload_review_and_extraction_notifications(self) -> None:
        fields = [
            {
                "key": "cliente",
                "label": "Cliente",
                "value": "DADO SENSÍVEL NÃO DEVE IR À MENSAGEM",
                "confidence": 0.4,
            }
        ]
        completed = AsyncMock(
            return_value=(
                fields,
                "classic",
                None,
                "generico",
                "local",
                None,
                None,
            )
        )
        with patch("backend.routes.documents.run_extraction", completed):
            response = self.upload_as_user(self.user_a)
        self.assertEqual(response.status_code, 201)
        document_id = response.json()["id"]

        owner_notifications = self.notification_rows(self.user_a["id"])
        self.assertEqual(
            [row["type"] for row in owner_notifications],
            ["extraction_completed"],
        )
        self.assertNotIn(
            "DADO SENSÍVEL",
            owner_notifications[0]["message"],
        )
        for admin in (self.admin, self.super_admin):
            types = {row["type"] for row in self.notification_rows(admin["id"])}
            self.assertEqual(
                types,
                {"document_pending_review", "low_confidence"},
            )

        # Baixa confiança sem confirmação bloqueia a aprovação no servidor.
        blocked = self.request_as(
            self.admin,
            "PUT",
            f"/documents/{document_id}",
            json={"fields": fields, "status": "approved"},
        )
        self.assertEqual(blocked.status_code, 422)
        reviewed_fields = [{**fields[0], "reviewed": True}]
        approved = self.request_as(
            self.admin,
            "PUT",
            f"/documents/{document_id}",
            json={"fields": reviewed_fields, "status": "approved"},
        )
        rejected = self.request_as(
            self.admin,
            "PUT",
            f"/documents/{document_id}",
            json={"fields": fields, "status": "rejected"},
        )
        self.assertEqual((approved.status_code, rejected.status_code), (200, 200))
        owner_types = {row["type"] for row in self.notification_rows(self.user_a["id"])}
        self.assertTrue(
            {"extraction_completed", "document_approved", "document_rejected"} <= owner_types
        )

    def test_fallback_and_extraction_failure_notifications(self) -> None:
        fallback_fields = [{"key": "cliente", "label": "Cliente", "value": "Sintético"}]
        fallback_extraction = AsyncMock(
            return_value=(
                fallback_fields,
                "classic",
                None,
                "generico",
                "local_fallback",
                "Gemini indisponível.",
                "Resultado obtido pela extração local.",
            )
        )
        with patch("backend.routes.documents.run_extraction", fallback_extraction):
            fallback = self.upload_as_user(self.user_a)
        self.assertEqual(fallback.status_code, 201)
        self.assertIn(
            "extraction_fallback",
            {row["type"] for row in self.notification_rows(self.user_a["id"])},
        )

        gemini = LLMSettings(
            provider="gemini",
            api_key="test-key",
            model="gemini-3.5-flash-lite",
            data_tier="paid",
            timeout_seconds=5,
        )
        failed_extraction = AsyncMock(side_effect=ExtractionFailure("provider_unavailable"))
        with (
            patch.object(config, "LLM_SETTINGS", gemini),
            patch("backend.routes.documents.run_extraction", failed_extraction),
        ):
            failure = self.upload_as_user(self.user_b, extraction_mode="auto")
        self.assertEqual(failure.status_code, 503)
        self.assertEqual(failure.json()["detail"]["status"], "erro_extracao")
        failure_messages = self.notification_rows(self.user_b["id"])
        self.assertEqual([row["type"] for row in failure_messages], ["extraction_failed"])
        self.assertIn("erro_extracao", failure_messages[0]["message"])


if __name__ == "__main__":
    unittest.main()
