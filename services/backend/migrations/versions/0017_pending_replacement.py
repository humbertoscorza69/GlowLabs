"""Agency approval of a connection replacement made through a client link,
the import checkpoint, and an index for the per-link start limit.

Additive. One new table with row-level security, one function, two columns
on ``instagram_imports`` and one index.

* ``instagram_pending_replacements``: an authorization a client gave from a
  link while the brand already had a connection to another account (or to
  several needing a choice). The connection is left untouched until a member
  approves. At most one per brand. The token is encrypted by the application
  exactly as on ``instagram_connections`` (same key, same organization and
  brand binding). The API's role may write it and delete the row but cannot
  read the token column; the worker's role has no access at all.
* ``instagram_replacement_apply(id, brand, actor)``: the only way the token
  moves from a pending replacement into the connection, inside SQL. Runs as
  the owner, with a fixed ``search_path``; it acts only inside the caller's
  tenant (``app_current_org()``), only on a replacement that has not expired,
  and only while the connection is exactly as it was when the client
  authorized. Returns the connection id, or NULL with nothing changed.
* ``instagram_imports.checkpoint_at`` / ``checkpoint_skipped``: the oldest
  timestamp the import has read (stored or skipped) and how many skipped
  items it counted at that second, so a resumed run neither re-counts nor
  re-charges what it already read (docs/instagram.md).

Downgrade (ADR-021): refused, changing nothing, while any pending replacement
exists (it holds a token). Otherwise it restores 0016 exactly; the two
checkpoint columns are dropped (0016 code resumes from the oldest stored
media, as it always did).

Revision ID: 0017
Revises: 0016
"""

from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

