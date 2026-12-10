import logging
from datetime import datetime

from fastapi import APIRouter, Depends

from ..auth.deps import get_current_user
from ..database import connect_db, serialize_document


logger = logging.getLogger("seda")
router = APIRouter(dependencies=[Depends(get_current_user)])


@router.get("/dashboard/summary")
def dashboard_summary(user: dict = Depends(get_current_user)) -> dict:
    owner_filter = " WHERE owner_id = ?" if user["role"] == "user" else ""
    params = (user["id"],) if owner_filter else ()
    with connect_db() as conn:
        rows = conn.execute(
            f"SELECT status, uploaded_at FROM documents{owner_filter}",
            params,
        ).fetchall()
        recent_rows = conn.execute(
            f"""
            SELECT id, filename, status, uploaded_at, file_size, content_type,
                   ocr_error, extraction_method, document_type, file_path,
                   extraction_mode, requested_columns_json, row_layout
            FROM documents
            {owner_filter}
            ORDER BY uploaded_at DESC
            LIMIT 5
            """,
            params,
        ).fetchall()

    now = datetime.now().astimezone()
    month_counts = {}
    for offset in range(5, -1, -1):
        month_index = now.month - offset
        year = now.year + (month_index - 1) // 12
        month = (month_index - 1) % 12 + 1
        month_counts[f"{year:04d}-{month:02d}"] = 0

    status_counts = {
        "total": len(rows),
        "review": 0,
        "approved": 0,
        "rejected": 0,
        "error": 0,
    }
    for row in rows:
        status = row["status"]
        if status in status_counts:
            status_counts[status] += 1
        try:
            uploaded_at = datetime.fromisoformat(row["uploaded_at"])
        except ValueError:
            logger.warning(
                "Data inválida no registro de documento: %s",
                row["uploaded_at"],
            )
            continue
        month_key = uploaded_at.strftime("%Y-%m")
        if month_key in month_counts:
            month_counts[month_key] += 1

    return {
        "counts": status_counts,
        "monthly": [
            {"month": month, "count": count}
            for month, count in month_counts.items()
        ],
        "recent_documents": [serialize_document(row) for row in recent_rows],
    }
