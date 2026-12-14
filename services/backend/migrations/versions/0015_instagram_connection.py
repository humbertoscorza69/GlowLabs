"""Read-only Instagram connection: authorization states, one connection per
brand with its encrypted token, synced media, and the ``instagram_sync`` job
kind.

Additive. Three new tables with row-level security and one more allowed
``jobs.kind``.

* ``meta_oauth_states``: a state is single-use and belongs to the member who
  started the authorization. Its policy is by user, not by organization: the
  callback knows who is signed in before it knows which organization the
  state names, and nobody else can read or use it.
* ``instagram_connections``: at most one per brand. The token is stored
  encrypted by the application (AES-256-GCM, key outside the database). The
  API's database role cannot read the token column at all; only the worker's
  role can.
* ``instagram_media``: what the last sync read. Counts are ``NULL`` when the
  API did not return them; the reason is in ``unavailable``.

Downgrade (ADR-021): refused, changing nothing, while any row of the new
tables or an ``instagram_sync`` job exists. Otherwise it drops the tables and
restores the 0014 constraint exactly.

Revision ID: 0015
Revises: 0014
"""

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

UPGRADE = r"""
ALTER TABLE jobs DROP CONSTRAINT jobs_kind_check;
ALTER TABLE jobs ADD CONSTRAINT jobs_kind_check
  CHECK (kind IN ('brand_snapshot', 'structured_summary', 'evidence_brief', 'conversation_flow',
                  'instagram_sync'));

CREATE TABLE meta_oauth_states (
  id               uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id  uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  brand_id         uuid NOT NULL,
  user_id          uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  -- SHA-256 of the state; the state itself is never stored.
  state_digest     text NOT NULL CHECK (length(state_digest) = 64),
  created_at       timestamptz NOT NULL DEFAULT now(),
  expires_at       timestamptz NOT NULL,
  consumed_at      timestamptz,
  PRIMARY KEY (id),
  UNIQUE (state_digest),
  FOREIGN KEY (organization_id, brand_id) REFERENCES brands (organization_id, id) ON DELETE CASCADE,
  CONSTRAINT meta_oauth_states_short_lived CHECK (expires_at <= created_at + interval '15 minutes')
);
CREATE INDEX meta_oauth_states_user_idx ON meta_oauth_states (user_id, created_at DESC);

CREATE TABLE instagram_connections (
  id                  uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id     uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  brand_id            uuid NOT NULL,
  status              text NOT NULL CHECK (status IN (
                        'needs_account_choice', 'connected', 'reauthorization_required', 'disconnected')),
  source              text NOT NULL CHECK (source IN ('mock', 'live')),
  ig_user_id          text CHECK (length(ig_user_id) BETWEEN 1 AND 64),
  username            text CHECK (length(username) BETWEEN 1 AND 60),
  -- Accounts the authorization covers, while the member has not chosen one.
  candidates          jsonb NOT NULL DEFAULT '[]',
  client_business_id  text,
  scopes              jsonb NOT NULL DEFAULT '[]',
  token_ciphertext    bytea,
  token_expires_at    timestamptz,
  -- False: Meta did not say whether or when the token expires.
  token_expiry_known  boolean NOT NULL DEFAULT false,
  profile             jsonb,
  connected_by        uuid REFERENCES users (id),
  connected_at        timestamptz,
  disconnected_at     timestamptz,
  last_synced_at      timestamptz,
  last_sync_job_id    uuid REFERENCES jobs (id),
  last_error          text,
  created_at          timestamptz NOT NULL DEFAULT now(),
  updated_at          timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (organization_id, id),
  UNIQUE (organization_id, brand_id),
  FOREIGN KEY (organization_id, brand_id) REFERENCES brands (organization_id, id) ON DELETE CASCADE,
  -- A token exists exactly while the connection can use it.
  CONSTRAINT instagram_connections_token_iff_usable CHECK (
    (token_ciphertext IS NOT NULL) = (status IN ('needs_account_choice', 'connected'))),
  CONSTRAINT instagram_connections_account_when_connected CHECK (
    status <> 'connected' OR (ig_user_id IS NOT NULL AND username IS NOT NULL))
);

CREATE TABLE instagram_media (
  id                  uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id     uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  brand_id            uuid NOT NULL,
  connection_id       uuid NOT NULL,
  ig_media_id         text NOT NULL CHECK (length(ig_media_id) BETWEEN 1 AND 200),
  caption             text,
  media_type          text,
  media_product_type  text,
  permalink           text,
  posted_at           timestamptz,
  -- Values the API returned; a missing one is absent here and named, with
  -- its reason, in ``unavailable``.
  metrics             jsonb NOT NULL DEFAULT '{}',
  unavailable         jsonb NOT NULL DEFAULT '{}',
  source              text NOT NULL CHECK (source IN ('mock', 'live')),
  job_id              uuid NOT NULL REFERENCES jobs (id),
  synced_at           timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (organization_id, connection_id, ig_media_id),
  FOREIGN KEY (organization_id, brand_id) REFERENCES brands (organization_id, id) ON DELETE CASCADE,
  FOREIGN KEY (organization_id, connection_id) REFERENCES instagram_connections (organization_id, id)
    ON DELETE CASCADE
);
CREATE INDEX instagram_media_brand_idx ON instagram_media (organization_id, brand_id, posted_at DESC);

ALTER TABLE meta_oauth_states ENABLE ROW LEVEL SECURITY;
ALTER TABLE instagram_connections ENABLE ROW LEVEL SECURITY;
ALTER TABLE instagram_media ENABLE ROW LEVEL SECURITY;
-- By user: only the member who started an authorization can see or use its
-- state. Creating one also requires being inside that organization's context.
CREATE POLICY meta_oauth_states_owner ON meta_oauth_states
  USING (user_id = app_current_user())
  WITH CHECK (user_id = app_current_user());
CREATE POLICY meta_oauth_states_insert_in_org ON meta_oauth_states AS RESTRICTIVE FOR INSERT
  WITH CHECK (organization_id = app_current_org());
CREATE POLICY instagram_connections_tenant ON instagram_connections
  USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());
CREATE POLICY instagram_media_tenant ON instagram_media
  USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());

GRANT SELECT, INSERT, UPDATE ON meta_oauth_states TO glowlabs_app;
-- The API writes the encrypted token but cannot read it back.
GRANT INSERT, UPDATE ON instagram_connections TO glowlabs_app;
GRANT SELECT (id, organization_id, brand_id, status, source, ig_user_id, username, candidates,
              client_business_id, scopes, token_expires_at, token_expiry_known, profile,
              connected_by, connected_at, disconnected_at, last_synced_at, last_sync_job_id,
              last_error, created_at, updated_at)
  ON instagram_connections TO glowlabs_app;
GRANT SELECT, UPDATE ON instagram_connections TO glowlabs_worker;
GRANT SELECT, DELETE ON instagram_media TO glowlabs_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON instagram_media TO glowlabs_worker;
"""

