"""Align the schema with the workflow engine.

Adds the fields the Python workflow needs but the original schema did not have:
run-level description/approval/config metadata, per-request usage details
(cached tokens, retries, budget rejections), per-area validation checks, and
warnings/assumptions on result versions.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ACTIVE_RUN_STATUSES = (
    "ARRAY['PENDING'::character varying, 'RUNNING'::character varying, "
    "'PAUSED'::character varying, 'NEEDS_REVIEW'::character varying]::text[]"
)

_RUN_STATUSES = (
    "ARRAY['PENDING'::character varying, 'RUNNING'::character varying, "
    "'PAUSED'::character varying, 'NEEDS_REVIEW'::character varying, "
    "'COMPLETED'::character varying, 'FAILED'::character varying, "
    "'CANCELLED'::character varying]::text[]"
)

_USAGE_STATUSES = (
    "ARRAY['SUCCESS'::character varying, 'FAILED'::character varying, "
    "'INCOMPLETE'::character varying, 'BUDGET_REJECTED'::character varying]::text[]"
)


def upgrade() -> None:
    # --- workflow.workflow_runs ------------------------------------------------
    op.add_column(
        "workflow_runs",
        sa.Column("project_description_id", sa.Uuid(), nullable=True),
        schema="workflow",
    )
    op.add_column(
        "workflow_runs",
        sa.Column(
            "approval_mode",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'AUTOMATIC'::character varying"),
        ),
        schema="workflow",
    )
    op.add_column(
        "workflow_runs",
        sa.Column(
            "config_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        schema="workflow",
    )
    op.add_column(
        "workflow_runs",
        sa.Column("error_message", sa.Text(), nullable=True),
        schema="workflow",
    )
    op.add_column(
        "workflow_runs",
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        schema="workflow",
    )
    op.create_foreign_key(
        "fk_workflow_runs_description",
        "workflow_runs",
        "project_descriptions",
        ["project_description_id"],
        ["id"],
        source_schema="workflow",
        referent_schema="projects",
        ondelete="RESTRICT",
    )
    op.create_index(
        "idx_workflow_runs_description",
        "workflow_runs",
        ["project_description_id"],
        schema="workflow",
    )
    op.create_index(
        "uq_workflow_runs_active_project",
        "workflow_runs",
        ["project_id"],
        unique=True,
        schema="workflow",
        postgresql_where=sa.text(f"status::text = ANY ({_ACTIVE_RUN_STATUSES})"),
    )
    op.execute("ALTER TABLE workflow.workflow_runs DROP CONSTRAINT chk_workflow_runs_status")
    op.execute(
        "ALTER TABLE workflow.workflow_runs ADD CONSTRAINT chk_workflow_runs_status "
        f"CHECK (status::text = ANY ({_RUN_STATUSES}))"
    )

    # --- results.stage_result_versions ----------------------------------------
    op.add_column(
        "stage_result_versions",
        sa.Column(
            "warnings",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        schema="results",
    )
    op.add_column(
        "stage_result_versions",
        sa.Column(
            "assumptions",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        schema="results",
    )

    # --- llm.llm_usage_records -------------------------------------------------
    op.add_column(
        "llm_usage_records",
        sa.Column(
            "attempt_number",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        schema="llm",
    )
    op.add_column(
        "llm_usage_records",
        sa.Column(
            "request_sent",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        schema="llm",
    )
    op.add_column(
        "llm_usage_records",
        sa.Column("estimated_input_tokens", sa.BigInteger(), nullable=True),
        schema="llm",
    )
    op.add_column(
        "llm_usage_records",
        sa.Column("cached_input_tokens", sa.BigInteger(), nullable=True),
        schema="llm",
    )
    op.add_column(
        "llm_usage_records",
        sa.Column("effective_input_limit", sa.Integer(), nullable=True),
        schema="llm",
    )
    op.add_column(
        "llm_usage_records",
        sa.Column("token_count_method", sa.String(length=30), nullable=True),
        schema="llm",
    )
    op.execute(
        "ALTER TABLE llm.llm_usage_records DROP CONSTRAINT chk_llm_usage_status"
    )
    op.execute(
        "ALTER TABLE llm.llm_usage_records ADD CONSTRAINT chk_llm_usage_status "
        f"CHECK (request_status::text = ANY ({_USAGE_STATUSES}))"
    )

    # --- results.validation_checks --------------------------------------------
    op.create_table(
        "validation_checks",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("substage_execution_id", sa.Uuid(), nullable=False),
        sa.Column("area", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "area::text = ANY (ARRAY['COMPLETENESS'::character varying, "
            "'REQUIREMENTS'::character varying, "
            "'INTERNAL_CONSISTENCY'::character varying, "
            "'ASSUMPTIONS'::character varying, "
            "'PREVIOUS_STAGE_CONSISTENCY'::character varying]::text[])",
            name="chk_validation_checks_area",
        ),
        sa.CheckConstraint(
            "status::text = ANY (ARRAY['CLEAR'::character varying, "
            "'ISSUE_FOUND'::character varying, "
            "'NOT_APPLICABLE'::character varying]::text[])",
            name="chk_validation_checks_status",
        ),
        sa.ForeignKeyConstraint(
            ["substage_execution_id"],
            ["workflow.workflow_substage_executions.id"],
            name="fk_validation_checks_substage",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="validation_checks_pkey"),
        sa.UniqueConstraint(
            "substage_execution_id",
            "area",
            name="uq_validation_checks_substage_area",
        ),
        schema="results",
    )
    op.create_index(
        "idx_validation_checks_substage",
        "validation_checks",
        ["substage_execution_id"],
        schema="results",
    )


def downgrade() -> None:
    op.drop_index(
        "idx_validation_checks_substage",
        table_name="validation_checks",
        schema="results",
    )
    op.drop_table("validation_checks", schema="results")

    op.execute(
        "ALTER TABLE llm.llm_usage_records DROP CONSTRAINT chk_llm_usage_status"
    )
    op.execute(
        "ALTER TABLE llm.llm_usage_records ADD CONSTRAINT chk_llm_usage_status "
        "CHECK (request_status::text = ANY (ARRAY['SUCCESS'::character varying, "
        "'FAILED'::character varying]::text[]))"
    )
    for column in (
        "token_count_method",
        "effective_input_limit",
        "cached_input_tokens",
        "estimated_input_tokens",
        "request_sent",
        "attempt_number",
    ):
        op.drop_column("llm_usage_records", column, schema="llm")

    op.drop_column("stage_result_versions", "assumptions", schema="results")
    op.drop_column("stage_result_versions", "warnings", schema="results")

    op.execute("ALTER TABLE workflow.workflow_runs DROP CONSTRAINT chk_workflow_runs_status")
    op.execute(
        "ALTER TABLE workflow.workflow_runs ADD CONSTRAINT chk_workflow_runs_status "
        "CHECK (status::text = ANY (ARRAY['PENDING'::character varying, "
        "'RUNNING'::character varying, 'COMPLETED'::character varying, "
        "'FAILED'::character varying, 'CANCELLED'::character varying]::text[]))"
    )
    op.drop_index(
        "uq_workflow_runs_active_project",
        table_name="workflow_runs",
        schema="workflow",
    )
    op.drop_index(
        "idx_workflow_runs_description",
        table_name="workflow_runs",
        schema="workflow",
    )
    op.drop_constraint(
        "fk_workflow_runs_description",
        "workflow_runs",
        schema="workflow",
        type_="foreignkey",
    )
    for column in (
        "heartbeat_at",
        "error_message",
        "config_snapshot",
        "approval_mode",
        "project_description_id",
    ):
        op.drop_column("workflow_runs", column, schema="workflow")
