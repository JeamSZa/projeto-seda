from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query

from ..auth.deps import get_current_user
from ..database import connect_db


router = APIRouter(
    prefix="/notifications",
    tags=["notifications"],
    dependencies=[Depends(get_current_user)],
)


def serialize_notification(row) -> dict:
    return {
        "id": row["id"],
        "type": row["type"],
        "title": row["title"],
        "message": row["message"],
        "document_id": row["document_id"],
        "created_at": row["created_at"],
        "read_at": row["read_at"],
    }


@router.get("")
def list_notifications(
    unread_only: bool = False,
    limit: int = Query(10, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: dict = Depends(get_current_user),
) -> dict:
    where_clause = "user_id = ?"
    parameters: list[object] = [user["id"]]
    if unread_only:
        where_clause += " AND read_at IS NULL"
    with connect_db() as conn:
        total = conn.execute(
            f"SELECT COUNT(*) FROM notifications WHERE {where_clause}",
            parameters,
        ).fetchone()[0]
        rows = conn.execute(
            f"""
            SELECT id, type, title, message, document_id, created_at, read_at
            FROM notifications
            WHERE {where_clause}
            ORDER BY created_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            (*parameters, limit, offset),
        ).fetchall()
    return {
        "items": [serialize_notification(row) for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/unread-count")
def unread_count(user: dict = Depends(get_current_user)) -> dict[str, int]:
    with connect_db() as conn:
        count = conn.execute(
            """
            SELECT COUNT(*) FROM notifications
            WHERE user_id = ? AND read_at IS NULL
            """,
            (user["id"],),
        ).fetchone()[0]
    return {"count": count}


@router.post("/{notification_id}/read")
def mark_notification_read(
    notification_id: int,
    user: dict = Depends(get_current_user),
) -> dict:
    read_at = datetime.now().astimezone().isoformat()
    with connect_db() as conn:
        cursor = conn.execute(
            """
            UPDATE notifications SET read_at = ?
            WHERE id = ? AND user_id = ? AND read_at IS NULL
            """,
            (read_at, notification_id, user["id"]),
        )
        row = conn.execute(
            """
            SELECT id, type, title, message, document_id, created_at, read_at
            FROM notifications WHERE id = ? AND user_id = ?
            """,
            (notification_id, user["id"]),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Notificação não encontrada.")
    if cursor.rowcount == 0:
        read_at = row["read_at"]
    return {"notification": serialize_notification(row), "read_at": read_at}


@router.post("/read-all")
def mark_all_notifications_read(user: dict = Depends(get_current_user)) -> dict[str, int]:
    read_at = datetime.now().astimezone().isoformat()
    with connect_db() as conn:
        cursor = conn.execute(
            """
            UPDATE notifications SET read_at = ?
            WHERE user_id = ? AND read_at IS NULL
            """,
            (read_at, user["id"]),
        )
    return {"updated_count": cursor.rowcount}
