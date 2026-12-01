"""Account administration: membership status and changes, invitations,
self-service password change (F1-03, ADR-023).

The runtime role still cannot write ``users`` or ``memberships``. Every change
goes through one of the SECURITY DEFINER functions below, which take the actor
from the transaction's tenant context, re-check the actor's own membership
under a per-organization lock and write the audit event themselves. The rule
"an organization always keeps an active owner" is a trigger, so it holds for
every path.

Errors the API translates are raised with SQLSTATE ``GL001`` and a stable
identifier as the message (see ``glowlabs.domain.accounts``).

Downgrade: refused, changing nothing, while a revoked membership or any
invitation exists (ADR-021): at 0009 a revoked membership would silently be
active again, and invitation records would be lost.

Revision ID: 0010
Revises: 0009
"""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

UPGRADE = r"""
-- Additive columns. NULL means "never changed": no timestamp is invented for
-- rows that exist already.
ALTER TABLE memberships
  ADD COLUMN status     text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'revoked')),
  ADD COLUMN updated_at timestamptz,
  ADD COLUMN updated_by uuid REFERENCES users (id);
ALTER TABLE users ADD COLUMN password_changed_at timestamptz;

-- A revoked membership no longer makes its organization visible.
ALTER POLICY organizations_visible ON organizations USING (
  id = app_current_org()
  OR id IN (SELECT m.organization_id FROM memberships m
             WHERE m.user_id = app_current_user() AND m.status = 'active'));

-- Who may give which role. An owner may do anything; an administrator manages
-- only editors, reviewers and viewers and can only assign those roles, so an
-- administrator can never create or touch an owner or another administrator.
-- p_current_role is NULL for somebody who is not a member yet.
CREATE FUNCTION membership_may_assign(p_actor_role text, p_current_role text, p_new_role text)
RETURNS boolean LANGUAGE sql IMMUTABLE AS $$
  SELECT coalesce(
    p_actor_role = 'owner'
    OR (p_actor_role = 'admin'
        AND coalesce(p_current_role, 'viewer') IN ('editor', 'reviewer', 'viewer')
        AND p_new_role IN ('editor', 'reviewer', 'viewer')), false)
$$;

-- An organization always keeps at least one active owner whose account is
-- active. The organization row is locked first, so two concurrent changes are
-- checked one after the other, each seeing the other's result.
CREATE FUNCTION memberships_keep_an_owner() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
  IF OLD.role = 'owner' AND OLD.status = 'active'
     AND NOT (NEW.role = 'owner' AND NEW.status = 'active') THEN
    PERFORM 1 FROM organizations o WHERE o.id = OLD.organization_id FOR UPDATE;
    IF NOT EXISTS (
      SELECT 1 FROM memberships m JOIN users u ON u.id = m.user_id
       WHERE m.organization_id = OLD.organization_id AND m.user_id <> OLD.user_id
         AND m.role = 'owner' AND m.status = 'active' AND u.is_active) THEN
      RAISE EXCEPTION 'last_owner' USING ERRCODE = 'GL001';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER memberships_keep_an_owner BEFORE UPDATE OF role, status ON memberships
  FOR EACH ROW EXECUTE FUNCTION memberships_keep_an_owner();

-- The actor of an administrative call: taken from the tenant context, locked
-- against concurrent membership changes, and required to be an active owner
-- or administrator of that organization right now.
CREATE FUNCTION account_admin_role() RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  v_role text;
BEGIN
  IF app_current_org() IS NULL OR app_current_user() IS NULL THEN
    RAISE EXCEPTION 'forbidden' USING ERRCODE = 'GL001';
  END IF;
  PERFORM 1 FROM organizations o WHERE o.id = app_current_org() FOR UPDATE;
  SELECT m.role INTO v_role FROM memberships m JOIN users u ON u.id = m.user_id
   WHERE m.organization_id = app_current_org() AND m.user_id = app_current_user()
     AND m.status = 'active' AND u.is_active;
  IF v_role IS NULL OR v_role NOT IN ('owner', 'admin') THEN
    RAISE EXCEPTION 'forbidden' USING ERRCODE = 'GL001';
  END IF;
  RETURN v_role;
END $$;

CREATE FUNCTION account_audit(p_org uuid, p_actor uuid, p_action text, p_entity_type text,
                              p_entity_id uuid, p_data jsonb) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  INSERT INTO audit_events (organization_id, actor_user_id, actor_label, action, entity_type, entity_id, data)
  SELECT p_org, u.id, u.email, p_action, p_entity_type, p_entity_id, p_data FROM users u WHERE u.id = p_actor
$$;

-- Members of the current organization, for its owners and administrators.
CREATE FUNCTION org_members_list()
RETURNS TABLE (user_id uuid, email text, display_name text, user_active boolean,
               role text, status text, created_at timestamptz, updated_at timestamptz)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
#variable_conflict use_column
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM memberships m JOIN users u ON u.id = m.user_id
     WHERE m.organization_id = app_current_org() AND m.user_id = app_current_user()
       AND m.status = 'active' AND u.is_active AND m.role IN ('owner', 'admin')) THEN
    RAISE EXCEPTION 'forbidden' USING ERRCODE = 'GL001';
  END IF;
  RETURN QUERY
    SELECT u.id, u.email, u.display_name, u.is_active, m.role, m.status, m.created_at, m.updated_at
      FROM memberships m JOIN users u ON u.id = m.user_id
     WHERE m.organization_id = app_current_org()
     ORDER BY u.email;
END $$;

-- Change a member's role and/or status (NULL = leave as it is).
CREATE FUNCTION membership_change(p_user uuid, p_role text, p_status text)
RETURNS TABLE (role text, status text, changed boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
#variable_conflict use_column
DECLARE
  v_actor_role text := account_admin_role();
  v_org        uuid := app_current_org();
  t            memberships%ROWTYPE;
  v_role       text;
  v_status     text;
  v_action     text;
BEGIN
  SELECT * INTO t FROM memberships m
   WHERE m.organization_id = v_org AND m.user_id = p_user FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'member_not_found' USING ERRCODE = 'GL001';
  END IF;
  v_role := coalesce(p_role, t.role);
  v_status := coalesce(p_status, t.status);
  IF v_role NOT IN ('owner', 'admin', 'editor', 'reviewer', 'viewer')
     OR v_status NOT IN ('active', 'revoked') THEN
    RAISE EXCEPTION 'invalid_value' USING ERRCODE = 'GL001';
  END IF;
  IF NOT membership_may_assign(v_actor_role, t.role, v_role) THEN
    RAISE EXCEPTION 'member_change_not_allowed' USING ERRCODE = 'GL001';
  END IF;
  IF v_role = t.role AND v_status = t.status THEN
    RETURN QUERY SELECT t.role, t.status, false;
    RETURN;
  END IF;
  UPDATE memberships m SET role = v_role, status = v_status, updated_at = now(),
         updated_by = app_current_user()
   WHERE m.organization_id = v_org AND m.user_id = p_user;
  v_action := CASE WHEN v_status = t.status THEN 'member.role_changed'
                   WHEN v_status = 'revoked' THEN 'member.revoked'
                   ELSE 'member.reactivated' END;
  PERFORM account_audit(v_org, app_current_user(), v_action, 'membership', p_user,
    jsonb_build_object('role_from', t.role, 'role_to', v_role,
                       'status_from', t.status, 'status_to', v_status));
  RETURN QUERY SELECT v_role, v_status, true;
END $$;

-- Invitations ----------------------------------------------------------------
-- Only the SHA-256 digest of the token is stored. "Expired" is not a stored
-- state: it is a pending invitation whose expires_at has passed.
CREATE TABLE invitations (
  id              uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  email           text NOT NULL CHECK (email = lower(email) AND length(email) BETWEEN 3 AND 254),
  role            text NOT NULL CHECK (role IN ('owner', 'admin', 'editor', 'reviewer', 'viewer')),
  token_hash      text NOT NULL UNIQUE CHECK (token_hash ~ '^[0-9a-f]{64}$'),
  status          text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'revoked')),
  expires_at      timestamptz NOT NULL,
  created_by      uuid NOT NULL REFERENCES users (id),
  created_at      timestamptz NOT NULL DEFAULT now(),
  accepted_by     uuid REFERENCES users (id),
  accepted_at     timestamptz,
  revoked_by      uuid REFERENCES users (id),
  revoked_at      timestamptz,
  revoked_reason  text CHECK (revoked_reason IN ('revoked_by_admin', 'replaced')),
  PRIMARY KEY (id),
  UNIQUE (organization_id, id),
  CONSTRAINT invitations_state_consistent CHECK (
    (status = 'pending' AND accepted_at IS NULL AND revoked_at IS NULL)
    OR (status = 'accepted' AND accepted_at IS NOT NULL AND accepted_by IS NOT NULL AND revoked_at IS NULL)
    OR (status = 'revoked' AND revoked_at IS NOT NULL AND revoked_reason IS NOT NULL AND accepted_at IS NULL))
);
-- At most one open invitation per person and organization.
CREATE UNIQUE INDEX invitations_one_pending ON invitations (organization_id, email)
  WHERE status = 'pending';
CREATE INDEX invitations_tenant_idx ON invitations (organization_id, created_at DESC);

ALTER TABLE invitations ENABLE ROW LEVEL SECURITY;
CREATE POLICY invitations_tenant ON invitations USING (organization_id = app_current_org());
-- Every column except the token digest.
GRANT SELECT (id, organization_id, email, role, status, expires_at, created_by, created_at,
              accepted_by, accepted_at, revoked_by, revoked_at, revoked_reason)
  ON invitations TO glowlabs_app;

CREATE FUNCTION invitation_create(p_email text, p_role text, p_token_hash text, p_ttl_hours integer)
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
  UPDATE invitations i SET status = 'revoked', revoked_at = now(), revoked_by = app_current_user(),
         revoked_reason = 'replaced'
   WHERE i.organization_id = v_org AND i.email = v_email AND i.status = 'pending';
  INSERT INTO invitations (organization_id, email, role, token_hash, expires_at, created_by)
  VALUES (v_org, v_email, p_role, p_token_hash, now() + make_interval(hours => p_ttl_hours),
          app_current_user())
  RETURNING invitations.id, invitations.expires_at INTO v_id, v_expires;
  PERFORM account_audit(v_org, app_current_user(), 'invitation.created', 'invitation', v_id,
    jsonb_build_object('email', v_email, 'role', p_role, 'expires_at', v_expires));
  RETURN QUERY SELECT v_id, v_expires;
END $$;

CREATE FUNCTION invitation_revoke(p_id uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  v_actor_role text := account_admin_role();
  inv          invitations%ROWTYPE;
BEGIN
  SELECT * INTO inv FROM invitations i
   WHERE i.organization_id = app_current_org() AND i.id = p_id FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'invitation_not_found' USING ERRCODE = 'GL001';
  END IF;
  IF NOT membership_may_assign(v_actor_role, NULL, inv.role) THEN
    RAISE EXCEPTION 'invitation_role_not_allowed' USING ERRCODE = 'GL001';
  END IF;
  IF inv.status <> 'pending' THEN
    RAISE EXCEPTION 'invitation_not_pending' USING ERRCODE = 'GL001';
  END IF;
  UPDATE invitations i SET status = 'revoked', revoked_at = now(), revoked_by = app_current_user(),
         revoked_reason = 'revoked_by_admin' WHERE i.id = p_id;
  PERFORM account_audit(inv.organization_id, app_current_user(), 'invitation.revoked', 'invitation',
    p_id, jsonb_build_object('email', inv.email, 'role', inv.role));
END $$;

-- What the holder of a token may see before deciding. No row for an unknown token.
CREATE FUNCTION invitation_lookup(p_token_hash text)
RETURNS TABLE (organization_name text, email text, role text, expires_at timestamptz,
               state text, account_exists boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT o.name, i.email, i.role, i.expires_at,
         CASE WHEN i.status = 'pending' AND i.expires_at <= now() THEN 'expired' ELSE i.status END,
         EXISTS (SELECT 1 FROM users u WHERE u.email = i.email)
    FROM invitations i JOIN organizations o ON o.id = i.organization_id
   WHERE i.token_hash = p_token_hash
$$;

-- Lock the invitation for acceptance and fail unless it can be used now.
-- Lock order is organization, then invitation, as in invitation_create.
CREATE FUNCTION invitation_take(p_token_hash text) RETURNS invitations
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  v_org uuid;
  inv   invitations%ROWTYPE;
BEGIN
  SELECT i.organization_id INTO v_org FROM invitations i WHERE i.token_hash = p_token_hash;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'invitation_invalid' USING ERRCODE = 'GL001';
  END IF;
  PERFORM 1 FROM organizations o WHERE o.id = v_org FOR UPDATE;
  SELECT * INTO inv FROM invitations i WHERE i.token_hash = p_token_hash FOR UPDATE;
  IF inv.status = 'accepted' THEN
    RAISE EXCEPTION 'invitation_used' USING ERRCODE = 'GL001';
  ELSIF inv.status = 'revoked' THEN
    RAISE EXCEPTION 'invitation_revoked' USING ERRCODE = 'GL001';
  ELSIF inv.expires_at <= clock_timestamp() THEN
    RAISE EXCEPTION 'invitation_expired' USING ERRCODE = 'GL001';
  END IF;
  RETURN inv;
END $$;

-- An existing account accepts: it must be signed in (tenant context carries
-- the user) and be the invited person. Its password is never touched.
CREATE FUNCTION invitation_accept_existing(p_token_hash text)
RETURNS TABLE (organization_id uuid, role text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
#variable_conflict use_column
DECLARE
  v_user  uuid := app_current_user();
  v_email text;
  inv     invitations%ROWTYPE;
  m       memberships%ROWTYPE;
BEGIN
  SELECT u.email INTO v_email FROM users u WHERE u.id = v_user AND u.is_active;
  IF v_email IS NULL THEN
    RAISE EXCEPTION 'forbidden' USING ERRCODE = 'GL001';
  END IF;
  inv := invitation_take(p_token_hash);
  IF inv.email <> v_email THEN
    RAISE EXCEPTION 'invitation_email_mismatch' USING ERRCODE = 'GL001';
  END IF;
  SELECT * INTO m FROM memberships x
   WHERE x.organization_id = inv.organization_id AND x.user_id = v_user FOR UPDATE;
  IF FOUND AND m.status = 'active' THEN
    RAISE EXCEPTION 'already_member' USING ERRCODE = 'GL001';
  ELSIF FOUND THEN
    UPDATE memberships x SET role = inv.role, status = 'active', updated_at = now(),
           updated_by = inv.created_by
     WHERE x.organization_id = inv.organization_id AND x.user_id = v_user;
  ELSE
    INSERT INTO memberships (organization_id, user_id, role, updated_by)
    VALUES (inv.organization_id, v_user, inv.role, inv.created_by);
  END IF;
  UPDATE invitations i SET status = 'accepted', accepted_by = v_user, accepted_at = now()
   WHERE i.id = inv.id;
  PERFORM account_audit(inv.organization_id, v_user, 'invitation.accepted', 'invitation', inv.id,
    jsonb_build_object('role', inv.role, 'account', 'existing'));
  RETURN QUERY SELECT inv.organization_id, inv.role;
END $$;

-- A person without an account accepts: the account is created for exactly the
-- invited e-mail address, with the password hash the API computed. Refused if
-- an account with that address exists (it must sign in instead).
CREATE FUNCTION invitation_accept_new(p_token_hash text, p_display_name text, p_password_hash text)
RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  inv    invitations%ROWTYPE;
  v_user uuid;
  v_name text := btrim(p_display_name);
BEGIN
  IF v_name IS NULL OR length(v_name) NOT BETWEEN 1 AND 120
     OR p_password_hash IS NULL OR p_password_hash NOT LIKE '$argon2id$%' THEN
    RAISE EXCEPTION 'invalid_value' USING ERRCODE = 'GL001';
  END IF;
  inv := invitation_take(p_token_hash);
  IF EXISTS (SELECT 1 FROM users u WHERE u.email = inv.email) THEN
    RAISE EXCEPTION 'account_exists' USING ERRCODE = 'GL001';
  END IF;
  INSERT INTO users (email, display_name, password_hash, password_changed_at)
  VALUES (inv.email, v_name, p_password_hash, now()) RETURNING id INTO v_user;
  INSERT INTO memberships (organization_id, user_id, role, updated_by)
  VALUES (inv.organization_id, v_user, inv.role, inv.created_by);
  UPDATE invitations i SET status = 'accepted', accepted_by = v_user, accepted_at = now()
   WHERE i.id = inv.id;
  PERFORM account_audit(inv.organization_id, v_user, 'invitation.accepted', 'invitation', inv.id,
    jsonb_build_object('role', inv.role, 'account', 'new'));
  RETURN v_user;
END $$;

-- Change the password of the signed-in user and end every session of that
-- user, atomically. p_expected_hash is the hash the API verified the current
-- password against: if it is no longer the stored one, nothing happens.
CREATE FUNCTION auth_change_own_password(p_expected_hash text, p_new_hash text) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  v_user    uuid := app_current_user();
  v_revoked integer;
BEGIN
  IF v_user IS NULL OR p_new_hash IS NULL OR p_new_hash NOT LIKE '$argon2id$%' THEN
    RAISE EXCEPTION 'forbidden' USING ERRCODE = 'GL001';
  END IF;
  UPDATE users u SET password_hash = p_new_hash, password_changed_at = now()
   WHERE u.id = v_user AND u.is_active AND u.password_hash = p_expected_hash;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'password_changed_concurrently' USING ERRCODE = 'GL001';
  END IF;
  UPDATE sessions s SET revoked_at = now() WHERE s.user_id = v_user AND s.revoked_at IS NULL;
  GET DIAGNOSTICS v_revoked = ROW_COUNT;
  -- Audit events belong to an organization: one per active membership.
  PERFORM account_audit(m.organization_id, v_user, 'user.password_changed', 'user', v_user,
            jsonb_build_object('sessions_revoked', v_revoked))
     FROM memberships m WHERE m.user_id = v_user AND m.status = 'active';
  RETURN v_revoked;
END $$;

-- Functions are executable by PUBLIC by default: close all of them, then open
-- exactly the entry points the API uses. The worker role gets none.
REVOKE ALL ON FUNCTION
  membership_may_assign(text, text, text), memberships_keep_an_owner(), account_admin_role(),
  account_audit(uuid, uuid, text, text, uuid, jsonb), org_members_list(),
  membership_change(uuid, text, text), invitation_create(text, text, text, integer),
  invitation_revoke(uuid), invitation_lookup(text), invitation_take(text),
  invitation_accept_existing(text), invitation_accept_new(text, text, text),
  auth_change_own_password(text, text)
FROM PUBLIC;
GRANT EXECUTE ON FUNCTION
  membership_may_assign(text, text, text), org_members_list(),
  membership_change(uuid, text, text), invitation_create(text, text, text, integer),
  invitation_revoke(uuid), invitation_lookup(text),
  invitation_accept_existing(text), invitation_accept_new(text, text, text),
  auth_change_own_password(text, text)
TO glowlabs_app;
"""

