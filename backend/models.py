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
