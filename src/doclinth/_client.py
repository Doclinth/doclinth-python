"""Sync and async Doclinth clients with resource namespaces."""

from __future__ import annotations

import asyncio
import json
import os
import time
from typing import Any, Literal, overload

import httpx

from doclinth._core import (
    DEFAULT_MAX_RETRIES,
    RETRY_ALL,
    RETRY_RATE_ONLY,
    backoff_seconds,
    build_generate_body,
    build_request,
    network_error,
    parse_error,
    resolve_idempotency_key,
    should_retry,
)
from doclinth._errors import DoclinthError, DoclinthTimeoutError
from doclinth._models import (
    CreatedTemplate,
    GenerationStatus,
    Margins,
    Metadata,
    QueuedGeneration,
    TemplateDetail,
    TemplateSummary,
    UrlResult,
    Watermark,
)

_DEFAULT_TIMEOUT = httpx.Timeout(60.0, connect=10.0)


def _resolve_base_url(base_url: str | None) -> str:
    base = base_url if base_url is not None else os.environ.get("DOCLINTH_BASE_URL")
    if not base:
        raise ValueError("Doclinth: `base_url` is required (or set DOCLINTH_BASE_URL).")
    return base.rstrip("/")


# ---------------------------------------------------------------------------
# Sync client
# ---------------------------------------------------------------------------


class _SyncTemplates:
    def __init__(self, client: Doclinth) -> None:
        self._client = client

    def list(self) -> list[TemplateSummary]:
        data = self._client._request_json("GET", "/v1/templates", retry_policy=RETRY_ALL)
        rows = data.get("data") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            rows = []
        return [TemplateSummary.model_validate(row) for row in rows]

    def get(self, template_id: str) -> TemplateDetail:
        if not template_id:
            raise ValueError("Doclinth: `template_id` is required.")
        data = self._client._request_json(
            "GET",
            f"/v1/templates/{template_id}",
            retry_policy=RETRY_ALL,
        )
        # Defensive defaults for optional lists.
        if isinstance(data, dict) and data.get("variables") is None:
            data = {**data, "variables": []}
        return TemplateDetail.model_validate(data)

    def create(
        self,
        prompt: str,
        *,
        quality: Literal["fast", "pro"] | None = None,
    ) -> CreatedTemplate:
        if not prompt:
            raise ValueError("Doclinth: `prompt` is required.")
        body: dict[str, Any] = {"prompt": prompt}
        if quality is not None:
            body["quality"] = quality
        data = self._client._request_json(
            "POST",
            "/v1/templates",
            json_body=body,
            retry_policy=RETRY_RATE_ONLY,
        )
        return CreatedTemplate.model_validate(data)


class _SyncGenerations:
    def __init__(self, client: Doclinth) -> None:
        self._client = client

    def get(self, generation_id: str) -> GenerationStatus:
        if not generation_id:
            raise ValueError("Doclinth: `generation_id` is required.")
        data = self._client._request_json(
            "GET",
            f"/v1/generations/{generation_id}",
            retry_policy=RETRY_ALL,
        )
        if isinstance(data, dict) and data.get("warnings") is None:
            data = {**data, "warnings": []}
        return GenerationStatus.model_validate(data)


