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
``Decimal``         finite; exact value: 1.0 == 1.00, -0 == 0, no rounding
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

Versions. The stored value starts with the version of the canonical form that
produced it. A stored fingerprint is never recomputed or reinterpreted.

``v2`` (current)
    A ``Decimal`` is written from its sign, digits and exponent as
    ``<coefficient>e<exponent>`` with trailing zeros of the coefficient moved
    into the exponent (``1.50`` -> ``15e-1``; any zero -> ``0``). No decimal
    arithmetic is involved, so the result does not depend on the precision,
    rounding mode, exponent limits or traps of the active decimal context,
    and its length does not grow with the exponent.
``v1`` (migration 0007 only; review finding FND-R2a)
    Used ``Decimal.normalize()``, which rounds to the active context: two
    different request values could share a fingerprint and one value could
    get two. Nothing is written in ``v1`` any more. A stored ``v1``
    fingerprint is compared only through ``fingerprint_as_stored`` and only
    with a request that holds no ``Decimal``: for such a request ``v1`` was
    exact, and a match proves the stored request held no ``Decimal`` either.
    A request that holds a ``Decimal`` cannot be verified against ``v1``.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from decimal import Context, Decimal
from typing import Any
from uuid import UUID

VERSION = "v2"
_V1 = "v1"
# v1 wrote the amount through normalize(); with this much precision that is
# exact for any amount the reservation table can hold (numeric(18, 6)).
_V1_AMOUNT_CONTEXT = Context(prec=60)
MAX_DEPTH = 32
DEFAULT_OPERATION_TYPE = "generic"


class UnsupportedRequest(ValueError):
    """The request holds a value outside the supported input contract."""

    code = "request_not_canonicalizable"


def _decimal(value: Decimal) -> str:
    """Exact text of a finite Decimal, the same for numerically equal values.
    Works on the stored digits only: no arithmetic, no decimal context."""
    sign, digits, exponent = value.as_tuple()
    if not isinstance(exponent, int):
        raise UnsupportedRequest("non-finite Decimal")
    end = len(digits)
    while end and digits[end - 1] == 0:
        end -= 1
    start = 0
    while start < end and digits[start] == 0:
        start += 1
    if start == end:
        return "0"  # every zero, of either sign and any exponent
    coefficient = "".join(map(str, digits[start:end]))
    return f"{'-' if sign else ''}{coefficient}e{exponent + len(digits) - end}"


def _decimal_v1_amount(value: Decimal) -> str:
    if not value.is_finite():
        raise UnsupportedRequest("non-finite Decimal")
    if value.is_zero():
        return "0"
    return format(value.normalize(_V1_AMOUNT_CONTEXT), "f")


def holds_decimal(value: Any) -> bool:
    if isinstance(value, Decimal):
        return True
    if isinstance(value, (list, tuple)):
        return any(holds_decimal(item) for item in value)
    if isinstance(value, dict):
        return any(holds_decimal(item) for item in value.values())
    return False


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


def fingerprint_as_stored(stored: str, **fields: Any) -> str | None:
    """Fingerprint of this request in the version of ``stored``, to compare
    with it. ``None`` when that version cannot verify this request (a ``v1``
    fingerprint and a request holding a ``Decimal``, or an unknown version):
    the caller must then treat the key as unusable, never as a match."""
    version = stored.partition(":")[0]
    if version == VERSION:
        return request_fingerprint(**fields)
    if version == _V1 and not holds_decimal(fields["request"]):
        return request_fingerprint(**fields, _version=_V1)
    return None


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
    _version: str = VERSION,
) -> str:
    if not operation_type or not isinstance(operation_type, str):
        raise UnsupportedRequest("operation type is required")
    if isinstance(operation_version, bool) or not isinstance(operation_version, int) or operation_version < 1:
        raise UnsupportedRequest("operation version must be a positive integer")
    envelope = {
        "fingerprint": _version,
        "organization": str(org_id),
        "operation_key": operation_key,
        "operation": {"type": operation_type, "version": str(operation_version)},
        "category": category,
        "provider": provider,
        "amount": _decimal(amount) if _version == VERSION else _decimal_v1_amount(amount),
        "currency": currency,
        "job": str(job_id) if job_id else None,
        "request": canonical(request),
    }
    encoded = json.dumps(envelope, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    try:
        digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    except UnicodeEncodeError as error:  # lone surrogate: not valid text
        raise UnsupportedRequest("text that is not valid Unicode") from error
    return f"{_version}:{digest}"
