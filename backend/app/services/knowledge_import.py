"""Idempotent import of the versioned Knowledge Base seed catalog.

Database triggers (migration 0009) hand any row a person changes to MANUAL;
the importer opens a transaction-local bypass for its own writes.

Ownership is explicit (``managed_by``): the importer creates SEED rows and
re-synchronizes only SEED rows that are still DRAFT, and only when a field
really changed.  MANUAL rows, and records a reviewer moved out of DRAFT
(VERIFIED, NEEDS_REVIEW, DEPRECATED), are never overwritten.  Nothing is ever
deleted: SEED rows missing from the file are only reported.
"""

from __future__ import annotations

import json
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, aliased

from ..db.models import (
    Technology,
    TechnologyCategory,
    TechnologyDocumentation,
    TechnologyRelation,
    TechnologyVersion,
)

DEFAULT_CATALOG_PATH = (
    Path(__file__).resolve().parents[1] / "db" / "seed" / "knowledge_catalog.json"
)

_CONFLICTING_TYPES = {"COMPATIBLE_WITH", "INCOMPATIBLE_WITH"}
Complexity = Literal["LOW", "MEDIUM", "HIGH", "VERY_HIGH"]
InfoStatus = Literal["DRAFT", "VERIFIED", "NEEDS_REVIEW", "DEPRECATED"]
RelationType = Literal[
    "COMPATIBLE_WITH",
    "INTEGRATES_WITH",
    "ALTERNATIVE_TO",
    "REPLACES",
    "REQUIRES",
    "INCOMPATIBLE_WITH",
]
CompatibilityLevel = Literal["FULL", "PARTIAL", "LIMITED", "NONE"]
DocumentType = Literal[
    "OFFICIAL_DOCUMENTATION",
    "API_REFERENCE",
    "TUTORIAL",
    "GUIDE",
    "REPOSITORY",
    "OTHER",
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CatalogCategory(_Strict):
    name: str = Field(min_length=1, max_length=150)
    description: str | None = None


class CatalogVersion(_Strict):
    version_number: str = Field(min_length=1, max_length=50)
    release_date: date | None = None
    end_of_support_date: date | None = None
    is_recommended: bool = False
    is_deprecated: bool = False
    source_url: str | None = None
    last_verified_at: datetime | None = None


class CatalogDocument(_Strict):
    document_type: DocumentType
    title: str = Field(min_length=1, max_length=255)
    url: str = Field(min_length=1)
    description: str | None = None
    last_verified_at: datetime | None = None


class CatalogTechnology(_Strict):
    slug: str = Field(min_length=1, max_length=180)
    name: str = Field(min_length=1, max_length=150)
    category: str
    technology_type: str = Field(min_length=1, max_length=50)
    description: str = Field(min_length=1)
    use_cases: list[str] = Field(default_factory=list)
    features: list[str] = Field(default_factory=list)
    advantages: list[str] = Field(default_factory=list)
    disadvantages: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    development_complexity: Complexity | None = None
    license_type: str | None = Field(default=None, max_length=100)
    performance_info: dict = Field(default_factory=dict)
    scalability_info: dict = Field(default_factory=dict)
    hardware_requirements: dict = Field(default_factory=dict)
    aliases: list[str] = Field(default_factory=list)
    info_status: InfoStatus = "DRAFT"
    source_url: str | None = None
    # Record-level review date. Link checks belong to documentation and
    # version entries, which carry their own ``last_verified_at``.
    last_verified_at: datetime | None = None
    versions: list[CatalogVersion] = Field(default_factory=list)
    documentation: list[CatalogDocument] = Field(default_factory=list)

    @model_validator(mode="after")
    def _verification_needs_verified_status(self) -> "CatalogTechnology":
        if self.last_verified_at is not None and self.info_status != "VERIFIED":
            raise ValueError(
                f"{self.slug}: last_verified_at is only valid for VERIFIED "
                "records; unreviewed content must not claim a review date."
            )
        return self


class CatalogRelation(_Strict):
    source: str
    target: str
    relation_type: RelationType
    compatibility_level: CompatibilityLevel | None = None
    description: str | None = None
    source_url: str | None = None


class Catalog(_Strict):
    catalog_version: str
    categories: list[CatalogCategory]
    technologies: list[CatalogTechnology]
    relations: list[CatalogRelation] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_references(self) -> "Catalog":
        category_names = [item.name for item in self.categories]
        if len(category_names) != len(set(category_names)):
            raise ValueError("Duplicate category names in catalog.")
        slugs = [item.slug for item in self.technologies]
        if len(slugs) != len(set(slugs)):
            raise ValueError("Duplicate technology slugs in catalog.")
        names = [(item.category, item.name.lower()) for item in self.technologies]
        if len(names) != len(set(names)):
            raise ValueError("Duplicate technology names within a category.")
        unknown_categories = {
            item.category for item in self.technologies
        } - set(category_names)
        if unknown_categories:
            raise ValueError(f"Unknown categories: {sorted(unknown_categories)}")
        known = set(slugs)
        for relation in self.relations:
            if relation.source not in known or relation.target not in known:
                raise ValueError(
                    f"Relation references an unknown technology: "
                    f"{relation.source} -> {relation.target}"
                )
            if relation.source == relation.target:
                raise ValueError(f"Self relation for {relation.source}.")
        pairs: dict[frozenset[str], set[str]] = {}
        for relation in self.relations:
            if relation.relation_type in _CONFLICTING_TYPES:
                pairs.setdefault(
                    frozenset((relation.source, relation.target)), set()
                ).add(relation.relation_type)
        contradictory = sorted(
            "/".join(sorted(pair))
            for pair, types in pairs.items()
            if types == _CONFLICTING_TYPES
        )
        if contradictory:
            raise ValueError(
                "Catalog declares both COMPATIBLE_WITH and INCOMPATIBLE_WITH "
                f"for: {contradictory}"
            )
        for technology in self.technologies:
            recommended = [v for v in technology.versions if v.is_recommended]
            if len(recommended) > 1:
                raise ValueError(
                    f"{technology.slug} has more than one recommended version."
                )
            if any(v.is_recommended and v.is_deprecated for v in technology.versions):
                raise ValueError(
                    f"{technology.slug} has a recommended deprecated version."
                )
        return self


SEED = "SEED"
SEED_IMPORT_SETTING = "knowledge_base.seed_import"


@dataclass
class ImportSummary:
    categories_created: int = 0
    technologies_created: int = 0
    technologies_updated: int = 0
    technologies_unchanged: int = 0
    # Present in the catalog but owned by people: never touched.
    technologies_skipped_manual: list[str] = field(default_factory=list)
    technologies_skipped_reviewed: list[str] = field(default_factory=list)
    relations_created: int = 0
    relations_updated: int = 0
    relations_skipped_manual: int = 0
    # Informational only: seed-managed rows that are no longer in the catalog.
    # They are never deleted or deactivated automatically.
    seed_technologies_not_in_catalog: list[str] = field(default_factory=list)
    seed_relations_not_in_catalog: list[str] = field(default_factory=list)
    # Warnings only: contradictory relations are never changed or removed.
    relation_conflicts: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "categories_created": self.categories_created,
            "technologies_created": self.technologies_created,
            "technologies_updated": self.technologies_updated,
            "technologies_unchanged": self.technologies_unchanged,
            "technologies_skipped_manual": self.technologies_skipped_manual,
            "technologies_skipped_reviewed": self.technologies_skipped_reviewed,
            "relations_created": self.relations_created,
            "relations_updated": self.relations_updated,
            "relations_skipped_manual": self.relations_skipped_manual,
            "seed_technologies_not_in_catalog": self.seed_technologies_not_in_catalog,
            "seed_relations_not_in_catalog": self.seed_relations_not_in_catalog,
            "relation_conflicts": self.relation_conflicts,
        }


