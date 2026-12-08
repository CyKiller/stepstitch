"""links from a failure to the tickets and pull requests that answer it, and when each
agent token was last used

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-03

Additive:

- one table, ``stepstitch_trace_links``. A row points a trace at a ticket, a pull request
  or a CI run by URL. The URL is stored as text and never fetched by the host; the service
  validates it (http or https, a host, at most 2,000 characters) before it is written.
  Nothing deletes a link with its trace at the database level: the retention purge and
  erase-by-user delete every link whose trace is gone, right after the traces.
- one nullable column, ``stepstitch_agents.last_used_at``: when the token last made an
  allowed request, written at most once a minute. NULL on every row until then.

IF NOT EXISTS throughout: db.py's SCHEMA_SQL already declares this table for fresh
databases, and alembic replays history on top of it (see 0009 for why).
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "0013"
down_revision: Union[str, None] = "0012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS stepstitch_trace_links (
            id          TEXT PRIMARY KEY,
            trace_id    TEXT NOT NULL,
            kind        TEXT NOT NULL,
            label       TEXT NOT NULL,
            url         TEXT NOT NULL,
            status      TEXT NOT NULL,
            created_by  TEXT NOT NULL,
            created_at  TIMESTAMPTZ NOT NULL,
            updated_at  TIMESTAMPTZ NOT NULL
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_stepstitch_trace_links_trace "
        "ON stepstitch_trace_links (trace_id, created_at DESC)"
    )
    op.execute(
        "ALTER TABLE stepstitch_agents ADD COLUMN IF NOT EXISTS last_used_at TIMESTAMPTZ")


def downgrade() -> None:
    op.execute("ALTER TABLE stepstitch_agents DROP COLUMN IF EXISTS last_used_at")
    op.execute("DROP INDEX IF EXISTS ix_stepstitch_trace_links_trace")
    op.execute("DROP TABLE IF EXISTS stepstitch_trace_links")
