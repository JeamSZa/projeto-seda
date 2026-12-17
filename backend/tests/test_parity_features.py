"""Testes das funcionalidades de extração em lote: várias linhas por arquivo,
modelos de colunas, padronização, Word, PDF com senha, WebP e localização."""

import os

os.environ["SEDA_JWT_SECRET"] = "test-only-signing-secret-that-is-not-used-outside-tests"

import io
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

import pymupdf
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from backend import config, database, main, standardize
from backend.extraction import gemini, llm
from backend.extraction.llm import LLMSettings
from backend.extraction.locate import (
    Word,
    find_sequence,
    locate_text,
    merge_by_line,
    tokenize,
)
from backend.extraction.schemas import TableCell, TableExtraction, TableRow
from auth_helpers import create_test_user, set_client_user


def table_extraction() -> TableExtraction:
    def row(item: str, qty: str, price: str, confidence: float) -> TableRow:
        return TableRow(
            cells=[
                TableCell(label="Item", value=item),
                TableCell(label="Total (Qtd × Preço)", value=price),
                TableCell(label="Qtd", value=qty),
            ],
            confidence=confidence,
            source_snippet=f"{item} {qty}",
        )

    return TableExtraction(
        rows=[
            row("Caneta", "2", "5,00", 0.9),
            row("Caderno", "1", "12,50", 0.7),
            TableRow(
                cells=[TableCell(label="Item", value=None)], confidence=0.1, source_snippet=""
            ),
        ]
    )


class ApiTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.upload_dir = root / "uploads"
        self.upload_dir.mkdir()
        for target, value in (
            ("DATABASE_PATH", root / "test.db"),
            ("UPLOAD_DIR", self.upload_dir),
        ):
            patcher = patch.object(config, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.temp_dir.cleanup)
        database.init_db()
        self.client = TestClient(main.app)
        self.test_user = create_test_user("admin")
        set_client_user(self.client, self.test_user)
        self.addCleanup(self.client.close)

    @staticmethod
    def pdf(text: str = "Nome: CLIENTE TESTE", password: str | None = None) -> bytes:
        with pymupdf.open() as document:
            document.new_page().insert_text((72, 72), text)
            if password:
                return document.tobytes(
                    encryption=pymupdf.PDF_ENCRYPT_AES_256,
                    user_pw=password,
                    owner_pw=password,
                )
            return document.tobytes()

    def upload(self, name="doc.pdf", content=None, ctype="application/pdf", **data):
        return self.client.post(
            "/documents",
            data=data,
            files={"file": (name, content if content is not None else self.pdf(), ctype)},
        )

    def insert_document(self, doc_id, name, fields, mode="custom", layout="single"):
        with database.connect_db() as conn:
            conn.execute(
                """INSERT INTO documents (id, filename, status, uploaded_at, fields_json,
                   extraction_mode, row_layout) VALUES (?, ?, 'approved', ?, ?, ?, ?)""",
                (
                    doc_id,
                    name,
                    f"2026-12-0{len(doc_id)}T10:00:00",
                    json.dumps(fields),
                    mode,
                    layout,
                ),
            )


class StandardizeTests(unittest.TestCase):
    def test_money_requires_symbol_or_decimal_comma(self) -> None:
        self.assertEqual(standardize.parse_money("R$ 1.234,56"), 1234.56)
        self.assertEqual(standardize.parse_money("12,5"), 12.5)
        self.assertEqual(standardize.parse_money("-45,00"), -45.0)
        self.assertEqual(standardize.parse_money("(100,00)"), -100.0)
        self.assertEqual(standardize.parse_money("1.234,56 D"), -1234.56)
        self.assertEqual(standardize.parse_money("1.234,56 C"), 1234.56)
        for text in ("12345678901", "000123", "1.234", "10%", "Total", "123.456.789-09"):
            self.assertIsNone(standardize.parse_money(text), text)

    def test_dates_are_day_first_and_validated(self) -> None:
        self.assertEqual(standardize.parse_date("05/12/2026"), date(2026, 12, 5))
        self.assertEqual(standardize.parse_date("5-1-26"), date(2026, 1, 5))
        self.assertEqual(standardize.parse_date("2026-12-05"), date(2026, 12, 5))
        self.assertIsNone(standardize.parse_date("31/02/2026"))
        self.assertIsNone(standardize.parse_date("de 01/01/2026 a 31/01/2026"))

    def test_standardize_keeps_unrecognized_values(self) -> None:
        self.assertEqual(standardize.standardize_value("123.456.789-09"), "123.456.789-09")
        self.assertEqual(standardize.standardize_value(""), "")
        self.assertEqual(standardize.standardize_value("R$ 10,00"), 10.0)
        self.assertEqual(standardize.display_text(1234.5), "1.234,50")
        self.assertEqual(standardize.display_text(date(2026, 1, 2)), "02/01/2026")
        self.assertEqual(standardize.csv_text(1234.5), "1234,50")


