import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from google.genai import types

from backend.extraction import gemini, llm
from backend.extraction.schemas import DocumentExtraction, ExtractedValue


def sample_extraction() -> DocumentExtraction:
    value = ExtractedValue(
        value="",
        confidence=0,
        source_snippet="",
    )
    return DocumentExtraction(
        cliente=value,
        documento=value,
        periodo=value,
        valor_total=value,
        instituicao=value,
        observacoes=value,
    )


class ExtractionFallbackTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.file_path = Path(self.temp_dir.name) / "documento.pdf"
        self.file_path.write_bytes(b"synthetic pdf fixture")
        self.settings = llm.LLMSettings(
            provider="gemini",
            api_key="test-key",
            model="gemini-3.8-flash",
            data_tier="free",
            timeout_seconds=5,
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    @patch("backend.extraction.llm.create_provider")
    @patch("backend.extraction.llm.extract_fields")
    @patch("backend.extraction.llm.extract_text_from_file")
    def test_free_tier_without_confirmation_stays_local(
        self,
        extract_text: Mock,
        extract_fields: Mock,
        create_provider: Mock,
    ) -> None:
        extract_text.return_value = ("Cliente: Exemplo", False)
        extract_fields.return_value = [{"key": "cliente", "value": "Exemplo"}]

        fields, method, warning = llm.extract_document(
            self.file_path,
            "application/pdf",
            self.settings,
            confirm_free_tier_privacy=False,
        )

        create_provider.assert_not_called()
        extract_text.assert_called_once_with(self.file_path)
        self.assertEqual(method, "classic")
        self.assertEqual(fields[0]["value"], "Exemplo")
        self.assertIn("anonimizado", warning or "")

    @patch("backend.extraction.llm.create_provider")
    def test_confirmed_free_tier_returns_structured_fields(
        self,
        create_provider: Mock,
    ) -> None:
        provider = Mock()
        provider.extract.return_value = sample_extraction().model_copy(
            update={
                "cliente": ExtractedValue(
                    value="Cliente teste",
                    confidence=0.91,
                    source_snippet="Cliente: Cliente teste",
                )
            }
        )
        create_provider.return_value = provider

        fields, method, warning = llm.extract_document(
            self.file_path,
            "application/pdf",
            self.settings,
            confirm_free_tier_privacy=True,
        )

        provider.extract.assert_called_once()
        self.assertEqual(method, "llm")
        self.assertIsNone(warning)
        self.assertEqual(fields[0]["value"], "Cliente teste")
        self.assertEqual(fields[0]["confidence"], 0.91)
        self.assertEqual(fields[0]["source_snippet"], "Cliente: Cliente teste")
        self.assertEqual(fields[-1]["key"], "texto_bruto")
        self.assertEqual(fields[-1]["value"], "")

    @patch("backend.extraction.llm.create_provider")
    @patch("backend.extraction.llm.extract_fields")
    @patch("backend.extraction.llm.extract_text_from_file")
    def test_provider_failure_falls_back_without_raw_error(
        self,
        extract_text: Mock,
        extract_fields: Mock,
        create_provider: Mock,
    ) -> None:
        create_provider.return_value.extract.side_effect = llm.ExtractionFailure(
            "rate_limited"
        )
        extract_text.return_value = ("", False)
        extract_fields.return_value = []

        fields, method, warning = llm.extract_document(
            self.file_path,
            "application/pdf",
            self.settings,
            confirm_free_tier_privacy=True,
        )

        self.assertEqual(fields, [])
        self.assertEqual(method, "classic")
        self.assertIn("limitou", warning or "")
        self.assertNotIn("test-key", warning or "")


class GeminiProviderTests(unittest.TestCase):
    @patch("backend.extraction.gemini.genai.Client")
    def test_uses_stateless_structured_document_request(
        self,
        create_client: Mock,
    ) -> None:
        client = Mock()
        client.interactions.create.return_value.output_text = (
            sample_extraction().model_dump_json()
        )
        create_client.return_value = client

        provider = gemini.GeminiProvider(
            api_key="test-key",
            model="gemini-3.8-flash",
            timeout_seconds=2,
        )
        result = provider.extract(
            file_bytes=b"synthetic pdf fixture",
            mime_type="application/pdf",
        )

        self.assertEqual(result.cliente.value, "")
        request = client.interactions.create.call_args.kwargs
        self.assertEqual(request["model"], "gemini-3.8-flash")
        self.assertFalse(request["store"])
        self.assertEqual(request["input"][0]["type"], "document")
        self.assertEqual(request["input"][0]["mime_type"], "application/pdf")
        self.assertEqual(
            request["response_format"]["mime_type"],
            "application/json",
        )
        self.assertEqual(
            request["response_format"]["schema"],
            DocumentExtraction.model_json_schema(),
        )
        create_client.assert_called_once_with(
            api_key="test-key",
            http_options=types.HttpOptions(timeout=2000),
        )

    def test_rejects_out_of_range_confidence(self) -> None:
        with self.assertRaises(ValueError):
            ExtractedValue(value="x", confidence=1.1, source_snippet="x")


if __name__ == "__main__":
    unittest.main()