def load_catalog(path: Path = DEFAULT_CATALOG_PATH) -> Catalog:
    return Catalog.model_validate(json.loads(path.read_text(encoding="utf-8")))


def _apply(row, values: dict) -> bool:
    """Set only the attributes that differ; report whether anything changed."""
    changed = False
    for key, value in values.items():
        if getattr(row, key) != value:
            setattr(row, key, value)
            changed = True
    return changed


def import_catalog(session: Session, catalog: Catalog) -> ImportSummary:
    """Upsert the catalog inside the caller's transaction.

    Ownership is explicit: the importer creates rows with ``managed_by='SEED'``
    and later synchronizes only rows that are still SEED-managed (and, for
    technologies, still ``DRAFT``).  ``MANUAL`` rows and rows a reviewer moved
    out of ``DRAFT`` are skipped.  Nothing is ever deleted.
    """
    # Pending edits by someone else must reach the database (and the guard
    # triggers) before the bypass opens.
    session.flush()
    session.execute(text(f"select set_config('{SEED_IMPORT_SETTING}', 'on', true)"))
    try:
        summary = _import_catalog(session, catalog)
        session.flush()
    except BaseException:
        # After a failed flush the transaction is dead and its rollback clears
        # the setting; touching it again would hide the real error. If the
        # session is still usable, close the bypass before re-raising.
        with suppress(Exception):
            if session.is_active:
                session.flush()
                _close_bypass(session)
        raise
    _close_bypass(session)
    return summary


