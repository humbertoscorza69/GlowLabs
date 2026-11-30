"""Canonical fingerprint of a metered operation request (docs/budgets.md).

An operation key is bound to *what was asked*, not only to its price: reusing
a key with different inputs is a conflict, never a silent replay. Only the
fingerprint is stored; the request itself is not.

Supported input contract for ``request`` (anything else is refused with
``UnsupportedRequest`` before a reservation is made):

==================  =========================================================
``None``            null
``bool``            true / false
``int``             exact integer
``str``             exact code points, no normalization
``Decimal``         finite; numerically equal values are equal (1.0 == 1.00)
``UUID``            canonical lower-case form
``date``            ISO 8601
``datetime``        timezone-aware only; compared as the same instant in UTC
``bytes``           by content
``list`` / tuple    ordered sequence
``dict``            string keys not starting with ``$``; key order ignored
==================  =========================================================

``float`` is refused: binary fractions make "the same amount" ambiguous; use
``Decimal`` or ``str``. Sets and arbitrary objects are refused: no defined
order or content. Values of different types never compare equal (``1``,
``"1"`` and ``Decimal("1")`` are three different requests).

The fingerprint also covers the organization and the operation key, so equal
requests of different tenants or operations cannot be correlated through it.
It is a plain hash, not a keyed one: someone who can read a tenant's rows
could test guesses for a low-entropy request.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

VERSION = "v1"
MAX_DEPTH = 32
DEFAULT_OPERATION_TYPE = "generic"


class UnsupportedRequest(ValueError):
    """The request holds a value outside the supported input contract."""

    code = "request_not_canonicalizable"


def _decimal(value: Decimal) -> str:
    if not value.is_finite():
        raise UnsupportedRequest("non-finite Decimal")
    if value == 0:
        return "0"
    return format(value.normalize(), "f")


def canonical(value: Any, _depth: int = 0) -> Any:
    """JSON-ready form in which equal requests are equal and unequal ones differ."""
    if _depth > MAX_DEPTH:
        raise UnsupportedRequest(f"nesting deeper than {MAX_DEPTH}")
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, int):
        return {"$int": str(value)}
    if isinstance(value, Decimal):
        return {"$decimal": _decimal(value)}
    if isinstance(value, UUID):
        return {"$uuid": str(value)}
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise UnsupportedRequest("datetime without a time zone")
        return {"$datetime": value.astimezone(timezone.utc).isoformat(timespec="microseconds")}
    if isinstance(value, date):
        return {"$date": value.isoformat()}
    if isinstance(value, (bytes, bytearray)):
        return {"$bytes": hashlib.sha256(bytes(value)).hexdigest()}
    if isinstance(value, (list, tuple)):
        return [canonical(item, _depth + 1) for item in value]
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str) or key.startswith("$"):
                raise UnsupportedRequest("dict keys must be strings not starting with '$'")
            out[key] = canonical(item, _depth + 1)
        return out
    raise UnsupportedRequest(f"unsupported type {type(value).__name__}")


def request_fingerprint(
    *,
    org_id: UUID,
    operation_key: str,
    operation_type: str,
    operation_version: int,
    category: str,
    provider: str | None,
    amount: Decimal,
    currency: str,
    job_id: UUID | None,
    request: Any,
) -> str:
    if not operation_type or not isinstance(operation_type, str):
        raise UnsupportedRequest("operation type is required")
    if isinstance(operation_version, bool) or not isinstance(operation_version, int) or operation_version < 1:
        raise UnsupportedRequest("operation version must be a positive integer")
    envelope = {
        "fingerprint": VERSION,
        "organization": str(org_id),
        "operation_key": operation_key,
        "operation": {"type": operation_type, "version": str(operation_version)},
        "category": category,
        "provider": provider,
        "amount": _decimal(amount),
        "currency": currency,
        "job": str(job_id) if job_id else None,
        "request": canonical(request),
    }
    encoded = json.dumps(envelope, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    try:
        digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    except UnicodeEncodeError as error:  # lone surrogate: not valid text
        raise UnsupportedRequest("text that is not valid Unicode") from error
    return f"{VERSION}:{digest}"
