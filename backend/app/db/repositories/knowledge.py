"""Read access to the Technology Knowledge Base catalog.

Search is PostgreSQL full-text search over ``technologies.search_vector``
(weighted English vector built by migration 0007) plus a case-insensitive
name/alias substring match, so partial names like "postg" still find records.
Results are ordered deterministically: rank, then name, then slug.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session, selectinload

from ..models import Technology, TechnologyCategory, TechnologyRelation


@dataclass(frozen=True)
class TechnologyFilters:
    query: str | None = None
    category_id: uuid.UUID | None = None
    technology_type: str | None = None
    development_complexity: str | None = None
    info_status: str | None = None


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _conditions(filters: TechnologyFilters) -> list:
    conditions = [Technology.is_active.is_(True)]
    if filters.category_id is not None:
        conditions.append(Technology.category_id == filters.category_id)
    if filters.technology_type:
        conditions.append(
            func.lower(Technology.technology_type)
            == filters.technology_type.lower()
        )
    if filters.development_complexity:
        conditions.append(
            Technology.development_complexity == filters.development_complexity
        )
    if filters.info_status:
        conditions.append(Technology.info_status == filters.info_status)
    if filters.query:
        alias_value = func.jsonb_array_elements_text(Technology.aliases).column_valued(
            "alias_value"
        )
        ts_query = func.websearch_to_tsquery("english", filters.query)
        pattern = f"%{_escape_like(filters.query)}%"
        conditions.append(
            or_(
                Technology.search_vector.op("@@")(ts_query),
                Technology.name.ilike(pattern, escape="\\"),
                # Match each alias on its own, never the JSON text of the array,
                # so punctuation such as "[" or '"' cannot match every record.
                exists().where(alias_value.ilike(pattern, escape="\\")),
            )
        )
    return conditions


def list_categories(session: Session) -> list[tuple[TechnologyCategory, int]]:
    """Categories with the number of active technologies in each."""
    counts = (
        select(Technology.category_id, func.count().label("total"))
        .where(Technology.is_active.is_(True))
        .group_by(Technology.category_id)
        .subquery()
    )
    rows = session.execute(
        select(TechnologyCategory, func.coalesce(counts.c.total, 0))
        .outerjoin(counts, counts.c.category_id == TechnologyCategory.id)
        .order_by(TechnologyCategory.name)
    )
    return [(category, int(total)) for category, total in rows]


def search_technologies(
    session: Session,
    filters: TechnologyFilters,
    *,
    limit: int,
    offset: int,
) -> tuple[int, list[Technology]]:
    conditions = _conditions(filters)
    total = session.scalar(
        select(func.count()).select_from(Technology).where(*conditions)
    )
    query = (
        select(Technology)
        .options(selectinload(Technology.category))
        .where(*conditions)
    )
    if filters.query:
        rank = func.ts_rank_cd(
            Technology.search_vector,
            func.websearch_to_tsquery("english", filters.query),
        )
        query = query.order_by(rank.desc())
    query = query.order_by(Technology.name, Technology.slug)
    rows = list(session.scalars(query.limit(limit).offset(offset)))
    return int(total or 0), rows


def get_technology_by_slug(session: Session, slug: str) -> Technology | None:
    return session.scalar(
        select(Technology)
        .options(
            selectinload(Technology.category),
            selectinload(Technology.technology_versions),
            selectinload(Technology.technology_documentation),
            selectinload(Technology.technology_relations_source_technology)
            .selectinload(TechnologyRelation.target_technology),
            selectinload(Technology.technology_relations_target_technology)
            .selectinload(TechnologyRelation.source_technology),
        )
        .where(Technology.slug == slug, Technology.is_active.is_(True))
    )


def list_technology_types(session: Session) -> list[str]:
    return list(
        session.scalars(
            select(Technology.technology_type)
            .where(Technology.is_active.is_(True))
            .distinct()
            .order_by(Technology.technology_type)
        )
    )
