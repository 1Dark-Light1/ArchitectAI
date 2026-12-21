"""Knowledge Base: schema rules, seed import and read API."""

from __future__ import annotations

import json
import uuid

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

from backend.app.db.models import (
    Technology,
    TechnologyCategory,
    TechnologyRelation,
    TechnologyVersion,
)
from backend.app.db.session import session_scope
from backend.app.services.knowledge_import import (
    DEFAULT_CATALOG_PATH,
    Catalog,
    import_catalog,
    load_catalog,
)
from backend.scripts import import_knowledge_catalog as seed_script
from backend.tests.api_helpers import auth_headers, login_user, register_user


def _headers(client: TestClient) -> dict[str, str]:
    register_user(client)
    return auth_headers(login_user(client)["access_token"])


def _mini_catalog(**overrides) -> Catalog:
    data = {
        "catalog_version": "test.1",
        "categories": [{"name": "Backend"}, {"name": "Databases"}],
        "technologies": [
            {
                "slug": "alpha",
                "name": "Alpha",
                "category": "Backend",
                "technology_type": "Framework",
                "description": "A web framework for building services.",
                "aliases": ["alfa"],
                "versions": [{"version_number": "1.0", "is_recommended": True}],
            },
            {
                "slug": "beta-db",
                "name": "Beta DB",
                "category": "Databases",
                "technology_type": "Database",
                "description": "A relational database for transactions.",
                "development_complexity": "HIGH",
            },
        ],
        "relations": [
            {
                "source": "alpha",
                "target": "beta-db",
                "relation_type": "COMPATIBLE_WITH",
                "compatibility_level": "FULL",
            }
        ],
    }
    data.update(overrides)
    return Catalog.model_validate(data)


@pytest.fixture()
def mini() -> Catalog:
    catalog = _mini_catalog()
    with session_scope() as session:
        import_catalog(session, catalog)
    return catalog


# --- seed file -----------------------------------------------------------


def test_seed_catalog_file_is_valid_and_covers_required_categories() -> None:
    catalog = load_catalog(DEFAULT_CATALOG_PATH)
    assert {item.name for item in catalog.categories} == {
        "Programming Languages",
        "Frontend",
        "Backend",
        "Databases",
        "Mobile",
        "Cloud",
        "Infrastructure",
        "DevOps",
        "Testing",
        "AI/ML",
    }
    used = {item.category for item in catalog.technologies}
    assert used == {item.name for item in catalog.categories}
    by_slug = {item.slug: item for item in catalog.technologies}
    assert {"javascript", "java", "csharp", "python", "typescript"} <= set(by_slug)
    for technology in catalog.technologies:
        # A seeded record must be traceable to an official page.
        assert technology.source_url, technology.slug
        assert technology.documentation, technology.slug
        # Unreviewed content must not claim a review date.
        if technology.info_status != "VERIFIED":
            assert technology.last_verified_at is None, technology.slug
        for version in technology.versions:
            assert version.source_url and version.last_verified_at, technology.slug
    for relation in catalog.relations:
        # A relation may only cite evidence that is not just the source
        # technology's home page, which does not document the relation.
        assert relation.source_url != by_slug[relation.source].source_url, (
            relation.source,
            relation.target,
        )
    wrongly_required = {
        (r.source, r.target)
        for r in catalog.relations
        if r.relation_type == "REQUIRES" and r.source in {"pytorch", "tensorflow"}
    }
    assert wrongly_required == set()  # both libraries also have non-Python APIs


def test_catalog_validation_rejects_bad_references() -> None:
    with pytest.raises(ValidationError):
        _mini_catalog(
            relations=[
                {"source": "alpha", "target": "missing", "relation_type": "REQUIRES"}
            ]
        )
    with pytest.raises(ValidationError):
        _mini_catalog(categories=[{"name": "Backend"}])  # Databases unknown
    with pytest.raises(ValidationError):
        data = json.loads(DEFAULT_CATALOG_PATH.read_text(encoding="utf-8"))
        data["technologies"].append(dict(data["technologies"][0]))
        Catalog.model_validate(data)
    with pytest.raises(ValidationError, match="last_verified_at"):
        bad = _mini_catalog().model_dump(mode="json")
        bad["technologies"][0]["last_verified_at"] = "2026-12-18T00:00:00+00:00"
        Catalog.model_validate(bad)  # DRAFT record claiming a review date


# --- schema rules --------------------------------------------------------


def test_seed_import_is_idempotent_and_search_vector_is_generated() -> None:
    catalog = load_catalog(DEFAULT_CATALOG_PATH)
    with session_scope() as session:
        first = import_catalog(session, catalog)
    assert first.technologies_created == len(catalog.technologies)
    assert first.relations_created == len(catalog.relations)
    with session_scope() as session:
        before = {
            row.slug: row.updated_at for row in session.scalars(select(Technology))
        }
    with session_scope() as session:
        second = import_catalog(session, catalog)
        assert second.technologies_created == 0
        assert second.categories_created == 0
        assert second.relations_created == 0
        assert second.relations_updated == 0
        assert second.technologies_updated == 0
        assert second.technologies_unchanged == len(catalog.technologies)
        after = {
            row.slug: row.updated_at for row in session.scalars(select(Technology))
        }
        assert after == before  # an unchanged re-import leaves updated_at alone
        empty_vectors = session.scalar(
            select(Technology.id).where(Technology.search_vector.is_(None)).limit(1)
        )
        assert empty_vectors is None
        count = session.scalar(text("select count(*) from knowledge_base.technologies"))
        assert count == len(catalog.technologies)


