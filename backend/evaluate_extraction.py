"""Avaliação de precisão da extração (clássica e/ou Gemini).

Conjunto JSONL anonimizado, um caso por linha. Dois formatos:

1. Texto (legado, comparável entre motores)::

       {"text": "Nome: ...", "expected": {"cliente": "...", "valor_total": "1234.56"}}

   No motor Gemini o texto é renderizado num PDF temporário e enviado
   como documento sintético.

2. Arquivo (documento anonimizado ao lado do dataset)::

       {"file": "extrato-01.pdf", "document_type": "extrato_bancario",
        "extraction_mode": "custom", "requested_columns": ["Data", "Valor"],
        "row_layout": "multiple",
        "expected": {"table_rows": [{"Data": "01/01/2026", "Valor": "100,00"}]}}

   `expected` aceita campos escalares (por chave ou rótulo) e tabelas
   (lista de linhas). O relatório traz só contagens e taxas, nunca os
   valores esperados/extraídos, para poder ser compartilhado.

Exemplos:
    python -m backend.evaluate_extraction dataset.jsonl --confirm-anonymized
    python -m backend.evaluate_extraction dataset.jsonl --confirm-anonymized \
        --engine both
"""

import argparse
import json
import mimetypes
import re
import sys
import tempfile
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import TextIO

from .extraction.classic import extract_fields
from .extraction.llm import (
    ExtractionFailure,
    LLMSettings,
    extract_document,
    extract_local_fallback,
)


EVALUATED_FIELDS = {
    "cliente",
    "documento",
    "periodo",
    "valor_total",
    "instituicao",
    "observacoes",
}


@dataclass(frozen=True)
class EvaluationCase:
    text: str = ""
    expected: dict = field(default_factory=dict)
    file: str = ""
    document_type: str = "generico"
    extraction_mode: str = "standard"
    requested_columns: tuple = ()
    row_layout: str = "single"


class DatasetError(ValueError):
    pass


