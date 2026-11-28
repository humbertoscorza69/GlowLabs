"""Identity, sessions, organizations, memberships and brands, with RLS.

Revision ID: 0001
Revises:
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

UPGRADE = r"""
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO glowlabs_app, glowlabs_worker;

-- Transaction-local identity set by the application (see glowlabs.db.engine).
-- Unset or empty context yields NULL, and NULL never satisfies a policy.
CREATE FUNCTION app_current_user() RETURNS uuid
LANGUAGE sql STABLE AS $$
  SELECT nullif(current_setting('app.user_id', true), '')::uuid
$$;

CREATE FUNCTION app_current_org() RETURNS uuid
LANGUAGE sql STABLE AS $$
  SELECT nullif(current_setting('app.org_id', true), '')::uuid
$$;

CREATE TABLE users (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  email         text NOT NULL,
  display_name  text NOT NULL,
  password_hash text NOT NULL,
  is_active     boolean NOT NULL DEFAULT true,
  created_at    timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT users_email_lowercase CHECK (email = lower(email))
);
CREATE UNIQUE INDEX users_email_key ON users (email);

CREATE TABLE sessions (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id     uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  token_hash  text NOT NULL UNIQUE,
  csrf_token  text NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now(),
  expires_at  timestamptz NOT NULL,
  revoked_at  timestamptz
);
CREATE INDEX sessions_user_idx ON sessions (user_id);

CREATE TABLE organizations (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name       text NOT NULL,
  slug       text NOT NULL UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE memberships (
  organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  user_id         uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  role            text NOT NULL
    CHECK (role IN ('owner', 'admin', 'editor', 'reviewer', 'viewer')),
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, user_id)
);
CREATE INDEX memberships_user_idx ON memberships (user_id);

CREATE TABLE brands (
  id               uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id  uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  name             text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 120),
  slug             text NOT NULL CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$' AND length(slug) <= 80),
  industry         text,
  description      text,
  audience         text,
  primary_locale   text,
  website_url      text,
  instagram_handle text,
  version          integer NOT NULL DEFAULT 1,
  created_by       uuid REFERENCES users (id),
  created_at       timestamptz NOT NULL DEFAULT now(),
  updated_at       timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  -- Target of composite foreign keys: a child row can only reference a brand
  -- that belongs to the same organization.
  UNIQUE (organization_id, id),
  UNIQUE (organization_id, slug)
);

-- Row level security ---------------------------------------------------------
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE organizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE brands ENABLE ROW LEVEL SECURITY;

CREATE POLICY users_self ON users
  USING (id = app_current_user());

CREATE POLICY sessions_self ON sessions
  USING (user_id = app_current_user())
  WITH CHECK (user_id = app_current_user());

CREATE POLICY memberships_visible ON memberships
  USING (organization_id = app_current_org() OR user_id = app_current_user());

CREATE POLICY organizations_visible ON organizations
  USING (
    id = app_current_org()
    OR id IN (SELECT m.organization_id FROM memberships m WHERE m.user_id = app_current_user())
  );

CREATE POLICY brands_tenant ON brands
  USING (organization_id = app_current_org())
  WITH CHECK (organization_id = app_current_org());

-- Pre-authentication lookups --------------------------------------------------
-- Before login there is no identity, so RLS hides every user and session.
-- These narrow SECURITY DEFINER functions are the only way in: each returns a
-- single row for an exact secret-derived key.
CREATE FUNCTION auth_find_user(p_email text)
RETURNS TABLE (user_id uuid, password_hash text, is_active boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT u.id, u.password_hash, u.is_active FROM users u WHERE u.email = lower(p_email)
$$;

CREATE FUNCTION auth_find_session(p_token_hash text)
RETURNS TABLE (session_id uuid, user_id uuid, csrf_token text,
               expires_at timestamptz, revoked_at timestamptz, user_active boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT s.id, s.user_id, s.csrf_token, s.expires_at, s.revoked_at, u.is_active
  FROM sessions s JOIN users u ON u.id = s.user_id
  WHERE s.token_hash = p_token_hash
$$;

REVOKE ALL ON FUNCTION auth_find_user(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION auth_find_session(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth_find_user(text) TO glowlabs_app;
GRANT EXECUTE ON FUNCTION auth_find_session(text) TO glowlabs_app;
GRANT EXECUTE ON FUNCTION app_current_user(), app_current_org() TO glowlabs_app, glowlabs_worker;

-- Least-privilege grants ------------------------------------------------------
GRANT SELECT ON users, organizations, memberships TO glowlabs_app;
GRANT SELECT, INSERT, UPDATE ON sessions TO glowlabs_app;
GRANT SELECT, INSERT, UPDATE ON brands TO glowlabs_app;
GRANT SELECT ON brands TO glowlabs_worker;
"""

DOWNGRADE = r"""
DROP FUNCTION IF EXISTS auth_find_session(text);
DROP FUNCTION IF EXISTS auth_find_user(text);
DROP TABLE IF EXISTS brands, memberships, organizations, sessions, users CASCADE;
DROP FUNCTION IF EXISTS app_current_org();
DROP FUNCTION IF EXISTS app_current_user();
"""


def _run_script(script: str) -> None:
    # Multi-statement scripts go straight to the driver (simple query protocol),
    # inside the transaction Alembic already opened.
    op.get_bind().connection.driver_connection.execute(script)


def upgrade() -> None:
    _run_script(UPGRADE)


def downgrade() -> None:
    _run_script(DOWNGRADE)
