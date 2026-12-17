from datetime import datetime

from fastapi import APIRouter, Depends

from ..auth.deps import get_current_user
from ..database import connect_db, serialize_document


router = APIRouter(dependencies=[Depends(get_current_user)])


@router.get("/dashboard/summary")
def dashboard_summary(user: dict = Depends(get_current_user)) -> dict:
    owner_clause = "WHERE owner_id = ?" if user["role"] == "user" else ""
    owner_and = "AND owner_id = ?" if user["role"] == "user" else ""
    params = (user["id"],) if user["role"] == "user" else ()
    with connect_db() as conn:
        status_rows = conn.execute(
            f"SELECT status, COUNT(*) AS total FROM documents {owner_clause} GROUP BY status",
            params,
        ).fetchall()
        source_rows = conn.execute(
            f"""
            SELECT COALESCE(extraction_source, 'desconhecido') AS source,
                   COUNT(*) AS total
            FROM documents {owner_clause}
            GROUP BY source
            """,
            params,
        ).fetchall()
        month_rows = conn.execute(
            f"""
            SELECT substr(uploaded_at, 1, 7) AS month, COUNT(*) AS total
            FROM documents
            WHERE uploaded_at >= date('now', '-5 months', 'start of month')
            {owner_and}
            GROUP BY month
            """,
            params,
        ).fetchall()
        recent_owner_clause = owner_clause.replace("owner_id", "documents.owner_id")
        recent_rows = conn.execute(
            f"""
            SELECT documents.*, users.name AS owner_name
            FROM documents
            LEFT JOIN users ON users.id = documents.owner_id
            {recent_owner_clause}
            ORDER BY documents.uploaded_at DESC
            LIMIT 8
            """,
            params,
        ).fetchall()

    counts = {"total": 0, "review": 0, "approved": 0, "rejected": 0, "error": 0}
    for row in status_rows:
        counts["total"] += row["total"]
        key = "error" if row["status"] in ("error", "erro_extracao") else row["status"]
        if key in counts:
            counts[key] += row["total"]

    now = datetime.now().astimezone()
    months: dict[str, int] = {}
    for offset in range(5, -1, -1):
        month_index = now.month - offset
        year = now.year + (month_index - 1) // 12
        month = (month_index - 1) % 12 + 1
        months[f"{year:04d}-{month:02d}"] = 0
    for row in month_rows:
        if row["month"] in months:
            months[row["month"]] = row["total"]

    return {
        "counts": counts,
        "sources": {row["source"]: row["total"] for row in source_rows},
        "monthly": [{"month": month, "count": count} for month, count in months.items()],
        "recent_documents": [serialize_document(row) for row in recent_rows],
    }
