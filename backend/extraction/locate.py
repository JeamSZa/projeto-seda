"""Localiza, no documento original, o trecho de onde um valor foi extraído.

Para PDFs com texto selecionável usa a camada de texto; para imagens e PDFs
digitalizados usa as caixas de palavras do Tesseract, se ele estiver disponível.
As coordenadas retornadas são relativas (0 a 1) ao tamanho da página/imagem.
"""
import io
import logging
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import pymupdf
import pytesseract
from PIL import Image, ImageOps


logger = logging.getLogger("seda")

MAX_IMAGE_SIDE = 1800
DEFAULT_DPI = 110


@dataclass(frozen=True)
class Word:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float


def normalize_token(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"[^0-9a-z]+", "", stripped)


def tokenize(text: str) -> list[str]:
    return [token for token in (normalize_token(part) for part in text.split()) if token]


def find_sequence(words: list[Word], tokens: list[str]) -> list[Word]:
    """Procura `tokens` como sequência contígua de palavras; aceita janelas menores."""
    normalized = [(normalize_token(word.text), word) for word in words]
    normalized = [(token, word) for token, word in normalized if token]
    if not tokens or not normalized:
        return []
    sequence = [token for token, _ in normalized]
    smallest = max(1, len(tokens) // 2) if len(tokens) > 2 else len(tokens)
    for size in range(len(tokens), smallest - 1, -1):
        for start in range(0, len(tokens) - size + 1):
            window = tokens[start:start + size]
            first = window[0]
            for index in range(0, len(sequence) - size + 1):
                if sequence[index] == first and sequence[index:index + size] == window:
                    return [word for _, word in normalized[index:index + size]]
    return []


def merge_by_line(words: list[Word]) -> list[dict[str, float]]:
    """Une palavras vizinhas da mesma linha em retângulos únicos."""
    rects: list[list[float]] = []
    for word in words:
        center = (word.y0 + word.y1) / 2
        height = max(word.y1 - word.y0, 1e-6)
        for rect in rects:
            rect_center = (rect[1] + rect[3]) / 2
            if abs(center - rect_center) <= height * 0.6:
                rect[0] = min(rect[0], word.x0)
                rect[1] = min(rect[1], word.y0)
                rect[2] = max(rect[2], word.x1)
                rect[3] = max(rect[3], word.y1)
                break
        else:
            rects.append([word.x0, word.y0, word.x1, word.y1])
    return [
        {
            "x": round(x0, 5),
            "y": round(y0, 5),
            "w": round(x1 - x0, 5),
            "h": round(y1 - y0, 5),
        }
        for x0, y0, x1, y1 in rects
    ]


def _ocr_languages() -> str:
    try:
        available = pytesseract.get_languages(config="")
    except (pytesseract.TesseractNotFoundError, pytesseract.TesseractError):
        return "por"
    if "por" in available:
        return "por+eng" if "eng" in available else "por"
    return "eng" if "eng" in available else (available[0] if available else "eng")


def ocr_words(image: Image.Image) -> list[Word]:
    data = pytesseract.image_to_data(
        image,
        lang=_ocr_languages(),
        output_type=pytesseract.Output.DICT,
    )
    width, height = image.size
    words = []
    for index, text in enumerate(data["text"]):
        text = (text or "").strip()
        if not text or float(data["conf"][index]) < 0:
            continue
        left, top = data["left"][index], data["top"][index]
        words.append(
            Word(
                text,
                left / width,
                top / height,
                (left + data["width"][index]) / width,
                (top + data["height"][index]) / height,
            )
        )
    return words


def load_image(file_path: Path) -> Image.Image:
    with Image.open(file_path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
    if max(image.size) > MAX_IMAGE_SIDE:
        image.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
    return image


def page_count(file_path: Path) -> int:
    if file_path.suffix.lower() == ".pdf":
        with pymupdf.open(file_path) as document:
            return document.page_count
    return 1


def render_page_png(file_path: Path, page_number: int, dpi: int = DEFAULT_DPI) -> bytes:
    if file_path.suffix.lower() == ".pdf":
        with pymupdf.open(file_path) as document:
            page = document[page_number - 1]
            return page.get_pixmap(dpi=dpi, alpha=False).tobytes("png")
    output = io.BytesIO()
    load_image(file_path).save(output, format="PNG")
    return output.getvalue()


def _pdf_page_words(page: pymupdf.Page) -> tuple[list[Word], bool]:
    width, height = page.rect.width, page.rect.height
    words = [
        Word(item[4], item[0] / width, item[1] / height, item[2] / width, item[3] / height)
        for item in page.get_text("words")
    ]
    if words:
        return words, False
    pixmap = page.get_pixmap(dpi=150, alpha=False)
    image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    return ocr_words(image), True


def locate_text(file_path: Path, text: str) -> dict:
    """Retorna a primeira página e os retângulos onde `text` aparece."""
    tokens = tokenize(text)
    total_pages = page_count(file_path)
    result = {
        "found": False,
        "page": None,
        "page_count": total_pages,
        "rects": [],
        "method": None,
    }
    if not tokens:
        return result

    try:
        if file_path.suffix.lower() == ".pdf":
            with pymupdf.open(file_path) as document:
                for index, page in enumerate(document, start=1):
                    words, used_ocr = _pdf_page_words(page)
                    match = find_sequence(words, tokens)
                    if match:
                        result.update(
                            found=True,
                            page=index,
                            rects=merge_by_line(match),
                            method="ocr" if used_ocr else "text-layer",
                        )
                        return result
            return result

        match = find_sequence(ocr_words(load_image(file_path)), tokens)
        if match:
            result.update(found=True, page=1, rects=merge_by_line(match), method="ocr")
    except (pytesseract.TesseractNotFoundError, pytesseract.TesseractError) as exc:
        logger.warning("Não foi possível localizar o trecho com OCR: %s", exc)
        result["method"] = "unavailable"
    return result
