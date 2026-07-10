"""Pydantic model parsing tests."""

from __future__ import annotations

from doclinth import (
    CreatedTemplate,
    GenerationStatus,
    QueuedGeneration,
    TemplateDetail,
    TemplateSummary,
    UrlResult,
)


def test_url_result() -> None:
    m = UrlResult.model_validate(
        {"url": "https://cdn.example/a.pdf", "expires_at": "2026-01-01T00:00:00Z"}
    )
    assert m.url.startswith("https://")
    assert m.expires_at.endswith("Z")


def test_queued_generation() -> None:
    m = QueuedGeneration.model_validate(
        {"generation_id": "gen_1", "status": "queued"}
    )
    assert m.generation_id == "gen_1"


def test_template_summary() -> None:
    m = TemplateSummary.model_validate(
        {
            "id": "tpl_1",
            "name": "Invoice",
            "description": None,
            "page_format": "A4",
            "published": True,
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-02T00:00:00Z",
        }
    )
    assert m.published is True
    assert m.description is None


def test_template_detail_defaults_variables() -> None:
    m = TemplateDetail.model_validate(
        {
            "id": "tpl_1",
            "name": "Invoice",
            "description": "d",
            "page_format": "Letter",
            "published": False,
            "created_at": "t1",
            "updated_at": "t2",
            "sample_data": {"x": 1},
            "html": None,
        }
    )
    assert m.variables == []
    assert m.html is None


def test_created_template() -> None:
    m = CreatedTemplate.model_validate(
        {
            "id": "tpl_new",
            "name": "Slip",
            "description": None,
            "sample_data": {"order": "1"},
        }
    )
    assert m.sample_data == {"order": "1"}


def test_generation_status_defaults_warnings() -> None:
    m = GenerationStatus.model_validate(
        {
            "id": "gen_1",
            "status": "success",
            "error_code": None,
            "duration_ms": 50,
            "created_at": "t",
        }
    )
    assert m.warnings == []
    assert m.status == "success"


def test_generation_status_coerces_non_success() -> None:
    m = GenerationStatus.model_validate(
        {
            "id": "gen_1",
            "status": "failed",
            "error_code": "render_error",
            "duration_ms": None,
            "created_at": "t",
            "warnings": [],
        }
    )
    assert m.status == "error"
