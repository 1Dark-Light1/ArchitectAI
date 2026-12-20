"""Technology Knowledge Base endpoints (read-only; any signed-in user)."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Query

from ...core.errors import ApiError
from ...db.models import Technology
from ...db.repositories import knowledge as knowledge_repo
from ..dependencies import CurrentUser, DbSession
from ..schemas.knowledge import (
    CategoryListResponse,
    CategoryResponse,
    RelatedTechnology,
    RelationResponse,
    TechnologyDetail,
    TechnologyListResponse,
    TechnologySummary,
    TechnologyTypeListResponse,
)

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


def _summary(technology: Technology) -> TechnologySummary:
    return TechnologySummary(
        id=technology.id,
        slug=technology.slug,
        name=technology.name,
        category_id=technology.category_id,
        category_name=technology.category.name,
        technology_type=technology.technology_type,
        description=technology.description,
        license_type=technology.license_type,
        development_complexity=technology.development_complexity,
        info_status=technology.info_status,
        last_verified_at=technology.last_verified_at,
        source_url=technology.source_url,
        aliases=[str(alias) for alias in technology.aliases],
    )


def _relations(technology: Technology) -> list[RelationResponse]:
    items: list[RelationResponse] = []
    # A deactivated technology is hidden everywhere, including as a related one.
    for relation in technology.technology_relations_source_technology:
        other = relation.target_technology
        if other.is_active:
            items.append(_relation(relation, "outgoing", other))
    for relation in technology.technology_relations_target_technology:
        other = relation.source_technology
        if other.is_active:
            items.append(_relation(relation, "incoming", other))
    return sorted(
        items,
        key=lambda item: (item.relation_type, item.technology.name, item.direction),
    )


def _relation(relation, direction: str, other: Technology) -> RelationResponse:
    return RelationResponse(
        direction=direction,
        relation_type=relation.relation_type,
        compatibility_level=relation.compatibility_level,
        description=relation.description,
        source_url=relation.source_url,
        constraints=relation.constraints,
        technology=RelatedTechnology(slug=other.slug, name=other.name),
    )


@router.get("/categories", response_model=CategoryListResponse)
def list_categories(_user: CurrentUser, session: DbSession) -> CategoryListResponse:
    return CategoryListResponse(
        items=[
            CategoryResponse(
                id=category.id,
                name=category.name,
                description=category.description,
                parent_category_id=category.parent_category_id,
                technology_count=count,
            )
            for category, count in knowledge_repo.list_categories(session)
        ]
    )


@router.get("/technology-types", response_model=TechnologyTypeListResponse)
def list_technology_types(
    _user: CurrentUser, session: DbSession
) -> TechnologyTypeListResponse:
    return TechnologyTypeListResponse(
        items=knowledge_repo.list_technology_types(session)
    )


@router.get("/technologies", response_model=TechnologyListResponse)
def list_technologies(
    _user: CurrentUser,
    session: DbSession,
    q: str | None = Query(default=None, min_length=1, max_length=200),
    category_id: uuid.UUID | None = Query(default=None),
    technology_type: str | None = Query(default=None, max_length=50),
    development_complexity: Literal["LOW", "MEDIUM", "HIGH", "VERY_HIGH"]
    | None = Query(default=None),
    info_status: Literal["DRAFT", "VERIFIED", "NEEDS_REVIEW", "DEPRECATED"]
    | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> TechnologyListResponse:
    total, rows = knowledge_repo.search_technologies(
        session,
        knowledge_repo.TechnologyFilters(
            query=q.strip() if q else None,
            category_id=category_id,
            technology_type=technology_type,
            development_complexity=development_complexity,
            info_status=info_status,
        ),
        limit=limit,
        offset=offset,
    )
    return TechnologyListResponse(
        total=total, items=[_summary(row) for row in rows]
    )


@router.get("/technologies/{slug}", response_model=TechnologyDetail)
def get_technology(
    slug: str, _user: CurrentUser, session: DbSession
) -> TechnologyDetail:
    technology = knowledge_repo.get_technology_by_slug(session, slug)
    if technology is None:
        raise ApiError(404, "not_found", "Technology not found.")
    summary = _summary(technology)
    return TechnologyDetail(
        **summary.model_dump(),
        use_cases=technology.use_cases,
        features=technology.features,
        advantages=technology.advantages,
        disadvantages=technology.disadvantages,
        limitations=technology.limitations,
        performance_info=technology.performance_info,
        scalability_info=technology.scalability_info,
        hardware_requirements=technology.hardware_requirements,
        versions=sorted(
            technology.technology_versions,
            key=lambda version: (not version.is_recommended, version.version_number),
        ),
        documentation=sorted(
            technology.technology_documentation,
            key=lambda document: (document.document_type, document.title),
        ),
        relations=_relations(technology),
        created_at=technology.created_at,
        updated_at=technology.updated_at,
    )
