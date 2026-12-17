import mimetypes
import os
import re
import unicodedata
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
        provider_value = os.getenv("SEDA_LLM_PROVIDER", "gemini").strip().lower()
        if provider_value not in ("classic", "gemini"):
            raise ValueError("SEDA_LLM_PROVIDER must be 'classic' or 'gemini'.")
        provider: ProviderName = "classic" if provider_value == "classic" else "gemini"

        data_tier_value = os.getenv("SEDA_LLM_DATA_TIER", "free").strip().lower()
        if data_tier_value not in ("free", "paid"):
            raise ValueError("SEDA_LLM_DATA_TIER must be 'free' or 'paid'.")
        data_tier: DataTier = "free" if data_tier_value == "free" else "paid"

        try:
            timeout_seconds = float(os.getenv("SEDA_GEMINI_TIMEOUT_SECONDS", "30"))
        except ValueError as exc:
            raise ValueError("SEDA_GEMINI_TIMEOUT_SECONDS must be a number.") from exc
        if not 1 <= timeout_seconds <= 300:
            raise ValueError("SEDA_GEMINI_TIMEOUT_SECONDS must be between 1 and 300.")

        model = os.getenv("SEDA_GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
        if not model:
            raise ValueError("SEDA_GEMINI_MODEL must not be empty.")
        try:
            max_retries = int(os.getenv("SEDA_GEMINI_MAX_RETRIES", "3"))
            total_timeout = float(os.getenv("SEDA_GEMINI_TOTAL_TIMEOUT_SECONDS", "90"))
            breaker_threshold = int(os.getenv("SEDA_GEMINI_BREAKER_FAILURES", "3"))
            breaker_window = float(os.getenv("SEDA_GEMINI_BREAKER_WINDOW_SECONDS", "60"))
            breaker_cooldown = float(os.getenv("SEDA_GEMINI_BREAKER_COOLDOWN_SECONDS", "60"))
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
        diagnostic_detail: str | None = None,
    ) -> None:
        super().__init__(reason)
        self.reason = reason
        self.retry_after_seconds = retry_after_seconds
        self.diagnostic_detail = diagnostic_detail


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
        row_meta = None
        if definition["type"] == "table":
            value = []
            row_meta = []
            for row in item.value or []:
                record = row.model_dump()
                row_meta.append(
                    {
                        "confidence": record.pop("confidence", None),
                        "source_snippet": str(record.pop("source_snippet", "") or "").strip(),
                    }
                )
                value.append(record)
        else:
            value = (value or "").strip()
        field = {
            "key": definition["key"],
            "label": definition["label"],
            "value": value,
            "confidence": item.confidence,
            "source_snippet": item.source_snippet.strip(),
        }
        if row_meta is not None:
            field["row_meta"] = row_meta
            confidences = [
                meta["confidence"]
                for meta in row_meta
                if isinstance(meta.get("confidence"), (int, float))
            ]
            if confidences:
                # A confiança do campo é a da pior linha, não a média:
                # uma linha duvidosa não pode se esconder entre as boas.
                field["confidence"] = min(confidences)
        fields.append(field)
    fields.append({"key": "texto_bruto", "label": "Texto extraído", "value": ""})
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
    parsed_rows: list[tuple[dict[str, str], float, str]] = []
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
            (
                {folded: value for folded, (_, value) in cells.items()},
                row.confidence,
                row.source_snippet.strip(),
            )
        )

    records: list[dict[str, str]] = []
    row_meta: list[dict] = []
    for values, confidence, snippet in parsed_rows:
        record = {column: values.get(column.casefold(), "") for column in columns}
        if any(record.values()):
            records.append(record)
            row_meta.append({"confidence": confidence, "source_snippet": snippet})

    field: dict = {
        "key": TABLE_ROWS_KEY,
        "label": TABLE_ROWS_LABEL,
        "value": records,
        "row_meta": row_meta,
        "source_snippet": "",
    }
    if row_meta:
        # Confiança do campo = pior linha (não a média), para a linha
        # duvidosa continuar destacada na conferência.
        field["confidence"] = min(meta["confidence"] for meta in row_meta)
    warning = None
    if not records:
        warning = (
            "Nenhuma linha foi identificada no documento. Confira o arquivo ou "
            "adicione as linhas manualmente."
        )
    return [field], warning