@pytest.mark.parametrize("status", ["VERIFIED", "NEEDS_REVIEW", "DEPRECATED"])
def test_a_reviewer_edit_hands_the_record_to_manual_and_survives_import(
    mini: Catalog, status: str
) -> None:
    with session_scope() as session:
        alpha = session.scalar(select(Technology).where(Technology.slug == "alpha"))
        alpha.info_status = status
        alpha.description = "Human reviewed text."
    changed = _mini_catalog()
    changed.technologies[0].description = "Seed text changed."
    with session_scope() as session:
        summary = import_catalog(session, changed)
        assert summary.technologies_skipped_manual == ["alpha"]  # trigger flipped it
        alpha = session.scalar(select(Technology).where(Technology.slug == "alpha"))
        assert alpha.description == "Human reviewed text."
        assert alpha.info_status == status  # a seed refresh must not un-deprecate


@pytest.mark.parametrize("status", ["VERIFIED", "NEEDS_REVIEW", "DEPRECATED"])
def test_seed_declared_non_draft_records_are_not_resynchronized(status: str) -> None:
    data = _mini_catalog().model_dump(mode="json")
    data["technologies"][0]["info_status"] = status
    if status == "VERIFIED":
        data["technologies"][0]["last_verified_at"] = "2026-12-18T00:00:00+00:00"
    first = Catalog.model_validate(data)
    with session_scope() as session:
        import_catalog(session, first)
    data["technologies"][0]["description"] = "Seed text changed."
    with session_scope() as session:
        summary = import_catalog(session, Catalog.model_validate(data))
        assert summary.technologies_skipped_reviewed == ["alpha"]
        assert summary.technologies_skipped_manual == []
        alpha = session.scalar(select(Technology).where(Technology.slug == "alpha"))
        assert alpha.description == "A web framework for building services."
        assert alpha.managed_by == "SEED"


def test_import_updates_only_what_changed(mini: Catalog) -> None:
    with session_scope() as session:
        before = session.scalar(
            select(Technology.updated_at).where(Technology.slug == "beta-db")
        )
    changed = _mini_catalog()
    changed.technologies[0].description = "A reworded framework description."
    changed.technologies[0].performance_info = {"throughput": "see docs"}
    changed.relations[0].compatibility_level = "PARTIAL"
    changed.relations[0].description = "Needs a driver."
    with session_scope() as session:
        summary = import_catalog(session, changed)
        assert summary.technologies_updated == 1
        assert summary.technologies_unchanged == 1
        assert summary.relations_updated == 1
        alpha = session.scalar(select(Technology).where(Technology.slug == "alpha"))
        assert alpha.description == "A reworded framework description."
        assert alpha.performance_info == {"throughput": "see docs"}
        relation = session.scalar(select(TechnologyRelation))
        assert (relation.compatibility_level, relation.description) == (
            "PARTIAL",
            "Needs a driver.",
        )
        assert (
            session.scalar(
                select(Technology.updated_at).where(Technology.slug == "beta-db")
            )
            == before
        )


def test_import_synchronizes_seed_relations_even_when_an_endpoint_was_reviewed(
    mini: Catalog,
) -> None:
    with session_scope() as session:
        beta = session.scalar(select(Technology).where(Technology.slug == "beta-db"))
        beta.info_status = "VERIFIED"
        beta.description = "Reviewed text."
    changed = _mini_catalog()
    changed.relations[0].compatibility_level = "LIMITED"
    changed.technologies[1].description = "Seed text."
    with session_scope() as session:
        summary = import_catalog(session, changed)
        assert summary.relations_updated == 1  # the relation row is SEED-managed
        assert session.scalar(select(TechnologyRelation)).compatibility_level == "LIMITED"
        beta = session.scalar(select(Technology).where(Technology.slug == "beta-db"))
        assert beta.description == "Reviewed text."  # the reviewed record is not


def test_importer_creates_seed_rows_and_database_default_is_manual(mini: Catalog) -> None:
    with session_scope() as session:
        assert set(session.scalars(select(Technology.managed_by))) == {"SEED"}
        assert set(session.scalars(select(TechnologyRelation.managed_by))) == {"SEED"}
        category_id = session.scalar(
            select(TechnologyCategory.id).where(TechnologyCategory.name == "Backend")
        )
        session.add(
            Technology(
                category_id=category_id,
                name="Handmade",
                slug="handmade",
                description="Created outside the importer.",
                technology_type="Tool",
            )
        )
        session.flush()
        stored = session.scalar(
            select(Technology.managed_by).where(Technology.slug == "handmade")
        )
        assert stored == "MANUAL"


@pytest.mark.parametrize("model", [Technology, TechnologyRelation])
def test_managed_by_only_accepts_seed_or_manual(mini: Catalog, model) -> None:
    with pytest.raises(IntegrityError):
        with session_scope() as session:
            row = session.scalar(select(model))
            row.managed_by = "IMPORTER"


