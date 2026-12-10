from collections.abc import Callable
from datetime import datetime

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .. import config
from ..database import connect_db, get_document_row

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Autenticação necessária.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise unauthorized
    try:
        payload = jwt.decode(
            credentials.credentials,
            config.JWT_SECRET,
            algorithms=["HS256"],
        )
        user_id = int(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError):
        raise unauthorized from None

    with connect_db() as conn:
        row = conn.execute(
            """
            SELECT id, name, email, role, is_active, must_change_password
            FROM users WHERE id = ?
            """,
            (user_id,),
        ).fetchone()
    if row is None or not row["is_active"]:
        raise unauthorized
    if row["must_change_password"] and request.url.path not in (
        "/auth/me",
        "/auth/change-password",
    ):
        raise HTTPException(
            status_code=403,
            detail="Altere sua senha antes de continuar.",
        )
    return dict(row)


def require_roles(*roles: str) -> Callable:
    def dependency(user: dict = Depends(get_current_user)) -> dict:
        if user["role"] not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Você não tem permissão para esta operação.",
            )
        return user

    return dependency


def authorized_document_row(doc_id: str, user: dict):
    row = get_document_row(doc_id)
    if user["role"] == "user" and row["owner_id"] != user["id"]:
        raise HTTPException(status_code=404, detail="Documento não encontrado.")
    return row


def audit(
    action: str,
    user_id: int | None,
    request: Request,
    document_id: str | None = None,
) -> None:
    with connect_db() as conn:
        conn.execute(
            """
            INSERT INTO audit_log (user_id, action, document_id, ip, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                user_id,
                action,
                document_id,
                request.client.host if request.client else None,
                datetime.now().astimezone().isoformat(),
            ),
        )
