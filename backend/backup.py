"""Backup, verificação e restauração do S.E.D.A.

O backup junta banco SQLite (cópia consistente via API de backup do
SQLite, sem precisar parar o serviço) e a pasta de uploads num único
ZIP com manifesto de hashes SHA-256. O `.env` nunca entra no backup:
guarde-o separadamente, com acesso restrito.

O ZIP em si não é criptografado. Guarde o arquivo em volume/disco
criptografado (BitLocker, LUKS ou equivalente) ou num cofre de backups
com criptografia; ele contém documentos financeiros.

Uso:
    python -m backend.backup criar backups/seda-2026-12-15.zip
    python -m backend.backup verificar backups/seda-2026-12-15.zip
    python -m backend.backup restaurar backups/seda-2026-12-15.zip \
        --confirmar-restauracao
"""

import argparse
import hashlib
import json
import sqlite3
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import TextIO

from . import config
from .version import APP_VERSION

MANIFEST_NAME = "manifest.json"
DATABASE_NAME = "app.db"
UPLOADS_PREFIX = "uploads/"


class BackupError(ValueError):
    pass


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def create_backup(destination: Path, force: bool = False) -> dict:
    if destination.exists() and not force:
        raise BackupError(f"{destination} já existe; use --force para sobrescrever.")
    if not config.DATABASE_PATH.is_file():
        raise BackupError(f"Banco não encontrado: {config.DATABASE_PATH}")
    destination.parent.mkdir(parents=True, exist_ok=True)

    entries: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory() as temp_dir:
        snapshot = Path(temp_dir) / DATABASE_NAME
        source = sqlite3.connect(config.DATABASE_PATH)
        try:
            target = sqlite3.connect(snapshot)
            try:
                source.backup(target)
            finally:
                target.close()
        finally:
            source.close()
        entries[DATABASE_NAME] = snapshot.read_bytes()

    if config.UPLOAD_DIR.is_dir():
        for path in sorted(config.UPLOAD_DIR.rglob("*")):
            if path.is_file() and path.name != ".gitkeep":
                relative = path.relative_to(config.UPLOAD_DIR).as_posix()
                entries[f"{UPLOADS_PREFIX}{relative}"] = path.read_bytes()

    manifest = {
        "format": "seda-backup-1",
        "app_version": APP_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "files": {
            name: {"sha256": _sha256(data), "size": len(data)}
            for name, data in sorted(entries.items())
        },
    }
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(entries.items()):
            archive.writestr(name, data)
        archive.writestr(MANIFEST_NAME, json.dumps(manifest, ensure_ascii=False, indent=2))
    return {
        "path": str(destination),
        "files": len(entries),
        "sha256": _sha256(destination.read_bytes()),
        "created_at": manifest["created_at"],
    }


def _read_verified(archive_path: Path) -> tuple[dict, dict[str, bytes]]:
    if not archive_path.is_file():
        raise BackupError(f"Backup não encontrado: {archive_path}")
    try:
        with zipfile.ZipFile(archive_path) as archive:
            names = archive.namelist()
            if MANIFEST_NAME not in names or DATABASE_NAME not in names:
                raise BackupError("Backup sem manifesto ou sem banco de dados.")
            manifest = json.loads(archive.read(MANIFEST_NAME))
            entries = {
                name: archive.read(name)
                for name in names
                if name != MANIFEST_NAME and not name.endswith("/")
            }
    except (zipfile.BadZipFile, json.JSONDecodeError) as exc:
        raise BackupError("Arquivo de backup inválido ou corrompido.") from exc
    expected = manifest.get("files") or {}
    if set(entries) != set(expected):
        raise BackupError("Conteúdo do backup difere do manifesto.")
    for name, data in entries.items():
        info = expected[name]
        if _sha256(data) != info.get("sha256") or len(data) != info.get("size"):
            raise BackupError(f"Hash divergente no arquivo {name}.")
    return manifest, entries


def verify_backup(archive_path: Path) -> dict:
    manifest, entries = _read_verified(archive_path)
    with tempfile.TemporaryDirectory() as temp_dir:
        snapshot = Path(temp_dir) / DATABASE_NAME
        snapshot.write_bytes(entries[DATABASE_NAME])
        conn = sqlite3.connect(snapshot)
        try:
            result = conn.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            conn.close()
    if result != "ok":
        raise BackupError(f"Integridade do banco do backup: {result}")
    return {
        "path": str(archive_path),
        "files": len(entries),
        "created_at": manifest.get("created_at"),
        "integrity": "ok",
    }


def restore_backup(archive_path: Path) -> dict:
    manifest, entries = _read_verified(archive_path)
    config.DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    # Banco primeiro via arquivo temporário no mesmo diretório.
    with tempfile.NamedTemporaryFile(
        dir=config.DATABASE_PATH.parent, delete=False, suffix=".restore"
    ) as temp:
        temp.write(entries[DATABASE_NAME])
        temp_path = Path(temp.name)
    temp_path.replace(config.DATABASE_PATH)
    for suffix in ("-wal", "-shm"):
        Path(f"{config.DATABASE_PATH}{suffix}").unlink(missing_ok=True)
    restored_uploads = 0
    for name, data in entries.items():
        if not name.startswith(UPLOADS_PREFIX):
            continue
        relative = Path(name[len(UPLOADS_PREFIX) :])
        if relative.is_absolute() or ".." in relative.parts:
            raise BackupError(f"Caminho inseguro no backup: {name}")
        destination = config.UPLOAD_DIR / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
        restored_uploads += 1
    return {
        "path": str(archive_path),
        "created_at": manifest.get("created_at"),
        "uploads_restored": restored_uploads,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Backup, verificação e restauração do S.E.D.A.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    create = subparsers.add_parser("criar", help="Cria um backup ZIP.")
    create.add_argument("destination", type=Path)
    create.add_argument("--force", action="store_true")
    verify = subparsers.add_parser("verificar", help="Verifica hashes e integridade.")
    verify.add_argument("archive", type=Path)
    restore = subparsers.add_parser(
        "restaurar", help="Restaura banco e uploads (pare o serviço antes)."
    )
    restore.add_argument("archive", type=Path)
    restore.add_argument(
        "--confirmar-restauracao",
        action="store_true",
        required=True,
        help="Confirma a substituição dos dados atuais.",
    )
    return parser


def main(
    argv: list[str] | None = None,
    stdout: TextIO = sys.stdout,
    stderr: TextIO = sys.stderr,
) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "criar":
            result = create_backup(args.destination, force=args.force)
            print(
                "Backup criado. Ele não é criptografado: guarde-o em volume/disco criptografado.",
                file=stderr,
            )
        elif args.command == "verificar":
            result = verify_backup(args.archive)
        else:
            result = restore_backup(args.archive)
            print(
                "Restauração concluída. Reinicie o S.E.D.A. e confira o "
                "login e um documento conhecido.",
                file=stderr,
            )
    except BackupError as exc:
        print(f"Erro: {exc}", file=stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2), file=stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
