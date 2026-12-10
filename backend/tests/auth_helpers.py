from datetime import datetime

from backend.auth.security import create_access_token, hash_password
from backend.database import connect_db


def create_test_user(role: str, email: str | None = None) -> dict:
    email = email or f"{role}@example.test"
    with connect_db() as conn:
        cursor = conn.execute(
            """
            INSERT INTO users
                (name, email, password_hash, role, is_active,
                 must_change_password, created_at)
            VALUES (?, ?, ?, ?, 1, 0, ?)
            """,
            (
                role.replace("_", " ").title(),
                email.lower(),
                hash_password("Test-password-123"),
                role,
                datetime.now().astimezone().isoformat(),
            ),
        )
        user_id = cursor.lastrowid
    return {
        "id": user_id,
        "name": role.replace("_", " ").title(),
        "email": email.lower(),
        "role": role,
        "access_token": create_access_token(user_id),
        "password": "Test-password-123",
    }


def set_client_user(client, user: dict) -> None:
    client.headers["Authorization"] = f"Bearer {user['access_token']}"