def _normalize_label(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    ascii_text = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", ascii_text).strip()


_LABEL_ALIASES = {
    "cliente": {"cliente", "nome", "nome do cliente", "titular", "razao social"},
    "documento": {"documento", "cpf", "cnpj", "cpf cnpj", "cpf ou cnpj"},
    "periodo": {"periodo", "periodo de referencia", "data", "competencia"},
    "valor_total": {"valor", "valor total", "total", "valor liquido", "valor bruto", "montante"},
    "instituicao": {"instituicao", "instituicao financeira", "banco", "corretora", "empresa"},
    "observacoes": {"observacoes", "observacao", "descricao", "historico"},
}


def _mapped_classic_value(column: str, classic_fields: list[dict]) -> str:
    normalized = _normalize_label(column)
    by_key = {field.get("key"): field for field in classic_fields}
    for field in classic_fields:
        if normalized in {
            _normalize_label(str(field.get("key", ""))),
            _normalize_label(str(field.get("label", ""))),
        }:
            return str(field.get("value") or "")
    for key, aliases in _LABEL_ALIASES.items():
        if normalized in aliases and key in by_key:
            return str(by_key[key].get("value") or "")
    # Ex.: "Valor total (R$)" ou "Nome do cliente completo".
    for key, aliases in _LABEL_ALIASES.items():
        if key in by_key and any(
            alias and (alias in normalized or normalized in alias) for alias in aliases
        ):
            return str(by_key[key].get("value") or "")
    return ""


_MONEY_LINE = re.compile(r"^-?\d{1,3}(?:\.\d{3})*,\d{2}-?$|^-?\d+,\d{2}-?$")
_DATE_LINE = re.compile(r"^(\d{2})/(\d{2})(?:/(\d{4}))?(?:\s+[A-Z])?$")


def _signed_money(value: str) -> str:
    value = value.strip()
    if value.endswith("-"):
        return f"-{value[:-1]}"
    return value


def _parse_bank_statement_rows(text: str) -> list[dict[str, str]]:
    """Monta linhas de extrato a partir da camada de texto/OCR.

    É um apoio determinístico do fallback local para o layout comum
    data/lançamento/valor/saldo. Não substitui o Gemini: a confiança
    continua baixa e a revisão humana é obrigatória.
    """
    emission = re.search(r"emiss[aã]o:\s*(\d{2})/(\d{2})/(\d{4})", text, re.I)
    emission_month = int(emission.group(2)) if emission else None
    emission_year = int(emission.group(3)) if emission else None
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    rows: list[dict[str, str]] = []
    future = False
    index = 0
    while index < len(lines):
        line = lines[index]
        if _normalize_label(line) == "lancamentos futuros":
            future = True
            index += 1
            continue
        date_match = _DATE_LINE.match(line)
        if not date_match:
            index += 1
            continue
        day, month, year = date_match.groups()
        if year is None and emission_year is not None:
            year_value = emission_year - (1 if int(month) > (emission_month or 0) else 0)
            date_value = f"{day}/{month}/{year_value}"
        elif year:
            date_value = f"{day}/{month}/{year}"
        else:
            date_value = f"{day}/{month}"
        description_parts: list[str] = []
        money: str | None = None
        index += 1
        while index < len(lines):
            current = lines[index]
            if _DATE_LINE.match(current) or _normalize_label(current) == "lancamentos futuros":
                break
            if _MONEY_LINE.match(current):
                money = _signed_money(current)
                index += 1
                break
            normalized = _normalize_label(current)
            if normalized in {"data", "lancamento", "lancamentos", "valor r", "saldo r"}:
                index += 1
                continue
            # Código interno isolado (ex.: 4385) ou zero da seção de futuros.
            if re.fullmatch(r"\d{3,5}", current) and description_parts:
                index += 1
                continue
            if current == "0" and future:
                index += 1
                continue
            description_parts.append(current)
            index += 1
        if money is None or not description_parts:
            continue
        description = " ".join(description_parts)
        description = re.sub(r"\s+", " ", description).strip()
        is_balance = _normalize_label(description) in {"s a l d o", "saldo", "saldo anterior"}
        if _normalize_label(description) == "s a l d o":
            description = "SALDO"
        if future:
            description = f"Futuro: {description}"
        rows.append(
            {
                "data": date_value,
                "lancamento": description,
                "valor": "" if is_balance and not future else money,
                "saldo": money if is_balance and not future else "",
            }
        )
    return rows if len(rows) >= 3 else []


def _statement_row_for_columns(parsed: dict[str, str], columns: list[str]) -> dict[str, str]:
    row: dict[str, str] = {}
    for column in columns:
        normalized = _normalize_label(column)
        if normalized in {"data", "data lancamento", "data do lancamento"}:
            row[column] = parsed["data"]
        elif normalized in {"lancamento", "lancamentos", "descricao", "historico", "movimentacao"}:
            row[column] = parsed["lancamento"]
        elif normalized.startswith("saldo"):
            row[column] = parsed["saldo"]
        elif normalized.startswith("valor") or normalized in {"debito credito", "montante"}:
            row[column] = parsed["valor"]
        else:
            row[column] = ""
    return row


def extract_local_fallback(
    file_path: Path,
    document_type: str | None = None,
    extraction_mode: ExtractionMode = "standard",
    requested_columns: list[str] | None = None,
    row_layout: RowLayout = "single",
) -> tuple[list[dict], str, str | None, str]:
    """Extração degradada com texto do PDF/Tesseract.

    Ela preserva a estrutura pedida para a revisão manual, mas não finge que
    o OCR local equivale ao Gemini em colunas arbitrárias ou tabelas.
    """
    resolved_type = document_type or DEFAULT_DOCUMENT_TYPE
    if get_document_type(resolved_type) is None:
        resolved_type = DEFAULT_DOCUMENT_TYPE
    extracted_text, ocr_failed = extract_text_from_file(file_path)
    classic = extract_fields(extracted_text)
    raw_field = next(
        (field for field in classic if field.get("key") == "texto_bruto"),
        {"key": "texto_bruto", "label": "Texto extraído", "value": extracted_text},
    )
    warning = OCR_ERROR_MESSAGE if ocr_failed else None

    if extraction_mode == "standard":
        return (
            _classic_fields(classic, resolved_type),
            "classic",
            warning,
            resolved_type,
        )

    if row_layout == "multiple":
        columns = list(requested_columns or [])
        statement_rows = _parse_bank_statement_rows(extracted_text)
        if statement_rows:
            if not columns:
                columns = ["Data", "Lançamento", "Valor (R$)", "Saldo (R$)"]
            rows = [_statement_row_for_columns(parsed, columns) for parsed in statement_rows]
            row_snippets = [
                " ".join(
                    part
                    for part in (
                        parsed["data"],
                        parsed["lancamento"],
                        parsed["valor"],
                        parsed["saldo"],
                    )
                    if part
                )[:400]
                for parsed in statement_rows
            ]
            confidence = 0.6
            statement_warning = (
                "O fallback local montou as linhas do extrato a partir do "
                "texto do documento; confira datas, valores e saldos."
            )
            warning = f"{warning} {statement_warning}" if warning else statement_warning
        else:
            if not columns:
                columns = [
                    str(field["label"])
                    for field in classic
                    if field.get("key") not in ("texto_bruto", "observacoes")
                ]
            rows = [{column: _mapped_classic_value(column, classic) for column in columns}]
            row_snippets = [""]
            confidence = 0.25
        fields = [
            {
                "key": TABLE_ROWS_KEY,
                "label": TABLE_ROWS_LABEL,
                "value": rows,
                "confidence": confidence,
                "row_meta": [
                    {"confidence": confidence, "source_snippet": snippet}
                    for snippet in row_snippets
                ],
                "source_snippet": "",
            },
            raw_field,
        ]
        return fields, "classic", warning, DEFAULT_DOCUMENT_TYPE

    if extraction_mode == "custom" and requested_columns:
        fields = []
        for index, column in enumerate(requested_columns, start=1):
            value = _mapped_classic_value(column, classic)
            fields.append(
                {
                    "key": f"column_{index}",
                    "label": column,
                    "value": value,
                    "confidence": 0.35 if value else 0.0,
                    "source_snippet": "",
                }
            )
        fields.append(raw_field)
        return fields, "classic", warning, DEFAULT_DOCUMENT_TYPE

    # Automático sem Gemini: usa os campos padrão reconhecíveis pelo OCR.
    return classic, "classic", warning, DEFAULT_DOCUMENT_TYPE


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
            if len({column.casefold() for column in requested_columns}) != len(requested_columns):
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
                requested_columns=requested_columns if extraction_mode == "custom" else None,
            )
            table_fields, table_warning = _table_fields(
                table,
                requested_columns if extraction_mode == "custom" else None,
            )
            return table_fields, "llm", table_warning, DEFAULT_DOCUMENT_TYPE
        extraction = provider.extract_columns(
            file_bytes=file_path.read_bytes(),
            mime_type=mime_type,
            requested_columns=requested_columns if extraction_mode == "custom" else None,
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
