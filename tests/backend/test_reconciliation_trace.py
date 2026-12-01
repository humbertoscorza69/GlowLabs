"""Reconciliation traceability (F1-05): an owner or administrator can see the
identity a provider was given for a reservation, which identity scheme it
follows and which fingerprint version it carries. Nothing here calls a
provider or derives a charge."""

from datetime import date
from decimal import Decimal

from sqlalchemy import create_engine, text

from account_helpers import add_user
from budget_helpers import ACTOR, call, make_budget, reservation, reserve
from conftest import TEST_PASSWORD, ApiClient
from glowlabs.api.app import create_app
from glowlabs.budgets import service
from glowlabs.db.engine import make_engine
from glowlabs.db.migrate import upgrade
from glowlabs.db.provision import provision
from glowlabs.seed import seed

LEGACY_DB = "glowlabs_test_trace_legacy"


def _items(client, org, budget):
    response = client.get(f"/api/v1/orgs/{org}/budgets/{budget}/reservations")
    assert response.status_code == 200, response.text
    return response.json()["items"]


def test_reservation_shows_its_provider_identity_and_unknown_stays_unknown(
    alice, app_engine, owner_engine, ids,
):
    org = ids["org_a"]
    budget = make_budget(owner_engine, org)
    row, _ = reserve(app_engine, org, "trace-open-0001", request={"price": Decimal("1.50")})
    call(app_engine, org, service.mark_dispatched, row["id"], ACTOR)
    call(app_engine, org, service.mark_uncertain, row["id"], "timeout", ACTOR)
    never_sent, _ = reserve(app_engine, org, "trace-unsent-0001")

    by_id = {item["id"]: item for item in _items(alice, org, budget)}
    unknown = by_id[str(row["id"])]
    assert unknown["provider_operation_id"] == f"glr1-{row['id']}"
    assert unknown["provider_identity_scheme"] == "reservation_v1"
    assert unknown["request_fingerprint_version"] == "v2"
    assert unknown["status"] == "reconciliation_required"
    # Unknown charge: null, not zero; and it was handed to the provider.
    assert unknown["actual_amount"] is None and unknown["dispatched_at"] is not None
    assert by_id[str(never_sent["id"])]["dispatched_at"] is None
    assert by_id[str(never_sent["id"])]["actual_amount"] is None
    # The fingerprint itself and the caller's key are not part of the contract.
    assert "request_fingerprint" not in unknown and "operation_key" not in unknown

    # Reading it changed nothing: identity, fingerprint, ledger and audit.
    before = (reservation(owner_engine, row["id"]), _counts(owner_engine))
    _items(alice, org, budget)
    assert (reservation(owner_engine, row["id"]), _counts(owner_engine)) == before

    # Manual resolution answers with the same, unchanged identity.
    resolved = alice.post(
        f"/api/v1/orgs/{org}/budget-reservations/{row['id']}/resolve",
        json={"resolution": "settled", "actual_amount": "1.25", "note": "Found in the provider invoice"},
    )
    assert resolved.status_code == 200
    body = resolved.json()
    assert (body["provider_operation_id"], body["provider_identity_scheme"],
            body["request_fingerprint_version"]) == (f"glr1-{row['id']}", "reservation_v1", "v2")
    assert Decimal(body["actual_amount"]) == Decimal("1.25")
    stored = reservation(owner_engine, row["id"])
    assert stored["provider_operation_id"] == before[0]["provider_operation_id"]
    assert stored["request_fingerprint"] == before[0]["request_fingerprint"]


def _counts(owner_engine) -> tuple:
    with owner_engine.connect() as conn:
        return tuple(conn.execute(text(
            "SELECT (SELECT count(*) FROM budget_ledger), (SELECT count(*) FROM audit_events)")).one())


