"""Doclinth SDK exceptions."""

from __future__ import annotations


class DoclinthError(Exception):
    """Raised for any non-2xx response (or network failure with ``status=0``)."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message

    def __str__(self) -> str:
        return self.message

    def __repr__(self) -> str:
        return (
            f"DoclinthError(status={self.status!r}, code={self.code!r}, "
            f"message={self.message!r})"
        )


class DoclinthTimeoutError(DoclinthError):
    """Raised by :meth:`~doclinth.Doclinth.wait_for_generation` when the deadline is exceeded."""
