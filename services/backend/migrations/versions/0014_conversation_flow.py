"""Offline conversation workflow: inbound events, contacts, reply intents,
handoffs, and the ``conversation_flow`` job kind.

Additive: four new tenant tables with row-level security and one more allowed
``jobs.kind``. No existing column or row changes.

Idempotency lives in the constraints, not in application code:

* an event is stored once per organization and platform, by its event id and
  by its comment id (two deliveries of one comment under different event ids
  are still one event);
* one reply intent per event and flow node; one handoff per event;
* one contact per brand, platform and platform user.

Every row of this revision is synthetic and every reply intent is simulated;
the CHECK constraints allow nothing else. A later revision widens them when a
live source or transport exists.

Downgrade (ADR-021): refused, changing nothing, while a conversation job or
any row of the new tables exists. Otherwise it drops the tables and restores
the 0013 constraint exactly.

Revision ID: 0014
Revises: 0013
"""

from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

UPGRADE = r"""
ALTER TABLE jobs DROP CONSTRAINT jobs_kind_check;
ALTER TABLE jobs ADD CONSTRAINT jobs_kind_check
  CHECK (kind IN ('brand_snapshot', 'structured_summary', 'evidence_brief', 'conversation_flow'));

CREATE TABLE conversation_events (
  id                 uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id    uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  brand_id           uuid NOT NULL,
  platform           text NOT NULL CHECK (platform IN ('instagram')),
  kind               text NOT NULL CHECK (kind IN ('comment')),
  source             text NOT NULL CHECK (source IN ('synthetic')),
  external_event_id  text NOT NULL CHECK (length(external_event_id) BETWEEN 1 AND 200),
  post_id            text NOT NULL CHECK (length(post_id) BETWEEN 1 AND 200),
  comment_id         text NOT NULL CHECK (length(comment_id) BETWEEN 1 AND 200),
  author_id          text NOT NULL CHECK (length(author_id) BETWEEN 1 AND 200),
  author_username    text NOT NULL CHECK (length(author_username) BETWEEN 1 AND 60),
  body               text NOT NULL CHECK (length(body) BETWEEN 1 AND 2200),
  -- Facts the policy gate reads. Stated by the synthetic event, not measured.
  eligibility        jsonb NOT NULL,
  flow_name          text NOT NULL,
  job_id             uuid REFERENCES jobs (id),
  outcome            text CHECK (outcome IN ('no_match', 'reply_intended', 'reply_denied', 'no_reply')),
  denial_reason      text,
  created_by         uuid REFERENCES users (id),
  created_at         timestamptz NOT NULL DEFAULT now(),
  processed_at       timestamptz,
  PRIMARY KEY (id),
  UNIQUE (organization_id, id),
  UNIQUE (organization_id, platform, external_event_id),
  UNIQUE (organization_id, platform, comment_id),
  FOREIGN KEY (organization_id, brand_id) REFERENCES brands (organization_id, id) ON DELETE CASCADE,
  CONSTRAINT conversation_events_denial_iff_denied
    CHECK ((denial_reason IS NOT NULL) = (outcome IS NOT DISTINCT FROM 'reply_denied'))
);
CREATE INDEX conversation_events_brand_idx ON conversation_events (organization_id, brand_id, created_at DESC);

CREATE TABLE contacts (
  id                 uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id    uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  brand_id           uuid NOT NULL,
  platform           text NOT NULL CHECK (platform IN ('instagram')),
  platform_user_id   text NOT NULL CHECK (length(platform_user_id) BETWEEN 1 AND 200),
  username           text NOT NULL CHECK (length(username) BETWEEN 1 AND 60),
  stage              text NOT NULL DEFAULT 'lead' CHECK (stage IN ('lead')),
  source             text NOT NULL CHECK (source IN ('instagram_comment')),
  synthetic          boolean NOT NULL CHECK (synthetic),
  first_event_id     uuid NOT NULL,
  last_event_id      uuid NOT NULL,
  event_count        integer NOT NULL DEFAULT 1 CHECK (event_count >= 1),
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (organization_id, id),
  UNIQUE (organization_id, brand_id, platform, platform_user_id),
  FOREIGN KEY (organization_id, brand_id) REFERENCES brands (organization_id, id) ON DELETE CASCADE,
  FOREIGN KEY (organization_id, first_event_id) REFERENCES conversation_events (organization_id, id),
  FOREIGN KEY (organization_id, last_event_id) REFERENCES conversation_events (organization_id, id)
);

CREATE TABLE reply_intents (
  id                 uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id    uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  brand_id           uuid NOT NULL,
  event_id           uuid NOT NULL,
  contact_id         uuid,
  job_id             uuid NOT NULL REFERENCES jobs (id),
  flow_name          text NOT NULL,
  node_id            text NOT NULL,
  channel            text NOT NULL CHECK (channel IN ('instagram_private_reply')),
  body               text NOT NULL CHECK (length(body) BETWEEN 1 AND 2200),
  -- Nothing but a simulated delivery by the fake transport can be stored.
  status             text NOT NULL CHECK (status IN ('simulated')),
  transport          text NOT NULL CHECK (transport IN ('fake')),
  transport_ref      text NOT NULL,
  policy             jsonb NOT NULL,
  created_at         timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (organization_id, event_id, node_id),
  FOREIGN KEY (organization_id, brand_id) REFERENCES brands (organization_id, id) ON DELETE CASCADE,
  FOREIGN KEY (organization_id, event_id) REFERENCES conversation_events (organization_id, id),
  FOREIGN KEY (organization_id, contact_id) REFERENCES contacts (organization_id, id),
  CONSTRAINT reply_intents_policy_allowed CHECK ((policy ->> 'allowed') IS NOT DISTINCT FROM 'true')
);

CREATE TABLE handoffs (
  id                 uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id    uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  brand_id           uuid NOT NULL,
  event_id           uuid NOT NULL,
  contact_id         uuid NOT NULL,
  job_id             uuid NOT NULL REFERENCES jobs (id),
  reason             text NOT NULL CHECK (length(reason) BETWEEN 1 AND 120),
  status             text NOT NULL DEFAULT 'open' CHECK (status IN ('open')),
  created_at         timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (organization_id, event_id),
  FOREIGN KEY (organization_id, brand_id) REFERENCES brands (organization_id, id) ON DELETE CASCADE,
  FOREIGN KEY (organization_id, event_id) REFERENCES conversation_events (organization_id, id),
  FOREIGN KEY (organization_id, contact_id) REFERENCES contacts (organization_id, id)
);

ALTER TABLE conversation_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE contacts ENABLE ROW LEVEL SECURITY;
ALTER TABLE reply_intents ENABLE ROW LEVEL SECURITY;
ALTER TABLE handoffs ENABLE ROW LEVEL SECURITY;
CREATE POLICY conversation_events_tenant ON conversation_events
  USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());
CREATE POLICY contacts_tenant ON contacts
  USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());
CREATE POLICY reply_intents_tenant ON reply_intents
  USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());
CREATE POLICY handoffs_tenant ON handoffs
  USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());

-- The API stores the event and reads everything; only the worker, committing
-- a finished run, writes contacts, intents and handoffs.
GRANT SELECT, INSERT, UPDATE ON conversation_events TO glowlabs_app;
GRANT SELECT, UPDATE ON conversation_events TO glowlabs_worker;
GRANT SELECT ON contacts, reply_intents, handoffs TO glowlabs_app;
GRANT SELECT, INSERT, UPDATE ON contacts TO glowlabs_worker;
GRANT SELECT, INSERT ON reply_intents, handoffs TO glowlabs_worker;
"""

