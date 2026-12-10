import argparse
import json
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from .extraction.classic import extract_fields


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
    text: str
    expected: dict[str, str]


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
                raise DatasetError(
                    f"Linha {line_number}: JSON inválido ({exc.msg})."
                ) from exc
            if not isinstance(record, dict):
                raise DatasetError(
                    f"Linha {line_number}: cada registro deve ser um objeto JSON."
                )
            text = record.get("text")
            expected = record.get("expected")
            if not isinstance(text, str) or not isinstance(expected, dict):
                raise DatasetError(
                    f"Linha {line_number}: informe 'text' e um objeto 'expected'."
                )
            if not expected or any(
                key not in EVALUATED_FIELDS or not isinstance(value, str)
                for key, value in expected.items()
            ):
                raise DatasetError(
                    f"Linha {line_number}: 'expected' deve conter campos "
                    "suportados e valores string."
                )
            cases.append(EvaluationCase(text=text, expected=expected))

    if not cases:
        raise DatasetError("O conjunto de avaliação não contém registros.")
    return cases


def normalize(value: str) -> str:
    return " ".join(value.split()).casefold()


def evaluate(cases: list[EvaluationCase]) -> dict[str, object]:
    counts: dict[str, dict[str, int]] = defaultdict(
        lambda: {"evaluated": 0, "correct": 0}
    )
    for case in cases:
        predicted = {
            field["key"]: field["value"]
            for field in extract_fields(case.text)
        }
        for key, expected in case.expected.items():
            counts[key]["evaluated"] += 1
            if normalize(predicted.get(key, "")) == normalize(expected):
                counts[key]["correct"] += 1

    field_results = {
        key: {
            **field_counts,
            "accuracy": round(
                field_counts["correct"] / field_counts["evaluated"],
                4,
            ),
        }
        for key, field_counts in sorted(counts.items())
    }
    evaluated = sum(item["evaluated"] for item in counts.values())
    correct = sum(item["correct"] for item in counts.values())
    return {
        "samples": len(cases),
        "fields_evaluated": evaluated,
        "correct_fields": correct,
        "accuracy": round(correct / evaluated, 4),
        "by_field": field_results,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Avalia a extração clássica local em um conjunto JSONL anonimizado."
        )
    )
    parser.add_argument(
        "dataset",
        type=Path,
        help="Arquivo JSONL local com texto e campos esperados anonimizados.",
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
        results = evaluate(load_dataset(args.dataset))
    except DatasetError as exc:
        print(f"Erro: {exc}", file=stderr)
        return 2
    print(json.dumps(results, ensure_ascii=False, indent=2), file=stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
