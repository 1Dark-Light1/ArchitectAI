"""Stage 2: manual approval, pause reasons, raw responses, artifact lifecycle.

Adds:
- ``workflow_stage_executions.approval_comment`` — decision comment;
- ``workflow_runs.pause_reason`` — why a run is paused (review/interrupted/rejected);
- ``workflow_substage_executions.raw_response`` + ``raw_response_received_at`` —
  the model answer is stored immediately after it is received so an interrupted
  run can be replayed without paying for the same request twice;
- ``SUPERSEDED`` artifact storage status — old RECOVERY_CONTEXT rows are marked,
  never deleted;
- a partial index for pending approvals.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ARTIFACT_STORAGE = (
    "ARRAY['ACTIVE'::character varying, 'PENDING_CLEANUP'::character varying, "
    "'DELETED'::character varying, 'PRESERVED'::character varying, "
    "'SUPERSEDED'::character varying]::text[]"
)


def upgrade() -> None:
    op.add_column(
        "workflow_stage_executions",
        sa.Column("approval_comment", sa.Text(), nullable=True),
        schema="workflow",
    )
    op.add_column(
        "workflow_runs",
        sa.Column("pause_reason", sa.Text(), nullable=True),
        schema="workflow",
    )
    op.add_column(
        "workflow_substage_executions",
        sa.Column("raw_response", sa.Text(), nullable=True),
        schema="workflow",
    )
    op.add_column(
        "workflow_substage_executions",
        sa.Column(
            "raw_response_received_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        schema="workflow",
    )

    op.execute(
        "ALTER TABLE workflow.workflow_artifacts "
        "DROP CONSTRAINT chk_workflow_artifacts_storage"
    )
    op.execute(
        "ALTER TABLE workflow.workflow_artifacts "
        "ADD CONSTRAINT chk_workflow_artifacts_storage "
        f"CHECK (storage_status::text = ANY ({_ARTIFACT_STORAGE}))"
    )

    op.create_index(
        "idx_stage_executions_pending_approval",
        "workflow_stage_executions",
        ["workflow_run_id"],
        schema="workflow",
        postgresql_where=sa.text("approval_status = 'PENDING'::character varying"),
    )


def downgrade() -> None:
    op.drop_index(
        "idx_stage_executions_pending_approval",
        table_name="workflow_stage_executions",
        schema="workflow",
    )
    op.execute(
        "ALTER TABLE workflow.workflow_artifacts "
        "DROP CONSTRAINT chk_workflow_artifacts_storage"
    )
    op.execute(
        "ALTER TABLE workflow.workflow_artifacts "
        "ADD CONSTRAINT chk_workflow_artifacts_storage "
        "CHECK (storage_status::text = ANY (ARRAY['ACTIVE'::character varying, "
        "'PENDING_CLEANUP'::character varying, 'DELETED'::character varying, "
        "'PRESERVED'::character varying]::text[]))"
    )
    op.drop_column("workflow_substage_executions", "raw_response_received_at", schema="workflow")
    op.drop_column("workflow_substage_executions", "raw_response", schema="workflow")
    op.drop_column("workflow_runs", "pause_reason", schema="workflow")
    op.drop_column("workflow_stage_executions", "approval_comment", schema="workflow")
