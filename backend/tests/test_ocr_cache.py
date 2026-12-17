import os

os.environ["SEDA_JWT_SECRET"] = "test-only-signing-secret-that-is-not-used-outside-tests"

import unittest
from unittest.mock import patch

from PIL import Image

from backend.extraction import ocr


class OcrCacheTests(unittest.TestCase):
    def setUp(self) -> None:
        ocr.clear_ocr_cache()
        self.addCleanup(ocr.clear_ocr_cache)
        self.image = Image.new("RGB", (40, 20), "white")

    def test_text_is_cached_for_same_image(self) -> None:
        with (
            patch.object(ocr.pytesseract, "get_languages", return_value=["por", "eng"]),
            patch.object(
                ocr.pytesseract, "image_to_string", return_value="RECIBO 777"
            ) as image_to_string,
        ):
            self.assertEqual(ocr.ocr_text(self.image), "RECIBO 777")
            self.assertEqual(ocr.ocr_text(self.image.copy()), "RECIBO 777")
        image_to_string.assert_called_once()
        self.assertEqual(image_to_string.call_args.kwargs["lang"], "por+eng")

    def test_data_is_cached_and_copied(self) -> None:
        payload = {"text": ["RECIBO"], "conf": [90]}
        with (
            patch.object(ocr.pytesseract, "get_languages", return_value=["por"]),
            patch.object(ocr.pytesseract, "image_to_data", return_value=payload) as image_to_data,
        ):
            first = ocr.ocr_data(self.image)
            first["text"].append("MUTADO")
            second = ocr.ocr_data(self.image)
        image_to_data.assert_called_once()
        self.assertEqual(second["text"], ["RECIBO"])

    def test_different_image_and_expired_entry_rerun_ocr(self) -> None:
        other = Image.new("RGB", (40, 20), "black")
        clock = [1000.0]
        with (
            patch.object(ocr, "_now", side_effect=lambda: clock[0]),
            patch.object(ocr.pytesseract, "get_languages", return_value=["eng"]),
            patch.object(
                ocr.pytesseract, "image_to_string", side_effect=["a", "b", "c"]
            ) as image_to_string,
        ):
            self.assertEqual(ocr.ocr_text(self.image), "a")
            self.assertEqual(ocr.ocr_text(other), "b")
            clock[0] += ocr.OCR_CACHE_TTL_SECONDS + 1
            self.assertEqual(ocr.ocr_text(self.image), "c")
        self.assertEqual(image_to_string.call_count, 3)

    def test_errors_are_not_cached(self) -> None:
        error = ocr.pytesseract.TesseractError(1, "falhou")
        with (
            patch.object(ocr.pytesseract, "get_languages", return_value=["por"]),
            patch.object(
                ocr.pytesseract,
                "image_to_string",
                side_effect=[error, "ok"],
            ) as image_to_string,
        ):
            with self.assertRaises(ocr.pytesseract.TesseractError):
                ocr.ocr_text(self.image)
            self.assertEqual(ocr.ocr_text(self.image), "ok")
        self.assertEqual(image_to_string.call_count, 2)


if __name__ == "__main__":
    unittest.main()
