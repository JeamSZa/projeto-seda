import secrets
import sqlite3
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..auth.deps import audit, require_roles
from ..auth.security import hash_password
from ..database import connect_db

router = APIRouter(prefix="", tags=["users"])


class UserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=10)
    role: str = Field(pattern="^(super_admin|admin|user)$")


class UserUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    email: str | None = Field(default=None, min_length=3, max_length=254)
    role: str | None = Field(default=None, pattern="^(super_admin|admin|user)$")
    is_active: bool | None = None


def _public_user(row) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "role": row["role"],
        "is_active": bool(row["is_active"]),
        "must_change_password": bool(row["must_change_password"]),
        "created_at": row["created_at"],
        "last_login_at": row["last_login_at"],
    }


@router.get("/users")
def list_users(actor: dict = Depends(require_roles("super_admin"))) -> list[dict]:
    with connect_db() as conn:
        rows = conn.execute("SELECT * FROM users ORDER BY name COLLATE NOCASE").fetchall()
    return [_public_user(row) for row in rows]


@router.post("/users", status_code=201)
def create_user(
    payload: UserCreate,
    request: Request,
    actor: dict = Depends(require_roles("super_admin")),
) -> dict:
    email = payload.email.strip().lower()
    local_part, separator, domain = email.partition("@")
    if not payload.name.strip():
        raise HTTPException(status_code=422, detail="Informe um nome válido.")
    if (
        not separator
        or not local_part
        or "." not in domain
        or any(character.isspace() for character in email)
    ):
        raise HTTPException(status_code=422, detail="Informe um e-mail válido.")
    if len(payload.password.encode("utf-8")) > 72:
        raise HTTPException(status_code=422, detail="A senha não pode exceder 72 bytes.")
    created_at = datetime.now().astimezone().isoformat()
    try:
        with connect_db() as conn:
            cursor = conn.execute(
                """
                INSERT INTO users
                    (name, email, password_hash, role, is_active,
                     must_change_password, created_at)
                VALUES (?, ?, ?, ?, 1, 1, ?)
                """,
                (
                    payload.name.strip(),
                    email,
                    hash_password(payload.password),
                    payload.role,
                    created_at,
                ),
            )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (cursor.lastrowid,)).fetchone()
    except sqlite3.IntegrityError as exc:
        if "users.email" in str(exc):
            raise HTTPException(status_code=409, detail="E-mail já cadastrado.") from exc
        raise
    audit("user_created", actor["id"], request)
    return _public_user(row)


@router.put("/users/{user_id}")
def update_user(
    user_id: int,
    payload: UserUpdate,
    request: Request,
    actor: dict = Depends(require_roles("super_admin")),
) -> dict:
    actor_id = actor["id"]
    with connect_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        target = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if target is None:
            raise HTTPException(status_code=404, detail="Usuário não encontrado.")
        values = payload.model_dump(exclude_unset=True, exclude_none=True)
        if "name" in values and not values["name"].strip():
            raise HTTPException(status_code=422, detail="Informe um nome válido.")
        if "email" in values:
            email = values["email"].strip().lower()
            local_part, separator, domain = email.partition("@")
            if (
                not separator
                or not local_part
                or "." not in domain
                or any(character.isspace() for character in email)
            ):
                raise HTTPException(status_code=422, detail="Informe um e-mail válido.")
            if conn.execute(
                "SELECT 1 FROM users WHERE email = ? AND id != ?",
                (email, user_id),
            ).fetchone():
                raise HTTPException(status_code=409, detail="E-mail já cadastrado.")
            values["email"] = email
        if user_id == actor_id and (
            values.get("role", target["role"]) != "super_admin"
            or values.get("is_active", bool(target["is_active"])) is False
        ):
            raise HTTPException(
                status_code=409,
                detail="O Super Admin não pode rebaixar ou desativar a própria conta.",
            )
        new_role = values.get("role", target["role"])
        new_active = values.get("is_active", bool(target["is_active"]))
        if (
            target["role"] == "super_admin"
            and target["is_active"]
            and (new_role != "super_admin" or not new_active)
        ):
            active_super_admins = conn.execute(
                """
                SELECT COUNT(*) AS count FROM users
                WHERE role = 'super_admin' AND is_active = 1
                """
            ).fetchone()["count"]
            if active_super_admins <= 1:
                raise HTTPException(
                    status_code=409,
                    detail="O sistema precisa manter ao menos um Super Admin ativo.",
                )
        conn.execute(
            """
            UPDATE users
            SET name = ?, email = ?, role = ?, is_active = ?,
                token_version = token_version + CASE
                    WHEN role != ? OR is_active != ? THEN 1 ELSE 0 END
            WHERE id = ?
            """,
            (
                values.get("name", target["name"]).strip(),
                values.get("email", target["email"]),
                new_role,
                int(new_active),
                new_role,
                int(new_active),
                user_id,
            ),
        )
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if "role" in values and values["role"] != target["role"]:
        audit(f"user_role_changed:{user_id}", actor_id, request)
    if "email" in values and values["email"] != target["email"]:
        audit(f"user_email_changed:{user_id}", actor_id, request)
    if "is_active" in values and bool(values["is_active"]) != bool(target["is_active"]):
        audit("user_activation_changed", actor_id, request)
    return _public_user(row)


