"""Deterministic ``brand_snapshot`` generator. Pure functions, no I/O, no AI.

Same brand data in, byte-identical JSON out: no timestamps, no random values,
no job identifiers inside the result. The result records which version of the
schema and of this generator produced it.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from typing import Any

SCHEMA_VERSION = "brand_snapshot.v1"
GENERATOR_VERSION = "1.0.0"

STAGES = ("normalize", "validate", "assemble")

_PROFILE_FIELDS = (
    "name",
    "slug",
    "industry",
    "description",
    "audience",
    "primary_locale",
    "website_url",
    "instagram_handle",
)
_REQUIRED = ("name", "slug")
_RECOMMENDED = ("industry", "description", "audience", "primary_locale")

_LOCALE_RE = re.compile(r"^[a-z]{2,3}(-[A-Z]{2})?$")
_URL_RE = re.compile(r"^https?://[^\s/]+\.[^\s/]+(/\S*)?$")
_HANDLE_RE = re.compile(r"^[a-z0-9._]{1,30}$")
_SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def canonical_json(value: Any) -> str:
    """Stable serialization used for hashing and equality."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_hex(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    text = unicodedata.normalize("NFC", str(value))
    text = " ".join(text.split())
    return text or None


def normalize_profile(brand: dict[str, Any]) -> dict[str, str | None]:
    profile = {field: _clean(brand.get(field)) for field in _PROFILE_FIELDS}
    handle = profile["instagram_handle"]
    if handle:
        profile["instagram_handle"] = handle.lstrip("@").lower()
    return profile


def validate_profile(profile: dict[str, str | None]) -> list[dict[str, str]]:
    """Issues carry stable codes; the UI translates them."""
    issues: list[dict[str, str]] = []

    def add(field: str, code: str, severity: str) -> None:
        issues.append({"field": field, "code": code, "severity": severity})

    for field in _REQUIRED:
        if not profile[field]:
            add(field, "required_missing", "error")
    for field in _RECOMMENDED:
        if not profile[field]:
            add(field, "recommended_missing", "warning")

    if profile["slug"] and not _SLUG_RE.match(profile["slug"]):
        add("slug", "invalid_format", "error")
    if profile["primary_locale"] and not _LOCALE_RE.match(profile["primary_locale"]):
        add("primary_locale", "invalid_format", "error")
    if profile["website_url"] and not _URL_RE.match(profile["website_url"]):
        add("website_url", "invalid_format", "error")
    if profile["instagram_handle"] and not _HANDLE_RE.match(profile["instagram_handle"]):
        add("instagram_handle", "invalid_format", "error")
    if profile["description"] and len(profile["description"]) < 20:
        add("description", "too_short", "warning")

    return sorted(issues, key=lambda i: (i["field"], i["code"]))


def build_snapshot(brand: dict[str, Any]) -> dict[str, Any]:
    profile = normalize_profile(brand)
    issues = validate_profile(profile)
    errors = sum(1 for i in issues if i["severity"] == "error")
    warnings = len(issues) - errors
    filled = sum(1 for field in _PROFILE_FIELDS if profile[field])
    return {
        "schema_version": SCHEMA_VERSION,
        "generator_version": GENERATOR_VERSION,
        "brand": {
            "id": str(brand["id"]),
            "organization_id": str(brand["organization_id"]),
            "version": int(brand["version"]),
            "profile": profile,
        },
        "validation": {
            "status": "invalid" if errors else ("valid_with_warnings" if warnings else "valid"),
            "error_count": errors,
            "warning_count": warnings,
            "issues": issues,
        },
        "completeness": {
            "filled_fields": filled,
            "total_fields": len(_PROFILE_FIELDS),
            "percent": round(100 * filled / len(_PROFILE_FIELDS)),
        },
        "profile_hash": sha256_hex(profile),
    }
