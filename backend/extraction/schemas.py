from enum import Enum
from functools import lru_cache
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, create_model


DEFAULT_DOCUMENT_TYPE = "generico"

DOCUMENT_SCHEMAS: dict[str, dict[str, Any]] = {
    "generico": {
        "label": "Genérico",
        "provisional": True,
        "description": "Os seis campos simples já existentes no S.E.D.A.",
        "fields": [
            {
                "key": "cliente",
                "label": "Nome do cliente",
                "type": "text",
                "classic_key": "cliente",
            },
            {"key": "documento", "label": "CPF / CNPJ", "type": "text", "classic_key": "documento"},
            {
                "key": "periodo",
                "label": "Período de referência",
                "type": "text",
                "classic_key": "periodo",
            },
            {
                "key": "valor_total",
                "label": "Valor total",
                "type": "text",
                "classic_key": "valor_total",
            },
            {
                "key": "instituicao",
                "label": "Instituição financeira",
                "type": "text",
                "classic_key": "instituicao",
            },
            {
                "key": "observacoes",
                "label": "Observações",
                "type": "textarea",
                "classic_key": "observacoes",
            },
        ],
    },
    "extrato_bancario": {
        "label": "Extrato bancário",
        "provisional": True,
        "description": "Schema provisório; validar com a empresa.",
        "fields": [
            {
                "key": "titular",
                "label": "Titular da conta",
                "type": "text",
                "classic_key": "cliente",
            },
            {
                "key": "documento_titular",
                "label": "CPF / CNPJ do titular",
                "type": "text",
                "classic_key": "documento",
            },
            {
                "key": "instituicao",
                "label": "Instituição financeira",
                "type": "text",
                "classic_key": "instituicao",
            },
            {
                "key": "periodo",
                "label": "Período do extrato",
                "type": "text",
                "classic_key": "periodo",
            },
            {"key": "saldo_final", "label": "Saldo final", "type": "text"},
            {
                "key": "lancamentos",
                "label": "Lançamentos",
                "type": "table",
                "columns": [
                    {"key": "data", "label": "Data"},
                    {"key": "descricao", "label": "Descrição"},
                    {"key": "valor", "label": "Valor"},
                    {"key": "saldo", "label": "Saldo"},
                ],
            },
            {
                "key": "observacoes",
                "label": "Observações",
                "type": "textarea",
                "classic_key": "observacoes",
            },
        ],
    },
    "informe_rendimentos": {
        "label": "Informe de rendimentos",
        "provisional": True,
        "description": "Schema provisório; validar com a empresa.",
        "fields": [
            {
                "key": "beneficiario",
                "label": "Beneficiário",
                "type": "text",
                "classic_key": "cliente",
            },
            {
                "key": "documento_beneficiario",
                "label": "CPF / CNPJ do beneficiário",
                "type": "text",
                "classic_key": "documento",
            },
            {"key": "ano_calendario", "label": "Ano-calendário", "type": "text"},
            {"key": "fonte_pagadora", "label": "Fonte pagadora", "type": "text"},
            {"key": "rendimentos_tributaveis", "label": "Rendimentos tributáveis", "type": "text"},
            {"key": "imposto_retido", "label": "Imposto retido na fonte", "type": "text"},
            {
                "key": "rendimentos_isentos",
                "label": "Rendimentos isentos e não tributáveis",
                "type": "text",
            },
            {
                "key": "observacoes",
                "label": "Observações",
                "type": "textarea",
                "classic_key": "observacoes",
            },
        ],
    },
    "nota_corretagem": {
        "label": "Nota de corretagem",
        "provisional": True,
        "description": "Schema provisório; validar com a empresa.",
        "fields": [
            {"key": "investidor", "label": "Investidor", "type": "text", "classic_key": "cliente"},
            {
                "key": "documento_investidor",
                "label": "CPF / CNPJ do investidor",
                "type": "text",
                "classic_key": "documento",
            },
            {"key": "corretora", "label": "Corretora", "type": "text"},
            {"key": "data_pregao", "label": "Data do pregão", "type": "text"},
            {"key": "numero_nota", "label": "Número da nota", "type": "text"},
            {"key": "valor_liquido", "label": "Valor líquido", "type": "text"},
            {
                "key": "lancamentos",
                "label": "Lançamentos",
                "type": "table",
                "columns": [
                    {"key": "operacao", "label": "Operação"},
                    {"key": "mercado", "label": "Mercado"},
                    {"key": "codigo", "label": "Código"},
                    {"key": "quantidade", "label": "Quantidade"},
                    {"key": "preco", "label": "Preço"},
                    {"key": "valor", "label": "Valor"},
                ],
            },
            {
                "key": "observacoes",
                "label": "Observações",
                "type": "textarea",
                "classic_key": "observacoes",
            },
        ],
    },
}

