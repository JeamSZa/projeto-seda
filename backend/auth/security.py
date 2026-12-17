from datetime import datetime, timedelta, timezone
from uuid import uuid4

import bcrypt
import jwt

from .. import config


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    encoded = password.encode("utf-8")
    if len(encoded) > 72:
        return False
    try:
        return bcrypt.checkpw(encoded, password_hash.encode("ascii"))
    except (ValueError, TypeError):
        return False


def create_access_token(user_id: int, token_version: int = 0) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": str(user_id),
            "jti": uuid4().hex,
            "token_version": int(token_version or 0),
            "iat": now,
            "exp": now + timedelta(minutes=config.JWT_EXPIRE_MINUTES),
        },
        config.JWT_SECRET,
        algorithm="HS256",
    )
