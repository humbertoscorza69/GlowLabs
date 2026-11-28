"""Contract drift check: the committed OpenAPI document must be the one the
code produces, and every JSON endpoint must declare its response shape."""

import json

from glowlabs.api.openapi import CONTRACT_PATH, render

REGENERATE = "API models changed. Run scripts\\contract.ps1 and commit the result."


def test_committed_contract_matches_the_code():
    assert CONTRACT_PATH.is_file(), REGENERATE
    assert CONTRACT_PATH.read_text(encoding="utf-8") == render(), REGENERATE


def test_every_json_endpoint_declares_its_response():
    spec = json.loads(render())
    assert spec["info"]["version"]
    binary = {("get", "/api/v1/orgs/{org_id}/assets/{asset_id}/content")}
    untyped = []
    for path, operations in spec["paths"].items():
        for method, operation in operations.items():
            if (method, path) in binary:
                continue
            success = next(v for k, v in operation["responses"].items() if k.startswith("2"))
            schema = success.get("content", {}).get("application/json", {}).get("schema", {})
            if "$ref" not in schema:
                untyped.append(f"{method.upper()} {path}")
    assert untyped == []


def test_contract_does_not_depend_on_local_configuration(monkeypatch):
    monkeypatch.setenv("GLOWLABS_DB_NAME", "some_other_database")
    monkeypatch.setenv("GLOWLABS_UPLOAD_MAX_BYTES", "12345")
    assert CONTRACT_PATH.read_text(encoding="utf-8") == render()
