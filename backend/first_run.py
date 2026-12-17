"""Primeira execução assistida do S.E.D.A.

Cria o ``.env`` a partir do ``.env.example`` gerando um segredo JWT forte
automaticamente e, se ainda não houver Super Admin, conduz a criação dele.

Regras de segurança:
- Um ``.env`` existente nunca é sobrescrito nem alterado.
- A chave do Gemini é opcional aqui: sem ela, o sistema sobe e usa o
  fallback local/Tesseract até a chave ser preenchida no ``.env``.
- A chave é lida com ``getpass`` (não aparece na tela) e nunca é impressa.
"""

from __future__ import annotations

import re
import secrets
from getpass import getpass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent


def _set_env_value(content: str, name: str, value: str) -> str:
    pattern = re.compile(rf"^{re.escape(name)}=.*$", re.MULTILINE)
    line = f"{name}={value}"
    if pattern.search(content):
        return pattern.sub(line, content, count=1)
    return content.rstrip("\n") + "\n" + line + "\n"


def ensure_env(root: Path = ROOT_DIR, gemini_key: str = "") -> bool:
    """Cria ``root/.env`` se ele não existir. Retorna True se criou."""
    env_path = root / ".env"
    if env_path.exists():
        return False
    key = gemini_key.strip()
    if any(char.isspace() for char in key):
        raise ValueError("A chave do Gemini não pode conter espaços.")
    example_path = root / ".env.example"
    content = (
        example_path.read_text(encoding="utf-8")
        if example_path.exists()
        else "SEDA_LLM_PROVIDER=gemini\nSEDA_LLM_DATA_TIER=free\n"
    )
    content = _set_env_value(content, "SEDA_JWT_SECRET", secrets.token_urlsafe(48))
    content = _set_env_value(content, "GEMINI_API_KEY", key)
    env_path.write_text(content, encoding="utf-8")
    return True


def has_super_admin() -> bool:
    # Import tardio: o .env precisa existir antes de backend.config carregá-lo.
    from .database import connect_db, init_db

    init_db()
    with connect_db() as conn:
        row = conn.execute("SELECT 1 FROM users WHERE role = 'super_admin' LIMIT 1").fetchone()
    return row is not None


def main() -> None:
    if (ROOT_DIR / ".env").exists():
        print("Arquivo .env já existe; nada foi alterado nele.")
    else:
        print("Criando o arquivo .env com um segredo JWT gerado automaticamente.")
        print(
            "Cole a chave do Gemini (não aparece na tela) ou pressione Enter "
            "para configurar depois; sem chave, o S.E.D.A. usa o fallback "
            "local/Tesseract."
        )
        ensure_env(ROOT_DIR, getpass("Chave do Gemini (opcional): "))
        print("Arquivo .env criado. Nunca compartilhe esse arquivo.")

    if has_super_admin():
        print("Super Admin já cadastrado.")
    else:
        print("Agora crie o primeiro Super Admin:")
        from .create_superadmin import main as create_super_admin

        create_super_admin()

    print("Pronto. O S.E.D.A. vai iniciar em http://127.0.0.1:8000")


if __name__ == "__main__":
    main()
