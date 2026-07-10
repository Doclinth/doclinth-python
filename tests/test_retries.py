"""Retry / backoff behavior for sync and async clients."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

import httpx
import pytest
import respx

from doclinth import AsyncDoclinth, Doclinth, DoclinthError
from doclinth._core import RETRY_ALL, RETRY_RATE_ONLY, backoff_seconds, should_retry

BASE = "https://api.test.doclinth"
API_KEY = "dl_test_abc"


def sync_client(**kwargs: Any) -> Doclinth:
    return Doclinth(API_KEY, base_url=BASE, **kwargs)


def async_client(**kwargs: Any) -> AsyncDoclinth:
    return AsyncDoclinth(API_KEY, base_url=BASE, **kwargs)


# ---------------------------------------------------------------------------
# Pure core helpers
# ---------------------------------------------------------------------------


def test_should_retry_429_always() -> None:
    assert should_retry(0, 2, 429, RETRY_RATE_ONLY) is True
    assert should_retry(0, 2, 429, RETRY_ALL) is True


def test_should_retry_5xx_only_when_policy_allows() -> None:
    assert should_retry(0, 2, 500, RETRY_ALL) is True
    assert should_retry(0, 2, 503, RETRY_RATE_ONLY) is False


def test_should_retry_network_only_when_policy_allows() -> None:
    exc = ConnectionError("boom")
    assert should_retry(0, 2, exc, RETRY_ALL) is True
    assert should_retry(0, 2, exc, RETRY_RATE_ONLY) is False


def test_should_retry_exhausted() -> None:
    assert should_retry(2, 2, 429, RETRY_ALL) is False
    assert should_retry(1, 2, 429, RETRY_ALL) is True


def test_backoff_honors_retry_after() -> None:
    with patch("doclinth._core.random.random", return_value=0.0):
        assert backoff_seconds(0, "3") == 3.0
        assert backoff_seconds(0, None) == 1.0  # 2**0
        assert backoff_seconds(3, None) == 8.0  # capped
        assert backoff_seconds(1, None) == 2.0


def test_backoff_jitter() -> None:
    with patch("doclinth._core.random.random", return_value=1.0):
        # jitter = 0.25
        assert backoff_seconds(0, None) == 1.25


# ---------------------------------------------------------------------------
# Integration with httpx / respx
# ---------------------------------------------------------------------------


@respx.mock
def test_retry_429_then_success() -> None:
    route = respx.post(f"{BASE}/v1/generate").mock(
        side_effect=[
            httpx.Response(429, json={"error": {"code": "rate_limited", "message": "slow"}}),
            httpx.Response(200, content=b"%PDF-ok"),
        ]
    )
    with patch("doclinth._client.time.sleep") as sleep:
        with sync_client(max_retries=2) as c:
            pdf = c.generate(template_id="tpl_1")
    assert pdf == b"%PDF-ok"
    assert route.call_count == 2
    assert sleep.called


@respx.mock
def test_retry_after_header_honored() -> None:
    respx.post(f"{BASE}/v1/generate").mock(
        side_effect=[
            httpx.Response(
                429,
                json={"error": {"code": "rate_limited", "message": "slow"}},
                headers={"retry-after": "3"},
            ),
            httpx.Response(200, content=b"%PDF"),
        ]
    )
    sleeps: list[float] = []

    def capture(seconds: float) -> None:
        sleeps.append(seconds)

    with patch("doclinth._client.time.sleep", side_effect=capture):
        with patch("doclinth._core.random.random", return_value=0.0):
            with sync_client(max_retries=2) as c:
                c.generate(template_id="tpl_1")
    assert sleeps
    assert sleeps[0] == 3.0


@respx.mock
def test_generate_retries_5xx() -> None:
    route = respx.post(f"{BASE}/v1/generate").mock(
        side_effect=[
            httpx.Response(500, json={"error": {"code": "error", "message": "boom"}}),
            httpx.Response(200, content=b"%PDF"),
        ]
    )
    with patch("doclinth._client.time.sleep"):
        with sync_client(max_retries=2) as c:
            assert c.generate(template_id="tpl_1") == b"%PDF"
    assert route.call_count == 2


@respx.mock
def test_get_retries_5xx() -> None:
    route = respx.get(f"{BASE}/v1/templates").mock(
        side_effect=[
            httpx.Response(503, content=b"unavailable"),
            httpx.Response(200, json={"data": []}),
        ]
    )
    with patch("doclinth._client.time.sleep"):
        with sync_client(max_retries=2) as c:
            assert c.templates.list() == []
    assert route.call_count == 2


@respx.mock
def test_templates_create_does_not_retry_5xx() -> None:
    route = respx.post(f"{BASE}/v1/templates").mock(
        return_value=httpx.Response(
            500, json={"error": {"code": "error", "message": "fail"}}
        )
    )
    with patch("doclinth._client.time.sleep") as sleep:
        with sync_client(max_retries=2) as c:
            with pytest.raises(DoclinthError) as ei:
                c.templates.create(prompt="invoice")
    assert ei.value.status == 500
    assert route.call_count == 1
    sleep.assert_not_called()


@respx.mock
def test_templates_create_retries_429() -> None:
    route = respx.post(f"{BASE}/v1/templates").mock(
        side_effect=[
            httpx.Response(
                429, json={"error": {"code": "rate_limited", "message": "slow"}}
            ),
            httpx.Response(
                200,
                json={
                    "id": "tpl_x",
                    "name": "N",
                    "description": None,
                    "sample_data": {},
                },
            ),
        ]
    )
    with patch("doclinth._client.time.sleep"):
        with sync_client(max_retries=2) as c:
            created = c.templates.create(prompt="x")
    assert created.id == "tpl_x"
    assert route.call_count == 2


@respx.mock
def test_templates_create_network_error_not_retried() -> None:
    def raise_connect(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    route = respx.post(f"{BASE}/v1/templates").mock(side_effect=raise_connect)
    with patch("doclinth._client.time.sleep") as sleep:
        with sync_client(max_retries=2) as c:
            with pytest.raises(DoclinthError) as ei:
                c.templates.create(prompt="x")
    assert ei.value.status == 0
    assert ei.value.code == "network_error"
    assert route.call_count == 1
    sleep.assert_not_called()


@respx.mock
def test_retries_exhausted_returns_last_status() -> None:
    route = respx.post(f"{BASE}/v1/generate").mock(
        return_value=httpx.Response(
            503, json={"error": {"code": "unavailable", "message": "down"}}
        )
    )
    with patch("doclinth._client.time.sleep"):
        with sync_client(max_retries=2) as c:
            with pytest.raises(DoclinthError) as ei:
                c.generate(template_id="tpl_1")
    # attempts: 0, 1, 2 → 3 total when max_retries=2
    assert route.call_count == 3
    assert ei.value.status == 503
    assert ei.value.code == "unavailable"


@respx.mock
@pytest.mark.asyncio
async def test_async_retry_429_then_success() -> None:
    respx.post(f"{BASE}/v1/generate").mock(
        side_effect=[
            httpx.Response(429, json={"error": {"code": "rate_limited", "message": "s"}}),
            httpx.Response(200, content=b"%PDF-a"),
        ]
    )
    with patch("doclinth._client.asyncio.sleep", return_value=None):
        async with async_client(max_retries=2) as c:
            pdf = await c.generate(template_id="tpl_1")
    assert pdf == b"%PDF-a"
