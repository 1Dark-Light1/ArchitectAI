"""SQLAlchemy engine/session factory.

The engine is created lazily so tests can point ``DATABASE_URL`` at a test
database by monkeypatching the environment before first use.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError
from sqlalchemy.orm import Session, sessionmaker

from ..config import get_settings
from .fencing import (
    LeaseLost,
    UnfencedWrite,
    assert_execution_owner,
    current_fence,
)

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = create_engine(
            get_settings().database_url,
            pool_pre_ping=True,
            future=True,
        )
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(
            bind=get_engine(),
            autoflush=False,
            expire_on_commit=False,
        )
    return _session_factory


def reset_engine() -> None:
    """Drop the cached engine (used by tests when switching databases)."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None


def _is_connection_loss(error: BaseException) -> bool:
    return isinstance(error, (OperationalError, InterfaceError)) or (
        isinstance(error, DBAPIError) and error.connection_invalidated
    )


@contextmanager
def session_scope(*, require_fence: bool = False) -> Iterator[Session]:
    """Transactional session scope: commit on success, rollback on error.

    When an execution fence is active (the manager's worker action), the
    session is bound to the lease connection and every transaction starts by
    asserting operation/run generations.  Reads and API/admin sessions keep
    the normal pooled behavior.
    """
    fence = current_fence()
    if fence is None:
        if require_fence:
            raise UnfencedWrite("Fenced write attempted without an execution fence.")
        session = get_session_factory()()
        try:
            yield session
            session.commit()
        except BaseException:
            try:
                session.rollback()
            except Exception:
                bind = session.get_bind()
                invalidate = getattr(bind, "invalidate", None)
                if callable(invalidate):
                    invalidate()
            raise
        finally:
            session.close()
        return

    connection = fence.connection
    if connection.closed:
        raise LeaseLost("Run lease connection is closed.")
    nested = connection.in_transaction()
    transaction = connection.begin_nested() if nested else connection.begin()
    session = Session(
        bind=connection,
        join_transaction_mode="rollback_only",
        expire_on_commit=False,
    )
    try:
        assert_execution_owner(session, fence)
        yield session
        session.flush()
        transaction.commit()
    except BaseException as error:
        try:
            if transaction.is_active:
                transaction.rollback()
        except Exception:
            connection.invalidate()
        if isinstance(error, Exception) and _is_connection_loss(error):
            raise LeaseLost(
                "Database connection was lost inside a fenced transaction."
            ) from error
        raise
    finally:
        session.close()


def get_db() -> Iterator[Session]:
    """FastAPI dependency."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()
