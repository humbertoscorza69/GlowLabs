"""F2-01 S4 / case 16: the deterministic fake provider and the provider
contract, as pure units (no database, no process)."""

import ast
import builtins
import inspect
import json
import os
import socket
import subprocess
import time

import pytest

from glowlabs.domain.summary import FAKE_BEHAVIORS, OUTPUT_SCHEMA, output_problem, summarize_brand
from glowlabs.providers import PROVIDER_NAMES, get_provider
from glowlabs.providers import fake as fake_module
from glowlabs.providers.base import (
    ProviderAuthRequired,
    ProviderRateLimited,
    ProviderTask,
    ProviderTimeout,
    ProviderUnavailable,
    ProviderUsage,
    UnknownProvider,
)
from glowlabs.providers.fake import FakeProvider
from provider_helpers import FIXTURES

BRAND = FIXTURES["brand_fixture"]
ORG = "00000000-0000-0000-0000-0000000000aa"


def task(attempt: int = 1, **options) -> ProviderTask:
    options.setdefault("fake_behavior", "ok")
    return ProviderTask(
        organization_id=ORG, job_id="j-1", attempt=attempt, task_kind="structured_summary",
        input={**options, "brand": {"name": BRAND["name"], "industry": BRAND["industry"]}},
        output_schema=OUTPUT_SCHEMA,
        deadline_seconds=int(options.get("deadline_seconds", 5)),
        principal_ref="fake", requested_model=options.get("requested_model"),
    )


class Slept(Exception):
    """Raised by a patched time.sleep."""


def test_registry_has_exactly_the_fake():
    assert PROVIDER_NAMES == ("fake",)
    assert isinstance(get_provider("fake"), FakeProvider) and get_provider("fake").name == "fake"
    for name in (None, "", "claude", "FAKE", "codex"):
        with pytest.raises(UnknownProvider):
            get_provider(name)


def test_availability_is_honest_and_secret_free():
    availability = FakeProvider().check_availability()
    assert availability.installed and availability.authenticated is None
    assert "synthetic" in availability.evidence


def test_fixture_matches_the_implementation_constants():
    assert fake_module.FAKE_MODEL == FIXTURES["fake_reported_model"]
    assert OUTPUT_SCHEMA == FIXTURES["output_schema"]
    assert len(FAKE_BEHAVIORS) == 9


def test_ok_output_and_reported_usage_match_the_fixture():
    result = FakeProvider().execute(task())
    assert result.output == FIXTURES["expected_output_for_brand_fixture"]
    assert output_problem(result.output) is None
    assert result.reported_model == "fake-deterministic-1"
    reported = FIXTURES["usage_shapes"]["reported"]
    for key, value in reported.items():
        assert getattr(result.usage, key) == value, key


def test_ok_usage_unavailable_has_nulls_and_reasons_never_zero():
    result = FakeProvider().execute(task(fake_behavior="ok_usage_unavailable"))
    assert result.output == FIXTURES["expected_output_for_brand_fixture"]
    for key, value in FIXTURES["usage_shapes"]["not_reported"].items():
        assert getattr(result.usage, key) == value, key
    assert result.usage.input_tokens is None and result.usage.output_tokens is None


def test_invalid_json_is_text_that_does_not_parse():
    result = FakeProvider().execute(task(fake_behavior="invalid_json"))
    assert result.output == "Sure! Here is the summary: {title: "
    with pytest.raises(json.JSONDecodeError):
        json.loads(result.output)
    assert result.usage.usage_source == "not_reported"


def test_schema_mismatch_is_json_that_violates_the_schema():
    result = FakeProvider().execute(task(fake_behavior="schema_mismatch"))
    assert result.output == {"title": "", "points": [], "synthetic": True, "extra": "not allowed"}
    assert output_problem(result.output) is not None


@pytest.mark.parametrize("attempt", [1, 2, 3, 4])
def test_every_behaviour_for_attempts_one_to_four(attempt, monkeypatch):
    provider = FakeProvider()
    sleeps: list[float] = []
    monkeypatch.setattr(time, "sleep", sleeps.append)

    with pytest.raises(ProviderTimeout) as timeout:
        provider.execute(task(attempt, fake_behavior="timeout", deadline_seconds=7))
    assert sleeps == [7] and timeout.value.retryable and timeout.value.code == "provider_timeout"
    with pytest.raises(ProviderAuthRequired) as auth:
        provider.execute(task(attempt, fake_behavior="auth_required"))
    assert not auth.value.retryable and auth.value.code == "auth_required"
    with pytest.raises(ProviderUnavailable) as unavailable:
        provider.execute(task(attempt, fake_behavior="unavailable"))
    assert unavailable.value.retryable and unavailable.value.code == "provider_unavailable"

    # rate_limited fails while attempt <= fake_fail_attempts, then behaves as ok.
    options = {"fake_behavior": "rate_limited", "fake_fail_attempts": 2, "fake_retry_after_seconds": 9}
    if attempt <= 2:
        with pytest.raises(ProviderRateLimited) as limited:
            provider.execute(task(attempt, **options))
        assert limited.value.retry_after_seconds == 9.0 and limited.value.retryable
        assert limited.value.code == "rate_limited"
    else:
        assert provider.execute(task(attempt, **options)).output == FIXTURES["expected_output_for_brand_fixture"]
    # fail_attempts 0: never limited. 9: limited on 1..4.
    assert provider.execute(task(attempt, fake_behavior="rate_limited")).output["synthetic"] is True
    with pytest.raises(ProviderRateLimited):
        provider.execute(task(attempt, fake_behavior="rate_limited", fake_fail_attempts=9))
    assert sleeps == [7]  # nothing else slept


