import mimetypes
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel

from .classic import OCR_ERROR_MESSAGE, extract_fields, extract_text_from_file
from .schemas import (
    DEFAULT_DOCUMENT_TYPE,
    DynamicExtraction,
    TableExtraction,
    get_document_type,
)


ProviderName = Literal["classic", "gemini"]
DataTier = Literal["free", "paid"]
FailureReason = Literal[
    "configuration_error",
    "invalid_credentials",
    "permission_denied",
    "rate_limited",
    "model_unavailable",
    "timeout",
    "provider_unavailable",
    "invalid_response",
    "request_failed",
]
ExtractionMode = Literal["standard", "custom", "auto"]
RowLayout = Literal["single", "multiple"]
TABLE_ROWS_KEY = "table_rows"
TABLE_ROWS_LABEL = "Linhas extraídas"


@dataclass(frozen=True)
class LLMSettings:
    provider: ProviderName
    api_key: str
    model: str
    data_tier: DataTier
    timeout_seconds: float
    max_retries: int = 3
    total_timeout_seconds: float = 90
    breaker_threshold: int = 3
    breaker_window_seconds: float = 60
    breaker_cooldown_seconds: float = 60
    fallback_model: str = ""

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

        model = os.getenv("SEDA_GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
        if not model:
            raise ValueError("SEDA_GEMINI_MODEL must not be empty.")
        try:
            max_retries = int(os.getenv("SEDA_GEMINI_MAX_RETRIES", "3"))
            total_timeout = float(
                os.getenv("SEDA_GEMINI_TOTAL_TIMEOUT_SECONDS", "90")
            )
            breaker_threshold = int(
                os.getenv("SEDA_GEMINI_BREAKER_FAILURES", "3")
            )
            breaker_window = float(
                os.getenv("SEDA_GEMINI_BREAKER_WINDOW_SECONDS", "60")
            )
            breaker_cooldown = float(
                os.getenv("SEDA_GEMINI_BREAKER_COOLDOWN_SECONDS", "60")
            )
        except ValueError as exc:
            raise ValueError("Gemini retry and breaker settings must be numeric.") from exc
        if not 0 <= max_retries <= 10:
            raise ValueError("SEDA_GEMINI_MAX_RETRIES must be between 0 and 10.")
        if total_timeout <= 0:
            raise ValueError("SEDA_GEMINI_TOTAL_TIMEOUT_SECONDS must be positive.")
        if breaker_threshold < 1 or breaker_window <= 0 or breaker_cooldown <= 0:
            raise ValueError("Gemini circuit breaker settings must be positive.")

        return cls(
            provider=provider,
            api_key=os.getenv("GEMINI_API_KEY", "").strip(),
            model=model,
            data_tier=data_tier,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
            total_timeout_seconds=total_timeout,
            breaker_threshold=breaker_threshold,
            breaker_window_seconds=breaker_window,
            breaker_cooldown_seconds=breaker_cooldown,
            fallback_model=os.getenv("SEDA_GEMINI_FALLBACK_MODEL", "").strip(),
        )


class ExtractionFailure(Exception):
    def __init__(
        self,
        reason: FailureReason,
        retry_after_seconds: int | None = None,
    ) -> None:
        super().__init__(reason)
        self.reason = reason
        self.retry_after_seconds = retry_after_seconds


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

    def extract_columns(
        self,
        *,
        file_bytes: bytes,
        mime_type: str,
        requested_columns: list[str] | None,
    ) -> DynamicExtraction: ...

    def extract_table(
        self,
        *,
        file_bytes: bytes,
        mime_type: str,
        requested_columns: list[str] | None,
    ) -> TableExtraction: ...


def create_provider(settings: LLMSettings) -> LLMProvider:
    from .gemini import GeminiProvider

    return GeminiProvider(
        api_key=settings.api_key,
        model=settings.model,
        timeout_seconds=settings.timeout_seconds,
        max_retries=settings.max_retries,
        total_timeout_seconds=settings.total_timeout_seconds,
        breaker_threshold=settings.breaker_threshold,
        breaker_window_seconds=settings.breaker_window_seconds,
        breaker_cooldown_seconds=settings.breaker_cooldown_seconds,
        fallback_model=settings.fallback_model,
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


def _dynamic_fields(
    extraction: DynamicExtraction,
    requested_columns: list[str] | None,
) -> list[dict]:
    extracted = extraction.fields
    labels = [field.label.strip() for field in extracted]
    normalized_labels = [label.casefold() for label in labels]
    if not all(labels) or len(set(normalized_labels)) != len(labels):
        raise ExtractionFailure("invalid_response")
    if requested_columns is not None and labels != requested_columns:
        raise ExtractionFailure("invalid_response")

    fields = []
    for index, item in enumerate(extracted, start=1):
        value = item.value
        fields.append(
            {
                "key": f"column_{index}",
                "label": item.label.strip(),
                "value": (value.value or "").strip(),
                "confidence": value.confidence,
                "source_snippet": value.source_snippet.strip(),
            }
        )
    return fields


def _table_fields(
    extraction: TableExtraction,
    requested_columns: list[str] | None,
) -> tuple[list[dict], str | None]:
    """Converte as linhas devolvidas pela IA em um único campo de tabela."""
    columns = list(requested_columns or [])
    known = {column.casefold() for column in columns}
    parsed_rows: list[tuple[dict[str, str], float]] = []
    for row in extraction.rows:
        cells: dict[str, tuple[str, str]] = {}
        for cell in row.cells:
            label = cell.label.strip()
            if not label:
                raise ExtractionFailure("invalid_response")
            cells.setdefault(label.casefold(), (label, (cell.value or "").strip()))
        if requested_columns is None:
            for folded, (label, _) in cells.items():
                if folded not in known:
                    known.add(folded)
                    columns.append(label)
        parsed_rows.append(
            ({folded: value for folded, (_, value) in cells.items()}, row.confidence)
        )

    records: list[dict[str, str]] = []
    confidences: list[float] = []
    for values, confidence in parsed_rows:
        record = {column: values.get(column.casefold(), "") for column in columns}
        if any(record.values()):
            records.append(record)
            confidences.append(confidence)

    field: dict = {
        "key": TABLE_ROWS_KEY,
        "label": TABLE_ROWS_LABEL,
        "value": records,
        "source_snippet": "",
    }
    if confidences:
        field["confidence"] = round(sum(confidences) / len(confidences), 3)
    warning = None
    if not records:
        warning = (
            "Nenhuma linha foi identificada no documento. Confira o arquivo ou "
            "adicione as linhas manualmente."
        )
    return [field], warning


def extract_document(
    file_path: Path,
    content_type: str,
    settings: LLMSettings,
    confirm_free_tier_privacy: bool,
    document_type: str | None = None,
    extraction_mode: ExtractionMode = "standard",
    requested_columns: list[str] | None = None,
    row_layout: RowLayout = "single",
) -> tuple[list[dict], str, str | None, str]:
    warning = None
    resolved_document_type = document_type or DEFAULT_DOCUMENT_TYPE
    if get_document_type(resolved_document_type) is None:
        raise ValueError(f"Unknown document type: {resolved_document_type}")

    if row_layout not in ("single", "multiple"):
        raise ValueError(f"Unknown row layout: {row_layout}")
    if row_layout == "multiple" and extraction_mode == "standard":
        raise ValueError("Multiple rows require custom or auto extraction.")

    if extraction_mode != "standard":
        if extraction_mode not in ("custom", "auto"):
            raise ValueError(f"Unknown extraction mode: {extraction_mode}")
        if extraction_mode == "custom":
            if not requested_columns or len(requested_columns) > 20:
                raise ValueError("Custom extraction requires 1 to 20 columns.")
            if len({column.casefold() for column in requested_columns}) != len(
                requested_columns
            ):
                raise ValueError("Requested columns must be unique.")
        elif requested_columns:
            raise ValueError("Auto extraction does not accept requested columns.")

        if settings.provider != "gemini" or not settings.api_key:
            raise ExtractionFailure("configuration_error")
        if settings.data_tier == "free" and not confirm_free_tier_privacy:
            raise ExtractionFailure("request_failed")

        mime_type = content_type
        if mime_type == "application/octet-stream":
            mime_type = mimetypes.guess_type(file_path.name)[0] or mime_type
        provider = create_provider(settings)
        if row_layout == "multiple":
            table = provider.extract_table(
                file_bytes=file_path.read_bytes(),
                mime_type=mime_type,
                requested_columns=requested_columns
                if extraction_mode == "custom"
                else None,
            )
            table_fields, table_warning = _table_fields(
                table,
                requested_columns if extraction_mode == "custom" else None,
            )
            return table_fields, "llm", table_warning, DEFAULT_DOCUMENT_TYPE
        extraction = provider.extract_columns(
            file_bytes=file_path.read_bytes(),
            mime_type=mime_type,
            requested_columns=requested_columns
            if extraction_mode == "custom"
            else None,
        )
        fields = _dynamic_fields(
            extraction,
            requested_columns if extraction_mode == "custom" else None,
        )
        return fields, "llm", None, DEFAULT_DOCUMENT_TYPE

    if settings.provider == "gemini":
        if not settings.api_key:
            raise ExtractionFailure("configuration_error")
        elif settings.data_tier == "free" and not confirm_free_tier_privacy:
            warning = (
                "Sem confirmação de que o arquivo é sintético ou anonimizado; "
                "foi usada a extração local."
            )
        else:
            mime_type = content_type
            if mime_type == "application/octet-stream":
                mime_type = mimetypes.guess_type(file_path.name)[0] or mime_type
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
