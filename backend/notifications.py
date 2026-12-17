from datetime import datetime

from .database import connect_db


ADMIN_ROLES = ("admin", "super_admin")


def notify(
    user_id: int | str,
    type: str,
    title: str,
    message: str,
    document_id: str | None = None,
) -> None:
    created_at = datetime.now().astimezone().isoformat()
    with connect_db() as conn:
        if isinstance(user_id, int):
            recipients = conn.execute(
                "SELECT id FROM users WHERE id = ? AND is_active = 1",
                (user_id,),
            ).fetchall()
        elif user_id == "admin":
            placeholders = ",".join("?" for _ in ADMIN_ROLES)
            recipients = conn.execute(
                f"""
                SELECT id FROM users
                WHERE role IN ({placeholders}) AND is_active = 1
                """,
                ADMIN_ROLES,
            ).fetchall()
        elif user_id in ("super_admin", "user"):
            recipients = conn.execute(
                "SELECT id FROM users WHERE role = ? AND is_active = 1",
                (user_id,),
            ).fetchall()
        else:
            raise ValueError(f"Unsupported notification target: {user_id!r}")

        conn.executemany(
            """
            INSERT INTO notifications
                (user_id, type, title, message, document_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (recipient["id"], type, title, message, document_id, created_at)
                for recipient in recipients
            ],
        )
