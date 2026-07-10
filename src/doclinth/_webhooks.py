"""Webhook signature verification (port of lib/webhooks.ts)."""

from __future__ import annotations

import hashlib
import hmac

WEBHOOK_SIGNATURE_HEADER = "X-Doclinth-Signature"


def verify_webhook(payload: bytes | str, signature: str, secret: str) -> bool:
    """Return True if ``signature`` is a valid HMAC-SHA256 of ``payload`` with ``secret``.

    Parameters
    ----------
    payload:
        The RAW request body (bytes preferred; ``str`` is encoded as UTF-8).
    signature:
        The ``X-Doclinth-Signature`` header value, format ``sha256=<hex>``.
    secret:
        The webhook signing secret (looks like ``whsec_…``).
    """
    if not isinstance(signature, str) or not signature.startswith("sha256="):
        return False
    expected_hex = signature[len("sha256=") :]
    if not expected_hex:
        return False
    # Reject non-hex / wrong length early so compare_digest never raises.
    try:
        int(expected_hex, 16)
    except ValueError:
        return False
    if len(expected_hex) != 64:
        return False

    body = payload.encode("utf-8") if isinstance(payload, str) else payload
    computed = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(computed, expected_hex.lower())