def _close_bypass(session: Session) -> None:
    session.execute(text(f"select set_config('{SEED_IMPORT_SETTING}', 'off', true)"))


def _import_catalog(session: Session, catalog: Catalog) -> ImportSummary:
    summary = ImportSummary()
    categories: dict[str, TechnologyCategory] = {}
    for item in catalog.categories:
        category = session.scalar(
            select(TechnologyCategory).where(TechnologyCategory.name == item.name)
        )
        if category is None:
            category = TechnologyCategory(name=item.name, description=item.description)
            session.add(category)
            summary.categories_created += 1
        categories[item.name] = category
    session.flush()

    technologies: dict[str, Technology] = {}
    for item in catalog.technologies:
        technology = session.scalar(
            select(Technology).where(Technology.slug == item.slug)
        )
        values = dict(
            category_id=categories[item.category].id,
            name=item.name,
            description=item.description,
            technology_type=item.technology_type,
            use_cases=item.use_cases,
            features=item.features,
            advantages=item.advantages,
            disadvantages=item.disadvantages,
            limitations=item.limitations,
            performance_info=item.performance_info,
            scalability_info=item.scalability_info,
            hardware_requirements=item.hardware_requirements,
            development_complexity=item.development_complexity,
            license_type=item.license_type,
            aliases=item.aliases,
            info_status=item.info_status,
            source_url=item.source_url,
            last_verified_at=item.last_verified_at,
        )
        if technology is None:
            technology = Technology(slug=item.slug, managed_by=SEED, **values)
            session.add(technology)
            session.flush()
            _sync_versions(session, technology, item)
            _sync_documentation(session, technology, item)
            summary.technologies_created += 1
        elif technology.managed_by != SEED:
            summary.technologies_skipped_manual.append(item.slug)
        elif technology.info_status != "DRAFT":
            summary.technologies_skipped_reviewed.append(item.slug)
        else:
            changed = _apply(technology, values)
            changed |= _sync_versions(session, technology, item)
            changed |= _sync_documentation(session, technology, item)
            if changed:
                technology.updated_at = func.now()
                summary.technologies_updated += 1
            else:
                summary.technologies_unchanged += 1
        technologies[item.slug] = technology
    session.flush()

    catalog_relations: set[tuple[str, str, str]] = set()
    for item in catalog.relations:
        catalog_relations.add((item.source, item.target, item.relation_type))
        source, target = technologies[item.source], technologies[item.target]
        values = dict(
            compatibility_level=item.compatibility_level,
            description=item.description,
            source_url=item.source_url,
        )
        existing = session.scalar(
            select(TechnologyRelation).where(
                TechnologyRelation.source_technology_id == source.id,
                TechnologyRelation.target_technology_id == target.id,
                TechnologyRelation.relation_type == item.relation_type,
            )
        )
        if existing is None:
            session.add(
                TechnologyRelation(
                    source_technology_id=source.id,
                    target_technology_id=target.id,
                    relation_type=item.relation_type,
                    managed_by=SEED,
                    **values,
                )
            )
            summary.relations_created += 1
        elif existing.managed_by != SEED:
            summary.relations_skipped_manual += 1
        elif _apply(existing, values):
            summary.relations_updated += 1
    session.flush()

    catalog_slugs = {item.slug for item in catalog.technologies}
    summary.seed_technologies_not_in_catalog = sorted(
        session.scalars(
            select(Technology.slug).where(
                Technology.managed_by == SEED,
                Technology.slug.not_in(catalog_slugs),
            )
        )
    )
    source_alias, target_alias = aliased(Technology), aliased(Technology)
    seed_relations = session.execute(
        select(
            source_alias.slug,
            target_alias.slug,
            TechnologyRelation.relation_type,
        )
        .join(source_alias, source_alias.id == TechnologyRelation.source_technology_id)
        .join(target_alias, target_alias.id == TechnologyRelation.target_technology_id)
        .where(TechnologyRelation.managed_by == SEED)
    ).all()
    summary.seed_relations_not_in_catalog = sorted(
        f"{source} -> {target} ({relation_type})"
        for source, target, relation_type in seed_relations
        if (source, target, relation_type) not in catalog_relations
    )
    summary.relation_conflicts = _relation_conflicts(session)
    return summary