DocumentTypeCode = Enum(
    "DocumentTypeCode",
    {key: key for key in DOCUMENT_SCHEMAS},
    type=str,
)


class ExtractedValue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: str | None = Field(
        description="Valor encontrado no documento; null se não houver evidência."
    )
    confidence: float = Field(
        ge=0,
        le=1,
        description="Estimativa de confiança do modelo, não calibrada.",
    )
    source_snippet: str = Field(
        max_length=400,
        description="Trecho curto do documento que sustenta o valor, ou string vazia.",
    )


class DocumentExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cliente: ExtractedValue
    documento: ExtractedValue
    periodo: ExtractedValue
    valor_total: ExtractedValue
    instituicao: ExtractedValue
    observacoes: ExtractedValue


class DocumentClassification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_type: DocumentTypeCode = Field(
        description="Categoria mais provável entre os tipos disponíveis."
    )


class ExtractedColumn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=100)
    value: ExtractedValue


class DynamicExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fields: list[ExtractedColumn] = Field(min_length=1, max_length=20)


class TableCell(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=100)
    value: str | None


class TableRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cells: list[TableCell] = Field(min_length=1, max_length=20)
    confidence: float = Field(
        ge=0,
        le=1,
        description="Estimativa de confiança do modelo para a linha, não calibrada.",
    )
    source_snippet: str = Field(
        max_length=400,
        description="Trecho curto e literal do documento de onde a linha veio.",
    )


class TableExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rows: list[TableRow] = Field(max_length=500)


def get_document_type(document_type: str) -> dict[str, Any] | None:
    return DOCUMENT_SCHEMAS.get(document_type)


def get_document_type_options() -> list[dict[str, Any]]:
    return [
        {
            "key": key,
            "label": schema["label"],
            "description": schema["description"],
            "provisional": schema["provisional"],
            "fields": [
                {
                    "key": field["key"],
                    "label": field["label"],
                    "type": field["type"],
                    "columns": field.get("columns", []),
                }
                for field in schema["fields"]
            ],
        }
        for key, schema in DOCUMENT_SCHEMAS.items()
    ]


@lru_cache(maxsize=None)
def get_extraction_model(document_type: str) -> type[BaseModel]:
    schema = get_document_type(document_type)
    if schema is None:
        raise ValueError(f"Unknown document type: {document_type}")
    if document_type == DEFAULT_DOCUMENT_TYPE:
        return DocumentExtraction

    response_fields: dict[str, tuple[type[BaseModel], Any]] = {}
    for field in schema["fields"]:
        field_key = field["key"]
        response_model = ExtractedValue
        if field["type"] == "table":
            row_fields = {
                column["key"]: (
                    str,
                    Field(description=column["label"]),
                )
                for column in field["columns"]
            }
            row_fields["confidence"] = (
                float,
                Field(
                    ge=0,
                    le=1,
                    description="Confiança estimada desta linha, não calibrada.",
                ),
            )
            row_fields["source_snippet"] = (
                str,
                Field(
                    max_length=400,
                    description="Trecho curto e literal de onde a linha veio.",
                ),
            )
            row_model = create_model(
                f"{document_type}_{field_key}_Row",
                __config__=ConfigDict(extra="forbid"),
                **row_fields,
            )
            response_model = create_model(
                f"{document_type}_{field_key}_Extraction",
                __config__=ConfigDict(extra="forbid"),
                value=(
                    list[row_model] | None,
                    Field(description="Linhas encontradas, ou null se não houver."),
                ),
                confidence=(
                    float,
                    Field(ge=0, le=1, description="Estimativa não calibrada."),
                ),
                source_snippet=(
                    str,
                    Field(max_length=400, description="Trecho literal de origem."),
                ),
            )
        response_fields[field_key] = (
            response_model,
            Field(description=field["label"]),
        )

    return create_model(
        f"{document_type}_Extraction",
        __config__=ConfigDict(extra="forbid"),
        **response_fields,
    )