class TableExtractionTests(unittest.TestCase):
    def test_custom_columns_keep_requested_order_and_drop_empty_rows(self) -> None:
        fields, warning = llm._table_fields(
            table_extraction(), ["Item", "Qtd", "Total (Qtd × Preço)"]
        )
        self.assertIsNone(warning)
        self.assertEqual(len(fields), 1)
        self.assertEqual(fields[0]["key"], "table_rows")
        self.assertEqual(
            fields[0]["value"],
            [
                {"Item": "Caneta", "Qtd": "2", "Total (Qtd × Preço)": "5,00"},
                {"Item": "Caderno", "Qtd": "1", "Total (Qtd × Preço)": "12,50"},
            ],
        )
        # Confiança do campo é a da pior linha, não a média (0,9 e 0,7).
        self.assertEqual(fields[0]["confidence"], 0.7)
        self.assertEqual(
            fields[0]["row_meta"],
            [
                {"confidence": 0.9, "source_snippet": "Caneta 2"},
                {"confidence": 0.7, "source_snippet": "Caderno 1"},
            ],
        )

    def test_auto_columns_are_the_union_in_first_seen_order(self) -> None:
        fields, _ = llm._table_fields(table_extraction(), None)
        self.assertEqual(list(fields[0]["value"][0]), ["Item", "Total (Qtd × Preço)", "Qtd"])

    def test_no_rows_returns_warning(self) -> None:
        fields, warning = llm._table_fields(TableExtraction(rows=[]), ["A"])
        self.assertEqual(fields[0]["value"], [])
        self.assertNotIn("confidence", fields[0])
        self.assertIn("Nenhuma linha", warning)

    @patch("backend.extraction.llm.create_provider")
    def test_extract_document_multiple_uses_table_provider(self, create_provider: Mock) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "a.pdf"
            path.write_bytes(b"pdf")
            provider = Mock()
            provider.extract_table.return_value = table_extraction()
            create_provider.return_value = provider
            settings = LLMSettings("gemini", "k", "m", "paid", 5)
            fields, method, warning, doc_type = llm.extract_document(
                path,
                "application/pdf",
                settings,
                True,
                extraction_mode="custom",
                requested_columns=["Item", "Qtd"],
                row_layout="multiple",
            )
        self.assertEqual(method, "llm")
        self.assertEqual(doc_type, "generico")
        self.assertEqual(len(fields[0]["value"]), 2)
        provider.extract_table.assert_called_once()
        provider.extract_columns.assert_not_called()

    def test_multiple_rows_reject_standard_mode(self) -> None:
        with self.assertRaises(ValueError):
            llm.extract_document(
                Path("x.pdf"),
                "application/pdf",
                LLMSettings("classic", "", "m", "free", 5),
                False,
                row_layout="multiple",
            )

    @patch("backend.extraction.gemini.genai.Client")
    def test_gemini_table_prompt_and_calculation_rule(self, create_client: Mock) -> None:
        client = Mock()
        client.interactions.create.return_value.output_text = table_extraction().model_dump_json()
        create_client.return_value = client
        provider = gemini.GeminiProvider(api_key="k", model="m", timeout_seconds=2)
        result = provider.extract_table(
            file_bytes=b"pdf",
            mime_type="application/pdf",
            requested_columns=["Item", "Total (Qtd × Preço)"],
        )
        self.assertEqual(len(result.rows), 3)
        request = client.interactions.create.call_args.kwargs
        self.assertEqual(
            request["response_format"]["schema"],
            gemini._simplify_schema_for_gemini(TableExtraction.model_json_schema()),
        )
        prompt = request["input"][1]["text"]
        self.assertIn("UMA LINHA", prompt)
        self.assertIn("Total (Qtd × Preço)", prompt)
        self.assertIn("calcule ou deduza", prompt)

    @patch("backend.extraction.gemini.genai.Client")
    def test_single_row_prompt_also_supports_calculated_columns(self, create_client: Mock) -> None:
        client = Mock()
        from backend.extraction.schemas import DynamicExtraction, ExtractedColumn, ExtractedValue

        client.interactions.create.return_value.output_text = DynamicExtraction(
            fields=[
                ExtractedColumn(
                    label="Total (A + B)",
                    value=ExtractedValue(value="3", confidence=0.8, source_snippet="1 2"),
                )
            ]
        ).model_dump_json()
        create_client.return_value = client
        provider = gemini.GeminiProvider(api_key="k", model="m", timeout_seconds=2)
        provider.extract_columns(
            file_bytes=b"x", mime_type="application/pdf", requested_columns=["Total (A + B)"]
        )
        self.assertIn(
            "nunca calcule", client.interactions.create.call_args.kwargs["input"][1]["text"]
        )