def test_import_never_touches_manually_managed_technologies(mini: Catalog) -> None:
    with session_scope() as session:
        alpha = session.scalar(select(Technology).where(Technology.slug == "alpha"))
        alpha.managed_by = "MANUAL"
        alpha.description = "Edited by hand."
    changed = _mini_catalog()
    changed.technologies[0].description = "Seed text."
    changed.technologies[0].versions[0].version_number = "2.0"
    with session_scope() as session:
        summary = import_catalog(session, changed)
        assert summary.technologies_skipped_manual == ["alpha"]
        assert summary.technologies_updated == 0
        alpha = session.scalar(select(Technology).where(Technology.slug == "alpha"))
        assert alpha.description == "Edited by hand."
        assert alpha.info_status == "DRAFT"  # DRAFT alone does not hand it back
        versions = list(
            session.scalars(
                select(TechnologyVersion.version_number).where(
                    TechnologyVersion.technology_id == alpha.id
                )
            )
        )
        assert versions == ["1.0"]


def test_import_synchronizes_only_seed_managed_relations(mini: Catalog) -> None:
    with session_scope() as session:
        relation = session.scalar(select(TechnologyRelation))
        relation.managed_by = "MANUAL"
        relation.description = "Hand written."
    changed = _mini_catalog()
    changed.relations[0].description = "Seed text."
    with session_scope() as session:
        summary = import_catalog(session, changed)
        assert summary.relations_skipped_manual == 1
        assert summary.relations_updated == 0
        assert session.scalar(select(TechnologyRelation)).description == "Hand written."


def test_import_never_deletes_and_only_reports_rows_missing_from_the_seed(
    mini: Catalog,
) -> None:
    with session_scope() as session:
        category_id = session.scalar(
            select(TechnologyCategory.id).where(TechnologyCategory.name == "Backend")
        )
        session.add(
            Technology(
                category_id=category_id,
                name="Handmade",
                slug="handmade",
                description="Created outside the importer.",
                technology_type="Tool",
            )
        )
    data = _mini_catalog().model_dump(mode="json")
    data["technologies"] = data["technologies"][:1]  # beta-db leaves the seed
    data["relations"] = []
    smaller = Catalog.model_validate(data)
    with session_scope() as session:
        summary = import_catalog(session, smaller)
        assert summary.seed_technologies_not_in_catalog == ["beta-db"]
        assert summary.seed_relations_not_in_catalog == [
            "alpha -> beta-db (COMPATIBLE_WITH)"
        ]
        assert "handmade" not in summary.seed_technologies_not_in_catalog
        slugs = set(session.scalars(select(Technology.slug)))
        assert slugs == {"alpha", "beta-db", "handmade"}
        assert all(session.scalars(select(Technology.is_active)))
        assert session.scalar(select(TechnologyRelation)) is not None


# --- characteristic fields (performance / scalability / hardware) --------


def test_characteristic_fields_are_stored_and_read_through_the_api(
    client: TestClient, mini: Catalog
) -> None:
    # Neutral placeholder values: this checks storage, not real characteristics.
    changed = _mini_catalog()
    changed.technologies[0].performance_info = {"note": "perf placeholder"}
    changed.technologies[0].scalability_info = {"note": "scale placeholder"}
    changed.technologies[0].hardware_requirements = {"note": "hardware placeholder"}
    with session_scope() as session:
        assert import_catalog(session, changed).technologies_updated == 1
    headers = _headers(client)
    alpha = client.get("/api/v1/knowledge/technologies/alpha", headers=headers).json()
    assert alpha["performance_info"] == {"note": "perf placeholder"}
    assert alpha["scalability_info"] == {"note": "scale placeholder"}
    assert alpha["hardware_requirements"] == {"note": "hardware placeholder"}
    beta = client.get("/api/v1/knowledge/technologies/beta-db", headers=headers).json()
    assert beta["performance_info"] == beta["scalability_info"] == {}
    assert beta["hardware_requirements"] == {}


@pytest.mark.parametrize(
    "column", ["performance_info", "scalability_info", "hardware_requirements"]
)
def test_characteristic_fields_must_be_json_objects(mini: Catalog, column: str) -> None:
    with pytest.raises(IntegrityError):
        with session_scope() as session:
            alpha = session.scalar(select(Technology).where(Technology.slug == "alpha"))
            setattr(alpha, column, ["not", "an", "object"])
    bad = _mini_catalog().model_dump(mode="json")
    bad["technologies"][0][column] = ["not", "an", "object"]
    with pytest.raises(ValidationError):
        Catalog.model_validate(bad)


def test_seed_does_not_invent_characteristics() -> None:
    catalog = load_catalog(DEFAULT_CATALOG_PATH)
    for technology in catalog.technologies:
        assert technology.performance_info == {}, technology.slug
        assert technology.scalability_info == {}, technology.slug
        assert technology.hardware_requirements == {}, technology.slug
        assert technology.info_status == "DRAFT", technology.slug


# --- one category per technology is enough for now ------------------------


def test_cross_category_technologies_are_found_by_search(client: TestClient) -> None:
    with session_scope() as session:
        import_catalog(session, load_catalog(DEFAULT_CATALOG_PATH))
    headers = _headers(client)

    def slugs(query: str) -> list[str]:
        response = client.get(f"/api/v1/knowledge/technologies?q={query}", headers=headers)
        assert response.status_code == 200, response.text
        return [item["slug"] for item in response.json()["items"]]

    assert "kotlin" in slugs("android")  # filed under Programming Languages
    assert "swift" in slugs("ios")
    kotlin = client.get("/api/v1/knowledge/technologies/kotlin", headers=headers).json()
    assert kotlin["category_name"] == "Programming Languages"


