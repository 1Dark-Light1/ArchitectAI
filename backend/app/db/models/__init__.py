"""SQLAlchemy ORM models for the ArchitectAI PostgreSQL schema.

Generated from the live schema (8 schemas, 29 tables) and then aligned with the
workflow engine (see alembic/versions/0002_engine_alignment.py). Table/class
grouping follows the database schemas:
auth, projects, workflow, results, knowledge_base, llm, experiments, system.

Note: expression indexes (``uq_users_email_lower``, ``uq_technologies_category_lower_name``)
are declared at the end of this module.
"""

from __future__ import annotations

import datetime
import decimal
import uuid
from typing import Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    FetchedValue,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    PrimaryKeyConstraint,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import INET, JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..base import Base

class Role(Base):
    __tablename__ = 'roles'
    __table_args__ = (
        CheckConstraint('length(TRIM(BOTH FROM name)) > 0', name='chk_roles_name_not_empty'),
        PrimaryKeyConstraint('id', name='roles_pkey'),
        UniqueConstraint('name', name='roles_name_key'),
        {'schema': 'auth'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    name: Mapped[str] = mapped_column(String(50), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    description: Mapped[Optional[str]] = mapped_column(Text)

    user_roles: Mapped[list['UserRole']] = relationship('UserRole', back_populates='role')


class User(Base):
    __tablename__ = 'users'
    __table_args__ = (
        CheckConstraint("jsonb_typeof(settings) = 'object'::text", name='chk_users_settings_object'),
        CheckConstraint('length(TRIM(BOTH FROM email)) > 0', name='chk_users_email_not_empty'),
        CheckConstraint('length(TRIM(BOTH FROM password_hash)) > 0', name='chk_users_password_hash_not_empty'),
        PrimaryKeyConstraint('id', name='users_pkey'),
        {'schema': 'auth'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('true'))
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    settings: Mapped[object] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    first_name: Mapped[Optional[str]] = mapped_column(String(100))
    last_name: Mapped[Optional[str]] = mapped_column(String(100))
    avatar_url: Mapped[Optional[str]] = mapped_column(Text)
    bio: Mapped[Optional[str]] = mapped_column(Text)
    last_login_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))

    stage_result_versions: Mapped[list['StageResultVersion']] = relationship('StageResultVersion', back_populates='author_user')
    workflow_stage_executions: Mapped[list['WorkflowStageExecution']] = relationship('WorkflowStageExecution', back_populates='users')
    auth_tokens: Mapped[list['AuthToken']] = relationship('AuthToken', back_populates='user')
    user_roles: Mapped[list['UserRole']] = relationship('UserRole', back_populates='user')
    user_sessions: Mapped[list['UserSession']] = relationship('UserSession', back_populates='user')
    experiment_cases: Mapped[list['ExperimentCase']] = relationship('ExperimentCase', back_populates='users')
    projects: Mapped[list['Project']] = relationship('Project', back_populates='owner')
    audit_logs: Mapped[list['AuditLog']] = relationship('AuditLog', back_populates='user')
    system_settings: Mapped[list['SystemSetting']] = relationship('SystemSetting', back_populates='users')
    project_descriptions: Mapped[list['ProjectDescription']] = relationship('ProjectDescription', back_populates='users')
    project_members_invited_by: Mapped[list['ProjectMember']] = relationship('ProjectMember', foreign_keys='[ProjectMember.invited_by]', back_populates='users')
    project_members_user: Mapped[list['ProjectMember']] = relationship('ProjectMember', foreign_keys='[ProjectMember.user_id]', back_populates='user')
    workflow_runs: Mapped[list['WorkflowRun']] = relationship('WorkflowRun', back_populates='users')


class TechnologyCategory(Base):
    __tablename__ = 'technology_categories'
    __table_args__ = (
        CheckConstraint('length(TRIM(BOTH FROM name)) > 0', name='chk_technology_categories_name'),
        CheckConstraint('parent_category_id IS NULL OR parent_category_id <> id', name='chk_technology_categories_parent'),
        ForeignKeyConstraint(['parent_category_id'], ['knowledge_base.technology_categories.id'], ondelete='RESTRICT', name='fk_technology_categories_parent'),
        PrimaryKeyConstraint('id', name='technology_categories_pkey'),
        UniqueConstraint('name', name='technology_categories_name_key'),
        Index('idx_technology_categories_parent', 'parent_category_id'),
        {'schema': 'knowledge_base'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    description: Mapped[Optional[str]] = mapped_column(Text)
    parent_category_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)

    parent_category: Mapped[Optional['TechnologyCategory']] = relationship('TechnologyCategory', remote_side=[id], back_populates='parent_category_reverse')
    parent_category_reverse: Mapped[list['TechnologyCategory']] = relationship('TechnologyCategory', remote_side=[parent_category_id], back_populates='parent_category')
    technologies: Mapped[list['Technology']] = relationship('Technology', back_populates='category')


class LlmModel(Base):
    __tablename__ = 'llm_models'
    __table_args__ = (
        CheckConstraint('context_window_tokens > 0', name='chk_llm_models_context_window'),
        CheckConstraint('input_price_per_million IS NULL OR input_price_per_million >= 0::numeric', name='chk_llm_models_input_price'),
        CheckConstraint('length(TRIM(BOTH FROM currency)) > 0', name='chk_llm_models_currency'),
        CheckConstraint('length(TRIM(BOTH FROM display_name)) > 0', name='chk_llm_models_display_name'),
        CheckConstraint('length(TRIM(BOTH FROM model_identifier)) > 0', name='chk_llm_models_identifier'),
        CheckConstraint('length(TRIM(BOTH FROM provider)) > 0', name='chk_llm_models_provider'),
        CheckConstraint('max_output_tokens IS NULL OR max_output_tokens > 0 AND max_output_tokens <= context_window_tokens', name='chk_llm_models_max_output'),
        CheckConstraint('output_price_per_million IS NULL OR output_price_per_million >= 0::numeric', name='chk_llm_models_output_price'),
        PrimaryKeyConstraint('id', name='llm_models_pkey'),
        UniqueConstraint('provider', 'model_identifier', name='uq_llm_models_provider_identifier'),
        Index('idx_llm_models_provider_active', 'provider', 'is_active'),
        {'schema': 'llm'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    model_identifier: Mapped[str] = mapped_column(String(150), nullable=False)
    display_name: Mapped[str] = mapped_column(String(150), nullable=False)
    context_window_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(10), nullable=False, server_default=text("'USD'::character varying"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('true'))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    base_url: Mapped[Optional[str]] = mapped_column(Text)
    max_output_tokens: Mapped[Optional[int]] = mapped_column(Integer)
    input_price_per_million: Mapped[Optional[decimal.Decimal]] = mapped_column(Numeric(14, 8))
    output_price_per_million: Mapped[Optional[decimal.Decimal]] = mapped_column(Numeric(14, 8))

    llm_configurations: Mapped[list['LlmConfiguration']] = relationship('LlmConfiguration', back_populates='model')
    llm_usage_records: Mapped[list['LlmUsageRecord']] = relationship('LlmUsageRecord', back_populates='model')


class StageResultVersion(Base):
    __tablename__ = 'stage_result_versions'
    __table_args__ = (
        CheckConstraint("author_type::text = 'USER'::text AND author_user_id IS NOT NULL OR author_type::text = 'LLM'::text AND author_user_id IS NULL", name='chk_result_versions_author_user'),
        CheckConstraint("author_type::text = ANY (ARRAY['LLM'::character varying, 'USER'::character varying]::text[])", name='chk_result_versions_author_type'),
        CheckConstraint("jsonb_typeof(content) = 'object'::text", name='chk_result_versions_content'),
        CheckConstraint("jsonb_typeof(input_versions) = 'object'::text", name='chk_result_versions_input_versions'),
        CheckConstraint('length(TRIM(BOTH FROM schema_version)) > 0', name='chk_result_versions_schema'),
        CheckConstraint('parent_version_id IS NULL OR parent_version_id <> id', name='chk_result_versions_parent'),
        CheckConstraint('version > 0', name='chk_result_versions_version'),
        ForeignKeyConstraint(['author_user_id'], ['auth.users.id'], ondelete='RESTRICT', name='fk_result_versions_author'),
        ForeignKeyConstraint(['source_substage_execution_id'], ['workflow.workflow_substage_executions.id'], ondelete='RESTRICT', name='fk_result_versions_substage'),
        ForeignKeyConstraint(['source_operation_id'], ['workflow.background_operations.operation_id'], ondelete='SET NULL', name='fk_result_versions_source_operation'),
        ForeignKeyConstraint(['stage_result_id', 'parent_version_id'], ['results.stage_result_versions.stage_result_id', 'results.stage_result_versions.id'], ondelete='RESTRICT', name='fk_result_versions_parent'),
        ForeignKeyConstraint(['stage_result_id', 'stage_execution_id'], ['results.stage_results.id', 'results.stage_results.stage_execution_id'], ondelete='CASCADE', name='fk_result_versions_result_execution'),
        PrimaryKeyConstraint('id', name='stage_result_versions_pkey'),
        UniqueConstraint('stage_execution_id', 'id', name='uq_result_versions_execution_id'),
        UniqueConstraint('stage_result_id', 'id', name='uq_result_versions_result_id'),
        UniqueConstraint('stage_result_id', 'version', name='uq_result_versions_result_version'),
        Index('idx_result_versions_author', 'author_user_id'),
        Index('idx_result_versions_parent', 'stage_result_id', 'parent_version_id'),
        Index('idx_result_versions_result_execution', 'stage_result_id', 'stage_execution_id'),
        Index('idx_result_versions_source_substage', 'source_substage_execution_id'),
        Index(
            'uq_result_versions_source_operation',
            'stage_execution_id',
            'source_operation_id',
            unique=True,
            postgresql_where=text('source_operation_id IS NOT NULL'),
        ),
        Index(
            'idx_result_versions_source_operation',
            'source_operation_id',
            postgresql_where=text('source_operation_id IS NOT NULL'),
        ),
        {'schema': 'results'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    stage_result_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    stage_execution_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[object] = mapped_column(JSONB, nullable=False)
    schema_version: Mapped[str] = mapped_column(String(30), nullable=False)
    author_type: Mapped[str] = mapped_column(String(20), nullable=False)
    input_versions: Mapped[object] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    author_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    source_substage_execution_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    source_operation_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    parent_version_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    change_reason: Mapped[Optional[str]] = mapped_column(Text)
    warnings: Mapped[object] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    assumptions: Mapped[object] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))

    author_user: Mapped[Optional['User']] = relationship('User', back_populates='stage_result_versions')
    source_substage_execution: Mapped[Optional['WorkflowSubstageExecution']] = relationship('WorkflowSubstageExecution', back_populates='stage_result_versions')
    stage_result_versions: Mapped[Optional['StageResultVersion']] = relationship('StageResultVersion', remote_side=[stage_result_id, id], back_populates='stage_result_versions_reverse')
    stage_result_versions_reverse: Mapped[list['StageResultVersion']] = relationship('StageResultVersion', remote_side=[stage_result_id, parent_version_id], back_populates='stage_result_versions')
    stage_results: Mapped['StageResult'] = relationship('StageResult', foreign_keys=[stage_result_id, stage_execution_id], back_populates='stage_result_versions_stage_result_stage_execution', overlaps='stage_result_versions,stage_result_versions_reverse')
    stage_results_id_current_version: Mapped[list['StageResult']] = relationship('StageResult', foreign_keys='[StageResult.id, StageResult.current_version_id]', back_populates='stage_result_versions')
    workflow_stage_executions: Mapped[list['WorkflowStageExecution']] = relationship('WorkflowStageExecution', back_populates='stage_result_versions')


class StageResult(Base):
    __tablename__ = 'stage_results'
    __table_args__ = (
        ForeignKeyConstraint(['id', 'current_version_id'], ['results.stage_result_versions.stage_result_id', 'results.stage_result_versions.id'], ondelete='RESTRICT', name='fk_stage_results_current_version'),
        ForeignKeyConstraint(['stage_execution_id'], ['workflow.workflow_stage_executions.id'], ondelete='RESTRICT', name='fk_stage_results_execution'),
        PrimaryKeyConstraint('id', name='stage_results_pkey'),
        UniqueConstraint('id', 'stage_execution_id', name='uq_stage_results_id_execution'),
        UniqueConstraint('stage_execution_id', name='stage_results_stage_execution_id_key'),
        {'schema': 'results'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    stage_execution_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    current_version_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)

    stage_result_versions_stage_result_stage_execution: Mapped[list['StageResultVersion']] = relationship('StageResultVersion', foreign_keys='[StageResultVersion.stage_result_id, StageResultVersion.stage_execution_id]', back_populates='stage_results', overlaps='stage_result_versions,stage_result_versions_reverse')
    stage_result_versions: Mapped[Optional['StageResultVersion']] = relationship('StageResultVersion', foreign_keys=[id, current_version_id], back_populates='stage_results_id_current_version')
    stage_execution: Mapped['WorkflowStageExecution'] = relationship('WorkflowStageExecution', back_populates='stage_results')


class WorkflowStageExecution(Base):
    __tablename__ = 'workflow_stage_executions'
    __table_args__ = (
        CheckConstraint("approval_status::text = 'APPROVED'::text AND approved_version_id IS NOT NULL AND approved_by IS NOT NULL AND approved_at IS NOT NULL OR approval_status::text <> 'APPROVED'::text AND approved_version_id IS NULL AND approved_by IS NULL AND approved_at IS NULL", name='chk_stage_executions_approved_data'),
        CheckConstraint("approval_status::text = ANY (ARRAY['NOT_REQUIRED'::character varying, 'PENDING'::character varying, 'APPROVED'::character varying, 'REJECTED'::character varying]::text[])", name='chk_stage_executions_approval'),
        CheckConstraint('completed_at IS NULL OR started_at IS NOT NULL AND completed_at >= started_at', name='chk_stage_executions_dates'),
        CheckConstraint('execution_order > 0', name='chk_stage_executions_order'),
        CheckConstraint('execution_revision > 0', name='chk_stage_executions_revision'),
        CheckConstraint('length(TRIM(BOTH FROM stage_key)) > 0', name='chk_stage_executions_key'),
        CheckConstraint("status::text = 'INVALIDATED'::text AND invalidated_at IS NOT NULL AND invalidation_reason IS NOT NULL OR status::text <> 'INVALIDATED'::text AND invalidated_at IS NULL AND invalidation_reason IS NULL", name='chk_stage_executions_invalidation'),
        CheckConstraint("status::text = ANY (ARRAY['PENDING'::character varying, 'RUNNING'::character varying, 'COMPLETED'::character varying, 'FAILED'::character varying, 'INVALIDATED'::character varying, 'SKIPPED'::character varying]::text[])", name='chk_stage_executions_status'),
        ForeignKeyConstraint(['approved_by'], ['auth.users.id'], ondelete='RESTRICT', name='fk_stage_executions_approved_by'),
        ForeignKeyConstraint(['id', 'approved_version_id'], ['results.stage_result_versions.stage_execution_id', 'results.stage_result_versions.id'], ondelete='RESTRICT', name='fk_stage_execution_approved_version'),
        ForeignKeyConstraint(['workflow_run_id'], ['workflow.workflow_runs.id'], ondelete='CASCADE', name='fk_stage_executions_run'),
        PrimaryKeyConstraint('id', name='workflow_stage_executions_pkey'),
        UniqueConstraint('workflow_run_id', 'stage_key', name='uq_stage_execution_run_key'),
        Index('idx_stage_executions_approved_by', 'approved_by'),
        Index('idx_stage_executions_run_order', 'workflow_run_id', 'execution_order'),
        Index('idx_stage_executions_pending_approval', 'workflow_run_id', postgresql_where=text("approval_status = 'PENDING'::character varying")),
        {'schema': 'workflow'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    workflow_run_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    stage_key: Mapped[str] = mapped_column(String(60), nullable=False)
    execution_order: Mapped[int] = mapped_column(Integer, nullable=False)
    execution_revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('1'))
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'PENDING'::character varying"))
    approval_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'NOT_REQUIRED'::character varying"))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    approved_version_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    approved_by: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    approved_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    approval_comment: Mapped[Optional[str]] = mapped_column(Text)
    invalidated_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    invalidation_reason: Mapped[Optional[str]] = mapped_column(Text)
    started_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    completed_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))

    stage_results: Mapped['StageResult'] = relationship('StageResult', uselist=False, back_populates='stage_execution')
    users: Mapped[Optional['User']] = relationship('User', back_populates='workflow_stage_executions')
    stage_result_versions: Mapped[Optional['StageResultVersion']] = relationship('StageResultVersion', back_populates='workflow_stage_executions')
    workflow_run: Mapped['WorkflowRun'] = relationship('WorkflowRun', back_populates='workflow_stage_executions')
    workflow_substage_executions: Mapped[list['WorkflowSubstageExecution']] = relationship('WorkflowSubstageExecution', back_populates='stage_execution')
    workflow_events: Mapped[list['WorkflowEvent']] = relationship('WorkflowEvent', back_populates='stage_execution')


class WorkflowSubstageExecution(Base):
    __tablename__ = 'workflow_substage_executions'
    __table_args__ = (
        CheckConstraint('attempt_number > 0', name='chk_substage_executions_attempt'),
        CheckConstraint('completed_at IS NULL OR started_at IS NOT NULL AND completed_at >= started_at', name='chk_substage_executions_dates'),
        CheckConstraint('execution_revision > 0', name='chk_substage_executions_revision'),
        CheckConstraint('length(TRIM(BOTH FROM substage_key)) > 0', name='chk_substage_executions_key'),
        CheckConstraint("status::text = ANY (ARRAY['PENDING'::character varying, 'RUNNING'::character varying, 'COMPLETED'::character varying, 'FAILED'::character varying, 'SKIPPED'::character varying]::text[])", name='chk_substage_executions_status'),
        ForeignKeyConstraint(['stage_execution_id'], ['workflow.workflow_stage_executions.id'], ondelete='CASCADE', name='fk_substage_executions_stage'),
        PrimaryKeyConstraint('id', name='workflow_substage_executions_pkey'),
        CheckConstraint('execution_attempt > 0', name='chk_substage_execution_attempt_positive'),
        Index('idx_substage_executions_stage_key', 'stage_execution_id', 'substage_key'),
        Index('idx_substage_executions_operation', 'operation_id'),
        Index(
            'uq_substage_provider_attempt_id',
            'provider_attempt_id',
            unique=True,
        ),
        Index(
            'uq_substage_legacy_attempt',
            'stage_execution_id',
            'substage_key',
            'execution_revision',
            'attempt_number',
            unique=True,
            postgresql_where=text('operation_id IS NULL'),
        ),
        Index(
            'uq_substage_operation_attempt',
            'operation_id',
            'execution_attempt',
            'stage_execution_id',
            'substage_key',
            'execution_revision',
            'attempt_number',
            unique=True,
            postgresql_where=text('operation_id IS NOT NULL'),
        ),
        ForeignKeyConstraint(
            ['operation_id'], ['workflow.background_operations.operation_id'],
            ondelete='SET NULL', name='fk_substage_executions_operation',
        ),
        {'schema': 'workflow'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    stage_execution_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    substage_key: Mapped[str] = mapped_column(String(60), nullable=False)
    execution_revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('1'))
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('1'))
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'PENDING'::character varying"))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    started_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    completed_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    error_code: Mapped[Optional[str]] = mapped_column(String(100))
    error_message: Mapped[Optional[str]] = mapped_column(Text)
    retry_reason: Mapped[Optional[str]] = mapped_column(Text)
    raw_response: Mapped[Optional[str]] = mapped_column(Text)
    raw_response_received_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    operation_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    execution_attempt: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('1'))
    provider_attempt_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, server_default=text('gen_random_uuid()'))
    provider_call_started_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))

    stage_result_versions: Mapped[list['StageResultVersion']] = relationship('StageResultVersion', back_populates='source_substage_execution')
    stage_execution: Mapped['WorkflowStageExecution'] = relationship('WorkflowStageExecution', back_populates='workflow_substage_executions')
    validation_findings: Mapped[list['ValidationFinding']] = relationship('ValidationFinding', back_populates='substage_execution')
    llm_usage_records: Mapped[list['LlmUsageRecord']] = relationship('LlmUsageRecord', back_populates='substage_execution')
    workflow_artifacts: Mapped[list['WorkflowArtifact']] = relationship('WorkflowArtifact', back_populates='substage_execution')


class AuthToken(Base):
    __tablename__ = 'auth_tokens'
    __table_args__ = (
        CheckConstraint('expires_at > created_at', name='chk_auth_tokens_expiration'),
        CheckConstraint('length(TRIM(BOTH FROM token_hash)) > 0', name='chk_auth_tokens_hash_not_empty'),
        CheckConstraint("token_type::text = ANY (ARRAY['EMAIL_VERIFICATION'::character varying, 'PASSWORD_RESET'::character varying]::text[])", name='chk_auth_tokens_type'),
        CheckConstraint('used_at IS NULL OR used_at >= created_at', name='chk_auth_tokens_used'),
        ForeignKeyConstraint(['user_id'], ['auth.users.id'], ondelete='CASCADE', name='fk_auth_tokens_user'),
        PrimaryKeyConstraint('id', name='auth_tokens_pkey'),
        UniqueConstraint('token_hash', name='auth_tokens_token_hash_key'),
        Index('idx_auth_tokens_user_type', 'user_id', 'token_type'),
        {'schema': 'auth'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    token_hash: Mapped[str] = mapped_column(Text, nullable=False)
    token_type: Mapped[str] = mapped_column(String(30), nullable=False)
    expires_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    used_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))

    user: Mapped['User'] = relationship('User', back_populates='auth_tokens')


class UserRole(Base):
    __tablename__ = 'user_roles'
    __table_args__ = (
        ForeignKeyConstraint(['role_id'], ['auth.roles.id'], ondelete='RESTRICT', name='fk_user_roles_role'),
        ForeignKeyConstraint(['user_id'], ['auth.users.id'], ondelete='CASCADE', name='fk_user_roles_user'),
        PrimaryKeyConstraint('id', name='user_roles_pkey'),
        UniqueConstraint('user_id', 'role_id', name='uq_user_roles_user_role'),
        Index('idx_user_roles_role_id', 'role_id'),
        {'schema': 'auth'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    role_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    assigned_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))

    role: Mapped['Role'] = relationship('Role', back_populates='user_roles')
    user: Mapped['User'] = relationship('User', back_populates='user_roles')


class UserSession(Base):
    __tablename__ = 'user_sessions'
    __table_args__ = (
        CheckConstraint('expires_at > created_at', name='chk_user_sessions_expiration'),
        CheckConstraint('length(TRIM(BOTH FROM token_hash)) > 0', name='chk_user_sessions_token_not_empty'),
        CheckConstraint('revoked_at IS NULL OR revoked_at >= created_at', name='chk_user_sessions_revocation'),
        ForeignKeyConstraint(['user_id'], ['auth.users.id'], ondelete='CASCADE', name='fk_user_sessions_user'),
        PrimaryKeyConstraint('id', name='user_sessions_pkey'),
        UniqueConstraint('token_hash', name='user_sessions_token_hash_key'),
        Index('idx_user_sessions_user_expires', 'user_id', 'expires_at'),
        {'schema': 'auth'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    token_hash: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    ip_address: Mapped[Optional[object]] = mapped_column(INET)
    user_agent: Mapped[Optional[str]] = mapped_column(Text)
    revoked_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))

    user: Mapped['User'] = relationship('User', back_populates='user_sessions')


class ExperimentCase(Base):
    __tablename__ = 'experiment_cases'
    __table_args__ = (
        CheckConstraint("jsonb_typeof(evaluation_criteria) = 'object'::text", name='chk_experiment_cases_evaluation_criteria'),
        CheckConstraint("jsonb_typeof(expected_outcomes) = 'object'::text", name='chk_experiment_cases_expected_outcomes'),
        CheckConstraint('length(TRIM(BOTH FROM name)) > 0', name='chk_experiment_cases_name'),
        CheckConstraint('length(TRIM(BOTH FROM project_description)) > 0', name='chk_experiment_cases_description'),
        ForeignKeyConstraint(['created_by'], ['auth.users.id'], ondelete='RESTRICT', name='fk_experiment_cases_creator'),
        PrimaryKeyConstraint('id', name='experiment_cases_pkey'),
        Index('idx_experiment_cases_created_by', 'created_by'),
        {'schema': 'experiments'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    project_description: Mapped[str] = mapped_column(Text, nullable=False)
    expected_outcomes: Mapped[object] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    evaluation_criteria: Mapped[object] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('true'))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    description: Mapped[Optional[str]] = mapped_column(Text)

    users: Mapped['User'] = relationship('User', back_populates='experiment_cases')
    experiment_runs: Mapped[list['ExperimentRun']] = relationship('ExperimentRun', back_populates='experiment_case')


class Technology(Base):
    __tablename__ = 'technologies'
    __table_args__ = (
        CheckConstraint("development_complexity IS NULL OR (development_complexity::text = ANY (ARRAY['LOW'::character varying, 'MEDIUM'::character varying, 'HIGH'::character varying, 'VERY_HIGH'::character varying]::text[]))", name='chk_technologies_complexity'),
        CheckConstraint("jsonb_typeof(advantages) = 'array'::text", name='chk_technologies_advantages'),
        CheckConstraint("jsonb_typeof(disadvantages) = 'array'::text", name='chk_technologies_disadvantages'),
        CheckConstraint("jsonb_typeof(features) = 'array'::text", name='chk_technologies_features'),
        CheckConstraint("jsonb_typeof(hardware_requirements) = 'object'::text", name='chk_technologies_hardware'),
        CheckConstraint("jsonb_typeof(limitations) = 'array'::text", name='chk_technologies_limitations'),
        CheckConstraint("jsonb_typeof(performance_info) = 'object'::text", name='chk_technologies_performance'),
        CheckConstraint("jsonb_typeof(scalability_info) = 'object'::text", name='chk_technologies_scalability'),
        CheckConstraint("jsonb_typeof(use_cases) = 'array'::text", name='chk_technologies_use_cases'),
        CheckConstraint('length(TRIM(BOTH FROM description)) > 0', name='chk_technologies_description'),
        CheckConstraint('length(TRIM(BOTH FROM name)) > 0', name='chk_technologies_name'),
        CheckConstraint('length(TRIM(BOTH FROM slug)) > 0', name='chk_technologies_slug'),
        CheckConstraint('length(TRIM(BOTH FROM technology_type)) > 0', name='chk_technologies_type'),
        ForeignKeyConstraint(['category_id'], ['knowledge_base.technology_categories.id'], ondelete='RESTRICT', name='fk_technologies_category'),
        PrimaryKeyConstraint('id', name='technologies_pkey'),
        CheckConstraint("info_status IN ('DRAFT', 'VERIFIED', 'NEEDS_REVIEW', 'DEPRECATED')", name='chk_technologies_info_status'),
        CheckConstraint("jsonb_typeof(aliases) = 'array'", name='chk_technologies_aliases'),
        CheckConstraint("managed_by IN ('SEED', 'MANUAL')", name='chk_technologies_managed_by'),
        CheckConstraint('source_url IS NULL OR length(TRIM(BOTH FROM source_url)) > 0', name='chk_technologies_source_url'),
        UniqueConstraint('slug', name='technologies_slug_key'),
        Index('idx_technologies_category_active', 'category_id', 'is_active'),
        Index('idx_technologies_search_vector', 'search_vector', postgresql_using='gin'),
        Index('idx_technologies_status_active', 'info_status', 'is_active'),
        {'schema': 'knowledge_base'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    category_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    slug: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    technology_type: Mapped[str] = mapped_column(String(50), nullable=False)
    advantages: Mapped[object] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    disadvantages: Mapped[object] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    limitations: Mapped[object] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    performance_info: Mapped[object] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    scalability_info: Mapped[object] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    hardware_requirements: Mapped[object] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('true'))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    use_cases: Mapped[object] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    features: Mapped[object] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    development_complexity: Mapped[Optional[str]] = mapped_column(String(30))
    license_type: Mapped[Optional[str]] = mapped_column(String(100))
    info_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'DRAFT'::character varying"))
    aliases: Mapped[object] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    last_verified_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    source_url: Mapped[Optional[str]] = mapped_column(Text)
    # SEED rows may be synchronized by the seed importer; MANUAL rows never are.
    # Triggers (migration 0009) may flip SEED to MANUAL on update, hence FetchedValue.
    managed_by: Mapped[str] = mapped_column(String(10), nullable=False, server_default=text("'MANUAL'::character varying"), server_onupdate=FetchedValue())
    # Generated by migration 0007 (weighted English FTS vector); read-only.
    search_vector: Mapped[Optional[object]] = mapped_column(
        TSVECTOR,
        Computed(
            "setweight(to_tsvector('english', coalesce(name, '')), 'A') || "
            "setweight(to_tsvector('english', coalesce(aliases::text, '')), 'A') || "
            "setweight(to_tsvector('english', coalesce(technology_type, '')), 'B') || "
            "setweight(to_tsvector('english', coalesce(description, '')), 'C') || "
            "setweight(to_tsvector('english', coalesce(use_cases::text, '') || ' ' || "
            "coalesce(features::text, '')), 'D')",
            persisted=True,
        ),
    )

    category: Mapped['TechnologyCategory'] = relationship('TechnologyCategory', back_populates='technologies')
    technology_documentation: Mapped[list['TechnologyDocumentation']] = relationship('TechnologyDocumentation', back_populates='technology')
    technology_relations_source_technology: Mapped[list['TechnologyRelation']] = relationship('TechnologyRelation', foreign_keys='[TechnologyRelation.source_technology_id]', back_populates='source_technology')
    technology_relations_target_technology: Mapped[list['TechnologyRelation']] = relationship('TechnologyRelation', foreign_keys='[TechnologyRelation.target_technology_id]', back_populates='target_technology')
    technology_versions: Mapped[list['TechnologyVersion']] = relationship('TechnologyVersion', back_populates='technology')


class LlmConfiguration(Base):
    __tablename__ = 'llm_configurations'
    __table_args__ = (
        CheckConstraint("jsonb_typeof(generation_parameters) = 'object'::text", name='chk_llm_configurations_parameters'),
        CheckConstraint('length(TRIM(BOTH FROM name)) > 0', name='chk_llm_configurations_name'),
        CheckConstraint('max_output_tokens IS NULL OR max_output_tokens > 0', name='chk_llm_configurations_max_output'),
        CheckConstraint('temperature IS NULL OR temperature >= 0::numeric AND temperature <= 2::numeric', name='chk_llm_configurations_temperature'),
        CheckConstraint('timeout_seconds > 0', name='chk_llm_configurations_timeout'),
        CheckConstraint('top_p IS NULL OR top_p >= 0::numeric AND top_p <= 1::numeric', name='chk_llm_configurations_top_p'),
        ForeignKeyConstraint(['model_id'], ['llm.llm_models.id'], ondelete='RESTRICT', name='fk_llm_configurations_model'),
        PrimaryKeyConstraint('id', name='llm_configurations_pkey'),
        UniqueConstraint('name', name='uq_llm_configurations_name'),
        Index('idx_llm_configurations_model', 'model_id', 'is_active'),
        Index('uq_llm_configurations_default', 'is_default', postgresql_where='((is_default = true) AND (is_active = true))', unique=True),
        {'schema': 'llm'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    model_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('120'))
    generation_parameters: Mapped[object] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('true'))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    description: Mapped[Optional[str]] = mapped_column(Text)
    temperature: Mapped[Optional[decimal.Decimal]] = mapped_column(Numeric(4, 3))
    top_p: Mapped[Optional[decimal.Decimal]] = mapped_column(Numeric(4, 3))
    max_output_tokens: Mapped[Optional[int]] = mapped_column(Integer)

    model: Mapped['LlmModel'] = relationship('LlmModel', back_populates='llm_configurations')
    llm_usage_records: Mapped[list['LlmUsageRecord']] = relationship('LlmUsageRecord', back_populates='configuration')


class Project(Base):
    __tablename__ = 'projects'
    __table_args__ = (
        CheckConstraint('deleted_at IS NULL OR deleted_at >= created_at', name='chk_projects_deleted_at'),
        CheckConstraint("jsonb_typeof(settings) = 'object'::text", name='chk_projects_settings_object'),
        CheckConstraint('length(TRIM(BOTH FROM name)) > 0', name='chk_projects_name_not_empty'),
        CheckConstraint("status::text = ANY (ARRAY['ACTIVE'::character varying, 'ARCHIVED'::character varying, 'COMPLETED'::character varying]::text[])", name='chk_projects_status'),
        ForeignKeyConstraint(['owner_id'], ['auth.users.id'], ondelete='RESTRICT', name='fk_projects_owner'),
        PrimaryKeyConstraint('id', name='projects_pkey'),
        {'schema': 'projects'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    owner_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'ACTIVE'::character varying"))
    settings: Mapped[object] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    deleted_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))

    owner: Mapped['User'] = relationship('User', back_populates='projects')
    project_descriptions: Mapped[list['ProjectDescription']] = relationship('ProjectDescription', back_populates='project')
    project_members: Mapped[list['ProjectMember']] = relationship('ProjectMember', back_populates='project')
    workflow_runs: Mapped[list['WorkflowRun']] = relationship('WorkflowRun', back_populates='project')


class ValidationFinding(Base):
    __tablename__ = 'validation_findings'
    __table_args__ = (
        CheckConstraint('is_resolved = false AND resolved_at IS NULL OR is_resolved = true AND resolved_at IS NOT NULL', name='chk_validation_findings_resolution'),
        CheckConstraint("jsonb_typeof(details) = 'object'::text", name='chk_validation_findings_details'),
        CheckConstraint('length(TRIM(BOTH FROM finding_type)) > 0', name='chk_validation_findings_type'),
        CheckConstraint('length(TRIM(BOTH FROM message)) > 0', name='chk_validation_findings_message'),
        CheckConstraint("severity::text = ANY (ARRAY['INFO'::character varying, 'WARNING'::character varying, 'ERROR'::character varying, 'CRITICAL'::character varying]::text[])", name='chk_validation_findings_severity'),
        ForeignKeyConstraint(['substage_execution_id'], ['workflow.workflow_substage_executions.id'], ondelete='CASCADE', name='fk_validation_findings_substage'),
        PrimaryKeyConstraint('id', name='validation_findings_pkey'),
        Index('idx_validation_findings_substage_severity', 'substage_execution_id', 'severity'),
        {'schema': 'results'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    substage_execution_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    finding_type: Mapped[str] = mapped_column(String(50), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[object] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    is_resolved: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    code: Mapped[Optional[str]] = mapped_column(String(100))
    resolved_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))

    substage_execution: Mapped['WorkflowSubstageExecution'] = relationship('WorkflowSubstageExecution', back_populates='validation_findings')


class AuditLog(Base):
    __tablename__ = 'audit_logs'
    __table_args__ = (
        CheckConstraint("jsonb_typeof(details) = 'object'::text", name='chk_audit_logs_details'),
        CheckConstraint('length(TRIM(BOTH FROM action)) > 0', name='chk_audit_logs_action'),
        ForeignKeyConstraint(['user_id'], ['auth.users.id'], ondelete='SET NULL', name='fk_audit_logs_user'),
        PrimaryKeyConstraint('id', name='audit_logs_pkey'),
        Index('idx_audit_logs_entity', 'entity_type', 'entity_id'),
        {'schema': 'system'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    details: Mapped[object] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    entity_type: Mapped[Optional[str]] = mapped_column(String(100))
    entity_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    ip_address: Mapped[Optional[object]] = mapped_column(INET)
    user_agent: Mapped[Optional[str]] = mapped_column(Text)

    user: Mapped[Optional['User']] = relationship('User', back_populates='audit_logs')


class SystemSetting(Base):
    __tablename__ = 'system_settings'
    __table_args__ = (
        CheckConstraint('length(TRIM(BOTH FROM setting_key)) > 0', name='chk_system_settings_key'),
        ForeignKeyConstraint(['updated_by'], ['auth.users.id'], ondelete='SET NULL', name='fk_system_settings_updated_by'),
        PrimaryKeyConstraint('id', name='system_settings_pkey'),
        UniqueConstraint('setting_key', name='system_settings_setting_key_key'),
        Index('idx_system_settings_updated_by', 'updated_by'),
        {'schema': 'system'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    setting_key: Mapped[str] = mapped_column(String(150), nullable=False)
    setting_value: Mapped[object] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    description: Mapped[Optional[str]] = mapped_column(Text)
    updated_by: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)

    users: Mapped[Optional['User']] = relationship('User', back_populates='system_settings')


class TechnologyDocumentation(Base):
    __tablename__ = 'technology_documentation'
    __table_args__ = (
        CheckConstraint("document_type::text = ANY (ARRAY['OFFICIAL_DOCUMENTATION'::character varying, 'API_REFERENCE'::character varying, 'TUTORIAL'::character varying, 'GUIDE'::character varying, 'REPOSITORY'::character varying, 'OTHER'::character varying]::text[])", name='chk_technology_documentation_type'),
        CheckConstraint('length(TRIM(BOTH FROM title)) > 0', name='chk_technology_documentation_title'),
        CheckConstraint('length(TRIM(BOTH FROM url)) > 0', name='chk_technology_documentation_url'),
        ForeignKeyConstraint(['technology_id'], ['knowledge_base.technologies.id'], ondelete='CASCADE', name='fk_technology_documentation_technology'),
        PrimaryKeyConstraint('id', name='technology_documentation_pkey'),
        Index('idx_technology_documentation_technology', 'technology_id'),
        {'schema': 'knowledge_base'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    technology_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    document_type: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    description: Mapped[Optional[str]] = mapped_column(Text)
    last_verified_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))

    technology: Mapped['Technology'] = relationship('Technology', back_populates='technology_documentation')


class TechnologyRelation(Base):
    __tablename__ = 'technology_relations'
    __table_args__ = (
        CheckConstraint("compatibility_level IS NULL OR (compatibility_level::text = ANY (ARRAY['FULL'::character varying, 'PARTIAL'::character varying, 'LIMITED'::character varying, 'NONE'::character varying]::text[]))", name='chk_technology_relations_compatibility'),
        CheckConstraint("jsonb_typeof(constraints) = 'object'::text", name='chk_technology_relations_constraints'),
        CheckConstraint("relation_type::text = ANY (ARRAY['COMPATIBLE_WITH'::character varying, 'INTEGRATES_WITH'::character varying, 'ALTERNATIVE_TO'::character varying, 'REPLACES'::character varying, 'REQUIRES'::character varying, 'INCOMPATIBLE_WITH'::character varying]::text[])", name='chk_technology_relations_type'),
        CheckConstraint('source_technology_id <> target_technology_id', name='chk_technology_relations_self'),
        ForeignKeyConstraint(['source_technology_id'], ['knowledge_base.technologies.id'], ondelete='CASCADE', name='fk_technology_relations_source'),
        ForeignKeyConstraint(['target_technology_id'], ['knowledge_base.technologies.id'], ondelete='CASCADE', name='fk_technology_relations_target'),
        PrimaryKeyConstraint('id', name='technology_relations_pkey'),
        CheckConstraint('source_url IS NULL OR length(TRIM(BOTH FROM source_url)) > 0', name='chk_technology_relations_source_url'),
        CheckConstraint("managed_by IN ('SEED', 'MANUAL')", name='chk_technology_relations_managed_by'),
        UniqueConstraint('source_technology_id', 'target_technology_id', 'relation_type', name='uq_technology_relations'),
        Index('idx_technology_relations_source', 'source_technology_id'),
        Index('idx_technology_relations_target', 'target_technology_id'),
        {'schema': 'knowledge_base'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    source_technology_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    target_technology_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    relation_type: Mapped[str] = mapped_column(String(30), nullable=False)
    constraints: Mapped[object] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    compatibility_level: Mapped[Optional[str]] = mapped_column(String(20))
    description: Mapped[Optional[str]] = mapped_column(Text)
    source_url: Mapped[Optional[str]] = mapped_column(Text)
    managed_by: Mapped[str] = mapped_column(String(10), nullable=False, server_default=text("'MANUAL'::character varying"), server_onupdate=FetchedValue())

    source_technology: Mapped['Technology'] = relationship('Technology', foreign_keys=[source_technology_id], back_populates='technology_relations_source_technology')
    target_technology: Mapped['Technology'] = relationship('Technology', foreign_keys=[target_technology_id], back_populates='technology_relations_target_technology')


class TechnologyVersion(Base):
    __tablename__ = 'technology_versions'
    __table_args__ = (
        CheckConstraint('NOT (is_recommended = true AND is_deprecated = true)', name='chk_technology_versions_recommended'),
        CheckConstraint('end_of_support_date IS NULL OR release_date IS NULL OR end_of_support_date >= release_date', name='chk_technology_versions_dates'),
        CheckConstraint('length(TRIM(BOTH FROM version_number)) > 0', name='chk_technology_versions_number'),
        ForeignKeyConstraint(['technology_id'], ['knowledge_base.technologies.id'], ondelete='CASCADE', name='fk_technology_versions_technology'),
        PrimaryKeyConstraint('id', name='technology_versions_pkey'),
        CheckConstraint('source_url IS NULL OR length(TRIM(BOTH FROM source_url)) > 0', name='chk_technology_versions_source_url'),
        UniqueConstraint('technology_id', 'version_number', name='uq_technology_versions_number'),
        Index('idx_technology_versions_recommended', 'technology_id', 'is_recommended'),
        Index('uq_technology_versions_one_recommended', 'technology_id', postgresql_where='(is_recommended = true)', unique=True),
        {'schema': 'knowledge_base'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    technology_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    version_number: Mapped[str] = mapped_column(String(50), nullable=False)
    is_recommended: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    is_deprecated: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    release_date: Mapped[Optional[datetime.date]] = mapped_column(Date)
    end_of_support_date: Mapped[Optional[datetime.date]] = mapped_column(Date)
    last_verified_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    source_url: Mapped[Optional[str]] = mapped_column(Text)

    technology: Mapped['Technology'] = relationship('Technology', back_populates='technology_versions')


class ProjectDescription(Base):
    __tablename__ = 'project_descriptions'
    __table_args__ = (
        CheckConstraint('length(TRIM(BOTH FROM content)) > 0', name='chk_project_descriptions_content'),
        CheckConstraint('version > 0', name='chk_project_descriptions_version'),
        ForeignKeyConstraint(['created_by'], ['auth.users.id'], ondelete='RESTRICT', name='fk_project_descriptions_author'),
        ForeignKeyConstraint(['project_id'], ['projects.projects.id'], ondelete='CASCADE', name='fk_project_descriptions_project'),
        PrimaryKeyConstraint('id', name='project_descriptions_pkey'),
        UniqueConstraint('project_id', 'version', name='uq_project_descriptions_version'),
        Index('idx_project_descriptions_created_by', 'created_by'),
        {'schema': 'projects'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))

    users: Mapped['User'] = relationship('User', back_populates='project_descriptions')
    project: Mapped['Project'] = relationship('Project', back_populates='project_descriptions')


class ProjectMember(Base):
    __tablename__ = 'project_members'
    __table_args__ = (
        CheckConstraint('joined_at IS NULL OR joined_at >= created_at', name='chk_project_members_joined_at'),
        CheckConstraint("member_role::text = ANY (ARRAY['ADMIN'::character varying, 'EDITOR'::character varying, 'VIEWER'::character varying]::text[])", name='chk_project_members_role'),
        ForeignKeyConstraint(['invited_by'], ['auth.users.id'], ondelete='SET NULL', name='fk_project_members_invited_by'),
        ForeignKeyConstraint(['project_id'], ['projects.projects.id'], ondelete='CASCADE', name='fk_project_members_project'),
        ForeignKeyConstraint(['user_id'], ['auth.users.id'], ondelete='CASCADE', name='fk_project_members_user'),
        PrimaryKeyConstraint('id', name='project_members_pkey'),
        UniqueConstraint('project_id', 'user_id', name='uq_project_members_project_user'),
        Index('idx_project_members_invited_by', 'invited_by'),
        Index('idx_project_members_user_project', 'user_id', 'project_id'),
        {'schema': 'projects'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    member_role: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'VIEWER'::character varying"))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    invited_by: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    joined_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))

    users: Mapped[Optional['User']] = relationship('User', foreign_keys=[invited_by], back_populates='project_members_invited_by')
    project: Mapped['Project'] = relationship('Project', back_populates='project_members')
    user: Mapped['User'] = relationship('User', foreign_keys=[user_id], back_populates='project_members_user')


class WorkflowRun(Base):
    __tablename__ = 'workflow_runs'
    __table_args__ = (
        CheckConstraint('completed_at IS NULL OR started_at IS NOT NULL AND completed_at >= started_at', name='chk_workflow_runs_dates'),
        CheckConstraint("retention_mode::text = ANY (ARRAY['STANDARD'::character varying, 'EXPERIMENT'::character varying]::text[])", name='chk_workflow_runs_retention'),
        CheckConstraint("status::text = ANY (ARRAY['PENDING'::character varying, 'RUNNING'::character varying, 'PAUSED'::character varying, 'NEEDS_REVIEW'::character varying, 'COMPLETED'::character varying, 'FAILED'::character varying, 'CANCELLED'::character varying]::text[])", name='chk_workflow_runs_status'),
        CheckConstraint('run_lock_generation >= 0', name='chk_workflow_runs_run_lock_generation'),
        CheckConstraint("knowledge_mode IN ('baseline', 'retrieval', 'full_catalog')", name='chk_workflow_runs_knowledge_mode'),
        ForeignKeyConstraint(['project_id'], ['projects.projects.id'], ondelete='RESTRICT', name='fk_workflow_runs_project'),
        ForeignKeyConstraint(['started_by'], ['auth.users.id'], ondelete='RESTRICT', name='fk_workflow_runs_user'),
        ForeignKeyConstraint(['project_description_id'], ['projects.project_descriptions.id'], ondelete='RESTRICT', name='fk_workflow_runs_description'),
        PrimaryKeyConstraint('id', name='workflow_runs_pkey'),
        Index('idx_workflow_runs_started_by', 'started_by'),
        Index('idx_workflow_runs_status_created', 'status', 'created_at'),
        Index('idx_workflow_runs_description', 'project_description_id'),
        Index('uq_workflow_runs_active_project', 'project_id', unique=True, postgresql_where=text("status::text = ANY (ARRAY['PENDING'::character varying, 'RUNNING'::character varying, 'PAUSED'::character varying, 'NEEDS_REVIEW'::character varying]::text[])")),
        {'schema': 'workflow'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    started_by: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'PENDING'::character varying"))
    retention_mode: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'STANDARD'::character varying"))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    started_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    completed_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    project_description_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    approval_mode: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'AUTOMATIC'::character varying"))
    config_snapshot: Mapped[object] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    error_message: Mapped[Optional[str]] = mapped_column(Text)
    pause_reason: Mapped[Optional[str]] = mapped_column(Text)
    heartbeat_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    run_lock_generation: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text('0'))
    knowledge_mode: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'baseline'::character varying"))

    workflow_stage_executions: Mapped[list['WorkflowStageExecution']] = relationship('WorkflowStageExecution', back_populates='workflow_run')
    project: Mapped['Project'] = relationship('Project', back_populates='workflow_runs')
    users: Mapped['User'] = relationship('User', back_populates='workflow_runs')
    experiment_runs: Mapped['ExperimentRun'] = relationship('ExperimentRun', uselist=False, back_populates='workflow_run')
    llm_usage_records: Mapped[list['LlmUsageRecord']] = relationship('LlmUsageRecord', back_populates='workflow_run')
    workflow_events: Mapped[list['WorkflowEvent']] = relationship('WorkflowEvent', back_populates='workflow_run')
    workflow_artifacts: Mapped[list['WorkflowArtifact']] = relationship('WorkflowArtifact', back_populates='workflow_run')


class RetrievalSnapshotRecord(Base):
    """Immutable Knowledge Base context given to a stage (migration 0010)."""

    __tablename__ = 'retrieval_snapshots'
    __table_args__ = (
        CheckConstraint("mode IN ('retrieval', 'full_catalog')", name='chk_retrieval_snapshots_mode'),
        CheckConstraint('length(content_sha256) = 64', name='chk_retrieval_snapshots_sha'),
        CheckConstraint('length(catalog_fingerprint) = 64', name='chk_retrieval_snapshots_fingerprint'),
        CheckConstraint('token_estimate >= 0', name='chk_retrieval_snapshots_tokens'),
        CheckConstraint("jsonb_typeof(snapshot) = 'object'", name='chk_retrieval_snapshots_json'),
        CheckConstraint('superseded_at IS NULL OR superseded_at >= created_at', name='chk_retrieval_snapshots_superseded'),
        ForeignKeyConstraint(['run_id'], ['workflow.workflow_runs.id'], ondelete='CASCADE', name='fk_retrieval_snapshots_run'),
        PrimaryKeyConstraint('id', name='retrieval_snapshots_pkey'),
        Index('uq_retrieval_snapshots_active', 'run_id', 'stage_key', unique=True, postgresql_where=text('superseded_at IS NULL')),
        Index('idx_retrieval_snapshots_run', 'run_id'),
        {'schema': 'workflow'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    stage_key: Mapped[str] = mapped_column(String(40), nullable=False)
    mode: Mapped[str] = mapped_column(String(20), nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(40), nullable=False)
    catalog_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    token_estimate: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[object] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    superseded_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))


class BackgroundOperation(Base):
    __tablename__ = 'background_operations'
    __table_args__ = (
        CheckConstraint(
            "operation_type::text = ANY (ARRAY['START_RUN'::character varying, "
            "'RESUME_RUN'::character varying, 'EDIT_STAGE'::character varying, "
            "'REGENERATE_STAGE'::character varying]::text[])",
            name='chk_background_operations_type',
        ),
        CheckConstraint(
            "status::text = ANY (ARRAY['QUEUED'::character varying, "
            "'RUNNING'::character varying, 'SUCCEEDED'::character varying, "
            "'FAILED'::character varying, 'RECOVERY_REQUIRED'::character varying]::text[])",
            name='chk_background_operations_status',
        ),
        CheckConstraint('attempts >= 0', name='chk_background_operations_attempts'),
        CheckConstraint('lock_generation >= 0', name='chk_background_operations_lock_generation'),
        CheckConstraint('execution_attempt > 0', name='chk_background_operations_execution_attempt'),
        CheckConstraint('contention_attempts >= 0', name='chk_background_operations_contention'),
        ForeignKeyConstraint(
            ['run_id'], ['workflow.workflow_runs.id'], ondelete='CASCADE',
            name='fk_background_operations_run',
        ),
        ForeignKeyConstraint(
            ['acknowledged_unknown_by'], ['auth.users.id'], ondelete='SET NULL',
            name='fk_background_operations_ack_user',
        ),
        PrimaryKeyConstraint('operation_id', name='background_operations_pkey'),
        Index(
            'uq_background_operations_request_key', 'request_key', unique=True
        ),
        Index(
            'uq_background_operations_active_run',
            'run_id',
            unique=True,
            postgresql_where=text(
                "status IN ('QUEUED'::character varying, "
                "'RUNNING'::character varying, "
                "'RECOVERY_REQUIRED'::character varying)"
            ),
        ),
        Index('idx_background_operations_due', 'status', 'next_attempt_at'),
        Index('idx_background_operations_run_id', 'run_id'),
        Index('idx_background_operations_status_heartbeat', 'status', 'action_heartbeat_at'),
        Index(
            'idx_background_operations_ack_user',
            'acknowledged_unknown_by',
            postgresql_where=text('acknowledged_unknown_by IS NOT NULL'),
        ),
        {'schema': 'workflow'},
    )

    operation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text('gen_random_uuid()')
    )
    request_key: Mapped[str] = mapped_column(Text, nullable=False)
    request_hash: Mapped[str] = mapped_column(Text, nullable=False)
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    operation_type: Mapped[str] = mapped_column(String(32), nullable=False)
    stage_key: Mapped[Optional[str]] = mapped_column(String(64))
    expected_revision: Mapped[Optional[int]] = mapped_column(Integer)
    baseline_state: Mapped[object] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    payload: Mapped[Optional[object]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'QUEUED'::character varying")
    )
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text('0')
    )
    next_attempt_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    last_error: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(True), nullable=False, server_default=text('now()')
    )
    started_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    finished_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    lock_generation: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text('0'))
    execution_attempt: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('1'))
    run_lock_generation: Mapped[Optional[int]] = mapped_column(BigInteger)
    action_finished_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    action_outcome: Mapped[Optional[str]] = mapped_column(String(32))
    action_lock_generation: Mapped[Optional[int]] = mapped_column(BigInteger)
    action_execution_attempt: Mapped[Optional[int]] = mapped_column(Integer)
    action_run_lock_generation: Mapped[Optional[int]] = mapped_column(BigInteger)
    contention_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('0'))
    lock_wait_started_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    action_heartbeat_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    acknowledged_unknown_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    acknowledged_unknown_by: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    acknowledgement: Mapped[Optional[object]] = mapped_column(JSONB)
    last_classification: Mapped[Optional[str]] = mapped_column(String(32))


class ExperimentRun(Base):
    __tablename__ = 'experiment_runs'
    __table_args__ = (
        CheckConstraint("approach::text = 'WITHOUT_KB'::text AND kb_snapshot IS NULL OR approach::text = 'WITH_KB'::text AND kb_snapshot IS NOT NULL", name='chk_experiment_runs_approach_snapshot'),
        CheckConstraint("approach::text = ANY (ARRAY['WITH_KB'::character varying, 'WITHOUT_KB'::character varying]::text[])", name='chk_experiment_runs_approach'),
        CheckConstraint('completed_at IS NULL OR started_at IS NOT NULL AND completed_at >= started_at', name='chk_experiment_runs_dates'),
        CheckConstraint("jsonb_typeof(execution_snapshot) = 'object'::text", name='chk_experiment_runs_execution_snapshot'),
        CheckConstraint("kb_snapshot IS NULL OR jsonb_typeof(kb_snapshot) = 'object'::text", name='chk_experiment_runs_kb_snapshot'),
        CheckConstraint('repetition_number > 0', name='chk_experiment_runs_repetition'),
        CheckConstraint("status::text = ANY (ARRAY['PENDING'::character varying, 'RUNNING'::character varying, 'COMPLETED'::character varying, 'FAILED'::character varying, 'CANCELLED'::character varying]::text[])", name='chk_experiment_runs_status'),
        ForeignKeyConstraint(['experiment_case_id'], ['experiments.experiment_cases.id'], ondelete='RESTRICT', name='fk_experiment_runs_case'),
        ForeignKeyConstraint(['workflow_run_id'], ['workflow.workflow_runs.id'], ondelete='RESTRICT', name='fk_experiment_runs_workflow'),
        PrimaryKeyConstraint('id', name='experiment_runs_pkey'),
        UniqueConstraint('experiment_case_id', 'approach', 'repetition_number', name='uq_experiment_runs_repetition'),
        UniqueConstraint('workflow_run_id', name='experiment_runs_workflow_run_id_key'),
        Index('idx_experiment_runs_case_approach', 'experiment_case_id', 'approach'),
        {'schema': 'experiments'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    experiment_case_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    workflow_run_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    approach: Mapped[str] = mapped_column(String(20), nullable=False)
    repetition_number: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('1'))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'PENDING'::character varying"))
    execution_snapshot: Mapped[object] = mapped_column(JSONB, nullable=False)
    store_raw_responses: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    preserve_failed_outputs: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    kb_snapshot: Mapped[Optional[object]] = mapped_column(JSONB)
    started_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    completed_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))

    experiment_case: Mapped['ExperimentCase'] = relationship('ExperimentCase', back_populates='experiment_runs')
    workflow_run: Mapped['WorkflowRun'] = relationship('WorkflowRun', back_populates='experiment_runs')
    experiment_metrics: Mapped[list['ExperimentMetric']] = relationship('ExperimentMetric', back_populates='experiment_run')


class LlmUsageRecord(Base):
    __tablename__ = 'llm_usage_records'
    __table_args__ = (
        CheckConstraint('duration_ms IS NULL OR duration_ms >= 0', name='chk_llm_usage_duration'),
        CheckConstraint('estimated_cost IS NULL OR estimated_cost >= 0::numeric', name='chk_llm_usage_cost'),
        CheckConstraint('input_tokens IS NULL OR input_tokens >= 0', name='chk_llm_usage_input_tokens'),
        CheckConstraint('length(TRIM(BOTH FROM currency)) > 0', name='chk_llm_usage_currency'),
        CheckConstraint('output_tokens IS NULL OR output_tokens >= 0', name='chk_llm_usage_output_tokens'),
        CheckConstraint("request_status::text = ANY (ARRAY['SUCCESS'::character varying, 'FAILED'::character varying, 'INCOMPLETE'::character varying, 'BUDGET_REJECTED'::character varying]::text[])", name='chk_llm_usage_status'),
        CheckConstraint('total_tokens IS NULL OR total_tokens >= 0', name='chk_llm_usage_total_tokens'),
        ForeignKeyConstraint(['configuration_id'], ['llm.llm_configurations.id'], ondelete='SET NULL', name='fk_llm_usage_configuration'),
        ForeignKeyConstraint(['model_id'], ['llm.llm_models.id'], ondelete='RESTRICT', name='fk_llm_usage_model'),
        ForeignKeyConstraint(['substage_execution_id'], ['workflow.workflow_substage_executions.id'], ondelete='SET NULL', name='fk_llm_usage_substage'),
        ForeignKeyConstraint(['workflow_run_id'], ['workflow.workflow_runs.id'], ondelete='RESTRICT', name='fk_llm_usage_workflow_run'),
        PrimaryKeyConstraint('id', name='llm_usage_records_pkey'),
        Index('idx_llm_usage_configuration', 'configuration_id'),
        Index('idx_llm_usage_substage', 'substage_execution_id'),
        {'schema': 'llm'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    workflow_run_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    model_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    currency: Mapped[str] = mapped_column(String(10), nullable=False, server_default=text("'USD'::character varying"))
    request_status: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    substage_execution_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    configuration_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    input_tokens: Mapped[Optional[int]] = mapped_column(BigInteger)
    output_tokens: Mapped[Optional[int]] = mapped_column(BigInteger)
    total_tokens: Mapped[Optional[int]] = mapped_column(BigInteger)
    estimated_cost: Mapped[Optional[decimal.Decimal]] = mapped_column(Numeric(18, 10))
    duration_ms: Mapped[Optional[int]] = mapped_column(BigInteger)
    provider_request_id: Mapped[Optional[str]] = mapped_column(String(255))
    error_code: Mapped[Optional[str]] = mapped_column(String(100))
    error_message: Mapped[Optional[str]] = mapped_column(Text)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('1'))
    request_sent: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('true'))
    estimated_input_tokens: Mapped[Optional[int]] = mapped_column(BigInteger)
    cached_input_tokens: Mapped[Optional[int]] = mapped_column(BigInteger)
    effective_input_limit: Mapped[Optional[int]] = mapped_column(Integer)
    token_count_method: Mapped[Optional[str]] = mapped_column(String(30))

    configuration: Mapped[Optional['LlmConfiguration']] = relationship('LlmConfiguration', back_populates='llm_usage_records')
    model: Mapped['LlmModel'] = relationship('LlmModel', back_populates='llm_usage_records')
    substage_execution: Mapped[Optional['WorkflowSubstageExecution']] = relationship('WorkflowSubstageExecution', back_populates='llm_usage_records')
    workflow_run: Mapped['WorkflowRun'] = relationship('WorkflowRun', back_populates='llm_usage_records')


class WorkflowEvent(Base):
    __tablename__ = 'workflow_events'
    __table_args__ = (
        CheckConstraint("jsonb_typeof(metadata) = 'object'::text", name='chk_workflow_events_metadata'),
        CheckConstraint('length(TRIM(BOTH FROM event_type)) > 0', name='chk_workflow_events_type'),
        ForeignKeyConstraint(['stage_execution_id'], ['workflow.workflow_stage_executions.id'], ondelete='SET NULL', name='fk_workflow_events_stage'),
        ForeignKeyConstraint(['workflow_run_id'], ['workflow.workflow_runs.id'], ondelete='CASCADE', name='fk_workflow_events_run'),
        PrimaryKeyConstraint('id', name='workflow_events_pkey'),
        Index('idx_workflow_events_stage', 'stage_execution_id'),
        {'schema': 'results'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    workflow_run_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    metadata_: Mapped[object] = mapped_column('metadata', JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    stage_execution_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    description: Mapped[Optional[str]] = mapped_column(Text)

    stage_execution: Mapped[Optional['WorkflowStageExecution']] = relationship('WorkflowStageExecution', back_populates='workflow_events')
    workflow_run: Mapped['WorkflowRun'] = relationship('WorkflowRun', back_populates='workflow_events')


class WorkflowArtifact(Base):
    __tablename__ = 'workflow_artifacts'
    __table_args__ = (
        CheckConstraint("artifact_type::text = ANY (ARRAY['ANALYSIS_OUTPUT'::character varying, 'GENERATION_CANDIDATE'::character varying, 'VALIDATION_OUTPUT'::character varying, 'RAW_LLM_RESPONSE'::character varying, 'RECOVERY_CONTEXT'::character varying]::text[])", name='chk_workflow_artifacts_type'),
        CheckConstraint('delete_after IS NULL OR delete_after >= created_at', name='chk_workflow_artifacts_delete_after'),
        CheckConstraint("retention_mode::text = ANY (ARRAY['STANDARD'::character varying, 'EXPERIMENT'::character varying]::text[])", name='chk_workflow_artifacts_retention'),
        CheckConstraint("storage_status::text = 'DELETED'::text AND content IS NULL AND deleted_at IS NOT NULL OR storage_status::text <> 'DELETED'::text AND deleted_at IS NULL", name='chk_workflow_artifacts_cleanup'),
        CheckConstraint("storage_status::text = ANY (ARRAY['ACTIVE'::character varying, 'PENDING_CLEANUP'::character varying, 'DELETED'::character varying, 'PRESERVED'::character varying, 'SUPERSEDED'::character varying]::text[])", name='chk_workflow_artifacts_storage'),
        ForeignKeyConstraint(['substage_execution_id'], ['workflow.workflow_substage_executions.id'], ondelete='SET NULL', name='fk_workflow_artifacts_substage'),
        ForeignKeyConstraint(['workflow_run_id'], ['workflow.workflow_runs.id'], ondelete='CASCADE', name='fk_workflow_artifacts_run'),
        PrimaryKeyConstraint('id', name='workflow_artifacts_pkey'),
        Index('idx_workflow_artifacts_cleanup', 'storage_status', 'delete_after'),
        Index('idx_workflow_artifacts_run', 'workflow_run_id'),
        Index('idx_workflow_artifacts_substage', 'substage_execution_id'),
        {'schema': 'workflow'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    workflow_run_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    artifact_type: Mapped[str] = mapped_column(String(40), nullable=False)
    storage_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'ACTIVE'::character varying"))
    retention_mode: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'STANDARD'::character varying"))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    substage_execution_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid)
    content: Mapped[Optional[object]] = mapped_column(JSONB)
    delete_after: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    deleted_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))

    substage_execution: Mapped[Optional['WorkflowSubstageExecution']] = relationship('WorkflowSubstageExecution', back_populates='workflow_artifacts')
    workflow_run: Mapped['WorkflowRun'] = relationship('WorkflowRun', back_populates='workflow_artifacts')


class ExperimentMetric(Base):
    __tablename__ = 'experiment_metrics'
    __table_args__ = (
        CheckConstraint("jsonb_typeof(details) = 'object'::text", name='chk_experiment_metrics_details'),
        CheckConstraint('length(TRIM(BOTH FROM evaluation_method)) > 0', name='chk_experiment_metrics_method'),
        CheckConstraint('length(TRIM(BOTH FROM metric_name)) > 0', name='chk_experiment_metrics_name'),
        ForeignKeyConstraint(['experiment_run_id'], ['experiments.experiment_runs.id'], ondelete='CASCADE', name='fk_experiment_metrics_run'),
        PrimaryKeyConstraint('id', name='experiment_metrics_pkey'),
        UniqueConstraint('experiment_run_id', 'metric_name', name='uq_experiment_metrics_name'),
        Index('idx_experiment_metrics_run', 'experiment_run_id'),
        {'schema': 'experiments'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    experiment_run_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    metric_name: Mapped[str] = mapped_column(String(100), nullable=False)
    evaluation_method: Mapped[str] = mapped_column(String(100), nullable=False)
    details: Mapped[object] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    evaluated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    metric_value: Mapped[Optional[decimal.Decimal]] = mapped_column(Numeric(18, 6))
    notes: Mapped[Optional[str]] = mapped_column(Text)

    experiment_run: Mapped['ExperimentRun'] = relationship('ExperimentRun', back_populates='experiment_metrics')


class ValidationCheck(Base):
    """Per-area outcome of a validation substage (engine ``ReviewArea``)."""

    __tablename__ = 'validation_checks'
    __table_args__ = (
        CheckConstraint("area::text = ANY (ARRAY['COMPLETENESS'::character varying, 'REQUIREMENTS'::character varying, 'INTERNAL_CONSISTENCY'::character varying, 'ASSUMPTIONS'::character varying, 'PREVIOUS_STAGE_CONSISTENCY'::character varying]::text[])", name='chk_validation_checks_area'),
        CheckConstraint("status::text = ANY (ARRAY['CLEAR'::character varying, 'ISSUE_FOUND'::character varying, 'NOT_APPLICABLE'::character varying]::text[])", name='chk_validation_checks_status'),
        ForeignKeyConstraint(['substage_execution_id'], ['workflow.workflow_substage_executions.id'], ondelete='CASCADE', name='fk_validation_checks_substage'),
        PrimaryKeyConstraint('id', name='validation_checks_pkey'),
        UniqueConstraint('substage_execution_id', 'area', name='uq_validation_checks_substage_area'),
        Index('idx_validation_checks_substage', 'substage_execution_id'),
        {'schema': 'results'}
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text('gen_random_uuid()'))
    substage_execution_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    area: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    details: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))

# --- Indexes with explicit ordering / expressions ---------------------------
# Created outside __table_args__ because the schema uses DESC ordering
# and an expression index, which declarative table args cannot express.
Index('idx_audit_logs_created', AuditLog.created_at.desc())
Index('idx_audit_logs_user_created', AuditLog.user_id, AuditLog.created_at.desc())
Index('idx_experiment_cases_active_created', ExperimentCase.is_active, ExperimentCase.created_at.desc())
Index('idx_experiment_runs_status_created', ExperimentRun.status, ExperimentRun.created_at.desc())
Index('idx_llm_usage_model_created', LlmUsageRecord.model_id, LlmUsageRecord.created_at.desc())
Index('idx_llm_usage_workflow_created', LlmUsageRecord.workflow_run_id, LlmUsageRecord.created_at.desc())
Index('idx_project_descriptions_project_version', ProjectDescription.project_id, ProjectDescription.version.desc())
Index('idx_projects_owner_updated', Project.owner_id, Project.updated_at.desc())
Index('idx_system_settings_updated', SystemSetting.updated_at.desc())
Index('idx_workflow_events_run_created', WorkflowEvent.workflow_run_id, WorkflowEvent.created_at.desc())
Index('idx_workflow_runs_project_created', WorkflowRun.project_id, WorkflowRun.created_at.desc())
Index("uq_users_email_lower", func.lower(User.email), unique=True)
Index(
    "uq_technologies_category_lower_name",
    Technology.category_id,
    func.lower(Technology.name),
    unique=True,
)
