"""Follow-up probes for FND-R2; no external provider calls."""
import sys
from pathlib import Path
from decimal import Decimal, localcontext

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from foundation_probes import IdempotentProvider, run, make_budget
from glowlabs.budgets.fingerprint import canonical
from glowlabs.budgets.service import OperationKeyConflict

pytest_plugins = ["conftest"]


def test_distinct_decimals_remain_distinct():
    left = Decimal("1.12345678901234567890123456781")
    right = Decimal("1.12345678901234567890123456782")
    assert left != right
    assert canonical(left) != canonical(right)


def test_decimal_canonicalization_is_context_independent():
    value = Decimal("1.234567")
    expected = canonical(value)
    with localcontext() as context:
        context.prec = 6
        assert canonical(value) == expected


def test_changed_decimal_request_is_rejected(owner_engine, app_engine, ids):
    make_budget(owner_engine, ids["org_a"])
    provider = IdempotentProvider()
    run(app_engine, ids["org_a"], provider,
        {"value": Decimal("1.12345678901234567890123456781")})
    with pytest.raises(OperationKeyConflict):
        run(app_engine, ids["org_a"], provider,
            {"value": Decimal("1.12345678901234567890123456782")})
