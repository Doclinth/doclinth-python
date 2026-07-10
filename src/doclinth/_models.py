"""Pydantic response models and TypedDict request shapes."""

from __future__ import annotations

from typing import Any, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Margins(TypedDict, total=False):
    top: str
    right: str
    bottom: str
    left: str


class Metadata(TypedDict, total=False):
    title: str
    author: str
    subject: str
    keywords: list[str]


class _WatermarkRequired(TypedDict):
    text: str


class Watermark(_WatermarkRequired, total=False):
    opacity: float


class UrlResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    url: str
    expires_at: str


class QueuedGeneration(BaseModel):
    model_config = ConfigDict(frozen=True)

    generation_id: str
    status: str  # "queued"


class TemplateSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    description: str | None = None
    page_format: str
    published: bool
    created_at: str
    updated_at: str


class TemplateDetail(TemplateSummary):
    sample_data: Any = None
    html: str | None = None
    variables: list[str] = Field(default_factory=list)


class CreatedTemplate(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    description: str | None = None
    sample_data: Any = None


class GenerationStatus(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    status: Literal["success", "error"]
    error_code: str | None = None
    duration_ms: int | None = None
    created_at: str
    warnings: list[str] = Field(default_factory=list)

    @field_validator("status", mode="before")
    @classmethod
    def _coerce_status(cls, value: object) -> str:
        # Mirror the Node SDK: anything other than "success" becomes "error".
        return "success" if value == "success" else "error"
