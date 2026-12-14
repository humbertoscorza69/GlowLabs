"""Client connection links and the historical Instagram import.

Additive. Three new tables with row-level security, three lookup functions,
one more column on ``instagram_connections`` and one more allowed
``jobs.kind`` (``instagram_history``).

* ``instagram_invitations``: a link an agency member creates for one brand so
  that the client, who has no GlowLabs account, can authorize the brand's
  Instagram account from their own browser. Only the SHA-256 of the link's
  secret is stored. A link expires, can be revoked and is used up by the
  first authorization that completes.
* ``instagram_invitation_states``: one row per authorization the client
  starts from a link. Like ``meta_oauth_states`` it is single-use and
  short-lived, but it is bound to the invitation and to the browser that
  started it (digest of a cookie), not to a member.
* ``instagram_imports``: progress and checkpoint of a historical import. The
  media itself goes to ``instagram_media``; a media id is stored once per
  connection, whatever read it.

The three functions are the only way to find an invitation or a state before
the tenant is known. They take a digest and return identifiers; whoever does
not hold the secret learns nothing.

Downgrade (ADR-021): refused, changing nothing, while any row of the new
tables, an ``instagram_history`` job or a connection made through a link
exists. Otherwise it restores 0015 exactly.

Revision ID: 0016
Revises: 0015
"""

from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None

