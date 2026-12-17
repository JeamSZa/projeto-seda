import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from google.genai import types

from backend.extraction import gemini, llm
from backend.extraction.schemas import (
    DocumentExtraction,
    DynamicExtraction,
    ExtractedColumn,
    ExtractedValue,
)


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


def sample_dynamic_extraction() -> DynamicExtraction:
    return DynamicExtraction(
        fields=[
            ExtractedColumn(
                label="Cliente",
                value=ExtractedValue(
                    value="Cliente teste",
                    confidence=0.93,
                    source_snippet="Cliente: Cliente teste",
                ),
            ),
            ExtractedColumn(
                label="Valor total",
                value=ExtractedValue(
                    value="1250,00",
                    confidence=0.88,
                    source_snippet="Total: R$ 1.250,00",
                ),
            ),
        ]
    )


class GeminiAPIStatusError(Exception):
    def __init__(
        self,
        status_code: int,
        headers: dict[str, str] | None = None,
        message: str = "Temporary Gemini API error.",
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.headers = headers or {}


class ExtractionFallbackTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.file_path = Path(self.temp_dir.name) / "documento.pdf"
        self.file_path.write_bytes(b"synthetic pdf fixture")
        self.settings = llm.LLMSettings(
            provider="gemini",
            api_key="test-key",
            model="gemini-3.5-flash-lite",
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

        fields, method, warning, document_type = llm.extract_document(
            self.file_path,
            "application/pdf",
            self.settings,
            confirm_free_tier_privacy=False,
        )

        create_provider.assert_not_called()
        extract_text.assert_called_once_with(self.file_path)
        self.assertEqual(method, "classic")
        self.assertEqual(document_type, "generico")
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
        provider.classify.return_value = "generico"
        create_provider.return_value = provider

        fields, method, warning, document_type = llm.extract_document(
            self.file_path,
            "application/pdf",
            self.settings,
            confirm_free_tier_privacy=True,
        )

        provider.extract.assert_called_once()
        self.assertEqual(method, "llm")
        self.assertEqual(document_type, "generico")
        self.assertIsNone(warning)
        self.assertEqual(fields[0]["value"], "Cliente teste")
        self.assertEqual(fields[0]["confidence"], 0.91)
        self.assertEqual(fields[0]["source_snippet"], "Cliente: Cliente teste")
        self.assertEqual(fields[-1]["key"], "texto_bruto")
        self.assertEqual(fields[-1]["value"], "")

    @patch("backend.extraction.llm.create_provider")
    def test_provider_failure_is_propagated_to_route_for_fallback(
        self,
        create_provider: Mock,
    ) -> None:
        create_provider.return_value.extract.side_effect = llm.ExtractionFailure("rate_limited")
        create_provider.return_value.classify.return_value = "generico"

        with self.assertRaises(llm.ExtractionFailure) as failure:
            llm.extract_document(
                self.file_path,
                "application/pdf",
                self.settings,
                confirm_free_tier_privacy=True,
            )

        self.assertEqual(failure.exception.reason, "rate_limited")

    @patch("backend.extraction.llm.create_provider")
    def test_custom_columns_return_exact_editable_fields(
        self,
        create_provider: Mock,
    ) -> None:
        provider = Mock()
        provider.extract_columns.return_value = sample_dynamic_extraction()
        create_provider.return_value = provider

        fields, method, warning, document_type = llm.extract_document(
            self.file_path,
            "application/pdf",
            self.settings,
            confirm_free_tier_privacy=True,
            extraction_mode="custom",
            requested_columns=["Cliente", "Valor total"],
        )

        self.assertEqual(method, "llm")
        self.assertIsNone(warning)
        self.assertEqual(document_type, "generico")
        self.assertEqual(
            [(field["key"], field["label"], field["value"]) for field in fields],
            [
                ("column_1", "Cliente", "Cliente teste"),
                ("column_2", "Valor total", "1250,00"),
            ],
        )
        self.assertEqual(fields[0]["confidence"], 0.93)
        provider.extract_columns.assert_called_once_with(
            file_bytes=b"synthetic pdf fixture",
            mime_type="application/pdf",
            requested_columns=["Cliente", "Valor total"],
        )

    @patch("backend.extraction.llm.create_provider")
    def test_custom_columns_reject_a_different_model_header(
        self,
        create_provider: Mock,
    ) -> None:
        provider = Mock()
        provider.extract_columns.return_value = sample_dynamic_extraction()
        create_provider.return_value = provider

        with self.assertRaises(llm.ExtractionFailure) as error:
            llm.extract_document(
                self.file_path,
                "application/pdf",
                self.settings,
                confirm_free_tier_privacy=True,
                extraction_mode="custom",
                requested_columns=["Cliente", "Valor"],
            )

        self.assertEqual(error.exception.reason, "invalid_response")

    @patch("backend.extraction.llm.create_provider")
    def test_auto_mode_keeps_ai_suggested_column_names(
        self,
        create_provider: Mock,
    ) -> None:
        provider = Mock()
        provider.extract_columns.return_value = sample_dynamic_extraction()
        create_provider.return_value = provider

        fields, method, warning, _ = llm.extract_document(
            self.file_path,
            "application/pdf",
            self.settings,
            confirm_free_tier_privacy=True,
            extraction_mode="auto",
        )

        self.assertEqual(method, "llm")
        self.assertIsNone(warning)
        self.assertEqual(
            [field["label"] for field in fields],
            ["Cliente", "Valor total"],
        )
        provider.extract_columns.assert_called_once_with(
            file_bytes=b"synthetic pdf fixture",
            mime_type="application/pdf",
            requested_columns=None,
        )


class GeminiProviderTests(unittest.TestCase):
    def setUp(self) -> None:
        with gemini.GeminiProvider._breaker_lock:
            gemini.GeminiProvider._breaker_failures.clear()
            gemini.GeminiProvider._breaker_open_until = 0

    def test_api_error_detail_redacts_key_and_limits_length(self) -> None:
        provider = gemini.GeminiProvider(
            api_key="private-test-key",
            model="gemini-3.5-flash-lite",
            timeout_seconds=2,
        )

        message = provider._safe_api_error_message(
            Exception(f"API key private-test-key rejected {'x' * 600}")
        )

        self.assertTrue(message.startswith("API key [redacted] rejected"))
        self.assertNotIn("private-test-key", message)
        self.assertLessEqual(len(message), 500)

    def test_classifies_permission_denied_separately_from_invalid_key(self) -> None:
        self.assertEqual(
            gemini.GeminiProvider._api_failure_reason(GeminiAPIStatusError(401)),
            "invalid_credentials",
        )
        self.assertEqual(
            gemini.GeminiProvider._api_failure_reason(GeminiAPIStatusError(403)),
            "permission_denied",
        )

    def test_retries_and_classifies_compatibility_api_503(self) -> None:
        provider = gemini.GeminiProvider(
            api_key="test-key",
            model="gemini-3.5-flash-lite",
            timeout_seconds=2,
            max_retries=1,
        )
        client = Mock()
        failure = GeminiAPIStatusError(503)
        client.interactions.create.side_effect = [failure, failure]

        with patch("backend.extraction.gemini.time.sleep"):
            with self.assertRaises(llm.ExtractionFailure) as error:
                provider._request(client, {}, DynamicExtraction)

        self.assertEqual(error.exception.reason, "provider_unavailable")
        self.assertEqual(client.interactions.create.call_count, 2)

    def test_sdk_timeout_error_falls_back_instead_of_crashing(self) -> None:
        class APITimeoutError(Exception):
            pass

        provider = gemini.GeminiProvider(
            api_key="test-key",
            model="gemini-3.5-flash-lite",
            timeout_seconds=2,
            max_retries=1,
        )
        client = Mock()
        client.interactions.create.side_effect = APITimeoutError(
            "Request timed out. This is a client-side timeout."
        )
        with patch("backend.extraction.gemini.time.sleep"):
            with self.assertRaises(llm.ExtractionFailure) as error:
                provider._request(client, {}, DynamicExtraction)
        self.assertEqual(error.exception.reason, "timeout")
        self.assertEqual(client.interactions.create.call_count, 2)

    def test_503_then_success_retries_once(self) -> None:
        provider = gemini.GeminiProvider(
            api_key="test-key",
            model="gemini-3.5-flash-lite",
            timeout_seconds=2,
            max_retries=1,
        )
        client = Mock()
        response = Mock()
        response.output_text = sample_dynamic_extraction().model_dump_json()
        client.interactions.create.side_effect = [
            GeminiAPIStatusError(503),
            response,
        ]

        with patch("backend.extraction.gemini.time.sleep"):
            result = provider._request(client, {}, DynamicExtraction)

        self.assertEqual(result.fields[0].label, "Cliente")
        self.assertEqual(client.interactions.create.call_count, 2)

    def test_client_errors_do_not_retry(self) -> None:
        for status_code, reason in ((400, "configuration_error"), (401, "invalid_credentials")):
            with self.subTest(status_code=status_code):
                provider = gemini.GeminiProvider(
                    api_key="test-key",
                    model="gemini-3.5-flash-lite",
                    timeout_seconds=2,
                    max_retries=3,
                )
                client = Mock()
                client.interactions.create.side_effect = GeminiAPIStatusError(status_code)

                with self.assertRaises(llm.ExtractionFailure) as failure:
                    provider._request(client, {}, DynamicExtraction)

                self.assertEqual(failure.exception.reason, reason)
                self.assertEqual(client.interactions.create.call_count, 1)

    def test_api_error_detail_is_attached_without_leaking_key(self) -> None:
        provider = gemini.GeminiProvider(
            api_key="private-test-key",
            model="gemini-3.5-flash-lite",
            timeout_seconds=2,
            max_retries=0,
        )
        client = Mock()
        client.interactions.create.side_effect = GeminiAPIStatusError(
            400,
            message="Invalid key private-test-key",
        )

        with self.assertRaises(llm.ExtractionFailure) as failure:
            provider._request(client, {}, DynamicExtraction)

        self.assertIn("[redacted]", failure.exception.diagnostic_detail)
        self.assertNotIn("private-test-key", failure.exception.diagnostic_detail)

    def test_retry_after_header_controls_wait(self) -> None:
        provider = gemini.GeminiProvider(
            api_key="test-key",
            model="gemini-3.5-flash-lite",
            timeout_seconds=2,
            max_retries=1,
        )
        client = Mock()
        response = Mock()
        response.output_text = sample_dynamic_extraction().model_dump_json()
        client.interactions.create.side_effect = [
            GeminiAPIStatusError(503, {"Retry-After": "2"}),
            response,
        ]

        with patch("backend.extraction.gemini.time.sleep") as sleep:
            provider._request(client, {}, DynamicExtraction)

        sleep.assert_called_once_with(2.0)
        self.assertEqual(client.interactions.create.call_count, 2)

    @patch("backend.extraction.gemini.genai.Client")
    def test_optional_fallback_model_is_tried_once_after_transient_retries(
        self,
        create_client: Mock,
    ) -> None:
        client = Mock()
        response = Mock()
        response.output_text = sample_extraction().model_dump_json()
        client.interactions.create.side_effect = [
            GeminiAPIStatusError(503),
            GeminiAPIStatusError(503),
            response,
        ]
        create_client.return_value = client
        provider = gemini.GeminiProvider(
            api_key="test-key",
            model="gemini-3.5-flash-lite",
            fallback_model="gemini-alternate",
            timeout_seconds=2,
            max_retries=1,
        )

        with patch("backend.extraction.gemini.time.sleep"):
            result = provider.extract(
                file_bytes=b"synthetic pdf fixture",
                mime_type="application/pdf",
                document_type="generico",
            )

        self.assertEqual(result.cliente.value, "")
        self.assertEqual(client.interactions.create.call_count, 3)
        self.assertEqual(
            [call.kwargs["model"] for call in client.interactions.create.call_args_list],
            [
                "gemini-3.5-flash-lite",
                "gemini-3.5-flash-lite",
                "gemini-alternate",
            ],
        )

    def test_circuit_breaker_opens_and_success_resets_it(self) -> None:
        provider = gemini.GeminiProvider(
            api_key="test-key",
            model="gemini-3.5-flash-lite",
            timeout_seconds=2,
            max_retries=0,
            breaker_threshold=2,
            breaker_cooldown_seconds=30,
        )
        client = Mock()
        client.interactions.create.side_effect = GeminiAPIStatusError(503)
        for _ in range(2):
            with self.assertRaises(llm.ExtractionFailure):
                provider._request(client, {}, DynamicExtraction)
        self.assertTrue(provider._breaker_is_open())
        self.assertEqual(client.interactions.create.call_count, 2)

        with self.assertRaises(llm.ExtractionFailure):
            provider._request(client, {}, DynamicExtraction)
        self.assertEqual(client.interactions.create.call_count, 2)

        with gemini.GeminiProvider._breaker_lock:
            cooldown_ends_at = gemini.GeminiProvider._breaker_open_until
        response = Mock()
        response.output_text = sample_dynamic_extraction().model_dump_json()
        client.interactions.create.side_effect = [response]
        with patch(
            "backend.extraction.gemini.time.monotonic",
            return_value=cooldown_ends_at + 1,
        ):
            provider._request(client, {}, DynamicExtraction)
            self.assertFalse(provider._breaker_is_open())
            self.assertEqual(len(gemini.GeminiProvider._breaker_failures), 0)
            self.assertEqual(client.interactions.create.call_count, 3)

    @patch("backend.extraction.gemini.genai.Client")
    def test_uses_stateless_structured_document_request(
        self,
        create_client: Mock,
    ) -> None:
        client = Mock()
        client.interactions.create.return_value.output_text = sample_extraction().model_dump_json()
        create_client.return_value = client

        provider = gemini.GeminiProvider(
            api_key="test-key",
            model="gemini-3.5-flash-lite",
            timeout_seconds=2,
        )
        result = provider.extract(
            file_bytes=b"synthetic pdf fixture",
            mime_type="application/pdf",
            document_type="generico",
        )

        self.assertEqual(result.cliente.value, "")
        request = client.interactions.create.call_args.kwargs
        self.assertEqual(request["model"], "gemini-3.5-flash-lite")
        self.assertFalse(request["store"])
        self.assertEqual(request["input"][0]["type"], "document")
        schema = request["response_format"]["schema"]
        self.assertIn("properties", schema)
        schema_text = str(schema)
        for constraint in (
            "minimum",
            "maximum",
            "minLength",
            "maxLength",
            "minItems",
            "maxItems",
        ):
            self.assertNotIn(constraint, schema_text)
        self.assertEqual(request["input"][0]["mime_type"], "application/pdf")
        self.assertEqual(
            request["response_format"]["mime_type"],
            "application/json",
        )
        create_client.assert_called_once_with(
            api_key="test-key",
            http_options=types.HttpOptions(
                timeout=2000,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

    @patch("backend.extraction.gemini.genai.Client")
    def test_custom_columns_use_structured_response_schema(
        self,
        create_client: Mock,
    ) -> None:
        client = Mock()
        client.interactions.create.return_value.output_text = (
            sample_dynamic_extraction().model_dump_json()
        )
        create_client.return_value = client
        provider = gemini.GeminiProvider(
            api_key="test-key",
            model="gemini-3.5-flash-lite",
            timeout_seconds=2,
        )

        result = provider.extract_columns(
            file_bytes=b"synthetic pdf fixture",
            mime_type="application/pdf",
            requested_columns=["Cliente", "Valor total"],
        )

        self.assertEqual(
            [field.label for field in result.fields],
            [
                "Cliente",
                "Valor total",
            ],
        )
        request = client.interactions.create.call_args.kwargs
        schema = request["response_format"]["schema"]
        self.assertIn("properties", schema)
        schema_text = str(schema)
        for constraint in (
            "minimum",
            "maximum",
            "minLength",
            "maxLength",
            "minItems",
            "maxItems",
        ):
            self.assertNotIn(constraint, schema_text)
        self.assertIn('"Cliente"', request["input"][1]["text"])
        self.assertFalse(request["store"])

    def test_rejects_out_of_range_confidence(self) -> None:
        with self.assertRaises(ValueError):
            ExtractedValue(value="x", confidence=1.1, source_snippet="x")


if __name__ == "__main__":
    unittest.main()
