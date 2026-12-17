import json
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request

from ..auth.deps import audit, get_current_user, require_roles
from ..database import connect_db
from ..models import ColumnTemplateIn
from .documents import parse_requested_columns


router = APIRouter(dependencies=[Depends(get_current_user)])
MAX_TEMPLATES = 50


def serialize_template(row) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "columns": json.loads(row["columns_json"]),
        "row_layout": row["row_layout"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"] if "updated_at" in row.keys() else row["created_at"],
        "owner_id": row["owner_id"] if "owner_id" in row.keys() else None,
        "owner_name": row["owner_name"] if "owner_name" in row.keys() else None,
    }


@router.get("/templates")
def list_templates() -> list[dict]:
    with connect_db() as conn:
        rows = conn.execute(
            """
            SELECT column_templates.*, users.name AS owner_name
            FROM column_templates
            LEFT JOIN users ON users.id = column_templates.owner_id
            ORDER BY column_templates.name COLLATE NOCASE
            """
        ).fetchall()
    return [serialize_template(row) for row in rows]


@router.post("/templates")
def save_template(
    payload: ColumnTemplateIn,
    request: Request,
    user: dict = Depends(require_roles("admin", "super_admin")),
) -> dict:
    """Cria um modelo de colunas ou atualiza o de mesmo nome."""
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Informe um nome para o modelo.")
    columns = parse_requested_columns(json.dumps(payload.columns))
    created_at = datetime.now().astimezone().isoformat()

    with connect_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            "SELECT id FROM column_templates WHERE lower(name) = lower(?)",
            (name,),
        ).fetchone()
        if existing:
            conn.execute(
                """
                UPDATE column_templates
                SET name = ?, columns_json = ?, row_layout = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    name,
                    json.dumps(columns, ensure_ascii=False),
                    payload.row_layout,
                    created_at,
                    existing["id"],
                ),
            )
            template_id = existing["id"]
        else:
            total = conn.execute("SELECT COUNT(*) AS total FROM column_templates").fetchone()[
                "total"
            ]
            if total >= MAX_TEMPLATES:
                raise HTTPException(
                    status_code=409,
                    detail=f"Limite de {MAX_TEMPLATES} modelos atingido. Exclua algum.",
                )
            template_id = uuid.uuid4().hex
            conn.execute(
                """
                INSERT INTO column_templates
                    (id, name, columns_json, row_layout, created_at, owner_id, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    template_id,
                    name,
                    json.dumps(columns, ensure_ascii=False),
                    payload.row_layout,
                    created_at,
                    user["id"],
                    created_at,
                ),
            )
        row = conn.execute(
            """
            SELECT column_templates.*, users.name AS owner_name
            FROM column_templates
            LEFT JOIN users ON users.id = column_templates.owner_id
            WHERE column_templates.id = ?
            """,
            (template_id,),
        ).fetchone()
    audit("template_created_or_updated", user["id"], request)
    return serialize_template(row)


@router.delete("/templates/{template_id}")
def delete_template(
    template_id: str,
    request: Request,
    user: dict = Depends(require_roles("admin", "super_admin")),
) -> dict[str, str]:
    with connect_db() as conn:
        cursor = conn.execute("DELETE FROM column_templates WHERE id = ?", (template_id,))
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Modelo não encontrado.")
    audit("template_deleted", user["id"], request)
    return {"message": "Modelo excluído.", "id": template_id}
