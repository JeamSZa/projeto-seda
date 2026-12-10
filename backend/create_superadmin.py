from datetime import datetime
from getpass import getpass
import sqlite3

from .auth.security import hash_password
from .database import connect_db, init_db


def main() -> None:
    init_db()
    name = input("Nome do Super Admin: ").strip()
    email = input("E-mail: ").strip().lower()
    password = getpass("Senha (mínimo 10 caracteres): ")
    confirmation = getpass("Confirme a senha: ")
    if not name or "@" not in email or len(password) < 10:
        raise SystemExit("Nome, e-mail válido e senha de ao menos 10 caracteres são obrigatórios.")
    if len(password.encode("utf-8")) > 72:
        raise SystemExit("A senha não pode exceder 72 bytes.")
    if password != confirmation:
        raise SystemExit("As senhas não coincidem.")

    with connect_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute(
            "SELECT 1 FROM users WHERE role = 'super_admin' LIMIT 1"
        ).fetchone():
            raise SystemExit("Já existe um Super Admin cadastrado.")
        try:
            conn.execute(
                """
                INSERT INTO users
                    (name, email, password_hash, role, is_active,
                     must_change_password, created_at)
                VALUES (?, ?, ?, 'super_admin', 1, 0, ?)
                """,
                (
                    name,
                    email,
                    hash_password(password),
                    datetime.now().astimezone().isoformat(),
                ),
            )
        except sqlite3.IntegrityError as exc:
            if "users.email" in str(exc):
                raise SystemExit("Esse e-mail já está cadastrado.") from exc
            raise
    print("Super Admin criado com sucesso.")


if __name__ == "__main__":
    main()