def test_hang_waits_forever_only_by_sleeping(monkeypatch):
    def sentinel(_seconds):
        raise Slept

    monkeypatch.setattr(time, "sleep", sentinel)
    with pytest.raises(Slept):
        FakeProvider().execute(task(fake_behavior="hang"))


@pytest.mark.parametrize("report,requested,expected", [
    (True, None, "fake-deterministic-1"), (True, "anything-1", "fake-deterministic-1"),
    (False, None, None), (False, "anything-1", None),
])
def test_reported_model_is_independent_of_the_requested_one(report, requested, expected):
    result = FakeProvider().execute(task(fake_report_model=report, requested_model=requested))
    assert result.reported_model == expected


def test_unknown_behaviour_is_unavailable_not_a_crash():
    with pytest.raises(ProviderUnavailable):
        FakeProvider().execute(task(fake_behavior="explode"))


def test_determinism_byte_for_byte():
    runs = [FakeProvider().execute(task()) for _ in range(3)]
    dumps = {json.dumps(r.output, sort_keys=True, ensure_ascii=False) for r in runs}
    assert len(dumps) == 1 and runs[0] == runs[1] == runs[2]
    # Independent of attempt number and of unrelated options.
    other = FakeProvider().execute(task(4, requested_model="x", deadline_seconds=9))
    assert other.output == runs[0].output


def test_summarize_brand_is_pure_and_bounded():
    assert summarize_brand({"name": "A", "industry": ""}) == {"title": "A", "points": ["name: A"], "synthetic": True}
    assert summarize_brand({})["title"] == "Unnamed brand"
    long = summarize_brand({"name": "N" * 200, "industry": "I" * 300})
    assert output_problem(long) is None


def test_no_external_effects_and_no_environment(monkeypatch):
    """Sockets, child processes, files and the environment are never touched:
    every non-hang behaviour works with all of them booby-trapped."""
    def forbidden(*_a, **_k):
        raise AssertionError("external effect")

    class NoEnvironment:
        def __getattr__(self, name):
            raise AssertionError("environment read")

        __getitem__ = __contains__ = __iter__ = __len__ = get = forbidden

    sleeps: list[float] = []
    provider = FakeProvider()
    seen = []
    with monkeypatch.context() as patch:
        patch.setattr(socket, "socket", forbidden)
        patch.setattr(subprocess, "Popen", forbidden)
        patch.setattr(builtins, "open", forbidden)
        patch.setattr(os, "environ", NoEnvironment())
        patch.setattr(os, "getenv", forbidden)
        patch.setattr(time, "sleep", sleeps.append)
        for behavior in FAKE_BEHAVIORS:
            if behavior == "hang":
                continue
            try:
                seen.append((behavior, provider.execute(task(fake_behavior=behavior, fake_fail_attempts=1))))
            except Exception as exc:  # noqa: BLE001 - typed provider errors are the behaviour
                seen.append((behavior, type(exc).__name__))
    outcomes = dict(seen)
    assert outcomes["auth_required"] == "ProviderAuthRequired" and outcomes["unavailable"] == "ProviderUnavailable"
    assert outcomes["timeout"] == "ProviderTimeout" and outcomes["rate_limited"] == "ProviderRateLimited"
    assert outcomes["ok"].output["synthetic"] is True
    assert sleeps == [5]  # only the deadline wait of "timeout"


def test_fake_source_imports_and_uses_no_io_modules():
    tree = ast.parse(inspect.getsource(fake_module))
    imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert imported <= {"__future__", "time", "glowlabs"}
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not ({"open", "os", "environ"} & names) and not ({"environ", "getenv"} & attrs)


def test_usage_invariants():
    with pytest.raises(ValueError):  # token null without a reason
        ProviderUsage(usage_source="not_reported", cost_null_reason="r")
    with pytest.raises(ValueError):  # only one token count known, no reason
        ProviderUsage(usage_source="provider_reported", input_tokens=1, cost_null_reason="r")
    with pytest.raises(ValueError):  # cost null without a reason
        ProviderUsage(usage_source="provider_reported", input_tokens=1, output_tokens=1)
    with pytest.raises(ValueError):  # partial cost
        ProviderUsage(usage_source="provider_reported", input_tokens=1, output_tokens=1, cost_amount="1.0",
                      cost_null_reason="r")
    with pytest.raises(ValueError):
        ProviderUsage(usage_source="provider_reported", input_tokens=1, output_tokens=1, cost_amount="1",
                      cost_currency="EUR", cost_kind="bogus")
    with pytest.raises(ValueError):
        ProviderUsage(usage_source="made_up", input_tokens=1, output_tokens=1, cost_null_reason="r")
    ok = ProviderUsage(usage_source="provider_reported", input_tokens=0, output_tokens=0,
                       cost_amount="0.01", cost_currency="EUR", cost_kind="actual")
    assert ok.input_tokens == 0  # a reported zero is a zero
