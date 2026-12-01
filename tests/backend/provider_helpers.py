"""Helpers shared by the F2-01 provider tests (not a test module)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy import text

from conftest import job_row, wait_for
from glowlabs.worker.main import Worker

FIXTURES = json.loads(
    (Path(__file__).resolve().parents[2] / "docs" / "proposals" / "f2-01-fixtures.json").read_text(encoding="utf-8")
)
CASES = {case["case"]: case for case in FIXTURES["cases"]}
TERMINAL = ("succeeded", "failed", "cancelled", "dead_letter")


def expected_output() -> dict[str, Any]:
    return FIXTURES["expected_output_for_brand_fixture"]


def shape(name: str) -> dict[str, Any]:
    return FIXTURES["usage_shapes"][name]


def usage_rows(owner_engine, job_id) -> list[dict]:
    with owner_engine.connect() as conn:
        return [dict(r) for r in conn.execute(
            text("SELECT * FROM usage_events WHERE job_id = :j ORDER BY attempt"), {"j": job_id}
        ).mappings()]


def assert_shape(row: dict, name: str) -> None:
    for key, value in shape(name).items():
        assert row[key] == value, (key, row[key], value)


def run_to_terminal(worker: Worker, owner_engine, job_id, timeout: float = 30.0) -> dict:
    """Run the worker until the job is terminal (waits out retry back-offs)."""
    def step():
        worker.run_once()
        job = job_row(owner_engine, job_id)
        return job if job["status"] in TERMINAL else None

    return wait_for(step, timeout=timeout, interval=0.02)


def audit_actions(owner_engine, job_id) -> list[dict]:
    with owner_engine.connect() as conn:
        return [dict(r) for r in conn.execute(
            text("SELECT action, data FROM audit_events WHERE job_id = :j ORDER BY created_at, id"),
            {"j": job_id},
        ).mappings()]


def table_text(owner_engine, job_id) -> str:
    """Every row that mentions the job, as text (to search for leaked content)."""
    parts: list[str] = []
    with owner_engine.connect() as conn:
        for table in ("jobs", "audit_events", "usage_events", "job_results"):
            parts += list(conn.execute(
                text(f"SELECT t::text FROM {table} t WHERE job_id = :j" if table != "jobs"
                     else "SELECT t::text FROM jobs t WHERE id = :j"), {"j": job_id}).scalars())
    return "\n".join(parts)


def script(tmp_path, lines: list, *, sleep: float = 0, exit_code: int = 0, name: str = "script.json") -> list[str]:
    """A handler command that plays back ``lines`` (see handlers/scripted_handler.py)."""
    from conftest import handler_command

    path = tmp_path / name
    path.write_text(json.dumps({"lines": lines, "sleep": sleep, "exit": exit_code}), encoding="utf-8")
    return handler_command("scripted_handler.py", path)


def usage_line(**overrides) -> dict:
    """A well-formed ``usage`` line as the fake reports it (42 / 17 tokens)."""
    usage = {"usage_source": "provider_reported", "input_tokens": 42, "output_tokens": 17,
             "tokens_null_reason": None, "cost_amount": None, "cost_currency": None, "cost_kind": None,
             "cost_null_reason": "not_applicable_subscription", "reported_model": "fake-deterministic-1"}
    usage.update(overrides)
    return {"type": "usage", "usage": usage}


def result_line() -> dict:
    return {"type": "result", "result": expected_output()}


def submit_ok(client, org, brand, job_input: dict, key: str | None = None) -> str:
    from conftest import submit_summary

    response = submit_summary(client, org, brand, job_input, key)
    assert response.status_code == 201, response.text
    return response.json()["id"]
