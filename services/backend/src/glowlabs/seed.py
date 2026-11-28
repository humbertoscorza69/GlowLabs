"""Synthetic fixtures: two separate organizations with their own users and
brands. All data is invented; ``.test`` is a reserved TLD (RFC 2606).

    python -m glowlabs.seed [--database NAME]

Runs as the schema-owner role (runtime roles cannot create users or
organizations). Idempotent: existing rows are left untouched, except that
fixture users get the current GLOWLABS_SEED_PASSWORD.
"""

from __future__ import annotations

import argparse
from typing import Any

from sqlalchemy import Connection, create_engine, text

from glowlabs.config import Settings, get_settings
from glowlabs.security import hash_password

FIXTURES: list[dict[str, Any]] = [
    {
        "name": "Aurora Studio",
        "slug": "aurora-studio",
        "users": [
            ("owner@aurora.test", "Alba Owner", "owner"),
            ("editor@aurora.test", "Edu Editor", "editor"),
            ("viewer@aurora.test", "Vera Viewer", "viewer"),
        ],
        "brands": [
            {
                "name": "Café Lumen",
                "slug": "cafe-lumen",
                "industry": "Specialty coffee",
                "description": "Neighbourhood coffee shop with its own roastery and weekend workshops.",
                "audience": "Remote workers and students, 22-40, urban.",
                "primary_locale": "es-ES",
                "website_url": "https://cafelumen.test",
                "instagram_handle": "cafelumen",
            },
            {
                "name": "Nido Yoga",
                "slug": "nido-yoga",
                "industry": "Wellness",
                "description": None,
                "audience": None,
                "primary_locale": "es",
                "website_url": None,
                "instagram_handle": "@Nido.Yoga",
            },
        ],
    },
    {
        "name": "Boreal Media",
        "slug": "boreal-media",
        "users": [("owner@boreal.test", "Bruno Owner", "owner")],
        "brands": [
            {
                "name": "Fjord Outdoor",
                "slug": "fjord-outdoor",
                "industry": "Outdoor equipment",
                "description": "Online store for hiking and cold-weather gear, shipping across Europe.",
                "audience": "Hikers and weekend campers, 25-50.",
                "primary_locale": "en-GB",
                "website_url": "https://fjordoutdoor.test",
                "instagram_handle": "fjord.outdoor",
            }
        ],
    },
]


def seed(conn: Connection, password: str) -> dict[str, Any]:
    """Insert fixtures; returns IDs keyed by slug/e-mail for tests."""
    password_hash = hash_password(password)
    ids: dict[str, Any] = {"orgs": {}, "users": {}, "brands": {}}
    for org in FIXTURES:
        org_id = conn.execute(
            text(
                "INSERT INTO organizations (name, slug) VALUES (:name, :slug)"
                " ON CONFLICT (slug) DO UPDATE SET name = EXCLUDED.name RETURNING id"
            ),
            {"name": org["name"], "slug": org["slug"]},
        ).scalar_one()
        ids["orgs"][org["slug"]] = org_id
        for email, display_name, role in org["users"]:
            user_id = conn.execute(
                text(
                    "INSERT INTO users (email, display_name, password_hash)"
                    " VALUES (:email, :name, :hash)"
                    " ON CONFLICT (email) DO UPDATE SET password_hash = EXCLUDED.password_hash"
                    " RETURNING id"
                ),
                {"email": email, "name": display_name, "hash": password_hash},
            ).scalar_one()
            ids["users"][email] = user_id
            conn.execute(
                text(
                    "INSERT INTO memberships (organization_id, user_id, role)"
                    " VALUES (:org, :user, :role) ON CONFLICT DO NOTHING"
                ),
                {"org": org_id, "user": user_id, "role": role},
            )
        for brand in org["brands"]:
            conn.execute(
                text(
                    "INSERT INTO brands (organization_id, name, slug, industry, description,"
                    " audience, primary_locale, website_url, instagram_handle)"
                    " VALUES (:org, :name, :slug, :industry, :description, :audience,"
                    " :primary_locale, :website_url, :instagram_handle)"
                    " ON CONFLICT (organization_id, slug) DO NOTHING"
                ),
                {**brand, "org": org_id},
            )
            ids["brands"][brand["slug"]] = conn.execute(
                text("SELECT id FROM brands WHERE organization_id = :org AND slug = :slug"),
                {"org": org_id, "slug": brand["slug"]},
            ).scalar_one()
    return ids


def run(settings: Settings, database: str | None = None, password: str | None = None) -> dict:
    password = password or settings.seed_password
    if not password or password == "CHANGE_ME":
        raise SystemExit("Set GLOWLABS_SEED_PASSWORD in .env before seeding.")
    engine = create_engine(settings.db_url("migrator", database))
    try:
        with engine.begin() as conn:
            return seed(conn, password)
    finally:
        engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", default=None)
    args = parser.parse_args()
    ids = run(get_settings(), args.database)
    print("Seeded organizations:", ", ".join(ids["orgs"]))
    print("Fixture users:", ", ".join(ids["users"]))
    print("Password: value of GLOWLABS_SEED_PASSWORD in .env")


if __name__ == "__main__":
    main()
