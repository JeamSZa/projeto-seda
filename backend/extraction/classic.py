import logging
import re
from pathlib import Path

import pymupdf
import pytesseract
from PIL import Image, ImageOps

from .ocr import ocr_text


logger = logging.getLogger("seda")
MAX_OCR_SIDE = 2400


def _prepare_image(image: Image.Image) -> Image.Image:
    prepared = ImageOps.exif_transpose(image).convert("RGB")
    if max(prepared.size) > MAX_OCR_SIDE:
        prepared.thumbnail((MAX_OCR_SIDE, MAX_OCR_SIDE))
    return prepared


OCR_ERROR_MESSAGE = (
    "O OCR não pôde ser concluído. Consulte o log da API para identificar se o "
    "problema é o executável, o idioma português ou o arquivo; os campos podem "
    "ser preenchidos manualmente."
)


def extract_text_from_file(file_path: Path) -> tuple[str, bool]:
    ocr_failed = False
    if file_path.suffix.lower() == ".pdf":
        text_parts = []
        with pymupdf.open(file_path) as document:
            for page in document:
                page_text = page.get_text().strip()
                if page_text:
                    text_parts.append(page_text)
                else:
                    zoom = min(
                        180 / 72,
                        MAX_OCR_SIDE / max(page.rect.width, page.rect.height, 1),
                    )
                    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
                    image = Image.frombytes(
                        "RGB",
                        (pixmap.width, pixmap.height),
                        pixmap.samples,
                    )
                    try:
                        page_text = ocr_text(image)
                    except (
                        pytesseract.TesseractNotFoundError,
                        pytesseract.TesseractError,
                    ) as exc:
                        logger.warning("Tesseract OCR failed for a PDF page: %s", exc)
                        ocr_failed = True
                        continue
                    if page_text.strip():
                        text_parts.append(page_text)
        return "\n".join(text_parts), ocr_failed

    with Image.open(file_path) as source:
        image = _prepare_image(source)
        try:
            return ocr_text(image), False
        except (
            pytesseract.TesseractNotFoundError,
            pytesseract.TesseractError,
        ) as exc:
            logger.warning("Tesseract OCR failed for image %s: %s", file_path.name, exc)
            return "", True


def extract_fields(text: str) -> list[dict[str, str]]:
    def labeled_value(pattern: str) -> str:
        match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
        return match.group(1).strip() if match else ""

    client = labeled_value(r"^\s*(?:cliente|titular|nome)\s*[:\-]\s*([^\r\n]+)")
    document_number = labeled_value(
        r"^\s*(?:cpf\s*/?\s*cnpj|cpf|cnpj|documento)\s*[:\-]\s*"
        r"([0-9./\-\s]{11,20})"
    )
    dates = re.findall(r"\b\d{2}[/-]\d{2}[/-]\d{4}\b", text)
    period = ""
    if len(dates) >= 2:
        period = f"{dates[0]} a {dates[1]}"
    elif dates:
        period = dates[0]

    amount_match = re.search(
        r"(?:valor\s*(?:total|líquido|bruto)?\s*[:\-]?\s*|R\$\s*)"
        r"R?\$?\s*([\d.]+(?:,\d{2}|\.\d{2}))",
        text,
        re.IGNORECASE,
    )
    amount = ""
    if amount_match:
        amount = amount_match.group(1).replace(".", "").replace(",", ".")
        if "," not in amount_match.group(1) and "." in amount_match.group(1):
            amount = amount_match.group(1)

    bank_match = re.search(
        r"\b(Banco do Brasil|Ita[uú]|Bradesco|Santander|Caixa(?: Econômica Federal)?|"
        r"Nubank|Inter|Sicredi|Sicoob)\b",
        text,
        re.IGNORECASE,
    )
    bank = bank_match.group(1).strip() if bank_match else ""

    return [
        {"key": "cliente", "label": "Nome do cliente", "value": client},
        {"key": "documento", "label": "CPF / CNPJ", "value": document_number},
        {"key": "periodo", "label": "Período de referência", "value": period},
        {"key": "valor_total", "label": "Valor Total", "value": amount},
        {
            "key": "instituicao",
            "label": "Instituição financeira",
            "value": bank,
        },
        {"key": "observacoes", "label": "Observações", "value": ""},
        {
            "key": "texto_bruto",
            "label": "Texto extraído",
            "value": text[:10000],
        },
    ]
