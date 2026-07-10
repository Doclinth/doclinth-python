"""Transport-agnostic request building, retry policy, and error parsing."""

from __future__ import annotations

import json
import random
import uuid
from dataclasses import dataclass
from typing import Any

from doclinth._errors import DoclinthError

DEFAULT_MAX_RETRIES = 2
MAX_BACKOFF_SECONDS = 8.0


@dataclass(frozen=True)
class RetryPolicy:
    """Which failures a request may retry.

    GETs and idempotency-keyed POSTs are safe to retry on everything; a
    non-idempotent POST (templates.create) retries only on 429 — which the
    server raises *before* doing any work — never on a 5xx or a dropped
    connection that might have succeeded server-side.
    """

    server_errors: bool
    network: bool


RETRY_ALL = RetryPolicy(server_errors=True, network=True)
RETRY_RATE_ONLY = RetryPolicy(server_errors=False, network=False)


@dataclass(frozen=True)
class BuiltRequest:
    method: str
    url: str
    headers: dict[str, str]
    json_body: dict[str, Any] | None
    retry_policy: RetryPolicy


def auth_headers(api_key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {api_key}"}


def build_generate_body(
    *,
    template_id: str,
    data: dict[str, Any] | None,
    output: str,
    strict: bool | None,
    webhook_url: str | None,
    format: str | None,  # noqa: A002 — matches API field name
    landscape: bool | None,
    margins: dict[str, Any] | None,
    metadata: dict[str, Any] | None,
    filename: str | None,
    watermark: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build the POST /v1/generate JSON body.

    Only option keys the caller actually passed are included (except ``output``,
    which always has a value via its default).
    """
    options: dict[str, Any] = {"output": output}
    if strict is not None:
        options["strict"] = strict
    if webhook_url is not None:
        options["webhook_url"] = webhook_url
    if format is not None:
        options["format"] = format
    if landscape is not None:
        options["landscape"] = landscape
    if margins is not None:
        options["margins"] = margins
    if metadata is not None:
        options["metadata"] = metadata
    if filename is not None:
        options["filename"] = filename
    if watermark is not None:
        options["watermark"] = watermark

    return {
        "template_id": template_id,
        "data": data if data is not None else {},
        "options": options,
    }


def resolve_idempotency_key(
    idempotency_key: str | None,
    max_retries: int,
) -> str | None:
    """Return the caller's key, an auto UUID when retries are on, or None."""
    if idempotency_key is not None:
        return idempotency_key
    if max_retries > 0:
        return str(uuid.uuid4())
    return None


def build_request(
    *,
    method: str,
    base_url: str,
    path: str,
    api_key: str,
    json_body: dict[str, Any] | None = None,
    idempotency_key: str | None = None,
    retry_policy: RetryPolicy = RETRY_ALL,
    extra_headers: dict[str, str] | None = None,
) -> BuiltRequest:
    headers = auth_headers(api_key)
    if json_body is not None:
        headers["Content-Type"] = "application/json"
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    if extra_headers:
        headers.update(extra_headers)
    return BuiltRequest(
        method=method.upper(),
        url=f"{base_url}{path}",
        headers=headers,
        json_body=json_body,
        retry_policy=retry_policy,
    )


def should_retry(
    attempt: int,
    max_retries: int,
    status_or_exception: int | BaseException,
    policy: RetryPolicy,
) -> bool:
    """Return True if the caller should sleep and re-send."""
    if attempt >= max_retries:
        return False
    if isinstance(status_or_exception, BaseException):
        return policy.network
    status = status_or_exception
    # 429 is ALWAYS retryable (server rejects before doing work).
    if status == 429:
        return True
    if policy.server_errors and status >= 500:
        return True
    return False


def backoff_seconds(attempt: int, retry_after_header: str | None) -> float:
    """Exponential backoff capped at 8s, overridden by numeric Retry-After, plus jitter."""
    ra: float | None = None
    if retry_after_header is not None:
        try:
            ra = float(retry_after_header)
        except (TypeError, ValueError):
            ra = None
    if ra is not None and ra >= 0:
        base = ra
    else:
        base = min(float(2**attempt), MAX_BACKOFF_SECONDS)
    jitter = random.random() * 0.25  # 0–0.25s
    return base + jitter


def parse_error(status: int, body_bytes: bytes) -> DoclinthError:
    """Parse the API error envelope into a :class:`DoclinthError`."""
    code = "error"
    message = f"HTTP {status}"
    if body_bytes:
        try:
            payload = json.loads(body_bytes.decode("utf-8"))
            err = payload.get("error") if isinstance(payload, dict) else None
            if isinstance(err, dict):
                code = str(err.get("code") or "error")
                message = str(err.get("message") or message)
            elif isinstance(payload, dict) and "message" in payload:
                message = str(payload["message"])
        except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
            # Fall back to status text-ish default.
            text = body_bytes.decode("utf-8", errors="replace").strip()
            if text:
                message = text[:500]
    return DoclinthError(status=status, code=code, message=message)


def network_error(exc: BaseException) -> DoclinthError:
    return DoclinthError(status=0, code="network_error", message=str(exc))
