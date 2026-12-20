"""Persistence of Knowledge Base retrieval snapshots (immutable rows)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ....workflow_knowledge import KnowledgeMode, RetrievalSnapshot
from ..models import RetrievalSnapshotRecord


def get_active(
    session: Session, run_id: uuid.UUID, stage_key: str
) -> RetrievalSnapshotRecord | None:
    return session.scalar(
        select(RetrievalSnapshotRecord).where(
            RetrievalSnapshotRecord.run_id == run_id,
            RetrievalSnapshotRecord.stage_key == stage_key,
            RetrievalSnapshotRecord.superseded_at.is_(None),
        )
    )


def list_for_run(session: Session, run_id: uuid.UUID) -> list[RetrievalSnapshotRecord]:
    return list(
        session.scalars(
            select(RetrievalSnapshotRecord)
            .where(RetrievalSnapshotRecord.run_id == run_id)
            .order_by(RetrievalSnapshotRecord.created_at)
        )
    )


def to_snapshot(record: RetrievalSnapshotRecord) -> RetrievalSnapshot:
    return RetrievalSnapshot.model_validate(record.snapshot)


def save(
    session: Session, run_id: uuid.UUID, stage_key: str, snapshot: RetrievalSnapshot
) -> RetrievalSnapshotRecord:
    """Store the snapshot; an existing active one is returned unchanged.

    Repeated generations and recovery reuse the stored snapshot (D9): it is
    replaced only through :func:`refresh`.
    """
    if snapshot.mode is KnowledgeMode.BASELINE:
        raise ValueError("A baseline run has no retrieval snapshot.")
    existing = get_active(session, run_id, stage_key)
    if existing is not None:
        return existing
    record = RetrievalSnapshotRecord(
        run_id=run_id,
        stage_key=stage_key,
        mode=snapshot.mode.value,
        algorithm_version=snapshot.algorithm_version,
        catalog_fingerprint=snapshot.catalog_fingerprint,
        content_sha256=snapshot.content_sha256,
        token_estimate=snapshot.token_estimate,
        snapshot=snapshot.model_dump(mode="json"),
    )
    session.add(record)
    session.flush()
    return record


def refresh(
    session: Session, run_id: uuid.UUID, stage_key: str, snapshot: RetrievalSnapshot
) -> RetrievalSnapshotRecord:
    """Explicit operation: supersede the active snapshot and store a new one."""
    existing = get_active(session, run_id, stage_key)
    if existing is not None:
        session.execute(
            update(RetrievalSnapshotRecord)
            .where(RetrievalSnapshotRecord.id == existing.id)
            .values(superseded_at=datetime.now(timezone.utc))
        )
        session.flush()
        session.expire(existing)
    return save(session, run_id, stage_key, snapshot)


def supersede(session: Session, run_id: uuid.UUID, stage_keys: list[str]) -> int:
    """Retire the active snapshots of stages whose inputs changed (history is kept)."""
    if not stage_keys:
        return 0
    result = session.execute(
        update(RetrievalSnapshotRecord)
        .where(
            RetrievalSnapshotRecord.run_id == run_id,
            RetrievalSnapshotRecord.stage_key.in_(stage_keys),
            RetrievalSnapshotRecord.superseded_at.is_(None),
        )
        .values(superseded_at=datetime.now(timezone.utc))
    )
    return result.rowcount or 0