class UploadFeatureTests(ApiTestCase):
    def test_multiple_rows_requires_columns_mode(self) -> None:
        response = self.upload(row_layout="multiple")
        self.assertEqual(response.status_code, 422)
        self.assertIn("várias linhas", response.json()["detail"])

    def test_multiple_rows_upload_persists_layout(self) -> None:
        settings = LLMSettings("gemini", "k", "m", "paid", 5)
        fields = [{"key": "table_rows", "label": "Linhas extraídas", "value": [{"A": "1"}]}]
        with (
            patch.object(config, "LLM_SETTINGS", settings),
            patch("backend.routes.documents.extract_document") as extract,
        ):
            extract.return_value = (fields, "llm", None, "generico")
            response = self.upload(
                extraction_mode="custom", requested_columns='["A"]', row_layout="multiple"
            )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["row_layout"], "multiple")
        self.assertEqual(extract.call_args.kwargs["row_layout"], "multiple")
        listed = self.client.get("/documents").json()
        self.assertEqual(listed[0]["row_layout"], "multiple")

    def test_webp_images_are_accepted(self) -> None:
        buffer = io.BytesIO()
        Image.new("RGB", (20, 20), "white").save(buffer, format="WEBP")
        with patch("backend.routes.documents.extract_document") as extract:
            extract.return_value = ([], "classic", None, "generico")
            response = self.upload("foto.webp", buffer.getvalue(), "image/webp")
        self.assertEqual(response.status_code, 201)

    def test_password_protected_pdf_flow(self) -> None:
        protected = self.pdf("Valor total: 10,00", password="segredo")
        with patch("backend.routes.documents.extract_document") as extract:
            extract.return_value = ([], "classic", None, "generico")
            missing = self.upload(content=protected)
            wrong = self.upload(content=protected, pdf_password="errada")
            right = self.upload(content=protected, pdf_password="segredo")
        self.assertEqual(missing.status_code, 422)
        self.assertIn("protegido por senha", missing.json()["detail"])
        self.assertEqual(wrong.status_code, 422)
        self.assertIn("incorreta", wrong.json()["detail"])
        self.assertEqual(right.status_code, 201)
        stored = next(self.upload_dir.iterdir())
        with pymupdf.open(stored) as document:  # cópia sem senha
            self.assertFalse(document.needs_pass)
            self.assertIn("Valor total", document[0].get_text())
        self.assertEqual(len(list(self.upload_dir.iterdir())), 1)  # falhas não deixam arquivo