class Doclinth:
    """Synchronous Doclinth client."""

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str | None = None,
        max_retries: int = DEFAULT_MAX_RETRIES,
        timeout: httpx.Timeout | float | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("Doclinth: `api_key` is required.")
        self._api_key = api_key
        self._base_url = _resolve_base_url(base_url)
        self._max_retries = max_retries
        self._owns_client = http_client is None
        if http_client is not None:
            self._http = http_client
        else:
            self._http = httpx.Client(
                timeout=timeout if timeout is not None else _DEFAULT_TIMEOUT,
            )
        self.templates = _SyncTemplates(self)
        self.generations = _SyncGenerations(self)

    def close(self) -> None:
        if self._owns_client:
            self._http.close()

    def __enter__(self) -> Doclinth:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    @overload
    def generate(
        self,
        template_id: str,
        *,
        data: dict[str, Any] | None = ...,
        output: Literal["binary"] = ...,
        strict: bool | None = ...,
        webhook_url: None = ...,
        format: Literal["A4", "Letter"] | None = ...,
        landscape: bool | None = ...,
        margins: Margins | None = ...,
        metadata: Metadata | None = ...,
        filename: str | None = ...,
        watermark: Watermark | None = ...,
        idempotency_key: str | None = ...,
    ) -> bytes: ...

    @overload
    def generate(
        self,
        template_id: str,
        *,
        data: dict[str, Any] | None = ...,
        output: Literal["url"],
        strict: bool | None = ...,
        webhook_url: None = ...,
        format: Literal["A4", "Letter"] | None = ...,
        landscape: bool | None = ...,
        margins: Margins | None = ...,
        metadata: Metadata | None = ...,
        filename: str | None = ...,
        watermark: Watermark | None = ...,
        idempotency_key: str | None = ...,
    ) -> UrlResult: ...

    @overload
    def generate(
        self,
        template_id: str,
        *,
        data: dict[str, Any] | None = ...,
        output: Literal["binary", "url"] = ...,
        strict: bool | None = ...,
        webhook_url: str,
        format: Literal["A4", "Letter"] | None = ...,
        landscape: bool | None = ...,
        margins: Margins | None = ...,
        metadata: Metadata | None = ...,
        filename: str | None = ...,
        watermark: Watermark | None = ...,
        idempotency_key: str | None = ...,
    ) -> QueuedGeneration: ...

    def generate(
        self,
        template_id: str,
        *,
        data: dict[str, Any] | None = None,
        output: Literal["binary", "url"] = "binary",
        strict: bool | None = None,
        webhook_url: str | None = None,
        format: Literal["A4", "Letter"] | None = None,  # noqa: A002
        landscape: bool | None = None,
        margins: Margins | None = None,
        metadata: Metadata | None = None,
        filename: str | None = None,
        watermark: Watermark | None = None,
        idempotency_key: str | None = None,
    ) -> bytes | UrlResult | QueuedGeneration:
        if not template_id:
            raise ValueError("Doclinth: `template_id` is required.")

        body = build_generate_body(
            template_id=template_id,
            data=data,
            output=output,
            strict=strict,
            webhook_url=webhook_url,
            format=format,
            landscape=landscape,
            margins={**margins} if margins is not None else None,
            metadata={**metadata} if metadata is not None else None,
            filename=filename,
            watermark={**watermark} if watermark is not None else None,
        )
        key = resolve_idempotency_key(idempotency_key, self._max_retries)
        status, content, _headers = self._request(
            "POST",
            "/v1/generate",
            json_body=body,
            idempotency_key=key,
            retry_policy=RETRY_ALL,
        )

        if webhook_url is not None or status == 202:
            return QueuedGeneration.model_validate(json.loads(content.decode("utf-8")))
        if output == "url":
            return UrlResult.model_validate(json.loads(content.decode("utf-8")))
        return content

    def wait_for_generation(
        self,
        generation_id: str,
        *,
        timeout: float = 120.0,
        poll_interval: float = 2.0,
    ) -> GenerationStatus:
        if not generation_id:
            raise ValueError("Doclinth: `generation_id` is required.")
        deadline = time.monotonic() + timeout
        while True:
            try:
                return self.generations.get(generation_id)
            except DoclinthError as e:
                if e.status == 404 and e.code == "generation_not_found":
                    if time.monotonic() >= deadline:
                        raise DoclinthTimeoutError(
                            status=0,
                            code="timeout",
                            message=(
                                f"Generation {generation_id} not finished after {timeout}s"
                            ),
                        ) from e
                    time.sleep(poll_interval)
                    continue
                raise

    # -- transport ------------------------------------------------------------

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
        retry_policy: Any = RETRY_ALL,
    ) -> tuple[int, bytes, httpx.Headers]:
        built = build_request(
            method=method,
            base_url=self._base_url,
            path=path,
            api_key=self._api_key,
            json_body=json_body,
            idempotency_key=idempotency_key,
            retry_policy=retry_policy,
        )
        attempt = 0
        while True:
            try:
                response = self._http.request(
                    built.method,
                    built.url,
                    headers=built.headers,
                    json=built.json_body,
                )
            except httpx.RequestError as exc:
                if should_retry(attempt, self._max_retries, exc, built.retry_policy):
                    time.sleep(backoff_seconds(attempt, None))
                    attempt += 1
                    continue
                raise network_error(exc) from exc

            if response.is_success:
                return response.status_code, response.content, response.headers

            if should_retry(
                attempt,
                self._max_retries,
                response.status_code,
                built.retry_policy,
            ):
                time.sleep(
                    backoff_seconds(attempt, response.headers.get("retry-after"))
                )
                attempt += 1
                continue

            raise parse_error(response.status_code, response.content)

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        retry_policy: Any = RETRY_ALL,
    ) -> Any:
        _status, content, _headers = self._request(
            method,
            path,
            json_body=json_body,
            retry_policy=retry_policy,
        )
        if not content:
            return {}
        return json.loads(content.decode("utf-8"))


