"""Account review corrections ACC-R1 and ACC-R2 (review of 4717ef4).

ACC-R1. A session is now issued by ``auth_issue_session``, the only way the
runtime role can create one (its INSERT privilege on ``sessions`` is
revoked). The function locks the user's row in share mode and issues the
session only if the stored password hash is still the one the API verified
and the account is active. A password change updates that row, so the two
cannot interleave:

  * change commits first  -> the login's locked re-check sees the new hash
                             and issues nothing;
  * login locks first     -> the change waits for the login to commit, and
                             its session revocation (a later statement, which
                             sees committed rows) revokes the new session.

The expensive password verification stays outside the lock; only the
comparison of two strings and one INSERT run under it.

ACC-R2. ``invitation_create`` replaced an open invitation for the same
address after checking only the requested role. It now applies the rule of
``invitation_revoke`` to every open invitation it would replace, before
writing anything, under the same organization lock; and it records the
replacement in the audit trail.

No table or data changes. Downgrade restores the 0010 definitions exactly,
and with them both defects: see docs/accounts.md, "Rolling back migration
0011".

Revision ID: 0011
Revises: 0010
"""

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

_INVITATION_CREATE_HEAD = r"""
CREATE OR REPLACE FUNCTION invitation_create(p_email text, p_role text, p_token_hash text, p_ttl_hours integer)
RETURNS TABLE (id uuid, expires_at timestamptz)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
#variable_conflict use_column
DECLARE
  v_actor_role text := account_admin_role();
  v_org        uuid := app_current_org();
  v_email      text := lower(btrim(p_email));
  v_member     memberships%ROWTYPE;
  v_id         uuid;
  v_expires    timestamptz;
  v_old        invitations%ROWTYPE;
BEGIN
  IF p_ttl_hours IS NULL OR p_ttl_hours NOT BETWEEN 1 AND 720 THEN
    RAISE EXCEPTION 'invalid_value' USING ERRCODE = 'GL001';
  END IF;
  SELECT m.* INTO v_member FROM memberships m JOIN users u ON u.id = m.user_id
   WHERE m.organization_id = v_org AND u.email = v_email;
  IF FOUND AND v_member.status = 'active' THEN
    RAISE EXCEPTION 'already_member' USING ERRCODE = 'GL001';
  END IF;
  -- For a former member the invitation is a reactivation: the same authority
  -- is needed as for changing that membership directly.
  IF NOT membership_may_assign(v_actor_role, v_member.role, p_role) THEN
    RAISE EXCEPTION 'invitation_role_not_allowed' USING ERRCODE = 'GL001';
  END IF;
"""

_INVITATION_CREATE_TAIL = r"""
  INSERT INTO invitations (organization_id, email, role, token_hash, expires_at, created_by)
  VALUES (v_org, v_email, p_role, p_token_hash, now() + make_interval(hours => p_ttl_hours),
          app_current_user())
  RETURNING invitations.id, invitations.expires_at INTO v_id, v_expires;
  PERFORM account_audit(v_org, app_current_user(), 'invitation.created', 'invitation', v_id,
    jsonb_build_object('email', v_email, 'role', p_role, 'expires_at', v_expires));
  RETURN QUERY SELECT v_id, v_expires;
END $$;
"""

# 0011: replacing is revoking. The caller needs the authority to revoke every
# open invitation for this address (the rule of invitation_revoke), checked
# before anything is written; each replacement is audited.
_REPLACE_CHECKED = r"""
  FOR v_old IN
    SELECT * FROM invitations i
     WHERE i.organization_id = v_org AND i.email = v_email AND i.status = 'pending'
     FOR UPDATE
  LOOP
    IF NOT membership_may_assign(v_actor_role, NULL, v_old.role) THEN
      RAISE EXCEPTION 'invitation_role_not_allowed' USING ERRCODE = 'GL001';
    END IF;
    UPDATE invitations i SET status = 'revoked', revoked_at = now(), revoked_by = app_current_user(),
           revoked_reason = 'replaced'
     WHERE i.id = v_old.id;
    PERFORM account_audit(v_org, app_current_user(), 'invitation.revoked', 'invitation', v_old.id,
      jsonb_build_object('email', v_old.email, 'role', v_old.role, 'reason', 'replaced'));
  END LOOP;
"""

# 0010, restored verbatim by the downgrade.
_REPLACE_UNCHECKED = r"""
  UPDATE invitations i SET status = 'revoked', revoked_at = now(), revoked_by = app_current_user(),
         revoked_reason = 'replaced'
   WHERE i.organization_id = v_org AND i.email = v_email AND i.status = 'pending';
"""

UPGRADE = (
    r"""
-- ACC-R1 ----------------------------------------------------------------------
CREATE FUNCTION auth_issue_session(p_user uuid, p_verified_hash text, p_token_hash text,
                                   p_csrf_token text, p_ttl_hours integer)
RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  v_hash    text;
  v_active  boolean;
  v_session uuid;
BEGIN
  IF p_verified_hash IS NULL OR p_token_hash IS NULL OR p_csrf_token IS NULL
     OR p_ttl_hours IS NULL OR p_ttl_hours < 1 THEN
    RAISE EXCEPTION 'credentials_changed' USING ERRCODE = 'GL001';
  END IF;
  -- Share lock: logins of the same user do not wait for each other, but a
  -- password change (an UPDATE of this row) and a login exclude each other.
  -- After waiting for a concurrent change the row is read again, so the
  -- comparison below is always against the committed hash.
  SELECT u.password_hash, u.is_active INTO v_hash, v_active
    FROM users u WHERE u.id = p_user FOR SHARE;
  IF NOT FOUND OR NOT v_active OR v_hash IS DISTINCT FROM p_verified_hash THEN
    RAISE EXCEPTION 'credentials_changed' USING ERRCODE = 'GL001';
  END IF;
  INSERT INTO sessions (user_id, token_hash, csrf_token, expires_at)
  VALUES (p_user, p_token_hash, p_csrf_token, now() + make_interval(hours => p_ttl_hours))
  RETURNING id INTO v_session;
  RETURN v_session;
END $$;
REVOKE ALL ON FUNCTION auth_issue_session(uuid, text, text, text, integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth_issue_session(uuid, text, text, text, integer) TO glowlabs_app;
-- The function is now the only way to create a session.
REVOKE INSERT ON sessions FROM glowlabs_app;

-- ACC-R2 ----------------------------------------------------------------------
"""
    + _INVITATION_CREATE_HEAD
    + _REPLACE_CHECKED
    + _INVITATION_CREATE_TAIL
)

DOWNGRADE = (
    r"""
GRANT INSERT ON sessions TO glowlabs_app;
DROP FUNCTION auth_issue_session(uuid, text, text, text, integer);
"""
    + _INVITATION_CREATE_HEAD.replace("  v_old        invitations%ROWTYPE;\n", "")
    # Without the separating blank lines: the function source is then byte
    # for byte the one migration 0010 created.
    + _REPLACE_UNCHECKED.lstrip("\n")
    + _INVITATION_CREATE_TAIL.lstrip("\n")
)


def _run_script(script: str) -> None:
    op.get_bind().connection.driver_connection.execute(script)


def upgrade() -> None:
    _run_script(UPGRADE)


def downgrade() -> None:
    _run_script(DOWNGRADE)