class TemplateTests(ApiTestCase):
    def test_template_crud_and_upsert(self) -> None:
        created = self.client.post(
            "/templates",
            json={"name": "Nota fiscal", "columns": ["Item", "Valor"], "row_layout": "multiple"},
        )
        self.assertEqual(created.status_code, 200)
        template = created.json()
        self.assertEqual(template["columns"], ["Item", "Valor"])
        again = self.client.post("/templates", json={"name": "nota FISCAL", "columns": ["Data"]})
        self.assertEqual(again.json()["id"], template["id"])
        listed = self.client.get("/templates").json()
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["columns"], ["Data"])
        self.assertEqual(listed[0]["row_layout"], "single")
        self.assertEqual(self.client.delete(f"/templates/{template['id']}").status_code, 200)
        self.assertEqual(self.client.delete(f"/templates/{template['id']}").status_code, 404)

    def test_template_validates_columns(self) -> None:
        duplicated = self.client.post("/templates", json={"name": "x", "columns": ["A", "a"]})
        self.assertEqual(duplicated.status_code, 422)
        empty = self.client.post("/templates", json={"name": "x", "columns": []})
        self.assertEqual(empty.status_code, 422)
        blank_name = self.client.post("/templates", json={"name": "   ", "columns": ["A"]})
        self.assertEqual(blank_name.status_code, 422)


class ExportFeatureTests(ApiTestCase):
    def setUp(self) -> None:
        super().setUp()
        rows_field = [
            {
                "key": "table_rows",
                "label": "Linhas extraídas",
                "value": [
                    {"Data": "05/12/2026", "Valor": "R$ 1.234,56", "CPF": "123.456.789-09"},
                    {"Data": "06/12/2026", "Valor": "=SOMA(A1)", "CPF": "000.000.000-00"},
                ],
            }
        ]
        single = [
            {"key": "column_1", "label": "Data", "value": "01/12/2026"},
            {"key": "column_2", "label": "Valor", "value": "10,00"},
        ]
        self.insert_document("aaaa", "extrato.pdf", rows_field, layout="multiple")
        self.insert_document("bbb", "recibo.pdf", single)

    def test_multiple_rows_expand_with_source_file_and_union_columns(self) -> None:
        response = self.client.get("/export?format=json")
        data = response.json()
        self.assertEqual(len(data), 3)
        self.assertEqual({row["Arquivo"] for row in data}, {"extrato.pdf", "recibo.pdf"})
        self.assertEqual(list(data[0]), ["Arquivo", "Data", "Valor", "CPF"])
        recibo = next(row for row in data if row["Arquivo"] == "recibo.pdf")
        self.assertEqual(recibo["CPF"], "")

    def test_normalize_converts_dates_and_amounts_but_not_ids(self) -> None:
        data = self.client.get("/export?format=json&normalize=true").json()
        extrato = [row for row in data if row["Arquivo"] == "extrato.pdf"]
        values = {row["Data"]: row for row in extrato}
        self.assertEqual(values["2026-12-05"]["Valor"], 1234.56)
        self.assertEqual(values["2026-12-05"]["CPF"], "123.456.789-09")
        self.assertEqual(values["2026-12-06"]["Valor"], "=SOMA(A1)")
        csv_text = self.client.get("/export?format=csv&normalize=true").content.decode("utf-8-sig")
        self.assertIn("1234,56", csv_text)
        self.assertIn("2026-12-05", csv_text)
        self.assertIn("'=SOMA(A1)", csv_text)

    def test_without_normalize_values_are_kept_as_extracted(self) -> None:
        data = self.client.get("/export?format=json").json()
        self.assertIn("R$ 1.234,56", [row["Valor"] for row in data])

    def test_xlsx_normalize_writes_native_numbers_and_dates(self) -> None:
        from openpyxl import load_workbook

        content = self.client.get("/export?normalize=true").content
        sheet = load_workbook(io.BytesIO(content)).active
        rows = list(sheet.iter_rows(values_only=True))
        extrato = [r for r in rows[1:] if r[0] == "extrato.pdf"]
        self.assertTrue(any(r[2] == 1234.56 for r in extrato))
        self.assertTrue(any(hasattr(r[1], "year") for r in extrato))

    def test_docx_export_contains_table(self) -> None:
        from docx import Document

        response = self.client.get("/export?format=docx&normalize=true")
        self.assertEqual(response.status_code, 200)
        self.assertIn("wordprocessingml", response.headers["content-type"])
        document = Document(io.BytesIO(response.content))
        table = document.tables[0]
        self.assertEqual([c.text for c in table.rows[0].cells], ["Arquivo", "Data", "Valor", "CPF"])
        self.assertEqual(len(table.rows), 4)
        self.assertTrue(any("1.234,56" in cell.text for row in table.rows for cell in row.cells))

    def test_individual_export_of_multi_row_document_has_a_table_sheet(self) -> None:
        from openpyxl import load_workbook

        response = self.client.get("/documents/aaaa/export")
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(io.BytesIO(response.content))
        self.assertEqual(workbook.sheetnames, ["Linhas extraídas"])
        rows = list(workbook.active.iter_rows(values_only=True))
        self.assertEqual(rows[0], ("Data", "Valor", "CPF"))
        self.assertEqual(len(rows), 3)

    def test_empty_multi_row_document_stays_visible(self) -> None:
        self.insert_document(
            "cccc",
            "vazio.pdf",
            [{"key": "table_rows", "label": "Linhas extraídas", "value": []}],
            layout="multiple",
        )
        data = self.client.get("/export?format=json").json()
        self.assertIn("vazio.pdf", [row["Arquivo"] for row in data])

    def test_multiple_rows_cannot_mix_with_standard_types(self) -> None:
        self.insert_document(
            "dddd",
            "padrao.pdf",
            [{"key": "cliente", "label": "Nome", "value": "X"}],
            mode="standard",
        )
        response = self.client.get("/export")
        self.assertEqual(response.status_code, 422)
        self.assertIn("separadamente", response.json()["detail"])

    def test_docx_not_available_for_standard_documents(self) -> None:
        with database.connect_db() as conn:
            conn.execute("DELETE FROM documents")
        self.insert_document(
            "eeee",
            "padrao.pdf",
            [{"key": "cliente", "label": "Nome", "value": "X"}],
            mode="standard",
        )
        self.assertEqual(self.client.get("/export?format=docx").status_code, 422)