UPGRADE = r"""
ALTER TABLE jobs DROP CONSTRAINT jobs_kind_check;
ALTER TABLE jobs ADD CONSTRAINT jobs_kind_check
  CHECK (kind IN ('brand_snapshot', 'structured_summary', 'evidence_brief', 'conversation_flow',
                  'instagram_sync', 'instagram_history'));

CREATE TABLE instagram_invitations (
  id               uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id  uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  brand_id         uuid NOT NULL,
  -- SHA-256 of the link's secret; the secret itself is never stored.
  token_digest     text NOT NULL CHECK (length(token_digest) = 64),
  created_by       uuid NOT NULL REFERENCES users (id),
  created_at       timestamptz NOT NULL DEFAULT now(),
  expires_at       timestamptz NOT NULL,
  revoked_at       timestamptz,
  revoked_by       uuid REFERENCES users (id),
  -- First time somebody opened the link.
  opened_at        timestamptz,
  -- Set by the authorization that completed: the link cannot be used again.
  used_at          timestamptz,
  connection_id    uuid,
  -- What the last authorization attempt from this link ended as.
  last_outcome     text CHECK (length(last_outcome) BETWEEN 1 AND 40),
  last_outcome_at  timestamptz,
  PRIMARY KEY (id),
  UNIQUE (organization_id, id),
  UNIQUE (token_digest),
  FOREIGN KEY (organization_id, brand_id) REFERENCES brands (organization_id, id) ON DELETE CASCADE,
  CONSTRAINT instagram_invitations_bounded CHECK (
    expires_at > created_at AND expires_at <= created_at + interval '30 days'),
  CONSTRAINT instagram_invitations_used_or_revoked CHECK (used_at IS NULL OR revoked_at IS NULL)
);
CREATE INDEX instagram_invitations_brand_idx
  ON instagram_invitations (organization_id, brand_id, created_at DESC);

CREATE TABLE instagram_invitation_states (
  id               uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id  uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  invitation_id    uuid NOT NULL,
  state_digest     text NOT NULL CHECK (length(state_digest) = 64),
  -- SHA-256 of the cookie given to the browser that started this
  -- authorization. The callback must come from that browser.
  browser_digest   text NOT NULL CHECK (length(browser_digest) = 64),
  created_at       timestamptz NOT NULL DEFAULT now(),
  expires_at       timestamptz NOT NULL,
  consumed_at      timestamptz,
  outcome          text CHECK (length(outcome) BETWEEN 1 AND 40),
  PRIMARY KEY (id),
  UNIQUE (state_digest),
  FOREIGN KEY (organization_id, invitation_id)
    REFERENCES instagram_invitations (organization_id, id) ON DELETE CASCADE,
  CONSTRAINT instagram_invitation_states_short_lived
    CHECK (expires_at <= created_at + interval '15 minutes')
);
CREATE INDEX instagram_invitation_states_browser_idx
  ON instagram_invitation_states (browser_digest, created_at DESC);

ALTER TABLE instagram_connections ADD COLUMN connected_via_invitation uuid;

CREATE TABLE instagram_imports (
  id                    uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id       uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  brand_id              uuid NOT NULL,
  connection_id         uuid NOT NULL,
  status                text NOT NULL DEFAULT 'queued' CHECK (status IN (
                          'queued', 'running', 'waiting', 'paused', 'completed', 'cancelled', 'failed')),
  -- Why a paused import stopped: item_limit | attempts_exhausted.
  pause_reason          text CHECK (length(pause_reason) BETWEEN 1 AND 40),
  error_code            text CHECK (length(error_code) BETWEEN 1 AND 60),
  -- The job running it now, or the last one that did.
  job_id                uuid REFERENCES jobs (id),
  runs                  integer NOT NULL DEFAULT 1 CHECK (runs >= 1),
  -- Most media one run may read before it pauses.
  item_limit            integer NOT NULL CHECK (item_limit BETWEEN 1 AND 10000),
  page_size             integer NOT NULL CHECK (page_size BETWEEN 1 AND 100),
  -- Checkpoint: the provider's cursor after the last page that was stored.
  -- NULL before the first page and once the provider has no more pages.
  next_cursor           text CHECK (length(next_cursor) BETWEEN 1 AND 2000),
  exhausted             boolean NOT NULL DEFAULT false,
  pages_done            integer NOT NULL DEFAULT 0 CHECK (pages_done >= 0),
  run_items             integer NOT NULL DEFAULT 0 CHECK (run_items >= 0),
  items_seen            integer NOT NULL DEFAULT 0 CHECK (items_seen >= 0),
  items_new             integer NOT NULL DEFAULT 0 CHECK (items_new >= 0),
  items_updated         integer NOT NULL DEFAULT 0 CHECK (items_updated >= 0),
  items_skipped         integer NOT NULL DEFAULT 0 CHECK (items_skipped >= 0),
  rate_limit_hits       integer NOT NULL DEFAULT 0 CHECK (rate_limit_hits >= 0),
  -- The account's own media count as the provider reported it; NULL when it
  -- did not. Compared with what was stored to show a coverage gap.
  provider_media_count  integer CHECK (provider_media_count >= 0),
  oldest_posted_at      timestamptz,
  newest_posted_at      timestamptz,
  created_by            uuid REFERENCES users (id),
  created_at            timestamptz NOT NULL DEFAULT now(),
  started_at            timestamptz,
  updated_at            timestamptz NOT NULL DEFAULT now(),
  finished_at           timestamptz,
  PRIMARY KEY (id),
  UNIQUE (organization_id, id),
  FOREIGN KEY (organization_id, brand_id) REFERENCES brands (organization_id, id) ON DELETE CASCADE,
  FOREIGN KEY (organization_id, connection_id) REFERENCES instagram_connections (organization_id, id)
    ON DELETE CASCADE,
  CONSTRAINT instagram_imports_exhausted_has_no_cursor CHECK (NOT exhausted OR next_cursor IS NULL)
);
CREATE INDEX instagram_imports_brand_idx ON instagram_imports (organization_id, brand_id, created_at DESC);
-- One import at a time per connection.
CREATE UNIQUE INDEX instagram_imports_one_active
  ON instagram_imports (connection_id) WHERE status IN ('queued', 'running', 'waiting');

ALTER TABLE instagram_invitations ENABLE ROW LEVEL SECURITY;
ALTER TABLE instagram_invitation_states ENABLE ROW LEVEL SECURITY;
ALTER TABLE instagram_imports ENABLE ROW LEVEL SECURITY;
CREATE POLICY instagram_invitations_tenant ON instagram_invitations
  USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());
CREATE POLICY instagram_invitation_states_tenant ON instagram_invitation_states
  USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());
CREATE POLICY instagram_imports_tenant ON instagram_imports
  USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());

GRANT SELECT, INSERT, UPDATE ON instagram_invitations TO glowlabs_app;
GRANT SELECT, INSERT, UPDATE ON instagram_invitation_states TO glowlabs_app;
GRANT SELECT (connected_via_invitation) ON instagram_connections TO glowlabs_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON instagram_imports TO glowlabs_app;
GRANT SELECT, UPDATE ON instagram_imports TO glowlabs_worker;

-- Lookups by digest, before the tenant is known. The caller proves it holds
-- the secret by presenting its digest; the answer is identifiers and the two
-- names the client is shown. Everything after that runs inside the tenant
-- context these identifiers name.
CREATE FUNCTION instagram_invitation_find(p_token_digest text)
RETURNS TABLE (invitation_id uuid, organization_id uuid, brand_id uuid, organization_name text,
               brand_name text, expires_at timestamptz, revoked_at timestamptz, used_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT i.id, i.organization_id, i.brand_id, o.name, b.name, i.expires_at, i.revoked_at, i.used_at
    FROM instagram_invitations i
    JOIN organizations o ON o.id = i.organization_id
    JOIN brands b ON b.organization_id = i.organization_id AND b.id = i.brand_id
   WHERE i.token_digest = p_token_digest
$$;

CREATE FUNCTION instagram_client_state_find(p_state_digest text)
RETURNS TABLE (state_id uuid, organization_id uuid, invitation_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT s.id, s.organization_id, s.invitation_id
    FROM instagram_invitation_states s
   WHERE s.state_digest = p_state_digest
$$;

-- The last authorization this browser started, for the page that tells the
-- client how it ended.
CREATE FUNCTION instagram_client_result_find(p_browser_digest text)
RETURNS TABLE (state_id uuid, organization_id uuid, invitation_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT s.id, s.organization_id, s.invitation_id
    FROM instagram_invitation_states s
   WHERE s.browser_digest = p_browser_digest
   ORDER BY s.created_at DESC
   LIMIT 1
$$;

REVOKE ALL ON FUNCTION instagram_invitation_find(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION instagram_client_state_find(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION instagram_client_result_find(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION instagram_invitation_find(text) TO glowlabs_app;
GRANT EXECUTE ON FUNCTION instagram_client_state_find(text) TO glowlabs_app;
GRANT EXECUTE ON FUNCTION instagram_client_result_find(text) TO glowlabs_app;
"""