@router.delete("/users/{user_id}")
def delete_user(
    user_id: int,
    request: Request,
    actor: dict = Depends(require_roles("super_admin")),
) -> dict[str, str]:
    if user_id == actor["id"]:
        raise HTTPException(
            status_code=409,
            detail="Você não pode excluir a própria conta.",
        )

    with connect_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        target = conn.execute(
            "SELECT id, role, is_active FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if target is None:
            raise HTTPException(status_code=404, detail="Usuário não encontrado.")
        if target["role"] == "super_admin" and target["is_active"]:
            active_super_admins = conn.execute(
                """
                SELECT COUNT(*) AS count FROM users
                WHERE role = 'super_admin' AND is_active = 1
                """
            ).fetchone()["count"]
            if active_super_admins <= 1:
                raise HTTPException(
                    status_code=409,
                    detail="O sistema precisa manter ao menos um Super Admin ativo.",
                )

        conn.execute(
            "UPDATE documents SET owner_id = ? WHERE owner_id = ?",
            (actor["id"], user_id),
        )
        conn.execute(
            "UPDATE column_templates SET owner_id = ? WHERE owner_id = ?",
            (actor["id"], user_id),
        )
        # Preserva o histórico de auditoria sem manter FK para usuário excluído.
        conn.execute("UPDATE audit_log SET user_id = NULL WHERE user_id = ?", (user_id,))
        conn.execute(
            "UPDATE documents SET updated_by = NULL WHERE updated_by = ?",
            (user_id,),
        )
        conn.execute(
            "UPDATE documents SET reviewed_by = NULL WHERE reviewed_by = ?",
            (user_id,),
        )
        conn.execute("DELETE FROM notifications WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))

    audit(f"user_deleted:{user_id}", actor["id"], request)
    return {"message": "Usuário excluído.", "id": str(user_id)}


@router.post("/users/{user_id}/reset-password")
def reset_password(
    user_id: int,
    request: Request,
    actor: dict = Depends(require_roles("super_admin")),
) -> dict:
    temporary_password = secrets.token_urlsafe(18)
    with connect_db() as conn:
        cursor = conn.execute(
            """
            UPDATE users
            SET password_hash = ?, must_change_password = 1,
                token_version = token_version + 1
            WHERE id = ?
            """,
            (hash_password(temporary_password), user_id),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Usuário não encontrado.")
    audit(f"password_reset:{user_id}", actor["id"], request)
    return {"temporary_password": temporary_password, "must_change_password": True}


@router.get("/audit-log")
def get_audit_log(
    limit: int = 100,
    offset: int = 0,
    actor: dict = Depends(require_roles("super_admin")),
) -> list[dict]:
    if not 1 <= limit <= 500 or offset < 0:
        raise HTTPException(status_code=422, detail="Paginação inválida.")
    with connect_db() as conn:
        rows = conn.execute(
            """
            SELECT audit_log.id, audit_log.user_id, users.name AS user_name,
                   audit_log.action, audit_log.document_id, audit_log.ip,
                   audit_log.created_at
            FROM audit_log
            LEFT JOIN users ON users.id = audit_log.user_id
            ORDER BY audit_log.id DESC LIMIT ? OFFSET ?
            """,
            (limit, offset),
        ).fetchall()
    return [dict(row) for row in rows]