# ---------------------------------------------------------------------------
# Async client
# ---------------------------------------------------------------------------


class _AsyncTemplates:
    def __init__(self, client: AsyncDoclinth) -> None:
        self._client = client

    async def list(self) -> list[TemplateSummary]:
        data = await self._client._request_json(
            "GET", "/v1/templates", retry_policy=RETRY_ALL
        )
        rows = data.get("data") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            rows = []
        return [TemplateSummary.model_validate(row) for row in rows]

    async def get(self, template_id: str) -> TemplateDetail:
        if not template_id:
            raise ValueError("Doclinth: `template_id` is required.")
        data = await self._client._request_json(
            "GET",
            f"/v1/templates/{template_id}",
            retry_policy=RETRY_ALL,
        )
        if isinstance(data, dict) and data.get("variables") is None:
            data = {**data, "variables": []}
        return TemplateDetail.model_validate(data)

    async def create(
        self,
        prompt: str,
        *,
        quality: Literal["fast", "pro"] | None = None,
    ) -> CreatedTemplate:
        if not prompt:
            raise ValueError("Doclinth: `prompt` is required.")
        body: dict[str, Any] = {"prompt": prompt}
        if quality is not None:
            body["quality"] = quality
        data = await self._client._request_json(
            "POST",
            "/v1/templates",
            json_body=body,
            retry_policy=RETRY_RATE_ONLY,
        )
        return CreatedTemplate.model_validate(data)


class _AsyncGenerations:
    def __init__(self, client: AsyncDoclinth) -> None:
        self._client = client

    async def get(self, generation_id: str) -> GenerationStatus:
        if not generation_id:
            raise ValueError("Doclinth: `generation_id` is required.")
        data = await self._client._request_json(
            "GET",
            f"/v1/generations/{generation_id}",
            retry_policy=RETRY_ALL,
        )
        if isinstance(data, dict) and data.get("warnings") is None:
            data = {**data, "warnings": []}
        return GenerationStatus.model_validate(data)