DOWNGRADE = r"""
SET LOCAL lock_timeout = '10s';
LOCK TABLE jobs IN ACCESS EXCLUSIVE MODE;
DO $$
DECLARE
  v_rows bigint;
BEGIN
  SELECT (SELECT count(*) FROM jobs WHERE kind = 'instagram_history')
       + (SELECT count(*) FROM instagram_invitations)
       + (SELECT count(*) FROM instagram_invitation_states)
       + (SELECT count(*) FROM instagram_imports)
       + (SELECT count(*) FROM instagram_connections WHERE connected_via_invitation IS NOT NULL)
    INTO v_rows;
  IF v_rows > 0 THEN
    RAISE EXCEPTION 'downgrade to 0015 refused: % client link or history import row(s) exist', v_rows
      USING HINT = 'Restore a backup taken before 0016 instead; see docs/instagram.md.';
  END IF;
END;
$$;

DROP FUNCTION instagram_client_result_find(text);
DROP FUNCTION instagram_client_state_find(text);
DROP FUNCTION instagram_invitation_find(text);
DROP TABLE instagram_imports;
DROP TABLE instagram_invitation_states;
DROP TABLE instagram_invitations;
ALTER TABLE instagram_connections DROP COLUMN connected_via_invitation;

ALTER TABLE jobs DROP CONSTRAINT jobs_kind_check;
ALTER TABLE jobs ADD CONSTRAINT jobs_kind_check
  CHECK (kind IN ('brand_snapshot', 'structured_summary', 'evidence_brief', 'conversation_flow',
                  'instagram_sync'));
"""


def _run_script(script: str) -> None:
    op.get_bind().connection.driver_connection.execute(script)


def upgrade() -> None:
    _run_script(UPGRADE)


def downgrade() -> None:
    _run_script(DOWNGRADE)