def test_case_insensitive_unique_name_per_category(mini: Catalog) -> None:
    with pytest.raises(IntegrityError):
        with session_scope() as session:
            category = session.scalar(
                select(TechnologyCategory).where(TechnologyCategory.name == "Backend")
            )
            session.add(
                Technology(
                    category_id=category.id,
                    name="ALPHA",
                    slug="alpha-duplicate",
                    description="Duplicate name, different slug.",
                    technology_type="Framework",
                )
            )


@pytest.mark.parametrize(
    "column,value",
    [("info_status", "UNKNOWN"), ("source_url", "   "), ("development_complexity", "EXTREME")],
)
def test_technology_check_constraints(mini: Catalog, column: str, value: str) -> None:
    with pytest.raises(IntegrityError):
        with session_scope() as session:
            alpha = session.scalar(select(Technology).where(Technology.slug == "alpha"))
            setattr(alpha, column, value)


def test_aliases_must_be_a_json_array(mini: Catalog) -> None:
    with pytest.raises(IntegrityError):
        with session_scope() as session:
            alpha = session.scalar(select(Technology).where(Technology.slug == "alpha"))
            alpha.aliases = {"not": "an array"}


def test_only_one_recommended_version_and_no_self_relation(mini: Catalog) -> None:
    with pytest.raises(IntegrityError):
        with session_scope() as session:
            alpha = session.scalar(select(Technology).where(Technology.slug == "alpha"))
            session.add(
                TechnologyVersion(
                    technology_id=alpha.id, version_number="2.0", is_recommended=True
                )
            )
    with pytest.raises(IntegrityError):
        with session_scope() as session:
            alpha = session.scalar(select(Technology).where(Technology.slug == "alpha"))
            session.add(
                TechnologyRelation(
                    source_technology_id=alpha.id,
                    target_technology_id=alpha.id,
                    relation_type="REQUIRES",
                )
            )


def test_deleting_technology_cascades_to_children(mini: Catalog) -> None:
    with session_scope() as session:
        session.execute(
            text("delete from knowledge_base.technologies where slug = 'alpha'")
        )
        assert session.scalar(text("select count(*) from knowledge_base.technology_versions")) == 0
        assert session.scalar(text("select count(*) from knowledge_base.technology_relations")) == 0


# --- read API ------------------------------------------------------------


def test_knowledge_endpoints_require_authentication(client: TestClient) -> None:
    for path in (
        "/api/v1/knowledge/categories",
        "/api/v1/knowledge/technologies",
        "/api/v1/knowledge/technologies/alpha",
        "/api/v1/knowledge/technology-types",
    ):
        assert client.get(path).status_code == 401, path


def test_categories_report_active_technology_counts(client: TestClient, mini: Catalog) -> None:
    response = client.get("/api/v1/knowledge/categories", headers=_headers(client))
    assert response.status_code == 200
    counts = {item["name"]: item["technology_count"] for item in response.json()["items"]}
    assert counts == {"Backend": 1, "Databases": 1}


def test_list_search_filter_and_pagination(client: TestClient, mini: Catalog) -> None:
    headers = _headers(client)

    everything = client.get("/api/v1/knowledge/technologies", headers=headers).json()
    assert everything["total"] == 2
    assert [item["slug"] for item in everything["items"]] == ["alpha", "beta-db"]

    page = client.get(
        "/api/v1/knowledge/technologies?limit=1&offset=1", headers=headers
    ).json()
    assert page["total"] == 2
    assert [item["slug"] for item in page["items"]] == ["beta-db"]

    def slugs(query: str) -> list[str]:
        response = client.get(f"/api/v1/knowledge/technologies?{query}", headers=headers)
        assert response.status_code == 200, response.text
        return [item["slug"] for item in response.json()["items"]]

    assert slugs("q=relational transactions") == ["beta-db"]  # full-text on description
    assert slugs("q=alfa") == ["alpha"]  # alias
    assert slugs("q=bet") == ["beta-db"]  # partial name
    assert slugs("q=nonexistentterm") == []
    assert slugs("development_complexity=HIGH") == ["beta-db"]
    assert slugs("technology_type=database") == ["beta-db"]  # case-insensitive
    assert slugs("info_status=VERIFIED") == []
    assert slugs("q=%25") == []  # LIKE wildcard is escaped, not a match-all


def test_list_filter_by_category_and_validation_errors(client: TestClient, mini: Catalog) -> None:
    headers = _headers(client)
    with session_scope() as session:
        backend_id = session.scalar(
            select(TechnologyCategory.id).where(TechnologyCategory.name == "Backend")
        )
    response = client.get(
        f"/api/v1/knowledge/technologies?category_id={backend_id}", headers=headers
    )
    assert [item["slug"] for item in response.json()["items"]] == ["alpha"]

    for bad in (
        "limit=0",
        "limit=101",
        "offset=-1",
        "development_complexity=EXTREME",
        "info_status=NOPE",
        "category_id=not-a-uuid",
        "q=",
    ):
        status = client.get(f"/api/v1/knowledge/technologies?{bad}", headers=headers).status_code
        assert status == 422, bad