def load_dataset(path: Path) -> list[EvaluationCase]:
    cases = []
    try:
        dataset = path.open(encoding="utf-8")
    except OSError as exc:
        raise DatasetError("Não foi possível abrir o conjunto de avaliação.") from exc

    with dataset:
        for line_number, line in enumerate(dataset, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise DatasetError(f"Linha {line_number}: JSON inválido ({exc.msg}).") from exc
            if not isinstance(record, dict):
                raise DatasetError(f"Linha {line_number}: cada registro deve ser um objeto JSON.")
            text = record.get("text", "")
            file = record.get("file", "")
            expected = record.get("expected")
            if not isinstance(expected, dict) or not expected:
                raise DatasetError(f"Linha {line_number}: informe um objeto 'expected' não vazio.")
            if bool(text) == bool(file):
                raise DatasetError(
                    f"Linha {line_number}: informe exatamente um de 'text' ou 'file'."
                )
            if text and (
                not isinstance(text, str)
                or any(
                    key not in EVALUATED_FIELDS or not isinstance(value, str)
                    for key, value in expected.items()
                )
            ):
                raise DatasetError(
                    f"Linha {line_number}: casos de texto aceitam apenas os "
                    "campos clássicos suportados, com valores string."
                )
            requested = record.get("requested_columns") or []
            if not isinstance(requested, list) or not all(
                isinstance(column, str) for column in requested
            ):
                raise DatasetError(
                    f"Linha {line_number}: 'requested_columns' deve ser uma lista de strings."
                )
            cases.append(
                EvaluationCase(
                    text=text if isinstance(text, str) else "",
                    expected=expected,
                    file=file if isinstance(file, str) else "",
                    document_type=str(record.get("document_type") or "generico"),
                    extraction_mode=str(record.get("extraction_mode") or "standard"),
                    requested_columns=tuple(requested),
                    row_layout=str(record.get("row_layout") or "single"),
                )
            )

    if not cases:
        raise DatasetError("O conjunto de avaliação não contém registros.")
    return cases


def normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", str(value))
    ascii_text = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(ascii_text.split()).casefold()


def _money(value: str) -> Decimal | None:
    text = re.sub(r"(?i)r\$\s*", "", str(value)).strip()
    if not re.fullmatch(r"-?[\d.]+(?:,\d{1,2})?|-?\d+\.\d{1,2}", text):
        return None
    try:
        if "," in text:
            return Decimal(text.replace(".", "").replace(",", "."))
        return Decimal(text)
    except InvalidOperation:
        return None


def _date(value: str) -> str | None:
    text = str(value).strip()
    match = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", text)
    if match:
        return f"{match.group(3)}-{match.group(2)}-{match.group(1)}"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return text
    return None


def values_equal(predicted: str, expected: str) -> bool:
    if normalize(predicted) == normalize(expected):
        return True
    money_a, money_b = _money(predicted), _money(expected)
    if money_a is not None and money_b is not None:
        return money_a == money_b
    date_a, date_b = _date(predicted), _date(expected)
    if date_a and date_b:
        return date_a == date_b
    digits_a = re.sub(r"\D", "", str(predicted))
    digits_b = re.sub(r"\D", "", str(expected))
    if len(digits_b) in (11, 14) and digits_a == digits_b:
        return True
    return False


def _predicted_map(fields: list[dict]) -> dict[str, object]:
    predicted: dict[str, object] = {}
    for item in fields:
        predicted[str(item.get("key"))] = item.get("value")
        predicted[normalize(str(item.get("label") or ""))] = item.get("value")
    return predicted


def _score_case(
    case: EvaluationCase,
    fields: list[dict],
    counts: dict,
    type_counts: dict,
    totals: dict,
) -> None:
    predicted = _predicted_map(fields)
    for key, expected in case.expected.items():
        value = predicted.get(key, predicted.get(normalize(key), ""))
        if isinstance(expected, list):
            rows = value if isinstance(value, list) else []
            for row_index, expected_row in enumerate(expected):
                if not isinstance(expected_row, dict):
                    continue
                totals["table_rows_evaluated"] += 1
                type_counts[case.document_type]["table_rows_evaluated"] += 1
                predicted_row = rows[row_index] if row_index < len(rows) else {}
                row_correct = True
                for column, expected_cell in expected_row.items():
                    cell = ""
                    if isinstance(predicted_row, dict):
                        cell = predicted_row.get(
                            column,
                            next(
                                (
                                    item
                                    for name, item in predicted_row.items()
                                    if normalize(name) == normalize(column)
                                ),
                                "",
                            ),
                        )
                    totals["table_cells_evaluated"] += 1
                    type_counts[case.document_type]["table_cells_evaluated"] += 1
                    if values_equal(str(cell or ""), str(expected_cell)):
                        totals["table_cells_correct"] += 1
                        type_counts[case.document_type]["table_cells_correct"] += 1
                    else:
                        row_correct = False
                        if not str(cell or "").strip():
                            totals["missing_fields"] += 1
                        else:
                            totals["wrong_fields"] += 1
                if row_correct:
                    totals["table_rows_exact"] += 1
                    type_counts[case.document_type]["table_rows_exact"] += 1
            continue
        counts[key]["evaluated"] += 1
        type_counts[case.document_type]["evaluated"] += 1
        totals["fields_evaluated"] += 1
        if values_equal(str(value or ""), str(expected)):
            counts[key]["correct"] += 1
            type_counts[case.document_type]["correct"] += 1
            totals["correct_fields"] += 1
        elif not str(value or "").strip():
            totals["missing_fields"] += 1
        else:
            totals["wrong_fields"] += 1


def _text_to_pdf(text: str, directory: Path) -> Path:
    import pymupdf

    path = directory / "caso-avaliacao.pdf"
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_textbox(
            pymupdf.Rect(36, 36, page.rect.width - 36, page.rect.height - 36),
            text,
            fontsize=11,
        )
        path.write_bytes(document.tobytes())
    return path


def _run_case(
    case: EvaluationCase,
    engine: str,
    settings: LLMSettings | None,
    base_dir: Path,
) -> tuple[list[dict], str]:
    if case.text and engine == "classic":
        return extract_fields(case.text), "classic"
    with tempfile.TemporaryDirectory() as temp_dir:
        if case.text:
            file_path = _text_to_pdf(case.text, Path(temp_dir))
        else:
            file_path = (base_dir / case.file).resolve()
            if not file_path.is_file():
                raise DatasetError(f"Arquivo do caso não encontrado: {case.file}")
        content_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        if engine == "classic":
            fields, _method, _warning, _type = extract_local_fallback(
                file_path,
                case.document_type,
                case.extraction_mode,  # type: ignore[arg-type]
                list(case.requested_columns) or None,
                case.row_layout,  # type: ignore[arg-type]
            )
            return fields, "classic"
        if settings is None:
            raise DatasetError("Motor Gemini sem configuração.")
        fields, _method, _warning, _type = extract_document(
            file_path,
            content_type,
            settings,
            True,  # dataset anonimizado confirmado pelo operador
            case.document_type,
            case.extraction_mode,  # type: ignore[arg-type]
            list(case.requested_columns) or None,
            case.row_layout,  # type: ignore[arg-type]
        )
        return fields, "llm"


def evaluate(
    cases: list[EvaluationCase],
    engine: str = "classic",
    settings: LLMSettings | None = None,
    base_dir: Path | None = None,
) -> dict[str, object]:
    counts: dict[str, dict[str, int]] = defaultdict(lambda: {"evaluated": 0, "correct": 0})
    type_counts: dict[str, dict[str, int]] = defaultdict(
        lambda: {
            "evaluated": 0,
            "correct": 0,
            "table_cells_evaluated": 0,
            "table_cells_correct": 0,
            "table_rows_evaluated": 0,
            "table_rows_exact": 0,
        }
    )
    totals = {
        "fields_evaluated": 0,
        "correct_fields": 0,
        "missing_fields": 0,
        "wrong_fields": 0,
        "table_cells_evaluated": 0,
        "table_cells_correct": 0,
        "table_rows_evaluated": 0,
        "table_rows_exact": 0,
        "failed_cases": 0,
    }
    for case in cases:
        try:
            fields, _source = _run_case(case, engine, settings, base_dir or Path.cwd())
        except DatasetError:
            raise
        except (ExtractionFailure, OSError, ValueError):
            totals["failed_cases"] += 1
            fields = []
        _score_case(case, fields, counts, type_counts, totals)

    def rate(correct: int, evaluated: int) -> float | None:
        return round(correct / evaluated, 4) if evaluated else None

    return {
        "engine": engine,
        "samples": len(cases),
        **totals,
        "accuracy": rate(totals["correct_fields"], totals["fields_evaluated"]),
        "table_cell_accuracy": rate(totals["table_cells_correct"], totals["table_cells_evaluated"]),
        "table_row_exact_rate": rate(totals["table_rows_exact"], totals["table_rows_evaluated"]),
        "by_field": {
            key: {**item, "accuracy": rate(item["correct"], item["evaluated"])}
            for key, item in sorted(counts.items())
        },
        "by_document_type": {
            key: {
                **item,
                "accuracy": rate(item["correct"], item["evaluated"]),
                "table_cell_accuracy": rate(
                    item["table_cells_correct"], item["table_cells_evaluated"]
                ),
            }
            for key, item in sorted(type_counts.items())
        },
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=("Avalia a extração (clássica e/ou Gemini) em um conjunto JSONL anonimizado.")
    )
    parser.add_argument(
        "dataset",
        type=Path,
        help="Arquivo JSONL local com casos e campos esperados anonimizados.",
    )
    parser.add_argument(
        "--engine",
        choices=("classic", "gemini", "both"),
        default="classic",
        help="Motor avaliado (padrão: classic). 'both' compara os dois.",
    )
    parser.add_argument(
        "--confirm-anonymized",
        action="store_true",
        required=True,
        help="Confirma que o conjunto foi anonimizado antes da avaliação.",
    )
    return parser


def main(
    argv: list[str] | None = None,
    stdout: TextIO = sys.stdout,
    stderr: TextIO = sys.stderr,
) -> int:
    args = build_parser().parse_args(argv)
    try:
        cases = load_dataset(args.dataset)
        base_dir = args.dataset.resolve().parent
        if args.engine == "classic":
            results: dict[str, object] = evaluate(cases, "classic", base_dir=base_dir)
        else:
            settings = LLMSettings.from_environment()
            if settings.provider != "gemini" or not settings.api_key:
                raise DatasetError(
                    "Motor Gemini exige SEDA_LLM_PROVIDER=gemini e "
                    "GEMINI_API_KEY configurada no ambiente (não passe a "
                    "chave pela linha de comando)."
                )
            if args.engine == "gemini":
                results = evaluate(cases, "gemini", settings=settings, base_dir=base_dir)
            else:
                results = {
                    "classic": evaluate(cases, "classic", base_dir=base_dir),
                    "gemini": evaluate(cases, "gemini", settings=settings, base_dir=base_dir),
                }
    except DatasetError as exc:
        print(f"Erro: {exc}", file=stderr)
        return 2
    print(json.dumps(results, ensure_ascii=False, indent=2), file=stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