DOWNGRADE = r"""
SET LOCAL lock_timeout = '10s';
LOCK TABLE memberships, invitations IN ACCESS EXCLUSIVE MODE;
DO $$
DECLARE
  v_revoked bigint;
  v_invitations bigint;
BEGIN
  SELECT count(*) INTO v_revoked FROM memberships WHERE status <> 'active';
  SELECT count(*) INTO v_invitations FROM invitations;
  IF v_revoked > 0 OR v_invitations > 0 THEN
    RAISE EXCEPTION 'downgrade to 0009 refused: % revoked membership(s) and % invitation record(s) exist',
      v_revoked, v_invitations
      USING ERRCODE = 'object_not_in_prerequisite_state',
            DETAIL = 'Revision 0009 has no membership status: a revoked member would have access again. It has no invitation table either: those records would be lost.',
            HINT = 'Stay on this revision and fix forward. Nothing was changed. See docs/accounts.md, "Rolling back migration 0010".';
  END IF;
END $$;

DROP FUNCTION auth_change_own_password(text, text);
DROP FUNCTION invitation_accept_new(text, text, text);
DROP FUNCTION invitation_accept_existing(text);
DROP FUNCTION invitation_take(text);
DROP FUNCTION invitation_lookup(text);
DROP FUNCTION invitation_revoke(uuid);
DROP FUNCTION invitation_create(text, text, text, integer);
DROP TABLE invitations;
DROP FUNCTION membership_change(uuid, text, text);
DROP FUNCTION org_members_list();
DROP FUNCTION account_audit(uuid, uuid, text, text, uuid, jsonb);
DROP FUNCTION account_admin_role();
DROP TRIGGER memberships_keep_an_owner ON memberships;
DROP FUNCTION memberships_keep_an_owner();
DROP FUNCTION membership_may_assign(text, text, text);
ALTER POLICY organizations_visible ON organizations USING (
  id = app_current_org()
  OR id IN (SELECT m.organization_id FROM memberships m WHERE m.user_id = app_current_user()));
ALTER TABLE users DROP COLUMN password_changed_at;
ALTER TABLE memberships DROP COLUMN updated_by, DROP COLUMN updated_at, DROP COLUMN status;
"""


def _run_script(script: str) -> None:
    op.get_bind().connection.driver_connection.execute(script)


def upgrade() -> None:
    _run_script(UPGRADE)


def downgrade() -> None:
    _run_script(DOWNGRADE)