def _relation_conflicts(session: Session) -> list[str]:
    """Describe every pair that is both COMPATIBLE_WITH and INCOMPATIBLE_WITH."""
    source_alias, target_alias = aliased(Technology), aliased(Technology)
    rows = session.execute(
        select(
            source_alias.slug,
            target_alias.slug,
            TechnologyRelation.relation_type,
            TechnologyRelation.managed_by,
        )
        .join(source_alias, source_alias.id == TechnologyRelation.source_technology_id)
        .join(target_alias, target_alias.id == TechnologyRelation.target_technology_id)
        .where(TechnologyRelation.relation_type.in_(_CONFLICTING_TYPES))
    ).all()
    by_pair: dict[frozenset[str], list[tuple[str, str, str, str]]] = {}
    for source, target, relation_type, managed_by in rows:
        by_pair.setdefault(frozenset((source, target)), []).append(
            (relation_type, source, target, managed_by)
        )
    messages = []
    for entries in by_pair.values():
        if {entry[0] for entry in entries} != _CONFLICTING_TYPES:
            continue
        described = " conflicts with ".join(
            f"{relation_type} {source} -> {target} ({managed_by})"
            for relation_type, source, target, managed_by in sorted(entries)
        )
        messages.append(
            f"{described}; neither relation was changed, a person must resolve it."
        )
    return sorted(messages)


def _sync_versions(
    session: Session, technology: Technology, item: CatalogTechnology
) -> bool:
    existing = {
        version.version_number: version
        for version in session.scalars(
            select(TechnologyVersion).where(
                TechnologyVersion.technology_id == technology.id
            )
        )
    }
    changed = False
    # The partial unique index allows one recommended version: demote first.
    incoming_recommended = next(
        (v.version_number for v in item.versions if v.is_recommended), None
    )
    if incoming_recommended is not None:
        for number, version in existing.items():
            if version.is_recommended and number != incoming_recommended:
                version.is_recommended = False
                changed = True
        session.flush()
    for version_item in item.versions:
        values = version_item.model_dump()
        row = existing.get(version_item.version_number)
        if row is None:
            session.add(TechnologyVersion(technology_id=technology.id, **values))
            changed = True
        else:
            changed |= _apply(row, values)
    session.flush()
    return changed


def _sync_documentation(
    session: Session, technology: Technology, item: CatalogTechnology
) -> bool:
    existing = {
        document.url: document
        for document in session.scalars(
            select(TechnologyDocumentation).where(
                TechnologyDocumentation.technology_id == technology.id
            )
        )
    }
    changed = False
    for document_item in item.documentation:
        values = document_item.model_dump()
        row = existing.get(document_item.url)
        if row is None:
            session.add(
                TechnologyDocumentation(technology_id=technology.id, **values)
            )
            changed = True
        elif _apply(row, values):
            row.updated_at = func.now()
            changed = True
    session.flush()
    return changed
