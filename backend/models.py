from typing import Literal

from pydantic import BaseModel, Field


class DocumentField(BaseModel):
    key: str = Field(min_length=1)
    label: str = Field(min_length=1)
    value: str | list[dict[str, str]]
    confidence: float | None = Field(default=None, ge=0, le=1)
    source_snippet: str | None = Field(default=None, max_length=400)


class FieldsUpdate(BaseModel):
    fields: list[DocumentField]
    status: Literal["approved", "rejected", "review"] = "approved"


class ReextractionRequest(BaseModel):
    document_type: str = Field(min_length=1)
    confirm_free_tier_privacy: bool = False
    extraction_mode: Literal["standard", "custom", "auto"] = "standard"
    requested_columns: list[str] = Field(default_factory=list, max_length=20)
    row_layout: Literal["single", "multiple"] = "single"
    use_local_fallback: bool = False


class ColumnTemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    columns: list[str] = Field(min_length=1, max_length=20)
    row_layout: Literal["single", "multiple"] = "single"
