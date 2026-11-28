"""Assets: immutable uploaded originals that belong to one brand, with RLS.

The row is the authority; the bytes live in the storage root under a path
derived only from the organization and asset IDs (never from the file name).

Revision ID: 0006
Revises: 0005
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

UPGRADE = r"""
CREATE TABLE assets (
  id                uuid NOT NULL,
  organization_id   uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  brand_id          uuid NOT NULL,
  -- Display name only. Never part of a filesystem path.
  original_filename text NOT NULL CHECK (
                      length(original_filename) BETWEEN 1 AND 255
                      AND original_filename !~ '[/\\[:cntrl:]]'),
  -- Detected from the content, not taken from the client.
  media_type        text NOT NULL,
  size_bytes        bigint NOT NULL CHECK (size_bytes > 0),
  sha256            text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
  created_by        uuid REFERENCES users (id),
  created_at        timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (organization_id, id),
  FOREIGN KEY (organization_id, brand_id) REFERENCES brands (organization_id, id)
);
-- No uniqueness on sha256: identical bytes uploaded twice are two assets, so
-- an upload can never reveal that the content already exists somewhere.
CREATE INDEX assets_brand_idx ON assets (organization_id, brand_id, created_at DESC);

ALTER TABLE assets ENABLE ROW LEVEL SECURITY;
CREATE POLICY assets_tenant ON assets
  USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());

-- Originals are immutable: runtime roles can add and read, never change or delete.
GRANT SELECT, INSERT ON assets TO glowlabs_app;
GRANT SELECT ON assets TO glowlabs_worker;
"""

DOWNGRADE = r"""
DROP TABLE IF EXISTS assets;
"""


def _run_script(script: str) -> None:
    op.get_bind().connection.driver_connection.execute(script)


def upgrade() -> None:
    _run_script(UPGRADE)


def downgrade() -> None:
    _run_script(DOWNGRADE)
