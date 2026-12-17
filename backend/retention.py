"""Política de retenção opcional dos documentos armazenados.

Desligada por padrão (`SEDA_RETENTION_DAYS=0`): documento financeiro não
some sem decisão explícita do operador. Quando configurada, na
inicialização são removidos documentos enviados há mais dias que o
limite, junto com o arquivo em disco e as notificações relacionadas.
A auditoria registra a limpeza agregada, sem nomes de arquivo.
"""

import logging
from datetime import datetime, timedelta, timezone

from . import config
from .database import connect_db, stored_file_path

logger = logging.getLogger("seda")


def purge_expired_documents(
    retention_days: int | None = None,
    now: datetime | None = None,
) -> int:
    days = config.retention_days() if retention_days is None else retention_days
    if days <= 0:
        return 0
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=days)
    with connect_db() as conn:
        rows = conn.execute("SELECT id, file_path, uploaded_at FROM documents").fetchall()
        expired = []
        for row in rows:
            try:
                uploaded = datetime.fromisoformat(str(row["uploaded_at"]))
            except ValueError:
                continue
            if uploaded.tzinfo is None:
                uploaded = uploaded.replace(tzinfo=timezone.utc)
            if uploaded < cutoff:
                expired.append(row)
        for row in expired:
            conn.execute("DELETE FROM notifications WHERE document_id = ?", (row["id"],))
            conn.execute("DELETE FROM documents WHERE id = ?", (row["id"],))
        if expired:
            conn.execute(
                """
                INSERT INTO audit_log (user_id, action, created_at)
                VALUES (NULL, ?, ?)
                """,
                (
                    f"retention_purge_{len(expired)}_documents_{days}_days",
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
    for row in expired:
        path = stored_file_path(row["file_path"])
        if path is not None:
            path.unlink(missing_ok=True)
    if expired:
        logger.info(
            "Retenção: %s documento(s) com mais de %s dia(s) removido(s).",
            len(expired),
            days,
        )
    return len(expired)
