"""Padronização opcional de datas e valores monetários na exportação.

A conversão é conservadora: só transforma textos que claramente são uma data
ou um valor em reais/moeda (com símbolo ou vírgula decimal). Qualquer outro
texto, como CPF/CNPJ, números de documento ou códigos, é mantido como está.
"""

import re
from datetime import date

MONEY_PATTERN = re.compile(
    r"""^
    (?P<neg1>[-−])?\s*
    (?P<symbol>R\$|US\$|\$|€)?\s*
    (?P<neg2>[-−])?\s*
    (?P<integer>\d{1,3}(?:\.\d{3})+|\d+)
    (?:,(?P<decimals>\d{1,2}))?
    \s*(?P<mark>[CD])?
    $""",
    re.VERBOSE | re.IGNORECASE,
)
DATE_BR_PATTERN = re.compile(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})$")
DATE_ISO_PATTERN = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


def parse_money(text: str) -> float | None:
    value = text.strip()
    parenthesized = value.startswith("(") and value.endswith(")")
    if parenthesized:
        value = value[1:-1].strip()
    match = MONEY_PATTERN.match(value)
    if not match:
        return None
    # Sem símbolo nem vírgula decimal não há como saber se é um valor
    # (pode ser um código ou documento), então o texto é preservado.
    if not (match["symbol"] or match["decimals"] is not None):
        return None
    number = float(match["integer"].replace(".", "") + "." + (match["decimals"] or "0"))
    negative = (
        parenthesized
        or bool(match["neg1"] or match["neg2"])
        or (match["mark"] or "").upper() == "D"
    )
    return -number if negative else number


def parse_date(text: str) -> date | None:
    value = text.strip()
    iso = DATE_ISO_PATTERN.match(value)
    try:
        if iso:
            return date(int(iso[1]), int(iso[2]), int(iso[3]))
        br = DATE_BR_PATTERN.match(value)
        if br:
            year = int(br[3])
            if len(br[3]) == 2:
                year += 2000 if year <= 69 else 1900
            return date(year, int(br[2]), int(br[1]))
    except ValueError:
        return None
    return None


def standardize_value(value: object) -> object:
    """Devolve `date`, `float` ou o valor original quando nada é reconhecido."""
    if not isinstance(value, str) or not value.strip():
        return value
    parsed_date = parse_date(value)
    if parsed_date is not None:
        return parsed_date
    amount = parse_money(value)
    return amount if amount is not None else value


def format_brazilian_number(number: float) -> str:
    return f"{number:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def display_text(value: object) -> str:
    """Texto para formatos legíveis (Word): datas DD/MM/AAAA, números 1.234,56."""
    if isinstance(value, date):
        return value.strftime("%d/%m/%Y")
    if isinstance(value, float):
        return format_brazilian_number(value)
    return "" if value is None else str(value)


def csv_text(value: object) -> object:
    """CSV com ';': datas ISO e decimais com vírgula (Excel em português)."""
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float):
        return f"{value:.2f}".replace(".", ",")
    return value


def json_value(value: object) -> object:
    return value.isoformat() if isinstance(value, date) else value
