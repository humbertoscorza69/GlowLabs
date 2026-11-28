"""Unit tests for the deterministic snapshot generator (no database)."""

from glowlabs.domain.snapshot import SCHEMA_VERSION, build_snapshot, canonical_json, sha256_hex

BRAND = {
    "id": "11111111-1111-1111-1111-111111111111",
    "organization_id": "22222222-2222-2222-2222-222222222222",
    "version": 3,
    "name": "  Café   Lumen ",
    "slug": "cafe-lumen",
    "industry": "Specialty coffee",
    "description": "Neighbourhood coffee shop with its own roastery.",
    "audience": "Remote workers",
    "primary_locale": "es-ES",
    "website_url": "https://cafelumen.test",
    "instagram_handle": "@CafeLumen",
}


def test_same_input_gives_identical_bytes():
    assert canonical_json(build_snapshot(BRAND)) == canonical_json(build_snapshot(dict(BRAND)))


def test_result_is_versioned_and_normalized():
    result = build_snapshot(BRAND)
    assert result["schema_version"] == SCHEMA_VERSION
    assert result["generator_version"]
    assert result["brand"]["profile"]["name"] == "Café Lumen"
    assert result["brand"]["profile"]["instagram_handle"] == "cafelumen"
    assert result["validation"]["status"] == "valid"
    assert result["completeness"]["percent"] == 100


def test_unicode_composition_does_not_change_the_hash():
    decomposed = {**BRAND, "name": "Café Lumen"}  # e + combining acute
    assert build_snapshot(decomposed)["profile_hash"] == build_snapshot(BRAND)["profile_hash"]


def test_changed_data_changes_the_hash():
    other = build_snapshot({**BRAND, "industry": "Bakery"})
    assert other["profile_hash"] != build_snapshot(BRAND)["profile_hash"]
    assert sha256_hex(other) != sha256_hex(build_snapshot(BRAND))


def test_validation_reports_stable_codes():
    result = build_snapshot(
        {**BRAND, "description": None, "primary_locale": "spanish", "website_url": "not a url"}
    )
    issues = {(i["field"], i["code"], i["severity"]) for i in result["validation"]["issues"]}
    assert ("description", "recommended_missing", "warning") in issues
    assert ("primary_locale", "invalid_format", "error") in issues
    assert ("website_url", "invalid_format", "error") in issues
    assert result["validation"]["status"] == "invalid"
    assert result["validation"]["error_count"] == 2