def test_identity_is_visible_to_owners_and_admins_of_that_organization_only(
    alice, bob, client_for, app_engine, owner_engine, ids,
):
    org = ids["org_a"]
    budget = make_budget(owner_engine, org)
    make_budget(owner_engine, ids["org_b"])
    row, _ = reserve(app_engine, org, "trace-tenant-0001")
    other, _ = reserve(app_engine, ids["org_b"], "trace-tenant-0001")  # same key, other tenant
    assert row["provider_operation_id"] != other["provider_operation_id"]

    add_user(owner_engine, "admin@aurora.test", org, "admin")
    assert _items(client_for("admin@aurora.test"), org, budget)[0]["provider_operation_id"] == f"glr1-{row['id']}"
    for email in ("editor@aurora.test", "viewer@aurora.test"):
        denied = client_for(email).get(f"/api/v1/orgs/{org}/budgets/{budget}/reservations")
        assert denied.status_code == 403 and "glr1-" not in denied.text
    for response in (bob.get(f"/api/v1/orgs/{org}/budgets/{budget}/reservations"),
                     bob.get(f"/api/v1/orgs/{ids['org_b']}/budgets/{budget}/reservations")):
        assert response.status_code == 404 and str(row["id"]) not in response.text


def test_v1_fingerprint_is_reported_as_v1(alice, owner_engine, ids):
    """A reservation written before fingerprint version 2 (ADR-020)."""
    org = ids["org_a"]
    budget = make_budget(owner_engine, org)
    with owner_engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO budget_reservations (organization_id, budget_id, operation_key, request_hash,"
            " request_fingerprint, amount_reserved, currency, expires_at, actor_label)"
            " VALUES (:o, :b, 'trace-v1-0001', 'h', 'v1:' || repeat('a', 64), 1, 'USD',"
            " now() + interval '1 hour', 'old')"), {"o": org, "b": budget})
    item = _items(alice, org, budget)[0]
    assert (item["provider_identity_scheme"], item["request_fingerprint_version"]) == ("reservation_v1", "v1")


def test_legacy_reservation_is_labelled_as_such(settings):
    """A reservation written before migration 0007 keeps the caller's key as
    its recorded identity. The API says so instead of presenting it as unique."""
    provision(settings, LEGACY_DB, drop=True)
    owner = create_engine(settings.db_url("migrator", LEGACY_DB))
    app_engine = make_engine(settings, "app", LEGACY_DB)
    try:
        upgrade(settings, LEGACY_DB, "0006")
        with owner.begin() as conn:
            ids = seed(conn, TEST_PASSWORD)
            org = ids["orgs"]["aurora-studio"]
            budget = conn.execute(text(
                "INSERT INTO budgets (organization_id, category, period_month, currency, limit_amount)"
                " VALUES (:o, 'research', :m, 'USD', 10) RETURNING id"),
                {"o": org, "m": date.today().replace(day=1)}).scalar()
            conn.execute(text(
                "INSERT INTO budget_reservations (organization_id, budget_id, operation_key, request_hash,"
                " amount_reserved, currency, status, dispatched_at, resolution_reason, expires_at, actor_label)"
                " VALUES (:o, :b, 'shared-key-0001', 'h', 1, 'USD', 'reconciliation_required', now(),"
                " 'outcome_unknown_after_dispatch', now() - interval '1 hour', 'old')"), {"o": org, "b": budget})
        upgrade(settings, LEGACY_DB, "head")

        client = ApiClient(create_app(settings, app_engine), "owner@aurora.test")
        item = _items(client, org, budget)[0]
        assert item["provider_operation_id"] == "shared-key-0001"
        assert item["provider_identity_scheme"] == "legacy_operation_key"
        assert item["request_fingerprint_version"] is None
        assert item["status"] == "reconciliation_required" and item["actual_amount"] is None
        # It can still be resolved by a person; the identity stays as recorded.
        resolved = client.post(
            f"/api/v1/orgs/{org}/budget-reservations/{item['id']}/resolve",
            json={"resolution": "released", "note": "Provider confirms no charge"})
        assert resolved.status_code == 200
        assert resolved.json()["provider_identity_scheme"] == "legacy_operation_key"
        assert resolved.json()["actual_amount"] is None
    finally:
        app_engine.dispose()
        owner.dispose()
        admin = create_engine(settings.db_url("admin", "postgres"), isolation_level="AUTOCOMMIT")
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{LEGACY_DB}" WITH (FORCE)'))
        admin.dispose()