def test_detail_includes_versions_docs_and_relations_in_both_directions(
    client: TestClient, mini: Catalog
) -> None:
    headers = _headers(client)
    alpha = client.get("/api/v1/knowledge/technologies/alpha", headers=headers).json()
    assert alpha["category_name"] == "Backend"
    assert alpha["versions"][0]["version_number"] == "1.0"
    assert alpha["versions"][0]["is_recommended"] is True
    assert alpha["relations"] == [
        {
            "direction": "outgoing",
            "relation_type": "COMPATIBLE_WITH",
            "compatibility_level": "FULL",
            "description": None,
            "source_url": None,
            "constraints": {},
            "technology": {"slug": "beta-db", "name": "Beta DB"},
        }
    ]
    beta = client.get("/api/v1/knowledge/technologies/beta-db", headers=headers).json()
    assert beta["relations"][0]["direction"] == "incoming"
    assert beta["relations"][0]["technology"]["slug"] == "alpha"


def test_unknown_technology_is_404_and_inactive_is_hidden(client: TestClient, mini: Catalog) -> None:
    headers = _headers(client)
    missing = client.get(f"/api/v1/knowledge/technologies/{uuid.uuid4()}", headers=headers)
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"

    with session_scope() as session:
        session.scalar(select(Technology).where(Technology.slug == "alpha")).is_active = False
    assert client.get("/api/v1/knowledge/technologies/alpha", headers=headers).status_code == 404
    listing = client.get("/api/v1/knowledge/technologies", headers=headers).json()
    assert [item["slug"] for item in listing["items"]] == ["beta-db"]
    categories = client.get("/api/v1/knowledge/categories", headers=headers).json()["items"]
    assert {item["name"]: item["technology_count"] for item in categories}["Backend"] == 0


def test_regular_users_cannot_modify_the_catalog(client: TestClient, mini: Catalog) -> None:
    headers = _headers(client)
    body = {"name": "x"}
    assert client.post("/api/v1/knowledge/technologies", json=body, headers=headers).status_code == 405
    assert client.patch("/api/v1/knowledge/technologies/alpha", json=body, headers=headers).status_code == 405
    assert client.delete("/api/v1/knowledge/technologies/alpha", headers=headers).status_code == 405
    with session_scope() as session:
        assert session.scalar(select(Technology).where(Technology.slug == "alpha")) is not None


# --- seed script safety --------------------------------------------------


