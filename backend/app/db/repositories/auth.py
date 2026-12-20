"""Authentication persistence: users, roles and refresh sessions."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Role, User, UserRole, UserSession


def get_user_by_email(session: Session, email: str) -> User | None:
    return session.scalar(
        select(User).where(func.lower(User.email) == email.strip().lower())
    )


def get_user(session: Session, user_id: uuid.UUID) -> User | None:
    return session.get(User, user_id)


def create_user(
    session: Session,
    *,
    email: str,
    password_hash: str,
    first_name: str | None = None,
    last_name: str | None = None,
) -> User:
    user = User(
        email=email.strip(),
        password_hash=password_hash,
        first_name=first_name,
        last_name=last_name,
        is_active=True,
        is_verified=True,
    )
    session.add(user)
    session.flush()
    return user


def get_or_create_role(session: Session, name: str) -> Role:
    role = session.scalar(select(Role).where(Role.name == name))
    if role is None:
        role = Role(name=name, description=f"{name} role")
        session.add(role)
        session.flush()
    return role


def assign_role(session: Session, user: User, role_name: str) -> None:
    role = get_or_create_role(session, role_name)
    existing = session.scalar(
        select(UserRole).where(
            UserRole.user_id == user.id,
            UserRole.role_id == role.id,
        )
    )
    if existing is None:
        session.add(UserRole(user_id=user.id, role_id=role.id))
        session.flush()


def get_role_names(session: Session, user_id: uuid.UUID) -> list[str]:
    return list(
        session.scalars(
            select(Role.name)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(UserRole.user_id == user_id)
        )
    )


def highest_role(roles: list[str]) -> str:
    if "ADMIN" in roles:
        return "ADMIN"
    if "USER" in roles:
        return "USER"
    return "USER"


def create_session(
    session: Session,
    *,
    user_id: uuid.UUID,
    token_hash: str,
    expires_at: datetime,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> UserSession:
    row = UserSession(
        user_id=user_id,
        token_hash=token_hash,
        expires_at=expires_at,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.add(row)
    session.flush()
    return row


def get_active_session_by_hash(
    session: Session, token_hash: str
) -> UserSession | None:
    now = datetime.now(timezone.utc)
    return session.scalar(
        select(UserSession).where(
            UserSession.token_hash == token_hash,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
    )


def revoke_session(session: Session, row: UserSession) -> None:
    if row.revoked_at is None:
        row.revoked_at = datetime.now(timezone.utc)
        session.flush()


def revoke_user_sessions(session: Session, user_id: uuid.UUID) -> int:
    now = datetime.now(timezone.utc)
    rows = session.scalars(
        select(UserSession).where(
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
        )
    ).all()
    for row in rows:
        row.revoked_at = now
    session.flush()
    return len(rows)


def revoke_user_sessions_on_reuse(
    session: Session, token_hash: str, grace_seconds: int
) -> bool:
    """Revoke all sessions of the owner of an already-revoked token.

    A token revoked within ``grace_seconds`` is treated as a concurrent refresh
    from another tab, not as theft.
    """
    row = session.scalar(
        select(UserSession).where(UserSession.token_hash == token_hash)
    )
    if row is None or row.revoked_at is None:
        return False
    age = (datetime.now(timezone.utc) - row.revoked_at).total_seconds()
    if age <= grace_seconds:
        return False
    revoke_user_sessions(session, row.user_id)
    return True


def update_last_login(session: Session, user: User) -> None:
    user.last_login_at = datetime.now(timezone.utc)
    session.flush()
