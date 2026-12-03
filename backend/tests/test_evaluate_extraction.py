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
