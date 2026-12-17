import threading
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..auth.deps import audit, get_current_user
from ..auth.security import create_access_token, hash_password, verify_password
from ..database import connect_db

router = APIRouter(prefix="/auth", tags=["auth"])
_attempts: dict[str, tuple[int, datetime]] = {}
_attempts_lock = threading.Lock()
_LOCKOUT_DURATION = timedelta(minutes=15)
_MAX_FAILURES = 5
_DUMMY_PASSWORD_HASH = hash_password("invalid-login-sentinel")


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=10, max_length=200)


def _attempt_key(email: str, request: Request) -> str:
    ip = request.client.host if request.client else "unknown"
    return f"{email.strip().lower()}|{ip}"


def _prune_attempts(now: datetime) -> None:
    expired = [key for key, (_, until) in _attempts.items() if until <= now]
    for key in expired:
        _attempts.pop(key, None)
    # Limite defensivo contra crescimento por e-mails/IPs únicos.
    while len(_attempts) > 10_000:
        _attempts.pop(next(iter(_attempts)), None)


def _is_locked(key: str) -> bool:
    with _attempts_lock:
        _prune_attempts(datetime.now(timezone.utc))
        entry = _attempts.get(key)
        if entry is None:
            return False
        failures, blocked_until = entry
        if failures >= _MAX_FAILURES and blocked_until > datetime.now(timezone.utc):
            return True
        if blocked_until <= datetime.now(timezone.utc):
            _attempts.pop(key, None)
        return False


def _record_failure(key: str) -> None:
    now = datetime.now(timezone.utc)
    with _attempts_lock:
        _prune_attempts(now)
        failures, blocked_until = _attempts.get(key, (0, now))
        if blocked_until <= now:
            failures = 0
        failures += 1
        _attempts[key] = (failures, now + _LOCKOUT_DURATION)


@router.post("/login")
def login(payload: LoginRequest, request: Request) -> dict:
    email = str(payload.email).strip().lower()
    attempt_key = _attempt_key(email, request)
    if _is_locked(attempt_key):
        audit("login_failed", None, request)
        raise HTTPException(
            status_code=429, detail="Muitas tentativas. Tente novamente em 15 minutos."
        )

    with connect_db() as conn:
        user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    password_matches = verify_password(
        payload.password,
        user["password_hash"] if user is not None else _DUMMY_PASSWORD_HASH,
    )
    if user is None or not user["is_active"] or not password_matches:
        _record_failure(attempt_key)
        audit("login_failed", user["id"] if user else None, request)
        raise HTTPException(status_code=401, detail="Credenciais inválidas.")

    with _attempts_lock:
        _attempts.pop(attempt_key, None)
    logged_at = datetime.now(timezone.utc).isoformat()
    with connect_db() as conn:
        conn.execute(
            "UPDATE users SET last_login_at = ? WHERE id = ?",
            (logged_at, user["id"]),
        )
    audit("login_succeeded", user["id"], request)
    return {
        "access_token": create_access_token(user["id"], user["token_version"]),
        "token_type": "bearer",
        "user": {
            "id": user["id"],
            "name": user["name"],
            "email": user["email"],
            "role": user["role"],
        },
        "must_change_password": bool(user["must_change_password"]),
    }


@router.get("/me")
def me(user: dict = Depends(get_current_user)) -> dict:
    return {key: user[key] for key in ("id", "name", "email", "role")} | {
        "must_change_password": bool(user["must_change_password"])
    }


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    user: dict = Depends(get_current_user),
) -> dict:
    if len(payload.new_password.encode("utf-8")) > 72:
        raise HTTPException(status_code=422, detail="A nova senha não pode exceder 72 bytes.")
    with connect_db() as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user["id"],)).fetchone()
        if not verify_password(payload.current_password, row["password_hash"]):
            raise HTTPException(status_code=400, detail="Senha atual inválida.")
        conn.execute(
            """
            UPDATE users
            SET password_hash = ?, must_change_password = 0,
                token_version = token_version + 1
            WHERE id = ?
            """,
            (hash_password(payload.new_password), user["id"]),
        )
    audit("password_changed", user["id"], request)
    # O token antigo foi revogado; devolve um novo para a sessão atual.
    with connect_db() as conn:
        row = conn.execute("SELECT token_version FROM users WHERE id = ?", (user["id"],)).fetchone()
    return {
        "message": "Senha alterada com sucesso.",
        "access_token": create_access_token(user["id"], row["token_version"]),
        "token_type": "bearer",
    }
