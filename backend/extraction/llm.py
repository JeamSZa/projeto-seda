import logging
import mimetypes
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel

from .classic import OCR_ERROR_MESSAGE, extract_fields, extract_text_from_file
from .schemas import (
    DEFAULT_DOCUMENT_TYPE,
    DOCUMENT_SCHEMAS,
    get_document_type,
)


logger = logging.getLogger("seda")

ProviderName = Literal["classic", "gemini"]
DataTier = Literal["free", "paid"]
FailureReason = Literal[
    "invalid_credentials",
    "rate_limited",
    "model_unavailable",
    "timeout",
    "provider_unavailable",
    "invalid_response",
    "request_failed",
]


@dataclass(frozen=True)
class LLMSettings:
    provider: ProviderName
    api_key: str
    model: str
    data_tier: DataTier
    timeout_seconds: float

    @classmethod
    def from_environment(cls) -> "LLMSettings":
        provider_value = os.getenv("SEDA_LLM_PROVIDER", "classic").strip().lower()
        if provider_value not in ("classic", "gemini"):
            raise ValueError("SEDA_LLM_PROVIDER must be 'classic' or 'gemini'.")
        provider: ProviderName = (
            "classic" if provider_value == "classic" else "gemini"
        )

        data_tier_value = os.getenv("SEDA_LLM_DATA_TIER", "free").strip().lower()
        if data_tier_value not in ("free", "paid"):
            raise ValueError("SEDA_LLM_DATA_TIER must be 'free' or 'paid'.")
        data_tier: DataTier = (
            "free" if data_tier_value == "free" else "paid"
        )

        try:
            timeout_seconds = float(os.getenv("SEDA_GEMINI_TIMEOUT_SECONDS", "30"))
        except ValueError as exc:
            raise ValueError(
                "SEDA_GEMINI_TIMEOUT_SECONDS must be a number."
            ) from exc
        if not 1 <= timeout_seconds <= 300:
            raise ValueError(
                "SEDA_GEMINI_TIMEOUT_SECONDS must be between 1 and 300."
            )

        model = os.getenv("SEDA_GEMINI_MODEL", "gemini-3.8-flash").strip()
        if not model:
            raise ValueError("SEDA_GEMINI_MODEL must not be empty.")

        return cls(
            provider=provider,
            api_key=os.getenv("GEMINI_API_KEY", "").strip(),
            model=model,
            data_tier=data_tier,
            timeout_seconds=timeout_seconds,
        )


class ExtractionFailure(Exception):
    def __init__(self, reason: FailureReason) -> None:
        super().__init__(reason)
        self.reason = reason


class LLMProvider(Protocol):
    def classify(
        self,
        *,
        file_bytes: bytes,
        mime_type: str,
    ) -> str: ...

    def extract(
        self,
        *,
        file_bytes: bytes,
        mime_type: str,
        document_type: str,
    ) -> BaseModel: ...


def create_provider(settings: LLMSettings) -> LLMProvider:
    from .gemini import GeminiProvider

    return GeminiProvider(
        api_key=settings.api_key,
        model=settings.model,
        timeout_seconds=settings.timeout_seconds,
    )


def _llm_fields(extraction: BaseModel, document_type: str) -> list[dict]:
    schema = get_document_type(document_type)
    if schema is None:
        raise ValueError(f"Unknown document type: {document_type}")

    fields = []
    for definition in schema["fields"]:
        item = getattr(extraction, definition["key"])
        value = item.value
        if definition["type"] == "table":
            value = [row.model_dump() for row in value or []]
        else:
            value = (value or "").strip()
        fields.append(
            {
                "key": definition["key"],
                "label": definition["label"],
                "value": value,
                "confidence": item.confidence,
                "source_snippet": item.source_snippet.strip(),
            }
        )
    fields.append(
        {"key": "texto_bruto", "label": "Texto extraído", "value": ""}
    )
    return fields


def _classic_fields(fields: list[dict], document_type: str) -> list[dict]:
    if document_type == DEFAULT_DOCUMENT_TYPE:
        return fields

    schema = get_document_type(document_type)
    if schema is None:
        raise ValueError(f"Unknown document type: {document_type}")
    classic_fields = {field["key"]: field for field in fields}
    adapted_fields = []
    for definition in schema["fields"]:
        source_key = definition.get("classic_key")
        source = classic_fields.get(source_key)
        if definition["type"] == "table":
            value: str | list[dict[str, str]] = []
        else:
            value = source["value"] if source else ""
        adapted_fields.append(
            {
                "key": definition["key"],
                "label": definition["label"],
                "value": value,
            }
        )
    raw_text = classic_fields.get("texto_bruto")
    if raw_text:
        adapted_fields.append(raw_text)
    return adapted_fields


def _fallback_message(reason: FailureReason) -> str:
    messages = {
        "invalid_credentials": "A chave da Gemini API foi rejeitada.",
        "rate_limited": "A Gemini API limitou a solicitação.",
        "model_unavailable": "O modelo Gemini configurado não está disponível.",
        "timeout": "A Gemini API excedeu o tempo limite.",
        "provider_unavailable": "A Gemini API está temporariamente indisponível.",
        "invalid_response": "A resposta estruturada da Gemini API era inválida.",
        "request_failed": "A solicitação à Gemini API falhou.",
    }
    return f"{messages[reason]} Foi usada a extração local."


def extract_document(
    file_path: Path,
    content_type: str,
    settings: LLMSettings,
    confirm_free_tier_privacy: bool,
    document_type: str | None = None,
) -> tuple[list[dict], str, str | None, str]:
    warning = None
    resolved_document_type = document_type or DEFAULT_DOCUMENT_TYPE
    if get_document_type(resolved_document_type) is None:
        raise ValueError(f"Unknown document type: {resolved_document_type}")

    if settings.provider == "gemini":
        if not settings.api_key:
            warning = (
                "GEMINI_API_KEY não está configurada. Foi usada a extração local."
            )
        elif settings.data_tier == "free" and not confirm_free_tier_privacy:
            warning = (
                "Sem confirmação de que o arquivo é sintético ou anonimizado; "
                "foi usada a extração local."
            )
        else:
            mime_type = content_type
            if mime_type == "application/octet-stream":
                mime_type = mimetypes.guess_type(file_path.name)[0] or mime_type
            try:
                file_bytes = file_path.read_bytes()
                provider = create_provider(settings)
                if document_type is None:
                    resolved_document_type = provider.classify(
                        file_bytes=file_bytes,
                        mime_type=mime_type,
                    )
                if get_document_type(resolved_document_type) is None:
                    raise ExtractionFailure("invalid_response")
                extraction = provider.extract(
                    file_bytes=file_bytes,
                    mime_type=mime_type,
                    document_type=resolved_document_type,
                )
            except ExtractionFailure as exc:
                logger.warning(
                    "Gemini extraction failed (%s); using local extraction.",
                    exc.reason,
                )
                warning = _fallback_message(exc.reason)
            else:
                return (
                    _llm_fields(extraction, resolved_document_type),
                    "llm",
                    None,
                    resolved_document_type,
                )

    extracted_text, ocr_failed = extract_text_from_file(file_path)
    fields = _classic_fields(
        extract_fields(extracted_text),
        resolved_document_type,
    )
    if ocr_failed:
        warning = f"{warning} {OCR_ERROR_MESSAGE}".strip() if warning else OCR_ERROR_MESSAGE
    return fields, "classic", warning, resolved_document_type