DOWNGRADE = r"""
SET LOCAL lock_timeout = '10s';
LOCK TABLE jobs IN ACCESS EXCLUSIVE MODE;
DO $$
DECLARE
  v_rows bigint;
BEGIN
  SELECT (SELECT count(*) FROM jobs WHERE kind = 'conversation_flow')
       + (SELECT count(*) FROM conversation_events)
       + (SELECT count(*) FROM contacts)
       + (SELECT count(*) FROM reply_intents)
       + (SELECT count(*) FROM handoffs)
    INTO v_rows;
  IF v_rows > 0 THEN
    RAISE EXCEPTION 'downgrade to 0013 refused: % conversation row(s) exist', v_rows
      USING HINT = 'Restore a backup taken before 0014 instead; see docs/conversations.md.';
  END IF;
END;
$$;

DROP TABLE handoffs;
DROP TABLE reply_intents;
DROP TABLE contacts;
DROP TABLE conversation_events;

ALTER TABLE jobs DROP CONSTRAINT jobs_kind_check;
ALTER TABLE jobs ADD CONSTRAINT jobs_kind_check
  CHECK (kind IN ('brand_snapshot', 'structured_summary', 'evidence_brief'));
"""


def _run_script(script: str) -> None:
    op.get_bind().connection.driver_connection.execute(script)


def upgrade() -> None:
    _run_script(UPGRADE)


def downgrade() -> None:
    _run_script(DOWNGRADE)
