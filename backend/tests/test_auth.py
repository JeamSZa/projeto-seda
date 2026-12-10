import os

os.environ["SEDA_JWT_SECRET"] = (
    "test-only-signing-secret-that-is-not-used-outside-tests"
)

import json
import tempfile
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import jwt
import pymupdf
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend import config, database, main
from backend.routes import auth as auth_routes
from auth_helpers import create_test_user


class AuthenticationTests(unittest.TestCase):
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
        with auth_routes._attempts_lock:
            auth_routes._attempts.clear()
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        self.super_admin = create_test_user("super_admin")
        self.admin = create_test_user("admin")
        self.user_a = create_test_user("user", "user-a@example.test")
        self.user_b = create_test_user("user", "user-b@example.test")

    def pdf(self) -> bytes:
        with pymupdf.open() as document:
            page = document.new_page()
            page.insert_text((72, 72), "ACME documento seguro")
            return document.tobytes()

    def insert_document(self, owner_id: int | None, status: str = "review") -> str:
        doc_id = uuid.uuid4().hex
        path = self.upload_dir / f"{doc_id}.pdf"
        path.write_bytes(self.pdf())
        with database.connect_db() as conn:
            conn.execute(
                """
                INSERT INTO documents
                    (id, filename, status, uploaded_at, fields_json, file_path,
                     file_size, content_type, extraction_mode, requested_columns_json,
                     owner_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'custom', '["Cliente"]', ?)
                """,
                (
                    doc_id,
                    f"{doc_id}.pdf",
                    status,
                    datetime.now().astimezone().isoformat(),
                    json.dumps([{
                        "key": "column_1",
                        "label": "Cliente",
                        "value": "ACME",
                    }]),
                    str(path),
                    path.stat().st_size,
                    "application/pdf",
                    owner_id,
                ),
            )
        return doc_id

    def request_as(self, user: dict, method: str, path: str, **kwargs):
        headers = kwargs.pop("headers", {})
        headers["Authorization"] = f"Bearer {user['access_token']}"
        return self.client.request(method, path, headers=headers, **kwargs)

    def test_login_success_failure_and_token_validation(self) -> None:
        response = self.client.post(
            "/auth/login",
            json={"email": "SUPER_ADMIN@example.test", "password": self.super_admin["password"]},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["user"]["role"], "super_admin")
        self.assertEqual(
            self.client.get(
                "/auth/me",
                headers={"Authorization": f"Bearer {response.json()['access_token']}"},
            ).status_code,
            200,
        )

        invalid = self.client.post(
            "/auth/login",
            json={"email": "missing@example.test", "password": "incorrect"},
        )
        bad_password = self.client.post(
            "/auth/login",
            json={"email": self.super_admin["email"], "password": "incorrect"},
        )
        self.assertEqual(invalid.status_code, 401)
        self.assertEqual(bad_password.status_code, 401)
        self.assertEqual(invalid.json()["detail"], "Credenciais inválidas.")
        self.assertEqual(invalid.json()["detail"], bad_password.json()["detail"])
        audit_rows = self.request_as(
            self.super_admin, "GET", "/audit-log"
        ).json()
        actions = {row["action"] for row in audit_rows}
        self.assertIn("login_succeeded", actions)
        self.assertIn("login_failed", actions)

        expired = jwt.encode(
            {
                "sub": str(self.super_admin["id"]),
                "exp": datetime.now(timezone.utc) - timedelta(seconds=1),
            },
            config.JWT_SECRET,
            algorithm="HS256",
        )
        for token in ("not-a-jwt", expired):
            rejected = self.client.get(
                "/auth/me", headers={"Authorization": f"Bearer {token}"}
            )
            self.assertEqual(rejected.status_code, 401)

    def test_login_locks_after_five_failures_for_email_and_ip(self) -> None:
        for _ in range(5):
            response = self.client.post(
                "/auth/login",
                json={"email": self.user_a["email"], "password": "wrong"},
            )
            self.assertEqual(response.status_code, 401)
        blocked = self.client.post(
            "/auth/login",
            json={"email": self.user_a["email"], "password": self.user_a["password"]},
        )
        self.assertEqual(blocked.status_code, 429)

    def test_jwt_secret_must_be_at_least_32_characters(self) -> None:
        for secret in ("", "too-short"):
            with patch.object(config, "JWT_SECRET", secret):
                with self.assertRaisesRegex(RuntimeError, "32 caracteres"):
                    config.validate_jwt_configuration()

    def test_user_route_permissions_and_owned_document_isolation(self) -> None:
        own_doc = self.insert_document(self.user_a["id"])
        other_doc = self.insert_document(self.user_b["id"])
        own_path = f"/documents/{own_doc}"
        other_path = f"/documents/{other_doc}"

        allowed_reads = [
            ("GET", "/documents"),
            ("GET", own_path),
            ("GET", f"/files/{own_doc}"),
            ("GET", f"/documents/{own_doc}/pages/1/image"),
            ("GET", f"/documents/{own_doc}/locate?text=ACME"),
            ("GET", "/document-types"),
            ("GET", "/templates"),
            ("GET", "/dashboard/summary"),
        ]
        for method, path in allowed_reads:
            with self.subTest(method=method, path=path):
                self.assertEqual(self.request_as(self.user_a, method, path).status_code, 200)

        listed = self.request_as(self.user_a, "GET", "/documents").json()
        self.assertEqual([document["id"] for document in listed], [own_doc])
        summary = self.request_as(
            self.user_a, "GET", "/dashboard/summary"
        ).json()
        self.assertEqual(summary["counts"]["total"], 1)
        for path in (
            other_path,
            f"/files/{other_doc}",
            f"/documents/{other_doc}/pages/1/image",
            f"/documents/{other_doc}/locate?text=ACME",
        ):
            self.assertEqual(self.request_as(self.user_a, "GET", path).status_code, 404)

        forbidden = [
            ("PUT", own_path, {"json": {"fields": [], "status": "approved"}}),
            ("POST", f"{own_path}/reextract", {"json": {"document_type": "generico"}}),
            ("DELETE", own_path, {}),
            ("GET", f"{own_path}/export", {}),
            ("GET", "/export", {}),
            ("POST", "/templates", {"json": {"name": "Teste", "columns": ["A"]}}),
            ("DELETE", "/templates/not-found", {}),
        ]
        for method, path, kwargs in forbidden:
            with self.subTest(method=method, path=path):
                self.assertEqual(
                    self.request_as(self.user_a, method, path, **kwargs).status_code,
                    403,
                )
        for path in ("/users", "/audit-log"):
            self.assertEqual(self.request_as(self.user_a, "GET", path).status_code, 403)
        self.assertEqual(
            self.request_as(
                self.user_a,
                "PUT",
                f"/users/{self.user_b['id']}",
                json={"role": "admin"},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.request_as(
                self.user_a,
                "POST",
                f"/users/{self.user_b['id']}/reset-password",
            ).status_code,
            403,
        )

        uploaded_pdf = self.pdf()
        with patch(
            "backend.routes.documents.extract_document",
            return_value=(
                [{"key": "cliente", "label": "Cliente", "value": "ACME"}],
                "classic",
                None,
                "generico",
            ),
        ):
            uploaded = self.request_as(
                self.user_a,
                "POST",
                "/documents",
                files={"file": ("owned.pdf", uploaded_pdf, "application/pdf")},
            )
        self.assertEqual(uploaded.status_code, 201)
        with database.connect_db() as conn:
            row = conn.execute(
                "SELECT owner_id FROM documents WHERE id = ?",
                (uploaded.json()["id"],),
            ).fetchone()
        self.assertEqual(row["owner_id"], self.user_a["id"])

    def test_admin_can_operate_on_all_documents_but_cannot_manage_users(self) -> None:
        doc_id = self.insert_document(self.user_a["id"])
        doc_path = f"/documents/{doc_id}"
        allowed = [
            ("GET", "/documents", {}),
            ("GET", doc_path, {}),
            ("GET", f"/files/{doc_id}", {}),
            ("GET", f"/documents/{doc_id}/pages/1/image", {}),
            ("GET", f"/documents/{doc_id}/locate?text=ACME", {}),
            ("GET", "/document-types", {}),
            ("GET", "/templates", {}),
            ("GET", "/dashboard/summary", {}),
            ("POST", f"{doc_path}/reextract", {"json": {"document_type": "generico"}}),
            ("PUT", doc_path, {"json": {"fields": [{"key": "client", "label": "Cliente", "value": "ACME"}], "status": "approved"}}),
            ("GET", f"{doc_path}/export", {}),
            ("GET", "/export?status=approved", {}),
            ("POST", "/templates", {"json": {"name": "Admin", "columns": ["A"]}}),
        ]
        with patch(
            "backend.routes.documents.extract_document",
            return_value=(
                [{"key": "cliente", "label": "Cliente", "value": "ACME"}],
                "classic",
                None,
                "generico",
            ),
        ):
            for method, path, kwargs in allowed:
                with self.subTest(method=method, path=path):
                    response = self.request_as(self.admin, method, path, **kwargs)
                    self.assertNotIn(response.status_code, (401, 403))

        for path in ("/users", "/audit-log"):
            self.assertEqual(self.request_as(self.admin, "GET", path).status_code, 403)
        self.assertEqual(
            self.request_as(
                self.admin,
                "POST",
                "/users",
                json={
                    "name": "Blocked",
                    "email": "blocked@example.test",
                    "password": "some-password-123",
                    "role": "user",
                },
            ).status_code,
            403,
        )
        template = self.request_as(
            self.admin,
            "POST",
            "/templates",
            json={"name": "To delete", "columns": ["A"]},
        ).json()
        self.assertEqual(
            self.request_as(
                self.admin, "DELETE", f"/templates/{template['id']}"
            ).status_code,
            200,
        )
        self.assertEqual(
            self.request_as(self.admin, "DELETE", doc_path).status_code,
            200,
        )
        for method, path, kwargs in (
            ("PUT", "/users/1", {"json": {"role": "admin"}}),
            ("POST", "/users/1/reset-password", {}),
        ):
            self.assertEqual(
                self.request_as(self.admin, method, path, **kwargs).status_code,
                403,
            )

    def test_super_admin_user_management_and_last_super_admin_rule(self) -> None:
        actor = self.super_admin
        doc_id = self.insert_document(self.user_a["id"])
        self.assertEqual(
            self.request_as(actor, "GET", f"/documents/{doc_id}").status_code,
            200,
        )
        self.assertEqual(
            self.request_as(actor, "GET", f"/files/{doc_id}").status_code,
            200,
        )
        self.assertEqual(
            self.request_as(actor, "GET", f"/documents/{doc_id}/pages/1/image").status_code,
            200,
        )
        own_update = self.request_as(
            actor,
            "PUT",
            f"/users/{actor['id']}",
            json={"role": "admin"},
        )
        self.assertEqual(own_update.status_code, 409)
        last_active = self.request_as(
            actor,
            "PUT",
            f"/users/{actor['id']}",
            json={"is_active": False},
        )
        self.assertEqual(last_active.status_code, 409)

        created = self.request_as(
            actor,
            "POST",
            "/users",
            json={
                "name": "New user",
                "email": "NEW-USER@example.test",
                "password": "Initial-password-123",
                "role": "user",
            },
        )
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.json()["email"], "new-user@example.test")
        self.assertEqual(created.json()["must_change_password"], True)
        self.assertEqual(self.request_as(actor, "GET", "/users").status_code, 200)
        target_id = created.json()["id"]
        updated = self.request_as(
            actor,
            "PUT",
            f"/users/{target_id}",
            json={"name": "Updated", "role": "admin"},
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["role"], "admin")
        reset = self.request_as(actor, "POST", f"/users/{target_id}/reset-password")
        self.assertEqual(reset.status_code, 200)
        temporary_password = reset.json()["temporary_password"]
        login = self.client.post(
            "/auth/login",
            json={"email": "new-user@example.test", "password": temporary_password},
        )
        self.assertEqual(login.status_code, 200)
        self.assertTrue(login.json()["must_change_password"])
        temporary_token = login.json()["access_token"]
        limited = self.client.get(
            "/documents", headers={"Authorization": f"Bearer {temporary_token}"}
        )
        self.assertEqual(limited.status_code, 403)
        changed = self.client.post(
            "/auth/change-password",
            headers={"Authorization": f"Bearer {temporary_token}"},
            json={
                "current_password": temporary_password,
                "new_password": "Replacement-password-456",
            },
        )
        self.assertEqual(changed.status_code, 200)
        self.assertGreater(len(self.request_as(actor, "GET", "/audit-log").json()), 0)
        with database.connect_db() as conn:
            conn.execute(
                "UPDATE users SET is_active = 0 WHERE id = ?", (self.user_b["id"],)
            )
        last_active_admin = self.request_as(
            actor,
            "PUT",
            f"/users/{self.user_b['id']}",
            json={"role": "admin"},
        )
        self.assertEqual(last_active_admin.status_code, 200)
        with database.connect_db() as conn:
            conn.execute(
                "UPDATE users SET role = 'super_admin', is_active = 0 WHERE id = ?",
                (self.user_b["id"],),
            )
        cannot_remove_last = self.request_as(
            actor,
            "PUT",
            f"/users/{actor['id']}",
            json={"role": "admin"},
        )
        self.assertEqual(cannot_remove_last.status_code, 409)

    def test_super_admin_can_change_email_and_email_is_unique(self) -> None:
        actor = self.super_admin
        changed = self.request_as(
            actor,
            "PUT",
            f"/users/{actor['id']}",
            json={"email": "NEW-SUPER-ADMIN@example.test"},
        )
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(changed.json()["email"], "new-super-admin@example.test")

        login = self.client.post(
            "/auth/login",
            json={
                "email": "NEW-SUPER-ADMIN@example.test",
                "password": actor["password"],
            },
        )
        self.assertEqual(login.status_code, 200)
        self.assertEqual(login.json()["user"]["email"], "new-super-admin@example.test")

        duplicate = self.request_as(
            actor,
            "PUT",
            f"/users/{actor['id']}",
            json={"email": self.admin["email"]},
        )
        self.assertEqual(duplicate.status_code, 409)

        invalid = self.request_as(
            actor,
            "PUT",
            f"/users/{actor['id']}",
            json={"email": "not-an-email"},
        )
        self.assertEqual(invalid.status_code, 422)

        forbidden = self.request_as(
            self.admin,
            "PUT",
            f"/users/{self.admin['id']}",
            json={"email": "admin-updated@example.test"},
        )
        self.assertEqual(forbidden.status_code, 403)

    def test_temporary_password_requires_change_before_other_routes(self) -> None:
        target = self.user_a
        with database.connect_db() as conn:
            conn.execute(
                "UPDATE users SET must_change_password = 1 WHERE id = ?",
                (target["id"],),
            )
        self.assertEqual(self.request_as(target, "GET", "/auth/me").status_code, 200)
        self.assertEqual(self.request_as(target, "GET", "/documents").status_code, 403)
        changed = self.request_as(
            target,
            "POST",
            "/auth/change-password",
            json={
                "current_password": target["password"],
                "new_password": "New-test-password-456",
            },
        )
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(self.request_as(target, "GET", "/documents").status_code, 200)

    def test_audit_and_path_traversal_protection(self) -> None:
        with self.assertRaises(HTTPException) as raised:
            database.get_document_row("../app.db")
        self.assertEqual(raised.exception.status_code, 404)
        document_id = self.insert_document(self.user_a["id"])
        outside = Path(self.temp_dir.name) / "outside.pdf"
        outside.write_bytes(self.pdf())
        with database.connect_db() as conn:
            conn.execute(
                "UPDATE documents SET file_path = ? WHERE id = ?",
                (str(outside), document_id),
            )
        self.assertEqual(
            self.request_as(self.user_a, "GET", f"/files/{document_id}").status_code,
            500,
        )
        self.assertEqual(
            self.client.get(f"/files/{document_id}").status_code,
            401,
        )
        self.client.post(
            "/auth/login",
            json={"email": self.user_a["email"], "password": "invalid"},
        )
        actions = self.request_as(self.super_admin, "GET", "/audit-log").json()
        self.assertTrue(any(item["action"] == "login_failed" for item in actions))
        self.assertNotIn("password", json.dumps(actions).lower())


if __name__ == "__main__":
    unittest.main()