class LocateTests(ApiTestCase):
    def test_token_matching_helpers(self) -> None:
        self.assertEqual(tokenize("R$ 1.234,56  Pagamento"), ["r", "123456", "pagamento"])
        words = [
            Word("Total:", 0, 0, 0.1, 0.02),
            Word("R$", 0.12, 0, 0.15, 0.02),
            Word("1.234,56", 0.16, 0, 0.3, 0.02),
            Word("Outro", 0, 0.1, 0.1, 0.12),
        ]
        match = find_sequence(words, tokenize("total r$ 1.234,56"))
        self.assertEqual(len(match), 3)
        rects = merge_by_line(match)
        self.assertEqual(len(rects), 1)
        self.assertAlmostEqual(rects[0]["w"], 0.3, places=3)
        partial = find_sequence(words, tokenize("total r$ 999"))
        self.assertTrue(partial)  # janela menor ainda acha "total r$"
        self.assertEqual(find_sequence(words, tokenize("inexistente")), [])

    def test_locate_in_pdf_text_layer_and_page_image(self) -> None:
        with patch("backend.routes.documents.extract_document") as extract:
            extract.return_value = ([], "classic", None, "generico")
            doc_id = self.upload(content=self.pdf("Fornecedor ACME Ltda valor 1.250,00")).json()[
                "id"
            ]
        result = self.client.get(f"/documents/{doc_id}/locate", params={"text": "ACME Ltda"}).json()
        self.assertTrue(result["found"])
        self.assertEqual(result["page"], 1)
        self.assertEqual(result["method"], "text-layer")
        rect = result["rects"][0]
        self.assertTrue(0 <= rect["x"] < 1 and 0 < rect["w"] < 1 and 0 < rect["h"] < 0.1)
        missing = self.client.get(
            f"/documents/{doc_id}/locate", params={"text": "nada disso aparece"}
        ).json()
        self.assertFalse(missing["found"])
        image = self.client.get(f"/documents/{doc_id}/pages/1/image")
        self.assertEqual(image.status_code, 200)
        self.assertEqual(image.headers["content-type"], "image/png")
        self.assertTrue(image.content.startswith(b"\x89PNG"))
        self.assertEqual(self.client.get(f"/documents/{doc_id}/pages/2/image").status_code, 404)
        self.assertEqual(
            self.client.get("/documents/naoexiste/locate", params={"text": "x"}).status_code, 404
        )

    def test_locate_in_image_uses_ocr(self) -> None:
        image = Image.new("RGB", (900, 200), "white")
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        with patch("backend.routes.documents.extract_document") as extract:
            extract.return_value = ([], "classic", None, "generico")
            doc_id = self.upload("nota.png", buffer.getvalue(), "image/png").json()["id"]
        with patch(
            "backend.extraction.locate.ocr_words",
            return_value=[
                Word("TOTAL", 0.05, 0.3, 0.3, 0.6),
                Word("1250", 0.32, 0.3, 0.5, 0.6),
            ],
        ):
            result = self.client.get(
                f"/documents/{doc_id}/locate",
                params={"text": "TOTAL 1250"},
            ).json()
        self.assertTrue(result["found"], result)
        self.assertEqual(result["method"], "ocr")
        self.assertEqual(len(result["rects"]), 1)
        self.assertAlmostEqual(result["rects"][0]["x"], 0.05)
        self.assertAlmostEqual(result["rects"][0]["w"], 0.45)

    def test_locate_scanned_pdf_falls_back_to_ocr(self) -> None:
        image = Image.new("RGB", (1200, 400), "white")
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        with pymupdf.open() as document:
            page = document.new_page(width=600, height=200)
            page.insert_image(page.rect, stream=buffer.getvalue())
            path = Path(self.temp_dir.name) / "scan.pdf"
            document.save(path)
        with patch(
            "backend.extraction.locate.ocr_words",
            return_value=[
                Word("RECIBO", 0.1, 0.3, 0.45, 0.5),
                Word("777", 0.48, 0.3, 0.65, 0.5),
            ],
        ):
            result = locate_text(path, "RECIBO 777")
        self.assertTrue(result["found"], result)
        self.assertEqual(result["method"], "ocr")


