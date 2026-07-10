"""Official Python SDK for the Doclinth PDF generation API."""

from __future__ import annotations

from doclinth._client import AsyncDoclinth, Doclinth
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
from doclinth._webhooks import WEBHOOK_SIGNATURE_HEADER, verify_webhook

__version__ = "0.1.0"

__all__ = [
    "AsyncDoclinth",
    "CreatedTemplate",
    "Doclinth",
    "DoclinthError",
    "DoclinthTimeoutError",
    "GenerationStatus",
    "Margins",
    "Metadata",
    "QueuedGeneration",
    "TemplateDetail",
    "TemplateSummary",
    "UrlResult",
    "WEBHOOK_SIGNATURE_HEADER",
    "Watermark",
    "__version__",
    "verify_webhook",
]
