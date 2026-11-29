"""the referee counts its runs and keeps a test the agent never sees

Revision ID: 0012
Revises: 0010
Create Date: 2026-11-28

Two kinds of evidence a fix verdict did not carry before:

- How many times the reproduction ran, and how many runs agreed. A failure seen once may
  be flake; a reproduction is handed to an agent only after every run of the freeze went
  red, and a fix is confirmed only after every run of the verification went green. The
  counts are stored so the proof can state them, not just the conclusion.
- A held-out reproduction: the same steps under a stricter oracle (any server error, any
  uncaught page error), frozen beside the visible test and never served to an agent. A fix
  that satisfies the visible test without fixing the flow (renaming the exception, moving
  the failure to another endpoint) fails it.

Every column is nullable: NULL marks a row frozen or verified before this existed, and
those rows degrade (reported as not measured) rather than refuse.

The number 0011 is deliberately skipped: it is taken on another line of development. That
line merges this one with a merge revision, not by renumbering.
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "0012"
down_revision: Union[str, None] = "0010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# IF NOT EXISTS throughout: db.py's SCHEMA_SQL already declares these columns for fresh
# databases, and alembic replays history on top of it (see 0009 for why).
_FROZEN = ("red_runs INTEGER", "red_failures INTEGER", "held_out_script TEXT",
           "held_out_sha256 TEXT", "held_out_red_verdict TEXT")
_VERIFIED = ("runs INTEGER", "runs_passed INTEGER", "held_out_result TEXT")


def upgrade() -> None:
    for column in _FROZEN:
        op.execute(f"ALTER TABLE stepstitch_frozen_repros ADD COLUMN IF NOT EXISTS {column}")
    for column in _VERIFIED:
        op.execute(f"ALTER TABLE stepstitch_verifications ADD COLUMN IF NOT EXISTS {column}")


def downgrade() -> None:
    for column in _VERIFIED:
        name = column.split()[0]
        op.execute(f"ALTER TABLE stepstitch_verifications DROP COLUMN IF EXISTS {name}")
    for column in _FROZEN:
        name = column.split()[0]
        op.execute(f"ALTER TABLE stepstitch_frozen_repros DROP COLUMN IF EXISTS {name}")
