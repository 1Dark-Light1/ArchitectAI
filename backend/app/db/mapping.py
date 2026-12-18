"""Explicit mapping between workflow-engine enums and database values.

The engine uses lowercase Python enums; the database stores uppercase SQL
strings with CHECK constraints. All conversions go through this module so a
mismatch fails loudly instead of silently corrupting data.
"""

from __future__ import annotations

from backend.workflow_models import (
    FindingCategory,
    FindingSeverity,
    ReviewArea,
    ReviewCheckStatus,
    StageId,
    ValidationOutcome,
    WorkflowStatus,
)

# --- Stages -----------------------------------------------------------------

STAGE_KEY_BY_ID: dict[StageId, str] = {
    StageId.PROJECT_ANALYSIS: "PROJECT_ANALYSIS",
    StageId.TECHNOLOGY_SELECTION: "TECHNOLOGY_SELECTION",
    StageId.ARCHITECTURE_DESIGN: "ARCHITECTURE_DESIGN",
    StageId.DATABASE_DESIGN: "DATABASE_DESIGN",
    StageId.API_DESIGN: "API_DESIGN",
    StageId.SECURITY_ANALYSIS: "SECURITY_ANALYSIS",
    StageId.DEVELOPMENT_PLAN: "DEVELOPMENT_PLAN",
}
STAGE_ID_BY_KEY: dict[str, StageId] = {v: k for k, v in STAGE_KEY_BY_ID.items()}

SUBSTAGE_KEY = {"analysis": "ANALYSIS", "generation": "GENERATION", "validation": "VALIDATION"}
SUBSTAGE_NAME_BY_KEY = {v: k for k, v in SUBSTAGE_KEY.items()}

# --- Run statuses -----------------------------------------------------------

RUN_STATUS_BY_WORKFLOW_STATUS: dict[WorkflowStatus, str] = {
    WorkflowStatus.WAITING: "PENDING",
    WorkflowStatus.IN_PROGRESS: "RUNNING",
    WorkflowStatus.COMPLETED: "COMPLETED",
    WorkflowStatus.NEEDS_REVIEW: "NEEDS_REVIEW",
    WorkflowStatus.FAILED: "FAILED",
}
ACTIVE_RUN_STATUSES = ("PENDING", "RUNNING", "PAUSED", "NEEDS_REVIEW")

WORKFLOW_STATUS_BY_RUN_STATUS: dict[str, WorkflowStatus] = {
    "PENDING": WorkflowStatus.WAITING,
    "RUNNING": WorkflowStatus.IN_PROGRESS,
    "PAUSED": WorkflowStatus.NEEDS_REVIEW,
    "NEEDS_REVIEW": WorkflowStatus.NEEDS_REVIEW,
    "COMPLETED": WorkflowStatus.COMPLETED,
    "FAILED": WorkflowStatus.FAILED,
    "CANCELLED": WorkflowStatus.FAILED,
}

# --- Stage statuses ---------------------------------------------------------
# The database keeps approval as a separate axis, so a stage that passed its
# validation is stored as COMPLETED with approval_status=PENDING in manual mode.

STAGE_STATUS_BY_OUTCOME: dict[ValidationOutcome, str] = {
    ValidationOutcome.PASSED: "COMPLETED",
    ValidationOutcome.NEEDS_REVIEW: "COMPLETED",
    ValidationOutcome.FAILED: "FAILED",
}

APPROVAL_STATUS_BY_OUTCOME: dict[ValidationOutcome, str] = {
    ValidationOutcome.PASSED: "NOT_REQUIRED",
    ValidationOutcome.NEEDS_REVIEW: "PENDING",
    ValidationOutcome.FAILED: "REJECTED",
}

# --- Validation -------------------------------------------------------------

FINDING_SEVERITY_TO_DB: dict[FindingSeverity, str] = {
    FindingSeverity.BLOCKING: "ERROR",
    FindingSeverity.NON_BLOCKING: "WARNING",
    FindingSeverity.INFORMATIONAL: "INFO",
}
FINDING_SEVERITY_FROM_DB: dict[str, FindingSeverity] = {
    "CRITICAL": FindingSeverity.BLOCKING,
    "ERROR": FindingSeverity.BLOCKING,
    "WARNING": FindingSeverity.NON_BLOCKING,
    "INFO": FindingSeverity.INFORMATIONAL,
}

FINDING_TYPE_TO_DB: dict[FindingCategory, str] = {
    category: category.value.upper() for category in FindingCategory
}
FINDING_TYPE_FROM_DB: dict[str, FindingCategory] = {
    v: k for k, v in FINDING_TYPE_TO_DB.items()
}