UPGRADE = r"""
CREATE TABLE instagram_pending_replacements (
  id                  uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id     uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  brand_id            uuid NOT NULL,
  connection_id       uuid NOT NULL,
  invitation_id       uuid NOT NULL,
  source              text NOT NULL CHECK (source IN ('mock', 'live')),
  -- One account (both set), or several to choose from (both NULL).
  ig_user_id          text CHECK (length(ig_user_id) BETWEEN 1 AND 64),
  username            text CHECK (length(username) BETWEEN 1 AND 60),
  candidates          jsonb NOT NULL DEFAULT '[]',
  client_business_id  text,
  scopes              jsonb NOT NULL DEFAULT '[]',
  token_ciphertext    bytea NOT NULL,
  token_expires_at    timestamptz,
  token_expiry_known  boolean NOT NULL DEFAULT false,
  -- The connection as it was when the client authorized. Approval applies
  -- only while it is still exactly so.
  base_status         text NOT NULL,
  base_ig_user_id     text,
  base_connected_at   timestamptz,
  requested_at        timestamptz NOT NULL DEFAULT now(),
  expires_at          timestamptz NOT NULL,
  PRIMARY KEY (id),
  UNIQUE (organization_id, id),
  UNIQUE (organization_id, brand_id),
  FOREIGN KEY (organization_id, brand_id) REFERENCES brands (organization_id, id) ON DELETE CASCADE,
  FOREIGN KEY (organization_id, connection_id) REFERENCES instagram_connections (organization_id, id)
    ON DELETE CASCADE,
  FOREIGN KEY (organization_id, invitation_id) REFERENCES instagram_invitations (organization_id, id)
    ON DELETE CASCADE,
  CONSTRAINT instagram_pending_replacements_account CHECK (
    (ig_user_id IS NULL) = (username IS NULL)
    AND (ig_user_id IS NOT NULL OR jsonb_array_length(candidates) >= 2)),
  CONSTRAINT instagram_pending_replacements_bounded CHECK (
    expires_at > requested_at AND expires_at <= requested_at + interval '30 days')
);

ALTER TABLE instagram_pending_replacements ENABLE ROW LEVEL SECURITY;
CREATE POLICY instagram_pending_replacements_tenant ON instagram_pending_replacements
  USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());

-- The API writes the encrypted token but cannot read it back.
GRANT INSERT, DELETE ON instagram_pending_replacements TO glowlabs_app;
GRANT SELECT (id, organization_id, brand_id, connection_id, invitation_id, source, ig_user_id,
              username, candidates, client_business_id, scopes, token_expires_at,
              token_expiry_known, base_status, base_ig_user_id, base_connected_at, requested_at,
              expires_at)
  ON instagram_pending_replacements TO glowlabs_app;
REVOKE ALL ON instagram_pending_replacements FROM glowlabs_worker;

CREATE FUNCTION instagram_replacement_apply(p_replacement_id uuid, p_brand_id uuid, p_actor uuid)
RETURNS uuid
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  v_org uuid := app_current_org();
  r instagram_pending_replacements%ROWTYPE;
  v_connection uuid;
BEGIN
  IF v_org IS NULL THEN
    RETURN NULL;
  END IF;
  SELECT * INTO r FROM instagram_pending_replacements
   WHERE id = p_replacement_id AND organization_id = v_org AND brand_id = p_brand_id
     AND expires_at > now()
   FOR UPDATE;
  IF NOT FOUND THEN
    RETURN NULL;
  END IF;
  UPDATE instagram_connections c SET
         status = CASE WHEN r.ig_user_id IS NULL THEN 'needs_account_choice' ELSE 'connected' END,
         source = r.source, ig_user_id = r.ig_user_id, username = r.username,
         candidates = r.candidates, client_business_id = r.client_business_id, scopes = r.scopes,
         token_ciphertext = r.token_ciphertext, token_expires_at = r.token_expires_at,
         token_expiry_known = r.token_expiry_known, connected_by = p_actor,
         connected_via_invitation = r.invitation_id, connected_at = now(), disconnected_at = NULL,
         last_error = NULL, profile = NULL, last_synced_at = NULL, last_sync_job_id = NULL,
         updated_at = now()
   WHERE c.id = r.connection_id AND c.organization_id = v_org AND c.brand_id = p_brand_id
     AND c.status = r.base_status AND c.ig_user_id IS NOT DISTINCT FROM r.base_ig_user_id
     AND c.connected_at IS NOT DISTINCT FROM r.base_connected_at
  RETURNING c.id INTO v_connection;
  IF v_connection IS NULL THEN
    RETURN NULL;
  END IF;
  DELETE FROM instagram_pending_replacements WHERE id = r.id;
  RETURN v_connection;
END;
$$;
REVOKE ALL ON FUNCTION instagram_replacement_apply(uuid, uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION instagram_replacement_apply(uuid, uuid, uuid) TO glowlabs_app;

ALTER TABLE instagram_imports ADD COLUMN checkpoint_at timestamptz;
ALTER TABLE instagram_imports ADD COLUMN checkpoint_skipped integer NOT NULL DEFAULT 0
  CHECK (checkpoint_skipped >= 0);

-- States created per link and hour (the start limit), counted under the
-- link's lock.
CREATE INDEX instagram_invitation_states_invitation_idx
  ON instagram_invitation_states (invitation_id, created_at DESC);
"""

DOWNGRADE = r"""
SET LOCAL lock_timeout = '10s';
LOCK TABLE instagram_pending_replacements IN ACCESS EXCLUSIVE MODE;
DO $$
DECLARE
  v_rows bigint;
BEGIN
  SELECT count(*) INTO v_rows FROM instagram_pending_replacements;
  IF v_rows > 0 THEN
    RAISE EXCEPTION 'downgrade to 0016 refused: % pending connection replacement(s) exist', v_rows
      USING HINT = 'Approve or reject them first, or restore a backup taken before 0017; see docs/instagram.md.';
  END IF;
END;
$$;

DROP INDEX instagram_invitation_states_invitation_idx;
ALTER TABLE instagram_imports DROP COLUMN checkpoint_skipped;
ALTER TABLE instagram_imports DROP COLUMN checkpoint_at;
DROP FUNCTION instagram_replacement_apply(uuid, uuid, uuid);
DROP TABLE instagram_pending_replacements;
"""


def _run_script(script: str) -> None:
    op.get_bind().connection.driver_connection.execute(script)


def upgrade() -> None:
    _run_script(UPGRADE)


def downgrade() -> None:
    _run_script(DOWNGRADE)
