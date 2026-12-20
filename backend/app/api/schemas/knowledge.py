"""Knowledge Base request/response schemas (read-only catalog)."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class CategoryResponse(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None = None
    parent_category_id: uuid.UUID | None = None
    technology_count: int = 0


class TechnologySummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    name: str
    category_id: uuid.UUID
    category_name: str
    technology_type: str
    description: str
    license_type: str | None = None
    development_complexity: str | None = None
    info_status: str
    last_verified_at: datetime | None = None
    source_url: str | None = None
    aliases: list[str] = Field(default_factory=list)


class VersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    version_number: str
    release_date: date | None = None
    end_of_support_date: date | None = None
    is_recommended: bool
    is_deprecated: bool
    last_verified_at: datetime | None = None
    source_url: str | None = None


class DocumentationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    document_type: str
    title: str
    url: str
    description: str | None = None
    last_verified_at: datetime | None = None


class RelatedTechnology(BaseModel):
    slug: str
    name: str


class RelationResponse(BaseModel):
    direction: str  # "outgoing": this technology -> other; "incoming": other -> this
    relation_type: str
    compatibility_level: str | None = None
    description: str | None = None
    source_url: str | None = None
    constraints: dict = Field(default_factory=dict)
    technology: RelatedTechnology


class TechnologyDetail(TechnologySummary):
    use_cases: list = Field(default_factory=list)
    features: list = Field(default_factory=list)
    advantages: list = Field(default_factory=list)
    disadvantages: list = Field(default_factory=list)
    limitations: list = Field(default_factory=list)
    performance_info: dict = Field(default_factory=dict)
    scalability_info: dict = Field(default_factory=dict)
    hardware_requirements: dict = Field(default_factory=dict)
    versions: list[VersionResponse] = Field(default_factory=list)
    documentation: list[DocumentationResponse] = Field(default_factory=list)
    relations: list[RelationResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class TechnologyListResponse(BaseModel):
    total: int
    items: list[TechnologySummary] = Field(default_factory=list)


class CategoryListResponse(BaseModel):
    items: list[CategoryResponse] = Field(default_factory=list)


class TechnologyTypeListResponse(BaseModel):
    items: list[str] = Field(default_factory=list)
