import os

os.environ["SEDA_JWT_SECRET"] = "test-only-signing-secret-that-is-not-used-outside-tests"

import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from backend import backup, config, database, retention


class StorageProtectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.upload_dir = root / "uploads"
        self.upload_dir.mkdir()
        self.database_path = root / "app.db"
        for target, value in (
            ("DATABASE_PATH", self.database_path),
            ("UPLOAD_DIR", self.upload_dir),
        ):
            patcher = patch.object(config, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.temp_dir.cleanup)
        database.init_db()

    def add_document(self, doc_id: str, uploaded_at: datetime) -> Path:
        file_path = self.upload_dir / f"{doc_id}.pdf"
        file_path.write_bytes(b"%PDF-sintetico")
        with database.connect_db() as conn:
            conn.execute(
                """
                INSERT INTO documents (
                    id, filename, status, uploaded_at, fields_json, file_path,
                    file_size, content_type
                ) VALUES (?, ?, 'review', ?, '[]', ?, ?, 'application/pdf')
                """,
                (
                    doc_id,
                    f"{doc_id}.pdf",
                    uploaded_at.isoformat(),
                    file_path.name,
                    file_path.stat().st_size,
                ),
            )
        return file_path

    def test_retention_off_by_default_and_purges_expired(self) -> None:
        now = datetime(2026, 12, 15, tzinfo=timezone.utc)
        old_file = self.add_document("old", now - timedelta(days=400))
        recent_file = self.add_document("recent", now - timedelta(days=10))

        self.assertEqual(retention.purge_expired_documents(0, now=now), 0)
        self.assertTrue(old_file.is_file())

        self.assertEqual(retention.purge_expired_documents(365, now=now), 1)
        self.assertFalse(old_file.exists())
        self.assertTrue(recent_file.is_file())
        with database.connect_db() as conn:
            ids = [row["id"] for row in conn.execute("SELECT id FROM documents")]
            actions = [row["action"] for row in conn.execute("SELECT action FROM audit_log")]
        self.assertEqual(ids, ["recent"])
        self.assertTrue(any(action.startswith("retention_purge_1") for action in actions))

    def test_backup_create_verify_restore_and_tamper_detection(self) -> None:
        self.add_document("doc1", datetime.now(timezone.utc))
        archive = Path(self.temp_dir.name) / "backup.zip"
        created = backup.create_backup(archive)
        self.assertEqual(created["files"], 2)
        self.assertEqual(backup.verify_backup(archive)["integrity"], "ok")
        with self.assertRaises(backup.BackupError):
            backup.create_backup(archive)

        # Apaga os dados e restaura.
        (self.upload_dir / "doc1.pdf").unlink()
        with database.connect_db() as conn:
            conn.execute("DELETE FROM documents")
        restored = backup.restore_backup(archive)
        self.assertEqual(restored["uploads_restored"], 1)
        self.assertTrue((self.upload_dir / "doc1.pdf").is_file())
        with database.connect_db() as conn:
            count = conn.execute("SELECT COUNT(*) AS total FROM documents").fetchone()
        self.assertEqual(count["total"], 1)

        # Adulteração é detectada pelo manifesto.
        tampered = Path(self.temp_dir.name) / "tampered.zip"
        with zipfile.ZipFile(archive) as source, zipfile.ZipFile(tampered, "w") as target:
            for name in source.namelist():
                data = source.read(name)
                if name == "uploads/doc1.pdf":
                    data = b"adulterado"
                target.writestr(name, data)
        with self.assertRaises(backup.BackupError):
            backup.verify_backup(tampered)


if __name__ == "__main__":
    unittest.main()