class AsyncDoclinth:
    """Asynchronous Doclinth client (httpx.AsyncClient)."""

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str | None = None,
        max_retries: int = DEFAULT_MAX_RETRIES,
        timeout: httpx.Timeout | float | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("Doclinth: `api_key` is required.")
        self._api_key = api_key
        self._base_url = _resolve_base_url(base_url)
        self._max_retries = max_retries
        self._owns_client = http_client is None
        if http_client is not None:
            self._http = http_client
        else:
            self._http = httpx.AsyncClient(
                timeout=timeout if timeout is not None else _DEFAULT_TIMEOUT,
            )
        self.templates = _AsyncTemplates(self)
        self.generations = _AsyncGenerations(self)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._http.aclose()

    async def __aenter__(self) -> AsyncDoclinth:
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.aclose()

    @overload
    async def generate(
        self,
        template_id: str,
        *,
        data: dict[str, Any] | None = ...,
        output: Literal["binary"] = ...,
        strict: bool | None = ...,
        webhook_url: None = ...,
        format: Literal["A4", "Letter"] | None = ...,
        landscape: bool | None = ...,
        margins: Margins | None = ...,
        metadata: Metadata | None = ...,
        filename: str | None = ...,
        watermark: Watermark | None = ...,
        idempotency_key: str | None = ...,
    ) -> bytes: ...

    @overload
    async def generate(
        self,
        template_id: str,
        *,
        data: dict[str, Any] | None = ...,
        output: Literal["url"],
        strict: bool | None = ...,
        webhook_url: None = ...,
        format: Literal["A4", "Letter"] | None = ...,
        landscape: bool | None = ...,
        margins: Margins | None = ...,
        metadata: Metadata | None = ...,
        filename: str | None = ...,
        watermark: Watermark | None = ...,
        idempotency_key: str | None = ...,
    ) -> UrlResult: ...

    @overload
    async def generate(
        self,
        template_id: str,
        *,
        data: dict[str, Any] | None = ...,
        output: Literal["binary", "url"] = ...,
        strict: bool | None = ...,
        webhook_url: str,
        format: Literal["A4", "Letter"] | None = ...,
        landscape: bool | None = ...,
        margins: Margins | None = ...,
        metadata: Metadata | None = ...,
        filename: str | None = ...,
        watermark: Watermark | None = ...,
        idempotency_key: str | None = ...,
    ) -> QueuedGeneration: ...

    async def generate(
        self,
        template_id: str,
        *,
        data: dict[str, Any] | None = None,
        output: Literal["binary", "url"] = "binary",
        strict: bool | None = None,
        webhook_url: str | None = None,
        format: Literal["A4", "Letter"] | None = None,  # noqa: A002
        landscape: bool | None = None,
        margins: Margins | None = None,
        metadata: Metadata | None = None,
        filename: str | None = None,
        watermark: Watermark | None = None,
        idempotency_key: str | None = None,
    ) -> bytes | UrlResult | QueuedGeneration:
        if not template_id:
            raise ValueError("Doclinth: `template_id` is required.")

        body = build_generate_body(
            template_id=template_id,
            data=data,
            output=output,
            strict=strict,
            webhook_url=webhook_url,
            format=format,
            landscape=landscape,
            margins={**margins} if margins is not None else None,
            metadata={**metadata} if metadata is not None else None,
            filename=filename,
            watermark={**watermark} if watermark is not None else None,
        )
        key = resolve_idempotency_key(idempotency_key, self._max_retries)
        status, content, _headers = await self._request(
            "POST",
            "/v1/generate",
            json_body=body,
            idempotency_key=key,
            retry_policy=RETRY_ALL,
        )

        if webhook_url is not None or status == 202:
            return QueuedGeneration.model_validate(json.loads(content.decode("utf-8")))
        if output == "url":
            return UrlResult.model_validate(json.loads(content.decode("utf-8")))
        return content

    async def wait_for_generation(
        self,
        generation_id: str,
        *,
        timeout: float = 120.0,
        poll_interval: float = 2.0,
    ) -> GenerationStatus:
        if not generation_id:
            raise ValueError("Doclinth: `generation_id` is required.")
        deadline = time.monotonic() + timeout
        while True:
            try:
                return await self.generations.get(generation_id)
            except DoclinthError as e:
                if e.status == 404 and e.code == "generation_not_found":
                    if time.monotonic() >= deadline:
                        raise DoclinthTimeoutError(
                            status=0,
                            code="timeout",
                            message=(
                                f"Generation {generation_id} not finished after {timeout}s"
                            ),
                        ) from e
                    await asyncio.sleep(poll_interval)
                    continue
                raise

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
        retry_policy: Any = RETRY_ALL,
    ) -> tuple[int, bytes, httpx.Headers]:
        built = build_request(
            method=method,
            base_url=self._base_url,
            path=path,
            api_key=self._api_key,
            json_body=json_body,
            idempotency_key=idempotency_key,
            retry_policy=retry_policy,
        )
        attempt = 0
        while True:
            try:
                response = await self._http.request(
                    built.method,
                    built.url,
                    headers=built.headers,
                    json=built.json_body,
                )
            except httpx.RequestError as exc:
                if should_retry(attempt, self._max_retries, exc, built.retry_policy):
                    await asyncio.sleep(backoff_seconds(attempt, None))
                    attempt += 1
                    continue
                raise network_error(exc) from exc

            if response.is_success:
                return response.status_code, response.content, response.headers

            if should_retry(
                attempt,
                self._max_retries,
                response.status_code,
                built.retry_policy,
            ):
                await asyncio.sleep(
                    backoff_seconds(attempt, response.headers.get("retry-after"))
                )
                attempt += 1
                continue

            raise parse_error(response.status_code, response.content)

    async def _request_json(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        retry_policy: Any = RETRY_ALL,
    ) -> Any:
        _status, content, _headers = await self._request(
            method,
            path,
            json_body=json_body,
            retry_policy=retry_policy,
        )
        if not content:
            return {}
        return json.loads(content.decode("utf-8"))
