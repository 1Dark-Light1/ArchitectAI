"""Project and user persistence."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Project, ProjectDescription, User

DEMO_EMAIL = "demo@architectai.local"


def get_or_create_user(
    session: Session,
    *,
    email: str = DEMO_EMAIL,
    first_name: str | None = None,
) -> User:
    user = session.scalar(select(User).where(func.lower(User.email) == email.lower()))
    if user is None:
        user = User(
            email=email,
            password_hash="!demo-account-no-login",
            first_name=first_name,
            is_verified=True,
        )
        session.add(user)
        session.flush()
    return user


def get_user_by_email(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(func.lower(User.email) == email.lower()))


def create_project(
    session: Session,
    *,
    owner_id: uuid.UUID,
    name: str,
    settings: dict | None = None,
) -> Project:
    project = Project(owner_id=owner_id, name=name, settings=settings or {})
    session.add(project)
    session.flush()
    return project


def get_project(session: Session, project_id: uuid.UUID) -> Project | None:
    return session.get(Project, project_id)


def add_description(
    session: Session,
    *,
    project_id: uuid.UUID,
    content: str,
    created_by: uuid.UUID,
) -> ProjectDescription:
    current = session.scalar(
        select(func.coalesce(func.max(ProjectDescription.version), 0)).where(
            ProjectDescription.project_id == project_id
        )
    )
    description = ProjectDescription(
        project_id=project_id,
        version=int(current) + 1,
        content=content,
        created_by=created_by,
    )
    session.add(description)
    session.flush()
    return description


def latest_description(
    session: Session, project_id: uuid.UUID
) -> ProjectDescription | None:
    return session.scalar(
        select(ProjectDescription)
        .where(ProjectDescription.project_id == project_id)
        .order_by(ProjectDescription.version.desc())
        .limit(1)
    )
