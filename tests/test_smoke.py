"""Live smoke tests — skipped unless DOCLINTH_SMOKE_* env vars are set."""

from __future__ import annotations

import os

import httpx
import pytest

from doclinth import Doclinth

BASE = os.environ.get("DOCLINTH_SMOKE_BASE_URL")
KEY = os.environ.get("DOCLINTH_SMOKE_API_KEY")

pytestmark = pytest.mark.skipif(
    not BASE or not KEY,
    reason="DOCLINTH_SMOKE_BASE_URL and DOCLINTH_SMOKE_API_KEY not set",
)


def _has_path(paths: dict[str, object], method: str, *needles: str) -> bool:
    """True if any OpenAPI path matches a needle and declares the HTTP method."""
    method = method.lower()
    for path, methods in paths.items():
        if not isinstance(methods, dict):
            continue
        if method not in methods:
            continue
        for needle in needles:
            if needle in path:
                return True
    return False


def test_openapi_spec_covers_sdk_paths() -> None:
    assert BASE is not None
    with httpx.Client(timeout=30.0) as http:
        res = http.get(f"{BASE.rstrip('/')}/openapi.json")
    assert res.status_code == 200
    spec = res.json()
    paths = spec.get("paths") or {}
    assert isinstance(paths, dict)

    assert _has_path(paths, "post", "/v1/generate", "/generate"), paths.keys()
    assert _has_path(paths, "get", "/v1/templates"), paths.keys()
    assert _has_path(paths, "post", "/v1/templates"), paths.keys()
    assert _has_path(paths, "get", "/templates/{", "templates/{id}", "templates/{template"), (
        paths.keys()
    )
    assert _has_path(
        paths, "get", "/generations/{", "generations/{id}", "generations/{generation"
    ), paths.keys()


def test_list_get_generate_binary_and_url() -> None:
    assert BASE is not None and KEY is not None
    with Doclinth(KEY, base_url=BASE, max_retries=1) as client:
        templates = client.templates.list()
        assert isinstance(templates, list)
        assert len(templates) >= 1, "need at least one template for smoke test"

        detail = client.templates.get(templates[0].id)
        assert detail.id == templates[0].id

        data = detail.sample_data if isinstance(detail.sample_data, dict) else {}
        pdf = client.generate(template_id=detail.id, data=data)
        assert isinstance(pdf, bytes)
        assert pdf[:4] == b"%PDF"

        url_result = client.generate(template_id=detail.id, data=data, output="url")
        assert url_result.url.startswith("https://") or url_result.url.startswith("http://")
        assert url_result.expires_at