@unittest.skipUnless(config.tesseract_available(), "Tesseract não instalado")
class TesseractIntegrationTests(ApiTestCase):
    def test_real_ocr_locates_image_text(self) -> None:
        image = Image.new("RGB", (900, 200), "white")
        ImageDraw.Draw(image).text(
            (30, 60),
            "TOTAL 1250 PAGO",
            fill="black",
            font=ImageFont.load_default(size=48),
        )
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        with patch("backend.routes.documents.extract_document") as extract:
            extract.return_value = ([], "classic", None, "generico")
            doc_id = self.upload("nota.png", buffer.getvalue(), "image/png").json()["id"]
        result = self.client.get(
            f"/documents/{doc_id}/locate",
            params={"text": "TOTAL 1250"},
        ).json()
        self.assertTrue(result["found"], result)
        self.assertEqual(result["method"], "ocr")

    def test_real_ocr_locates_scanned_pdf_text(self) -> None:
        image = Image.new("RGB", (1200, 400), "white")
        ImageDraw.Draw(image).text(
            (40, 120),
            "RECIBO 777",
            fill="black",
            font=ImageFont.load_default(size=70),
        )
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        with pymupdf.open() as document:
            page = document.new_page(width=600, height=200)
            page.insert_image(page.rect, stream=buffer.getvalue())
            path = Path(self.temp_dir.name) / "scan.pdf"
            document.save(path)
        result = locate_text(path, "RECIBO 777")
        self.assertTrue(result["found"], result)
        self.assertEqual(result["method"], "ocr")


if __name__ == "__main__":
    unittest.main()
