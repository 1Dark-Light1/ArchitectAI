"""Tests for the engine <-> database enum mapping."""

from __future__ import annotations

import pytest

from backend.app.db import mapping
from backend.workflow_models import (
    FindingCategory,
    FindingSeverity,
    ReviewArea,
    ReviewCheckStatus,
    StageId,
    ValidationOutcome,
    WorkflowStatus,
)


def test_every_stage_has_a_database_key() -> None:
    assert set(mapping.STAGE_KEY_BY_ID) == set(StageId)
    for stage_id, key in mapping.STAGE_KEY_BY_ID.items():
        assert mapping.stage_id(key) is stage_id


def test_every_workflow_status_maps_to_a_run_status() -> None:
    for status in WorkflowStatus:
        value = mapping.run_status(status)
        assert value in mapping.WORKFLOW_STATUS_BY_RUN_STATUS


def test_every_validation_outcome_maps_to_a_stage_status() -> None:
    for outcome in ValidationOutcome:
        assert mapping.stage_status(outcome) in {
            "COMPLETED",
            "FAILED",
        }


def test_manual_mode_puts_passed_stages_in_review() -> None:
    assert (
        mapping.approval_status(ValidationOutcome.PASSED, approval_mode="MANUAL")
        == "PENDING"
    )
    assert (
        mapping.approval_status(ValidationOutcome.PASSED, approval_mode="AUTOMATIC")
        == "NOT_REQUIRED"
    )
    assert (
        mapping.approval_status(ValidationOutcome.FAILED, approval_mode="MANUAL")
        == "REJECTED"
    )


def test_finding_severity_roundtrip() -> None:
    for severity in FindingSeverity:
        db_value = mapping.finding_severity(severity)
        assert mapping.finding_severity_from_db(db_value) is severity
    assert mapping.finding_severity_from_db("CRITICAL") is FindingSeverity.BLOCKING


def test_finding_category_roundtrip() -> None:
    for category in FindingCategory:
        assert mapping.finding_type_from_db(mapping.finding_type(category)) is category


def test_review_area_and_check_status_roundtrip() -> None:
    for area in ReviewArea:
        assert mapping.review_area_from_db(mapping.review_area(area)) is area
    for status in ReviewCheckStatus:
        assert (
            mapping.review_check_status_from_db(mapping.review_check_status(status))
            is status
        )


def test_request_status_mapping() -> None:
    for engine_value, db_value in mapping.REQUEST_STATUS_TO_DB.items():
        assert mapping.request_status(engine_value) == db_value
        assert mapping.request_status_from_db(db_value) == engine_value


def test_unknown_values_fail_loudly() -> None:
    with pytest.raises(ValueError):
        mapping.stage_id("NOT_A_STAGE")
    with pytest.raises(ValueError):
        mapping.workflow_status("SOMETHING_ELSE")
    with pytest.raises(ValueError):
        mapping.approval_mode("WEEKENDS")
    with pytest.raises(ValueError):
        mapping.request_status("maybe")
