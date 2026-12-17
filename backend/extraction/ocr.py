"""OCR local (Tesseract) com cache compartilhado.

A extração clássica (`classic.py`) e a localização de origem (`locate.py`)
chamam o Tesseract sobre as mesmas páginas: revisar um documento e clicar
em vários campos repetia o OCR da mesma imagem a cada clique, e reextrair
o mesmo arquivo repetia tudo de novo. Este módulo centraliza as chamadas
numa função única com cache em memória com TTL de 5 minutos, chaveado pelo
conteúdo da imagem (hash), pelo tipo de saída (texto ou caixas de palavras)
e pelo idioma. Erros do Tesseract não são cacheados.
"""

import copy
import hashlib
import threading
import time
from collections import OrderedDict

import pytesseract
from PIL import Image

OCR_CACHE_TTL_SECONDS = 300
OCR_CACHE_MAX_ENTRIES = 64

_lock = threading.Lock()
_cache: OrderedDict[tuple, tuple[float, object]] = OrderedDict()
_languages_cache: tuple[float, list[str]] | None = None


def _now() -> float:
    return time.monotonic()


def _available_languages() -> list[str]:
    global _languages_cache
    with _lock:
        if _languages_cache and _now() - _languages_cache[0] < OCR_CACHE_TTL_SECONDS:
            return list(_languages_cache[1])
    try:
        languages = list(pytesseract.get_languages(config=""))
    except Exception:
        languages = []
    with _lock:
        _languages_cache = (_now(), languages)
    return list(languages)


def ocr_language() -> str:
    """Idioma do OCR: português (+inglês) quando disponível."""
    available = _available_languages()
    if "por" in available:
        return "por+eng" if "eng" in available else "por"
    if "eng" in available:
        return "eng"
    return available[0] if available else "por"


def _fingerprint(image: Image.Image) -> str:
    digest = hashlib.sha256()
    digest.update(image.mode.encode())
    digest.update(f"{image.width}x{image.height}".encode())
    digest.update(image.tobytes())
    return digest.hexdigest()


def _cached(kind: str, image: Image.Image, producer):
    key = (kind, ocr_language(), _fingerprint(image))
    with _lock:
        entry = _cache.get(key)
        if entry and _now() - entry[0] < OCR_CACHE_TTL_SECONDS:
            _cache.move_to_end(key)
            return copy.deepcopy(entry[1])
        if entry:
            del _cache[key]
    # OCR fora do lock: é a parte lenta e não deve bloquear outras threads.
    value = producer(key[1])
    with _lock:
        _cache[key] = (_now(), copy.deepcopy(value))
        _cache.move_to_end(key)
        while len(_cache) > OCR_CACHE_MAX_ENTRIES:
            _cache.popitem(last=False)
    return value


def ocr_text(image: Image.Image) -> str:
    """Texto da imagem via Tesseract, com cache de 5 minutos."""
    return _cached(
        "text",
        image,
        lambda lang: pytesseract.image_to_string(image, lang=lang),
    )


def ocr_data(image: Image.Image) -> dict:
    """Caixas de palavras (image_to_data) via Tesseract, com cache."""
    return _cached(
        "data",
        image,
        lambda lang: pytesseract.image_to_data(
            image,
            lang=lang,
            output_type=pytesseract.Output.DICT,
        ),
    )


def clear_ocr_cache() -> None:
    """Limpa o cache (usado em testes e após trocar o executável/idioma)."""
    global _languages_cache
    with _lock:
        _cache.clear()
        _languages_cache = None
