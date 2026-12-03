import base64
import time

import httpx2
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

from .llm import ExtractionFailure, FailureReason
from .schemas import (
    DOCUMENT_SCHEMAS,
    DocumentClassification,
    get_extraction_model,
)


class GeminiProvider:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        timeout_seconds: float,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds

    def extract(
        self,
        *,
        file_bytes: bytes,
        mime_type: str,
        document_type: str,
    ) -> BaseModel:
        schema = get_extraction_model(document_type)
        instructions = (
            "Extraia somente os campos definidos no schema JSON para o tipo "
            f"'{DOCUMENT_SCHEMAS[document_type]['label']}'. Leia o documento "
            "diretamente, inclusive texto, tabelas e elementos visuais. Não infira "
            "nem invente dados. Se um campo simples não estiver claramente "
            "presente, use null para value, 0 para confidence e string vazia para "
            "source_snippet. Para listas/tabelas, retorne as linhas visíveis; use "
            "null se nenhuma linha puder ser extraída. Inclua um trecho curto e "
            "literal de origem. confidence é uma estimativa do modelo, não uma "
            "probabilidade calibrada. Retorne somente os campos do schema."
        )
        return self._generate(
            file_bytes=file_bytes,
            mime_type=mime_type,
            instructions=instructions,
            response_schema=schema,
        )

    def classify(
        self,
        *,
        file_bytes: bytes,
        mime_type: str,
    ) -> str:
        type_names = ", ".join(
            f"{key} ({schema['label']})"
            for key, schema in DOCUMENT_SCHEMAS.items()
        )
        instructions = (
            "Classifique o documento em exatamente uma destas categorias: "
            f"{type_names}. Use 'generico' quando o documento não corresponder "
            "claramente a outra categoria. Não extraia campos."
        )
        result = self._generate(
            file_bytes=file_bytes,
            mime_type=mime_type,
            instructions=instructions,
            response_schema=DocumentClassification,
        )
        return getattr(result, "document_type").value

    def _generate(
        self,
        *,
        file_bytes: bytes,
        mime_type: str,
        instructions: str,
        response_schema: type[BaseModel],
    ) -> BaseModel:
        client = genai.Client(
            api_key=self.api_key,
            http_options=types.HttpOptions(
                timeout=round(self.timeout_seconds * 1000),
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
        try:
            content_type = "document" if mime_type == "application/pdf" else "image"
            request = {
                "model": self.model,
                "input": [
                    {
                        "type": content_type,
                        "data": base64.b64encode(file_bytes).decode("ascii"),
                        "mime_type": mime_type,
                    },
                    {"type": "text", "text": instructions},
                ],
                "response_format": {
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": response_schema.model_json_schema(),
                },
                "store": False,
            }
            return self._request(client, request, response_schema)
        finally:
            client.close()

    def _request(
        self,
        client: genai.Client,
        request: dict,
        response_schema: type[BaseModel],
    ) -> BaseModel:
        for attempt in range(2):
            try:
                response = client.interactions.create(**request)
            except errors.APIError as exc:
                reason = self._api_failure_reason(exc)
                if attempt == 0 and self._is_retryable(exc):
                    time.sleep(0.25)
                    continue
                raise ExtractionFailure(reason) from None
            except httpx2.RequestError as exc:
                if attempt == 0:
                    time.sleep(0.25)
                    continue
                reason: FailureReason = (
                    "timeout" if isinstance(exc, httpx2.TimeoutException)
                    else "provider_unavailable"
                )
                raise ExtractionFailure(reason) from None
            except TimeoutError:
                if attempt == 0:
                    time.sleep(0.25)
                    continue
                raise ExtractionFailure("timeout") from None

            try:
                output_text = response.output_text
                if not output_text:
                    raise ValueError("Empty structured response.")
                return response_schema.model_validate_json(output_text)
            except (AttributeError, TypeError, ValueError, ValidationError):
                raise ExtractionFailure("invalid_response") from None

        raise ExtractionFailure("provider_unavailable")

    @staticmethod
    def _api_failure_reason(exc: errors.APIError) -> FailureReason:
        code = getattr(exc, "code", None)
        status = str(getattr(exc, "status", "")).upper()
        if code in (401, 403) or status in ("UNAUTHENTICATED", "PERMISSION_DENIED"):
            return "invalid_credentials"
        if code == 404 or status == "NOT_FOUND":
            return "model_unavailable"
        if code == 429 or status == "RESOURCE_EXHAUSTED":
            return "rate_limited"
        if code in (408, 504) or status == "DEADLINE_EXCEEDED":
            return "timeout"
        if isinstance(code, int) and code >= 500:
            return "provider_unavailable"
        return "request_failed"

    @staticmethod
    def _is_retryable(exc: errors.APIError) -> bool:
        code = getattr(exc, "code", None)
        status = str(getattr(exc, "status", "")).upper()
        return (
            code in (408, 429)
            or (isinstance(code, int) and code >= 500)
            or status in ("DEADLINE_EXCEEDED", "INTERNAL", "UNAVAILABLE")
        )
