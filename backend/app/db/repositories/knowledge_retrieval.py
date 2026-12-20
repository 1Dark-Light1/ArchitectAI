"""Read queries used by Stage 2 retrieval (all DB access for it lives here)."""

from __future__ import annotations

import uuid

from sqlalchemy import Float, and_, cast, func, literal, select
from sqlalchemy.orm import Session, joinedload

from ..models import Technology, TechnologyCategory, TechnologyRelation

_USABLE = (Technology.is_active.is_(True), Technology.info_status != "DEPRECATED")


def category_names(session: Session) -> set[str]:
    return set(session.scalars(select(TechnologyCategory.name)))


def ranked_technologies(
    session: Session, categories: list[str], tsquery: str
) -> list[tuple[Technology, float]]:
    """Usable technologies of ``categories`` with their full-text rank (0 if none)."""
    if tsquery:
        rank = func.ts_rank_cd(
            Technology.search_vector, func.to_tsquery("english", tsquery), 32
        )
    else:
        rank = cast(literal(0.0), Float)
    stmt = (
        select(Technology, rank)
        .join(TechnologyCategory, Technology.category_id == TechnologyCategory.id)
        .where(TechnologyCategory.name.in_(categories), *_USABLE)
        .options(joinedload(Technology.category))
        .order_by(Technology.slug)
    )
    return [(row, float(value or 0.0)) for row, value in session.execute(stmt).unique()]


def all_usable_technologies(session: Session) -> list[Technology]:
    stmt = (
        select(Technology)
        .where(*_USABLE)
        .options(joinedload(Technology.category))
        .order_by(Technology.slug)
    )
    return list(session.scalars(stmt).unique())


def technologies_by_ids(session: Session, ids: set[uuid.UUID]) -> list[Technology]:
    if not ids:
        return []
    stmt = (
        select(Technology)
        .where(Technology.id.in_(ids), *_USABLE)
        .options(joinedload(Technology.category))
        .order_by(Technology.slug)
    )
    return list(session.scalars(stmt).unique())


def relations_touching(
    session: Session, ids: set[uuid.UUID]
) -> list[TechnologyRelation]:
    """Relations with at least one endpoint in ``ids``."""
    if not ids:
        return []
    stmt = (
        select(TechnologyRelation)
        .where(
            (TechnologyRelation.source_technology_id.in_(ids))
            | (TechnologyRelation.target_technology_id.in_(ids))
        )
        .options(
            joinedload(TechnologyRelation.source_technology),
            joinedload(TechnologyRelation.target_technology),
        )
    )
    return list(session.scalars(stmt).unique())


def fingerprint_rows(session: Session) -> list[tuple[str, str, str, str]]:
    stmt = select(
        Technology.slug,
        func.to_char(Technology.updated_at, 'YYYY-MM-DD"T"HH24:MI:SS.US'),
        Technology.info_status,
        Technology.managed_by,
    )
    return [tuple(map(str, row)) for row in session.execute(stmt)]


def facet_ranked_technologies(
    session: Session, queries: dict[str, str]
) -> list[tuple[Technology, dict[str, tuple[float, bool]]]]:
    """Every usable technology with a full-text rank and match flag per facet query."""
    columns = []
    for name, query in queries.items():
        ts_query = func.to_tsquery("english", query)
        columns.append(func.ts_rank_cd(Technology.search_vector, ts_query, 32).label(f"rank_{name}"))
        columns.append(Technology.search_vector.op("@@")(ts_query).label(f"hit_{name}"))
    stmt = (
        select(Technology, *columns)
        .where(*_USABLE)
        .options(joinedload(Technology.category))
        .order_by(Technology.slug)
    )
    result = []
    for row in session.execute(stmt).unique():
        technology, values = row[0], row[1:]
        facets = {
            name: (float(values[2 * i] or 0.0), bool(values[2 * i + 1]))
            for i, name in enumerate(queries)
        }
        result.append((technology, facets))
    return result


def relations_among_usable(session: Session) -> list[TechnologyRelation]:
    """Relations whose endpoints are both usable (active, not deprecated)."""
    source = Technology.__table__.alias("src")
    target = Technology.__table__.alias("tgt")
    stmt = (
        select(TechnologyRelation)
        .join(source, TechnologyRelation.source_technology_id == source.c.id)
        .join(target, TechnologyRelation.target_technology_id == target.c.id)
        .where(
            source.c.is_active.is_(True),
            source.c.info_status != "DEPRECATED",
            target.c.is_active.is_(True),
            target.c.info_status != "DEPRECATED",
        )
        .options(
            joinedload(TechnologyRelation.source_technology),
            joinedload(TechnologyRelation.target_technology),
        )
    )
    return list(session.scalars(stmt).unique())