REVIEW_AREA_TO_DB: dict[ReviewArea, str] = {
    area: area.value.upper() for area in ReviewArea
}
REVIEW_AREA_FROM_DB: dict[str, ReviewArea] = {v: k for k, v in REVIEW_AREA_TO_DB.items()}

REVIEW_CHECK_STATUS_TO_DB: dict[ReviewCheckStatus, str] = {
    status: status.value.upper() for status in ReviewCheckStatus
}
REVIEW_CHECK_STATUS_FROM_DB: dict[str, ReviewCheckStatus] = {
    v: k for k, v in REVIEW_CHECK_STATUS_TO_DB.items()
}

# --- LLM usage --------------------------------------------------------------

REQUEST_STATUS_TO_DB: dict[str, str] = {
    "succeeded": "SUCCESS",
    "failed": "FAILED",
    "incomplete": "INCOMPLETE",
    "budget_rejected": "BUDGET_REJECTED",
}
REQUEST_STATUS_FROM_DB: dict[str, str] = {v: k for k, v in REQUEST_STATUS_TO_DB.items()}

# --- Artifacts / settings ---------------------------------------------------

ARTIFACT_ANALYSIS = "ANALYSIS_OUTPUT"
ARTIFACT_GENERATION = "GENERATION_CANDIDATE"
ARTIFACT_VALIDATION = "VALIDATION_OUTPUT"
ARTIFACT_RAW_RESPONSE = "RAW_LLM_RESPONSE"
ARTIFACT_RECOVERY_CONTEXT = "RECOVERY_CONTEXT"

APPROVAL_MODES = ("AUTOMATIC", "MANUAL")


def _require(value, table, label: str):
    try:
        return table[value]
    except KeyError as error:
        raise ValueError(f"{label}: unsupported value {value!r}") from error


def stage_key(stage_id: StageId) -> str:
    return _require(stage_id, STAGE_KEY_BY_ID, "stage_id")


def stage_id(key: str) -> StageId:
    return _require(key, STAGE_ID_BY_KEY, "stage_key")


def substage_key(name: str) -> str:
    return _require(name, SUBSTAGE_KEY, "substage")


def run_status(status: WorkflowStatus | str) -> str:
    if isinstance(status, str):
        status = WorkflowStatus(status)
    return _require(status, RUN_STATUS_BY_WORKFLOW_STATUS, "run status")


def workflow_status(status: str) -> WorkflowStatus:
    return _require(status, WORKFLOW_STATUS_BY_RUN_STATUS, "run status")


def stage_status(outcome: ValidationOutcome) -> str:
    return _require(outcome, STAGE_STATUS_BY_OUTCOME, "validation outcome")


def approval_status(outcome: ValidationOutcome, *, approval_mode: str) -> str:
    if approval_mode not in APPROVAL_MODES:
        raise ValueError(f"approval mode: unsupported value {approval_mode!r}")
    if outcome is ValidationOutcome.PASSED and approval_mode == "MANUAL":
        return "PENDING"
    return _require(outcome, APPROVAL_STATUS_BY_OUTCOME, "validation outcome")


def finding_severity(severity: FindingSeverity) -> str:
    return _require(severity, FINDING_SEVERITY_TO_DB, "finding severity")


def finding_severity_from_db(value: str) -> FindingSeverity:
    return _require(value, FINDING_SEVERITY_FROM_DB, "finding severity")


def finding_type(category: FindingCategory) -> str:
    return _require(category, FINDING_TYPE_TO_DB, "finding category")


def finding_type_from_db(value: str) -> FindingCategory:
    return _require(value, FINDING_TYPE_FROM_DB, "finding category")


def review_area(area: ReviewArea) -> str:
    return _require(area, REVIEW_AREA_TO_DB, "review area")


def review_area_from_db(value: str) -> ReviewArea:
    return _require(value, REVIEW_AREA_FROM_DB, "review area")


def review_check_status(status: ReviewCheckStatus) -> str:
    return _require(status, REVIEW_CHECK_STATUS_TO_DB, "review check status")


def review_check_status_from_db(value: str) -> ReviewCheckStatus:
    return _require(value, REVIEW_CHECK_STATUS_FROM_DB, "review check status")


def request_status(status: str) -> str:
    return _require(status, REQUEST_STATUS_TO_DB, "request status")


def request_status_from_db(value: str) -> str:
    return _require(value, REQUEST_STATUS_FROM_DB, "request status")


def approval_mode(value: str) -> str:
    if value not in APPROVAL_MODES:
        raise ValueError(f"approval mode: unsupported value {value!r}")
    return value
