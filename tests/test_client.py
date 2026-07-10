"""Client generate / templates / generations tests (sync + async)."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
import respx

from doclinth import (
    AsyncDoclinth,
    Doclinth,
    DoclinthError,
    QueuedGeneration,
    UrlResult,
)

BASE = "https://api.test.doclinth"
API_KEY = "dl_test_abc"


def sync_client(**kwargs: Any) -> Doclinth:
    return Doclinth(API_KEY, base_url=BASE, **kwargs)


def async_client(**kwargs: Any) -> AsyncDoclinth:
    return AsyncDoclinth(API_KEY, base_url=BASE, **kwargs)


# ---------------------------------------------------------------------------
# Construction
# ---------------------------------------------------------------------------


def test_requires_api_key() -> None:
    with pytest.raises(ValueError, match="api_key"):
        Doclinth("", base_url=BASE)


def test_requires_base_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DOCLINTH_BASE_URL", raising=False)
    with pytest.raises(ValueError, match="base_url"):
        Doclinth(API_KEY)


def test_base_url_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DOCLINTH_BASE_URL", "https://from-env.example/")
    c = Doclinth(API_KEY)
    assert c._base_url == "https://from-env.example"
    c.close()


def test_context_manager() -> None:
    with Doclinth(API_KEY, base_url=BASE) as c:
        assert c._base_url == BASE


# ---------------------------------------------------------------------------
# generate — sync
# ---------------------------------------------------------------------------


@respx.mock
def test_generate_binary() -> None:
    route = respx.post(f"{BASE}/v1/generate").mock(
        return_value=httpx.Response(
            200,
            content=b"%PDF-1.4 binary",
            headers={"content-type": "application/pdf", "x-request-id": "req_1"},
        )
    )
    with sync_client() as c:
        pdf = c.generate(template_id="tpl_1", data={"a": 1})
    assert pdf == b"%PDF-1.4 binary"
    assert route.called
    body = json.loads(route.calls[0].request.content)
    assert body["template_id"] == "tpl_1"
    assert body["data"] == {"a": 1}
    assert body["options"] == {"output": "binary"}
    assert route.calls[0].request.headers["authorization"] == f"Bearer {API_KEY}"


@respx.mock
def test_generate_url() -> None:
    respx.post(f"{BASE}/v1/generate").mock(
        return_value=httpx.Response(
            200,
            json={"url": "https://cdn.example/x.pdf", "expires_at": "2026-01-01T00:00:00Z"},
        )
    )
    with sync_client() as c:
        result = c.generate(template_id="tpl_1", data={}, output="url")
    assert isinstance(result, UrlResult)
    assert result.url == "https://cdn.example/x.pdf"
    assert result.expires_at == "2026-01-01T00:00:00Z"


@respx.mock
def test_generate_webhook_queued() -> None:
    respx.post(f"{BASE}/v1/generate").mock(
        return_value=httpx.Response(
            202,
            json={"generation_id": "gen_99", "status": "queued"},
        )
    )
    with sync_client() as c:
        result = c.generate(
            template_id="tpl_1",
            data={},
            webhook_url="https://hooks.example/pdf",
        )
    assert isinstance(result, QueuedGeneration)
    assert result.generation_id == "gen_99"
    assert result.status == "queued"


@respx.mock
def test_generate_options_only_passed_keys() -> None:
    route = respx.post(f"{BASE}/v1/generate").mock(
        return_value=httpx.Response(200, content=b"%PDF")
    )
    with sync_client() as c:
        c.generate(
            template_id="tpl_1",
            data={},
            format="Letter",
            landscape=True,
            filename="inv.pdf",
        )
    body = json.loads(route.calls[0].request.content)
    opts = body["options"]
    assert opts == {
        "output": "binary",
        "format": "Letter",
        "landscape": True,
        "filename": "inv.pdf",
    }
    assert "strict" not in opts
    assert "webhook_url" not in opts
    assert "margins" not in opts


@respx.mock
def test_generate_auto_idempotency_key() -> None:
    route = respx.post(f"{BASE}/v1/generate").mock(
        return_value=httpx.Response(200, content=b"%PDF")
    )
    with sync_client(max_retries=2) as c:
        c.generate(template_id="tpl_1")
    assert "idempotency-key" in route.calls[0].request.headers
    key = route.calls[0].request.headers["idempotency-key"]
    assert len(key) == 36  # uuid4


@respx.mock
def test_generate_no_idempotency_when_retries_disabled() -> None:
    route = respx.post(f"{BASE}/v1/generate").mock(
        return_value=httpx.Response(200, content=b"%PDF")
    )
    with sync_client(max_retries=0) as c:
        c.generate(template_id="tpl_1")
    assert "idempotency-key" not in route.calls[0].request.headers


@respx.mock
def test_generate_caller_idempotency_key_wins() -> None:
    route = respx.post(f"{BASE}/v1/generate").mock(
        return_value=httpx.Response(200, content=b"%PDF")
    )
    with sync_client(max_retries=2) as c:
        c.generate(template_id="tpl_1", idempotency_key="order-42")
    assert route.calls[0].request.headers["idempotency-key"] == "order-42"


@respx.mock
def test_error_envelope() -> None:
    respx.post(f"{BASE}/v1/generate").mock(
        return_value=httpx.Response(
            429,
            json={"error": {"code": "quota_exceeded", "message": "out of pages"}},
        )
    )
    with sync_client(max_retries=0) as c:
        with pytest.raises(DoclinthError) as ei:
            c.generate(template_id="tpl_1")
    err = ei.value
    assert err.status == 429
    assert err.code == "quota_exceeded"
    assert err.message == "out of pages"
    assert str(err) == "out of pages"


@respx.mock
def test_error_non_json_body() -> None:
    respx.post(f"{BASE}/v1/generate").mock(
        return_value=httpx.Response(502, content=b"Bad Gateway", text="Bad Gateway")
    )
    with sync_client(max_retries=0) as c:
        with pytest.raises(DoclinthError) as ei:
            c.generate(template_id="tpl_1")
    assert ei.value.status == 502
    assert ei.value.code == "error"


# ---------------------------------------------------------------------------
# templates / generations
# ---------------------------------------------------------------------------


@respx.mock
def test_templates_list_and_get() -> None:
    respx.get(f"{BASE}/v1/templates").mock(
        return_value=httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "tpl_1",
                        "name": "Invoice",
                        "description": None,
                        "page_format": "A4",
                        "published": True,
                        "created_at": "2026-01-01T00:00:00Z",
                        "updated_at": "2026-01-02T00:00:00Z",
                    }
                ]
            },
        )
    )
    respx.get(f"{BASE}/v1/templates/tpl_1").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "tpl_1",
                "name": "Invoice",
                "description": "GST",
                "page_format": "A4",
                "published": True,
                "created_at": "2026-01-01T00:00:00Z",
                "updated_at": "2026-01-02T00:00:00Z",
                "sample_data": {"total": 1},
                "html": "<p>hi</p>",
                "variables": ["total"],
            },
        )
    )
    with sync_client() as c:
        items = c.templates.list()
        assert len(items) == 1
        assert items[0].id == "tpl_1"
        assert items[0].page_format == "A4"
        detail = c.templates.get("tpl_1")
        assert detail.sample_data == {"total": 1}
        assert detail.variables == ["total"]


@respx.mock
def test_templates_list_missing_data() -> None:
    respx.get(f"{BASE}/v1/templates").mock(return_value=httpx.Response(200, json={}))
    with sync_client() as c:
        assert c.templates.list() == []


@respx.mock
def test_templates_create() -> None:
    route = respx.post(f"{BASE}/v1/templates").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "tpl_new",
                "name": "Slip",
                "description": None,
                "sample_data": {"order": "1"},
            },
        )
    )
    with sync_client() as c:
        created = c.templates.create(prompt="A packing slip", quality="fast")
    assert created.id == "tpl_new"
    body = json.loads(route.calls[0].request.content)
    assert body == {"prompt": "A packing slip", "quality": "fast"}


@respx.mock
def test_generations_get() -> None:
    respx.get(f"{BASE}/v1/generations/gen_1").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "gen_1",
                "status": "success",
                "error_code": None,
                "duration_ms": 120,
                "created_at": "2026-01-01T00:00:00Z",
                "warnings": ["x"],
            },
        )
    )
    with sync_client() as c:
        status = c.generations.get("gen_1")
    assert status.status == "success"
    assert status.duration_ms == 120
    assert status.warnings == ["x"]


# ---------------------------------------------------------------------------
# async parity (spot checks)
# ---------------------------------------------------------------------------


@respx.mock
@pytest.mark.asyncio
async def test_async_generate_binary() -> None:
    respx.post(f"{BASE}/v1/generate").mock(
        return_value=httpx.Response(200, content=b"%PDF-async")
    )
    async with async_client() as c:
        pdf = await c.generate(template_id="tpl_1", data={})
    assert pdf == b"%PDF-async"


@respx.mock
@pytest.mark.asyncio
async def test_async_generate_url_and_webhook() -> None:
    respx.post(f"{BASE}/v1/generate").mock(
        side_effect=[
            httpx.Response(
                200,
                json={"url": "https://cdn.example/a.pdf", "expires_at": "t"},
            ),
            httpx.Response(202, json={"generation_id": "g", "status": "queued"}),
        ]
    )
    async with async_client() as c:
        url = await c.generate(template_id="tpl_1", output="url")
        assert isinstance(url, UrlResult)
        q = await c.generate(
            template_id="tpl_1",
            webhook_url="https://hooks.example/h",
        )
        assert isinstance(q, QueuedGeneration)


@respx.mock
@pytest.mark.asyncio
async def test_async_templates_list() -> None:
    respx.get(f"{BASE}/v1/templates").mock(
        return_value=httpx.Response(200, json={"data": []})
    )
    async with async_client() as c:
        assert await c.templates.list() == []
