"""Webhook signature verification tests."""

from __future__ import annotations

import hashlib
import hmac

from doclinth import WEBHOOK_SIGNATURE_HEADER, verify_webhook


def _sign(secret: str, body: bytes) -> str:
    hexdigest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return f"sha256={hexdigest}"


def test_header_constant() -> None:
    assert WEBHOOK_SIGNATURE_HEADER == "X-Doclinth-Signature"


def test_valid_signature_bytes() -> None:
    secret = "whsec_testsecret"
    body = b'{"generation_id":"g1","status":"success"}'
    sig = _sign(secret, body)
    assert verify_webhook(body, sig, secret) is True


def test_valid_signature_str_payload() -> None:
    secret = "whsec_testsecret"
    body_str = '{"ok":true}'
    sig = _sign(secret, body_str.encode("utf-8"))
    assert verify_webhook(body_str, sig, secret) is True


def test_tampered_body() -> None:
    secret = "whsec_testsecret"
    body = b'{"generation_id":"g1"}'
    sig = _sign(secret, body)
    assert verify_webhook(b'{"generation_id":"g2"}', sig, secret) is False


def test_wrong_secret() -> None:
    secret = "whsec_testsecret"
    body = b'{"a":1}'
    sig = _sign(secret, body)
    assert verify_webhook(body, sig, "whsec_other") is False


def test_malformed_header_no_prefix() -> None:
    secret = "whsec_x"
    body = b"{}"
    assert verify_webhook(body, "not-a-sig", secret) is False


def test_malformed_header_non_hex() -> None:
    assert verify_webhook(b"{}", "sha256=zzzz", "whsec_x") is False


def test_malformed_header_empty() -> None:
    assert verify_webhook(b"{}", "sha256=", "whsec_x") is False


def test_malformed_header_wrong_type() -> None:
    # type: ignore[arg-type]
    assert verify_webhook(b"{}", None, "whsec_x") is False  # type: ignore[arg-type]
