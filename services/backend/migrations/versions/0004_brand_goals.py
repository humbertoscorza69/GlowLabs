"""Brand goals: measurable targets that belong to one brand, with RLS.

Revision ID: 0004
Revises: 0003
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

UPGRADE = r"""
CREATE TABLE brand_goals (
  id                   uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id      uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  brand_id             uuid NOT NULL,
  name                 text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 120),
  goal_type            text NOT NULL CHECK (goal_type IN (
                         'awareness', 'engagement', 'audience_growth', 'traffic',
                         'leads', 'sales', 'retention', 'other')),
  metric               text NOT NULL CHECK (metric IN (
                         'reach', 'impressions', 'followers', 'engagement_rate', 'video_views',
                         'profile_visits', 'link_clicks', 'leads', 'conversions', 'revenue',
                         'custom')),
  -- Required for a custom metric: what exactly is being counted.
  metric_label         text CHECK (metric_label IS NULL OR length(btrim(metric_label)) BETWEEN 1 AND 120),
  data_source          text NOT NULL CHECK (data_source IN (
                         'instagram_insights', 'meta_ads', 'web_analytics', 'crm',
                         'ecommerce', 'manual', 'other')),
  unit                 text NOT NULL CHECK (unit IN ('count', 'percent', 'currency', 'ratio')),
  currency             text CHECK (currency ~ '^[A-Z]{3}$'),
  direction            text NOT NULL CHECK (direction IN ('increase', 'decrease')),
  -- Unknown baseline is NULL plus a reason, never a fabricated zero.
  baseline_value       numeric(20, 4) CHECK (baseline_value >= 0),
  baseline_null_reason text CHECK (baseline_null_reason IN ('not_measured_yet', 'not_available')),
  target_value         numeric(20, 4) NOT NULL CHECK (target_value >= 0),
  starts_on            date NOT NULL,
  due_on               date NOT NULL,
  status               text NOT NULL DEFAULT 'active' CHECK (status IN (
                         'draft', 'active', 'achieved', 'missed', 'archived')),
  archived_at          timestamptz,
  version              integer NOT NULL DEFAULT 1,
  created_by           uuid REFERENCES users (id),
  created_at           timestamptz NOT NULL DEFAULT now(),
  updated_at           timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (organization_id, id),
  -- A goal can only reference a brand of the same organization.
  FOREIGN KEY (organization_id, brand_id) REFERENCES brands (organization_id, id) ON DELETE CASCADE,
  CONSTRAINT brand_goals_timeframe CHECK (due_on > starts_on),
  CONSTRAINT brand_goals_custom_metric_label CHECK (metric <> 'custom' OR metric_label IS NOT NULL),
  CONSTRAINT brand_goals_currency_iff_unit CHECK ((unit = 'currency') = (currency IS NOT NULL)),
  CONSTRAINT brand_goals_percent_range CHECK (
    unit <> 'percent' OR (target_value <= 100 AND coalesce(baseline_value, 0) <= 100)),
  CONSTRAINT brand_goals_baseline_known_or_reason CHECK (
    (baseline_value IS NOT NULL AND baseline_null_reason IS NULL)
    OR (baseline_value IS NULL AND baseline_null_reason IS NOT NULL)),
  CONSTRAINT brand_goals_target_moves CHECK (
    baseline_value IS NULL
    OR (direction = 'increase' AND target_value > baseline_value)
    OR (direction = 'decrease' AND target_value < baseline_value)),
  -- Leads, conversions and revenue are business outcomes. They cannot be read
  -- from social engagement data: likes are not sales.
  CONSTRAINT brand_goals_outcome_needs_outcome_source CHECK (
    metric NOT IN ('leads', 'conversions', 'revenue') OR data_source <> 'instagram_insights'),
  CONSTRAINT brand_goals_archived_consistent CHECK ((status = 'archived') = (archived_at IS NOT NULL))
);
CREATE INDEX brand_goals_brand_idx ON brand_goals (organization_id, brand_id, due_on);

ALTER TABLE brand_goals ENABLE ROW LEVEL SECURITY;
CREATE POLICY brand_goals_tenant ON brand_goals
  USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());

GRANT SELECT, INSERT, UPDATE ON brand_goals TO glowlabs_app;
"""

DOWNGRADE = r"""
DROP TABLE IF EXISTS brand_goals;
"""


def _run_script(script: str) -> None:
    op.get_bind().connection.driver_connection.execute(script)


def upgrade() -> None:
    _run_script(UPGRADE)


def downgrade() -> None:
    _run_script(DOWNGRADE)
