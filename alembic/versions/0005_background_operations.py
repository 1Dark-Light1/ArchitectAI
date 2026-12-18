"""Background operation lifecycle, retry state and provider call checkpoints.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OPERATION_TYPES = (
    "ARRAY['START_RUN'::character varying, 'RESUME_RUN'::character varying, "
    "'EDIT_STAGE'::character varying, 'REGENERATE_STAGE'::character varying]::text[]"
)
_OPERATION_STATUSES = (
    "ARRAY['QUEUED'::character varying, 'RUNNING'::character varying, "
    "'SUCCEEDED'::character varying, 'FAILED'::character varying, "
    "'RECOVERY_REQUIRED'::character varying]::text[]"
)


def upgrade() -> None:
    op.create_table(
        "background_operations",
        sa.Column(
            "operation_id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("request_key", sa.Text(), nullable=False),
        sa.Column("request_hash", sa.Text(), nullable=False),
        sa.Column(
            "run_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("operation_type", sa.String(32), nullable=False),
        sa.Column("stage_key", sa.String(64), nullable=True),
        sa.Column("expected_revision", sa.Integer(), nullable=True),
        sa.Column(
            "baseline_state",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("payload", postgresql.JSONB(), nullable=True),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'QUEUED'::character varying"),
        ),
        sa.Column(
            "attempts",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            f"operation_type::text = ANY ({_OPERATION_TYPES})",
            name="chk_background_operations_type",
        ),
        sa.CheckConstraint(
            f"status::text = ANY ({_OPERATION_STATUSES})",
            name="chk_background_operations_status",
        ),
        sa.CheckConstraint(
            "attempts >= 0",
            name="chk_background_operations_attempts",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["workflow.workflow_runs.id"],
            name="fk_background_operations_run",
            ondelete="CASCADE",
        ),
        schema="workflow",
    )
    op.create_index(
        "uq_background_operations_request_key",
        "background_operations",
        ["request_key"],
        unique=True,
        schema="workflow",
    )
    op.create_index(
        "uq_background_operations_active_run",
        "background_operations",
        ["run_id"],
        unique=True,
        schema="workflow",
        postgresql_where=sa.text(
            "status IN ('QUEUED'::character varying, 'RUNNING'::character varying, "
            "'RECOVERY_REQUIRED'::character varying)"
        ),
    )
    op.create_index(
        "idx_background_operations_due",
        "background_operations",
        ["status", "next_attempt_at"],
        schema="workflow",
    )

    op.add_column(
        "workflow_substage_executions",
        sa.Column(
            "operation_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        schema="workflow",
    )
    op.add_column(
        "workflow_substage_executions",
        sa.Column(
            "provider_call_started_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        schema="workflow",
    )
    op.create_index(
        "idx_substage_executions_operation",
        "workflow_substage_executions",
        ["operation_id"],
        schema="workflow",
    )
    op.create_foreign_key(
        "fk_substage_executions_operation",
        "workflow_substage_executions",
        "background_operations",
        ["operation_id"],
        ["operation_id"],
        source_schema="workflow",
        referent_schema="workflow",
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_substage_executions_operation",
        "workflow_substage_executions",
        schema="workflow",
        type_="foreignkey",
    )
    op.drop_index(
        "idx_substage_executions_operation",
        table_name="workflow_substage_executions",
        schema="workflow",
    )
    op.drop_column(
        "workflow_substage_executions",
        "provider_call_started_at",
        schema="workflow",
    )
    op.drop_column(
        "workflow_substage_executions",
        "operation_id",
        schema="workflow",
    )
    op.drop_index(
        "idx_background_operations_due",
        table_name="background_operations",
        schema="workflow",
    )
    op.drop_index(
        "uq_background_operations_active_run",
        table_name="background_operations",
        schema="workflow",
    )
    op.drop_index(
        "uq_background_operations_request_key",
        table_name="background_operations",
        schema="workflow",
    )
    op.drop_table("background_operations", schema="workflow")