class _NoConnectionAllowed(AssertionError):
    pass


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://u:p@127.0.0.1:5432/architectai_bd",  # working DB
        "postgresql+psycopg://u:p@127.0.0.1:5432/some_other_db",
        "postgresql+psycopg://u:p@db.example.com:5432/architectai_test",  # remote
    ],
)
def test_seed_script_refuses_unsafe_targets_without_connecting(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    def forbidden(*args, **kwargs):
        raise _NoConnectionAllowed("an engine was created for an unsafe target")

    monkeypatch.setattr(seed_script, "create_engine", forbidden)
    with pytest.raises(seed_script.UnsafeSeedTarget):
        seed_script.run_import(make_url(url))


def test_seed_script_imports_into_the_test_database_and_is_repeatable() -> None:
    from backend.app.db.session import get_engine

    url = get_engine().url
    first = seed_script.run_import(url)
    second = seed_script.run_import(url)
    catalog = load_catalog(DEFAULT_CATALOG_PATH)
    assert first["database"] == "architectai_test"
    assert first["technologies_created"] == len(catalog.technologies)
    assert second["technologies_created"] == 0
    assert second["technologies_updated"] == 0
    assert second["technologies_unchanged"] == len(catalog.technologies)


# --- ownership triggers (migration 0009) ----------------------------------


def _owner(slug: str) -> str:
    with session_scope() as session:
        return session.scalar(
            select(Technology.managed_by).where(Technology.slug == slug)
        )


def test_manual_edit_of_a_seed_technology_hands_it_to_manual(mini: Catalog) -> None:
    assert _owner("alpha") == "SEED"
    with session_scope() as session:
        alpha = session.scalar(select(Technology).where(Technology.slug == "alpha"))
        alpha.description = "Edited by a person."
        session.flush()
        # The trigger changed the column; the ORM object reflects it without a reload.
        assert alpha.managed_by == "MANUAL"
    assert _owner("alpha") == "MANUAL"


def test_touching_updated_at_or_rewriting_the_same_values_keeps_seed(
    mini: Catalog,
) -> None:
    with session_scope() as session:
        session.execute(
            text("update knowledge_base.technologies set updated_at = now() where slug = 'alpha'")
        )
        session.execute(
            text("update knowledge_base.technologies set name = name where slug = 'alpha'")
        )
    assert _owner("alpha") == "SEED"


def test_rows_created_outside_the_importer_cannot_claim_seed(mini: Catalog) -> None:
    with session_scope() as session:
        category_id = session.scalar(
            select(TechnologyCategory.id).where(TechnologyCategory.name == "Backend")
        )
        session.add(
            Technology(
                category_id=category_id,
                name="Claims seed",
                slug="claims-seed",
                description="Inserted by hand with managed_by=SEED.",
                technology_type="Tool",
                managed_by="SEED",
            )
        )
    assert _owner("claims-seed") == "MANUAL"
    with session_scope() as session:
        alpha_id, beta_id = (
            session.scalar(select(Technology.id).where(Technology.slug == slug))
            for slug in ("alpha", "beta-db")
        )
        session.add(
            TechnologyRelation(
                source_technology_id=beta_id,
                target_technology_id=alpha_id,
                relation_type="ALTERNATIVE_TO",
                managed_by="SEED",
            )
        )
    with session_scope() as session:
        row = session.scalar(
            select(TechnologyRelation).where(
                TechnologyRelation.relation_type == "ALTERNATIVE_TO"
            )
        )
        assert row.managed_by == "MANUAL"


def test_explicit_hand_over_manual_to_seed_is_allowed(mini: Catalog) -> None:
    with session_scope() as session:
        alpha = session.scalar(select(Technology).where(Technology.slug == "alpha"))
        alpha.description = "Edited by a person."
    assert _owner("alpha") == "MANUAL"
    with session_scope() as session:
        session.execute(
            text("update knowledge_base.technologies set managed_by = 'SEED' where slug = 'alpha'")
        )
    assert _owner("alpha") == "SEED"  # the deliberate way to give a row to the seed


def test_manual_edit_of_a_seed_relation_hands_it_to_manual(mini: Catalog) -> None:
    with session_scope() as session:
        relation = session.scalar(select(TechnologyRelation))
        relation.description = "Edited by a person."
        session.flush()
        assert relation.managed_by == "MANUAL"
    changed = _mini_catalog()
    changed.relations[0].description = "Seed text."
    with session_scope() as session:
        summary = import_catalog(session, changed)
        assert summary.relations_skipped_manual == 1
        assert session.scalar(select(TechnologyRelation)).description == "Edited by a person."


_CHILD_EDITS = {
    "version insert": "insert into knowledge_base.technology_versions (technology_id, version_number) select id, '9.9' from knowledge_base.technologies where slug = 'alpha'",
    "version update": "update knowledge_base.technology_versions set release_date = date '2026-01-01' where version_number = '1.0'",
    "version delete": "delete from knowledge_base.technology_versions where version_number = '1.0'",
    "document insert": "insert into knowledge_base.technology_documentation (technology_id, document_type, title, url) select id, 'GUIDE', 'Mine', 'https://x.example/guide' from knowledge_base.technologies where slug = 'alpha'",
    "document update": "update knowledge_base.technology_documentation set title = 'Human title'",
    "document delete": "delete from knowledge_base.technology_documentation",
}


@pytest.fixture()
def mini_with_docs() -> Catalog:
    data = _mini_catalog().model_dump(mode="json")
    data["technologies"][0]["documentation"] = [
        {
            "document_type": "OFFICIAL_DOCUMENTATION",
            "title": "Seed title",
            "url": "https://a.example/docs",
        }
    ]
    catalog = Catalog.model_validate(data)
    with session_scope() as session:
        import_catalog(session, catalog)
    return catalog


@pytest.mark.parametrize("edit", sorted(_CHILD_EDITS))
def test_manual_version_or_document_changes_hand_the_technology_to_manual(
    mini_with_docs: Catalog, edit: str
) -> None:
    assert _owner("alpha") == "SEED"
    with session_scope() as session:
        session.execute(text(_CHILD_EDITS[edit]))
    assert _owner("alpha") == "MANUAL"
    assert _owner("beta-db") == "SEED"  # unrelated technologies are untouched


def test_import_never_overwrites_manual_versions_or_documents(
    mini_with_docs: Catalog,
) -> None:
    with session_scope() as session:
        alpha_id = session.scalar(select(Technology.id).where(Technology.slug == "alpha"))
        # A person promotes their own version and retitles the seed document.
        session.execute(text("update knowledge_base.technology_versions set is_recommended = false"))
        session.add(
            TechnologyVersion(technology_id=alpha_id, version_number="9.9", is_recommended=True)
        )
        session.execute(
            text("update knowledge_base.technology_documentation set title = 'Human title'")
        )
    changed = _mini_catalog().model_dump(mode="json")
    changed["technologies"][0]["documentation"] = [
        {"document_type": "OFFICIAL_DOCUMENTATION", "title": "Seed title again", "url": "https://a.example/docs"}
    ]
    with session_scope() as session:
        summary = import_catalog(session, Catalog.model_validate(changed))
        assert summary.technologies_skipped_manual == ["alpha"]
        versions = {
            v.version_number: v.is_recommended
            for v in session.scalars(select(TechnologyVersion))
        }
        assert versions == {"1.0": False, "9.9": True}  # no demotion, nothing deleted
        title = session.scalar(text("select title from knowledge_base.technology_documentation"))
        assert title == "Human title"


def test_importer_writes_do_not_trip_the_guard_and_the_bypass_does_not_leak(
    mini: Catalog,
) -> None:
    changed = _mini_catalog()
    changed.technologies[0].description = "Seed text changed."
    changed.technologies[0].versions[0].source_url = "https://a.example/release"
    with session_scope() as session:
        assert import_catalog(session, changed).technologies_updated == 1
        # Same transaction, after the import: a person's edit must still be caught.
        beta = session.scalar(select(Technology).where(Technology.slug == "beta-db"))
        beta.description = "Edited right after the import."
    assert _owner("alpha") == "SEED"  # the importer's own update kept ownership
    assert _owner("beta-db") == "MANUAL"


def test_pending_manual_edit_is_flushed_before_the_import_bypass_opens(
    mini: Catalog,
) -> None:
    changed = _mini_catalog()
    changed.technologies[1].description = "Seed text changed."
    with session_scope() as session:
        beta = session.scalar(select(Technology).where(Technology.slug == "beta-db"))
        beta.description = "Unflushed human edit."  # not flushed yet
        summary = import_catalog(session, changed)
        assert summary.technologies_skipped_manual == ["beta-db"]
        assert beta.description == "Unflushed human edit."
    assert _owner("beta-db") == "MANUAL"


# --- contradictory relations ------------------------------------------------


def _add_manual_relation(source: str, target: str, relation_type: str) -> None:
    with session_scope() as session:
        ids = {
            slug: session.scalar(select(Technology.id).where(Technology.slug == slug))
            for slug in (source, target)
        }
        session.add(
            TechnologyRelation(
                source_technology_id=ids[source],
                target_technology_id=ids[target],
                relation_type=relation_type,
                compatibility_level="NONE",
            )
        )


@pytest.mark.parametrize("source,target", [("alpha", "beta-db"), ("beta-db", "alpha")])
def test_import_warns_about_contradictory_relations_and_changes_nothing(
    mini: Catalog, source: str, target: str
) -> None:
    _add_manual_relation(source, target, "INCOMPATIBLE_WITH")
    with session_scope() as session:
        summary = import_catalog(session, _mini_catalog())
        assert len(summary.relation_conflicts) == 1
        message = summary.relation_conflicts[0]
        assert "COMPATIBLE_WITH alpha -> beta-db (SEED)" in message
        assert f"INCOMPATIBLE_WITH {source} -> {target} (MANUAL)" in message
        assert "neither relation was changed" in message
        relations = {
            (r.relation_type, r.managed_by) for r in session.scalars(select(TechnologyRelation))
        }
        assert relations == {("COMPATIBLE_WITH", "SEED"), ("INCOMPATIBLE_WITH", "MANUAL")}
    # The warning repeats on every run until a person resolves it.
    with session_scope() as session:
        assert len(import_catalog(session, _mini_catalog()).relation_conflicts) == 1


def test_no_conflict_warning_without_a_contradiction(mini: Catalog) -> None:
    _add_manual_relation("alpha", "beta-db", "ALTERNATIVE_TO")
    with session_scope() as session:
        assert import_catalog(session, _mini_catalog()).relation_conflicts == []


def test_seed_catalog_itself_must_not_contradict_itself() -> None:
    data = _mini_catalog().model_dump(mode="json")
    data["relations"].append(
        {"source": "beta-db", "target": "alpha", "relation_type": "INCOMPATIBLE_WITH"}
    )
    with pytest.raises(ValidationError, match="both COMPATIBLE_WITH and INCOMPATIBLE_WITH"):
        Catalog.model_validate(data)
    assert load_catalog(DEFAULT_CATALOG_PATH).relations  # the shipped seed is clean


def test_seed_script_result_exposes_conflict_warnings() -> None:
    from backend.app.db.session import get_engine

    result = seed_script.run_import(get_engine().url)
    assert result["relation_conflicts"] == []


# --- bypass isolation and failure paths -------------------------------------


def _catalog_with_extra_seed_row() -> Catalog:
    data = _mini_catalog().model_dump(mode="json")
    data["technologies"].append(
        {
            "slug": "gamma",
            "name": "Gamma",
            "category": "Backend",
            "technology_type": "Tool",
            "description": "Will leave the catalog.",
        }
    )
    return Catalog.model_validate(data)


def test_bypass_is_private_to_the_importing_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from backend.app.db.session import get_engine
    from backend.app.services import knowledge_import

    with session_scope() as session:
        import_catalog(session, _catalog_with_extra_seed_row())  # gamma is SEED
    other = create_engine(get_engine().url)
    seen: dict[str, object] = {}
    original = knowledge_import._relation_conflicts

    def edit_from_another_connection(session):
        # Runs while the importer's bypass is open on its own connection.
        with Session(other) as b:
            seen["other"] = b.execute(
                text("select current_setting('knowledge_base.seed_import', true)")
            ).scalar()
            b.execute(
                text(
                    "update knowledge_base.technologies "
                    "set description = 'human' where slug = 'gamma'"
                )
            )
            b.commit()
        seen["importer"] = session.execute(
            text("select current_setting('knowledge_base.seed_import', true)")
        ).scalar()
        return original(session)

    monkeypatch.setattr(knowledge_import, "_relation_conflicts", edit_from_another_connection)
    try:
        with session_scope() as session:
            import_catalog(session, _mini_catalog())
    finally:
        other.dispose()
    assert seen["importer"] == "on"
    assert not seen["other"]  # the other connection never sees the bypass
    assert _owner("gamma") == "MANUAL"  # so its edit was caught by the trigger


def test_bypass_does_not_survive_the_transaction_on_a_reused_connection() -> None:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from backend.app.db.session import get_engine

    engine = create_engine(get_engine().url, pool_size=1, max_overflow=0)
    try:
        with Session(engine) as session:
            import_catalog(session, _catalog_with_extra_seed_row())
            session.commit()
        with Session(engine) as session:  # same pooled connection
            assert not session.execute(
                text("select current_setting('knowledge_base.seed_import', true)")
            ).scalar()
            session.execute(
                text(
                    "update knowledge_base.technologies "
                    "set description = 'human' where slug = 'gamma'"
                )
            )
            session.commit()
    finally:
        engine.dispose()
    assert _owner("gamma") == "MANUAL"


def test_bypass_is_closed_when_the_import_fails_but_the_session_survives(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend.app.services import knowledge_import

    with session_scope() as session:
        import_catalog(session, _catalog_with_extra_seed_row())

    def boom(session):
        raise RuntimeError("import failed halfway")

    monkeypatch.setattr(knowledge_import, "_relation_conflicts", boom)
    with session_scope() as session:
        with pytest.raises(RuntimeError, match="halfway"):
            import_catalog(session, _mini_catalog())
        # The caller keeps using the same transaction: its edit must be caught.
        gamma = session.scalar(select(Technology).where(Technology.slug == "gamma"))
        gamma.description = "Edited after the failed import."
    assert _owner("gamma") == "MANUAL"


def test_a_database_error_during_import_is_not_masked() -> None:
    with session_scope() as session:
        category = TechnologyCategory(name="Backend")
        session.add(category)
        session.flush()
        session.add(
            Technology(
                category_id=category.id,
                name="Alpha",  # same name as the catalog's alpha, other slug
                slug="handmade",
                description="Created outside the importer.",
                technology_type="Tool",
            )
        )
    with pytest.raises(IntegrityError):  # not PendingRollbackError
        with session_scope() as session:
            import_catalog(session, _mini_catalog())


# --- search noise (L1) and inactive relations (L2) ---------------------------


@pytest.mark.parametrize("noise", ["[", '"', "[]", "]", "{", "\\", "%", "_", ","])
def test_search_punctuation_does_not_match_every_record(
    client: TestClient, mini: Catalog, noise: str
) -> None:
    # alpha has the alias "alfa", so its stored JSON text contains "[", '"' and ",".
    response = client.get(
        "/api/v1/knowledge/technologies", params={"q": noise}, headers=_headers(client)
    )
    assert response.status_code == 200, response.text
    assert response.json()["items"] == []


def test_alias_search_matches_the_alias_itself_case_insensitively(
    client: TestClient, mini: Catalog
) -> None:
    headers = _headers(client)

    def slugs(query: str) -> list[str]:
        response = client.get(
            "/api/v1/knowledge/technologies", params={"q": query}, headers=headers
        )
        assert response.status_code == 200, response.text
        return [item["slug"] for item in response.json()["items"]]

    assert slugs("alfa") == ["alpha"]
    assert slugs("ALF") == ["alpha"]  # partial and case-insensitive
    assert slugs("lfa") == ["alpha"]
    assert slugs("zzz") == []


def test_detail_hides_relations_to_deactivated_technologies(
    client: TestClient, mini: Catalog
) -> None:
    headers = _headers(client)
    with session_scope() as session:
        session.scalar(select(Technology).where(Technology.slug == "beta-db")).is_active = False
    alpha = client.get("/api/v1/knowledge/technologies/alpha", headers=headers).json()
    assert alpha["relations"] == []  # the outgoing relation to beta-db is not exposed
    # The row itself is kept, so reactivating the technology brings it back.
    with session_scope() as session:
        assert session.scalar(select(TechnologyRelation)) is not None
        session.scalar(select(Technology).where(Technology.slug == "beta-db")).is_active = True
    alpha = client.get("/api/v1/knowledge/technologies/alpha", headers=headers).json()
    assert [item["technology"]["slug"] for item in alpha["relations"]] == ["beta-db"]


def test_detail_hides_incoming_relations_from_deactivated_technologies(
    client: TestClient, mini: Catalog
) -> None:
    headers = _headers(client)
    with session_scope() as session:
        session.scalar(select(Technology).where(Technology.slug == "alpha")).is_active = False
    beta = client.get("/api/v1/knowledge/technologies/beta-db", headers=headers).json()
    assert beta["relations"] == []


def test_seed_script_primary_target_needs_primary_opt_in(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    def forbidden(*args, **kwargs):
        raise _NoConnectionAllowed("an engine was created without the primary opt-in")

    monkeypatch.setattr(seed_script, "create_engine", forbidden)
    url = make_url("postgresql+psycopg://u:p@127.0.0.1:5432/architectai_bd")
    monkeypatch.delenv("ALLOW_PRIMARY_MIGRATION", raising=False)
    with pytest.raises(seed_script.UnsafeSeedTarget, match="ALLOW_PRIMARY_MIGRATION"):
        seed_script.run_import(url)
    backup = tmp_path / "bd.dump"
    backup.write_bytes(b"PGDMP-backup")
    monkeypatch.setenv("ALLOW_PRIMARY_MIGRATION", "1")
    monkeypatch.setenv("MIGRATION_DB_NAME", "architectai_bd")
    monkeypatch.setenv("PRIMARY_BACKUP_PATH", str(backup))
    seed_script.assert_seed_target(url)  # opt-in satisfied: target accepted
    with pytest.raises(seed_script.UnsafeSeedTarget, match="non-local"):
        seed_script.assert_seed_target(
            make_url("postgresql+psycopg://u:p@db.example.com:5432/architectai_bd")
        )


def test_seed_script_primary_role_requires_primary_database_url(
    monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    monkeypatch.setattr(seed_script, "load_dotenv", lambda *args, **kwargs: None)
    for url in ("", "postgresql+psycopg://u:p@127.0.0.1:5432/architectai_test"):
        monkeypatch.setenv("DATABASE_URL", url)
        assert seed_script.main(["--role", "primary"]) == 2
        assert "architectai_bd" in capsys.readouterr().err
