from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class RowMeta(BaseModel):
    """Confiança/evidência de uma linha de tabela, paralela a `value`."""

    confidence: float | None = Field(default=None, ge=0, le=1)
    source_snippet: str | None = Field(default=None, max_length=400)
    manual: bool = False
    reviewed: bool = False


class DocumentField(BaseModel):
    key: str = Field(min_length=1, max_length=100)
    label: str = Field(min_length=1, max_length=120)
    value: str | list[dict[str, str]]
    confidence: float | None = Field(default=None, ge=0, le=1)
    source_snippet: str | None = Field(default=None, max_length=400)
    manual: bool = False
    reviewed: bool = False
    row_meta: list[RowMeta] | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_row_meta(self) -> "DocumentField":
        if self.row_meta is not None:
            if not isinstance(self.value, list):
                raise ValueError("row_meta só se aplica a campos de tabela.")
            if len(self.row_meta) != len(self.value):
                raise ValueError("row_meta deve ter um item para cada linha da tabela.")
        return self

    @field_validator("key", "label")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("O campo não pode ficar vazio.")
        return value

    @field_validator("value")
    @classmethod
    def validate_value_size(cls, value: str | list[dict[str, str]]) -> str | list[dict[str, str]]:
        if isinstance(value, str):
            if len(value) > 20_000:
                raise ValueError("Um campo pode ter no máximo 20.000 caracteres.")
            return value
        if len(value) > 500:
            raise ValueError("Uma tabela pode ter no máximo 500 linhas.")
        for row in value:
            if len(row) > 30:
                raise ValueError("Uma linha pode ter no máximo 30 colunas.")
            for column, cell in row.items():
                if not column.strip() or len(column) > 120:
                    raise ValueError("Nome de coluna inválido.")
                if len(cell) > 5_000:
                    raise ValueError("Uma célula pode ter no máximo 5.000 caracteres.")
        return value


class FieldsUpdate(BaseModel):
    fields: list[DocumentField] = Field(max_length=100)
    status: Literal["approved", "rejected", "review"] = "approved"
    expected_version: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def validate_unique_keys(self) -> "FieldsUpdate":
        keys = [field.key.casefold() for field in self.fields]
        if len(keys) != len(set(keys)):
            raise ValueError("Os campos não podem ter chaves duplicadas.")
        return self


class ReextractionRequest(BaseModel):
    document_type: str = Field(min_length=1, max_length=80)
    confirm_free_tier_privacy: bool = False
    extraction_mode: Literal["standard", "custom", "auto"] = "standard"
    requested_columns: list[str] = Field(default_factory=list, max_length=20)
    row_layout: Literal["single", "multiple"] = "single"
    use_local_fallback: bool = False
    expected_version: int | None = Field(default=None, ge=1)
    preserve_manual_corrections: bool = True


class ColumnTemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    columns: list[str] = Field(min_length=1, max_length=20)
    row_layout: Literal["single", "multiple"] = "single"
