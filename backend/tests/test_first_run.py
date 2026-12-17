import tempfile
import unittest
from pathlib import Path

from backend.first_run import ensure_env

EXAMPLE = (
    "SEDA_LLM_PROVIDER=gemini\n"
    "GEMINI_API_KEY=cole-sua-chave\n"
    "SEDA_LLM_DATA_TIER=free\n"
    "SEDA_JWT_SECRET=troque-este-segredo\n"
)


class FirstRunTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        (self.root / ".env.example").write_text(EXAMPLE, encoding="utf-8")

    def test_creates_env_with_strong_secret_and_no_key(self) -> None:
        self.assertTrue(ensure_env(self.root))
        content = (self.root / ".env").read_text(encoding="utf-8")
        self.assertIn("SEDA_LLM_PROVIDER=gemini", content)
        self.assertIn("GEMINI_API_KEY=\n", content)
        secret_line = next(
            line for line in content.splitlines() if line.startswith("SEDA_JWT_SECRET=")
        )
        self.assertGreaterEqual(len(secret_line.split("=", 1)[1]), 32)
        self.assertNotIn("troque-este-segredo", content)

    def test_inserts_provided_gemini_key(self) -> None:
        self.assertTrue(ensure_env(self.root, "chave-de-teste"))
        content = (self.root / ".env").read_text(encoding="utf-8")
        self.assertIn("GEMINI_API_KEY=chave-de-teste", content)

    def test_never_overwrites_existing_env(self) -> None:
        (self.root / ".env").write_text("CONTEUDO=original\n", encoding="utf-8")
        self.assertFalse(ensure_env(self.root, "outra-chave"))
        self.assertEqual((self.root / ".env").read_text(encoding="utf-8"), "CONTEUDO=original\n")

    def test_rejects_key_with_spaces(self) -> None:
        with self.assertRaises(ValueError):
            ensure_env(self.root, "chave com espacos")
        self.assertFalse((self.root / ".env").exists())


if __name__ == "__main__":
    unittest.main()
