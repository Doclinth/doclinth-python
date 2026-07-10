"""wait_for_generation polling helper tests."""

from __future__ import annotations

from unittest.mock import patch

import httpx
import pytest
import respx

from doclinth import AsyncDoclinth, Doclinth, DoclinthError, DoclinthTimeoutError

BASE = "https://api.test.doclinth"
API_KEY = "dl_test_abc"


@respx.mock
def test_wait_polls_through_not_found_then_success() -> None:
    route = respx.get(f"{BASE}/v1/generations/gen_1").mock(
        side_effect=[
            httpx.Response(
                404,
                json={
                    "error": {
                        "code": "generation_not_found",
                        "message": "not ready",
                    }
                },
            ),
            httpx.Response(
                404,
                json={
                    "error": {
                        "code": "generation_not_found",
                        "message": "not ready",
                    }
                },
            ),
            httpx.Response(
                200,
                json={
                    "id": "gen_1",
                    "status": "success",
                    "error_code": None,
                    "duration_ms": 80,
                    "created_at": "t",
                    "warnings": [],
                },
            ),
        ]
    )
    with patch("doclinth._client.time.sleep"):
        with Doclinth(API_KEY, base_url=BASE) as c:
            status = c.wait_for_generation("gen_1", timeout=30.0, poll_interval=0.01)
    assert status.status == "success"
    assert route.call_count == 3


@respx.mock
def test_wait_other_error_reraises() -> None:
    respx.get(f"{BASE}/v1/generations/gen_1").mock(
        return_value=httpx.Response(
            401,
            json={"error": {"code": "unauthorized", "message": "bad key"}},
        )
    )
    with Doclinth(API_KEY, base_url=BASE, max_retries=0) as c:
        with pytest.raises(DoclinthError) as ei:
            c.wait_for_generation("gen_1", timeout=5.0, poll_interval=0.01)
    assert ei.value.code == "unauthorized"
    assert not isinstance(ei.value, DoclinthTimeoutError)


@respx.mock
def test_wait_timeout() -> None:
    respx.get(f"{BASE}/v1/generations/gen_1").mock(
        return_value=httpx.Response(
            404,
            json={
                "error": {
                    "code": "generation_not_found",
                    "message": "not ready",
                }
            },
        )
    )
    # Force deadline exceeded immediately after first 404.
    times = iter([0.0, 1000.0])  # start, then past deadline

    with patch("doclinth._client.time.monotonic", side_effect=lambda: next(times)):
        with patch("doclinth._client.time.sleep"):
            with Doclinth(API_KEY, base_url=BASE) as c:
                with pytest.raises(DoclinthTimeoutError) as ei:
                    c.wait_for_generation("gen_1", timeout=1.0, poll_interval=0.01)
    assert ei.value.code == "timeout"
    assert "gen_1" in ei.value.message


@respx.mock
@pytest.mark.asyncio
async def test_async_wait_success() -> None:
    respx.get(f"{BASE}/v1/generations/gen_2").mock(
        side_effect=[
            httpx.Response(
                404,
                json={
                    "error": {
                        "code": "generation_not_found",
                        "message": "not ready",
                    }
                },
            ),
            httpx.Response(
                200,
                json={
                    "id": "gen_2",
                    "status": "error",
                    "error_code": "render_error",
                    "duration_ms": 10,
                    "created_at": "t",
                    "warnings": [],
                },
            ),
        ]
    )
    with patch("doclinth._client.asyncio.sleep", return_value=None):
        async with AsyncDoclinth(API_KEY, base_url=BASE) as c:
            status = await c.wait_for_generation(
                "gen_2", timeout=30.0, poll_interval=0.01
            )
    assert status.status == "error"
    assert status.error_code == "render_error"
