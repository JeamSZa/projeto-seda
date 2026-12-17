import json
import tempfile
import unittest
from pathlib import Path

from backend.evaluate_extraction import DatasetError, evaluate, load_dataset


class ExtractionEvaluationTests(unittest.TestCase):
    def test_evaluate_reports_aggregate_metrics_without_values(self) -> None:
        case = {
            "text": "Nome: CLIENTE TESTE\nValor total: R$ 1.234,56",
            "expected": {
                "cliente": "cliente teste",
                "valor_total": "1234.56",
            },
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            dataset_path = Path(temp_dir) / "evaluation.jsonl"
            dataset_path.write_text(json.dumps(case), encoding="utf-8")
            results = evaluate(load_dataset(dataset_path))

        self.assertEqual(results["samples"], 1)
        self.assertEqual(results["fields_evaluated"], 2)
        self.assertEqual(results["correct_fields"], 2)
        self.assertEqual(results["accuracy"], 1.0)
        self.assertNotIn("CLIENTE TESTE", json.dumps(results))

    def test_dataset_rejects_fields_outside_supported_extractor(self) -> None:
        case = {"text": "Texto sintético", "expected": {"cpf": "000"}}
        with tempfile.TemporaryDirectory() as temp_dir:
            dataset_path = Path(temp_dir) / "evaluation.jsonl"
            dataset_path.write_text(json.dumps(case), encoding="utf-8")
            with self.assertRaises(DatasetError):
                load_dataset(dataset_path)


class GeminiEvaluationTests(unittest.TestCase):
    def test_table_metrics_and_money_normalization(self) -> None:
        from unittest.mock import patch

        from backend.evaluate_extraction import EvaluationCase, evaluate

        case = EvaluationCase(
            file="extrato.pdf",
            document_type="extrato_bancario",
            extraction_mode="custom",
            requested_columns=("Data", "Valor"),
            row_layout="multiple",
            expected={
                "table_rows": [
                    {"Data": "01/01/2026", "Valor": "R$ 100,00"},
                    {"Data": "02/01/2026", "Valor": "-35,00"},
                ]
            },
        )
        fields = [
            {
                "key": "table_rows",
                "label": "Linhas extraídas",
                "value": [
                    {"Data": "2026-01-01", "Valor": "100.00"},
                    {"Data": "02/01/2026", "Valor": ""},
                ],
            }
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "extrato.pdf").write_bytes(b"%PDF-fake")
            with patch(
                "backend.evaluate_extraction.extract_local_fallback",
                return_value=(fields, "classic", None, "generico"),
            ):
                results = evaluate([case], base_dir=Path(temp_dir))
        self.assertEqual(results["table_cells_evaluated"], 4)
        self.assertEqual(results["table_cells_correct"], 3)
        self.assertEqual(results["table_rows_exact"], 1)
        self.assertEqual(results["missing_fields"], 1)
        self.assertEqual(
            results["by_document_type"]["extrato_bancario"]["table_cell_accuracy"],
            0.75,
        )

    def test_gemini_engine_scores_text_case(self) -> None:
        from unittest.mock import Mock, patch

        from backend.evaluate_extraction import EvaluationCase, evaluate
        from backend.extraction.llm import LLMSettings
        from backend.extraction.schemas import DocumentExtraction, ExtractedValue

        def value(text):
            return ExtractedValue(value=text, confidence=0.9, source_snippet=text)

        provider = Mock()
        provider.extract.return_value = DocumentExtraction(
            cliente=value("CLIENTE TESTE"),
            documento=value(""),
            periodo=value(""),
            valor_total=value("1.234,56"),
            instituicao=value(""),
            observacoes=value(""),
        )
        settings = LLMSettings(
            provider="gemini",
            api_key="chave-falsa",
            model="modelo",
            data_tier="free",
            timeout_seconds=5,
        )
        case = EvaluationCase(
            text="Nome: CLIENTE TESTE\nValor total: R$ 1.234,56",
            expected={"cliente": "cliente teste", "valor_total": "1234.56"},
        )
        with patch("backend.extraction.llm.create_provider", return_value=provider):
            results = evaluate([case], engine="gemini", settings=settings)
        self.assertEqual(results["engine"], "gemini")
        self.assertEqual(results["accuracy"], 1.0)
        provider.extract.assert_called_once()