DOWNGRADE = r"""
SET LOCAL lock_timeout = '10s';
LOCK TABLE jobs IN ACCESS EXCLUSIVE MODE;
DO $$
DECLARE
  v_rows bigint;
BEGIN
  SELECT (SELECT count(*) FROM jobs WHERE kind = 'instagram_sync')
       + (SELECT count(*) FROM meta_oauth_states)
       + (SELECT count(*) FROM instagram_connections)
       + (SELECT count(*) FROM instagram_media)
    INTO v_rows;
  IF v_rows > 0 THEN
    RAISE EXCEPTION 'downgrade to 0014 refused: % Instagram connection row(s) exist', v_rows
      USING HINT = 'Restore a backup taken before 0015 instead; see docs/instagram.md.';
  END IF;
END;
$$;

DROP TABLE instagram_media;
DROP TABLE instagram_connections;
DROP TABLE meta_oauth_states;

ALTER TABLE jobs DROP CONSTRAINT jobs_kind_check;
ALTER TABLE jobs ADD CONSTRAINT jobs_kind_check
  CHECK (kind IN ('brand_snapshot', 'structured_summary', 'evidence_brief', 'conversation_flow'));
"""


def _run_script(script: str) -> None:
    op.get_bind().connection.driver_connection.execute(script)


def upgrade() -> None:
    _run_script(UPGRADE)


def downgrade() -> None:
    _run_script(DOWNGRADE)
