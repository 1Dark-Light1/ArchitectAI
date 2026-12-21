"""Stage 2 Knowledge Base retrieval, algorithm v1 (kb-retrieval-1): kept reproducible."""

from __future__ import annotations

import pytest

from backend import workflow_knowledge as wk
from backend.app.db.session import session_scope
from backend.app.services.knowledge_import import (
    DEFAULT_CATALOG_PATH,
    Catalog,
    import_catalog,
    load_catalog,
)
from backend.app.services.knowledge_retrieval import retrieve
from backend.workflow_models import ProjectAnalysisOutput, Requirement

DESCRIPTION = (
    "I want to create a web application for students where users can create events, "
    "register for events, communicate with organizers, receive notifications and "
    "manage their personal calendars."
)


def _analysis(**overrides) -> ProjectAnalysisOutput:
    data = {
        "project_overview": "A web platform for student events.",
        "project_type": "Web application",
        "purpose": "Help students organise and attend events.",
        "main_features": ["Event creation", "Event registration", "Notifications"],
        "functional_requirements": [
            Requirement(description="Users can create events"),
            Requirement(description="Users can register for events"),
        ],
        "complexity_assessment": "Medium",
    }
    data.update(overrides)
    return ProjectAnalysisOutput(**data)


@pytest.fixture()
def seeded() -> None:
    with session_scope() as session:
        import_catalog(session, load_catalog(DEFAULT_CATALOG_PATH))


def _run(mode, analysis=None, description=DESCRIPTION, params=None):
    with session_scope() as session:
        # this file pins algorithm v1; v2 is covered by test_knowledge_retrieval_v2.py
        return retrieve(
            session, mode, analysis or _analysis(), description, params,
            algorithm="kb-retrieval-1",
        )


# --- pure logic ----------------------------------------------------------


def test_query_terms_are_deterministic_and_meaningful() -> None:
    params = wk.RetrievalParams()
    a = wk.derive_query_terms(_analysis(), DESCRIPTION, params)
    assert a == wk.derive_query_terms(_analysis(), DESCRIPTION, params)
    assert "events" in a and "the" not in a and "for" not in a
    assert len(a) == len(set(a))


def test_tsquery_string_is_injection_safe() -> None:
    assert wk.to_tsquery_string(["c#", "node.js", "a|b&c!", "ok"]) == "nodejs | abc"


def test_category_rules_and_default() -> None:
    cats, matched = wk.required_categories(["web", "events"])
    assert matched and cats[:3] == ["Frontend", "Backend", "Databases"]
    cats, matched = wk.required_categories(["zzz"])
    assert not matched and cats == ["Frontend", "Backend", "Databases"]
    cats, _ = wk.required_categories(["mobile", "ai"])
    assert "Mobile" in cats and "AI/ML" in cats


def test_exact_match_is_whole_word_and_case_insensitive() -> None:
    assert wk.exact_match(["PostgreSQL", "postgres"], "we use postgres daily")
    assert not wk.exact_match(["go"], "mongodb and django")
    assert wk.exact_match(["react native"], "a react native app")


def test_symmetric_relations_are_deduplicated() -> None:
    relations = [
        wk.KbRelation(source="b", target="a", relation_type="ALTERNATIVE_TO"),
        wk.KbRelation(source="a", target="b", relation_type="ALTERNATIVE_TO"),
        wk.KbRelation(source="a", target="b", relation_type="REQUIRES"),
        wk.KbRelation(source="b", target="a", relation_type="REQUIRES"),
    ]
    ordered = wk.order_relations(relations)
    assert len(ordered) == 3  # one ALTERNATIVE_TO, two directed REQUIRES


# --- baseline never uses the Knowledge Base ------------------------------


def test_baseline_returns_nothing_and_never_queries_the_database() -> None:
    class Forbidden:
        def __getattr__(self, name):
            raise AssertionError("baseline touched the database")

    assert retrieve(Forbidden(), wk.KnowledgeMode.BASELINE, _analysis(), DESCRIPTION) is None


# --- retrieval mode ------------------------------------------------------


def test_retrieval_is_deterministic_and_hash_is_stable(seeded) -> None:
    first = _run(wk.KnowledgeMode.RETRIEVAL)
    second = _run(wk.KnowledgeMode.RETRIEVAL)
    assert first.content_sha256 == second.content_sha256
    assert first.model_dump() == second.model_dump()
    assert first.algorithm_version == wk.RETRIEVAL_ALGORITHM_VERSION


def test_retrieval_covers_required_categories_within_limits(seeded) -> None:
    snap = _run(wk.KnowledgeMode.RETRIEVAL)
    categories = {e.category for e in snap.entries}
    assert {"Frontend", "Backend", "Databases"} <= categories
    assert len(snap.entries) <= snap.params.max_candidates + snap.params.max_required_extra
    per_category = {}
    for e in snap.entries:
        if e.selection != "requires":
            per_category[e.category] = per_category.get(e.category, 0) + 1
    assert max(per_category.values()) <= snap.params.per_category
    assert snap.token_estimate <= snap.params.block_token_budget


def test_exact_name_in_the_description_ranks_first(seeded) -> None:
    snap = _run(
        wk.KnowledgeMode.RETRIEVAL,
        description="A web shop that must use PostgreSQL and React.",
    )
    databases = [e for e in snap.entries if e.category == "Databases"]
    frontend = [e for e in snap.entries if e.category == "Frontend"]
    assert databases[0].slug == "postgresql"
    assert frontend[0].slug == "react"


def test_alias_matches_the_technology(seeded) -> None:
    snap = _run(
        wk.KnowledgeMode.RETRIEVAL,
        description="Store data in postgres for the web application.",
    )
    assert [e for e in snap.entries if e.category == "Databases"][0].slug == "postgresql"


def test_draft_entries_are_marked_and_unknown_facts_are_absent(seeded) -> None:
    snap = _run(wk.KnowledgeMode.RETRIEVAL)
    context = snap.to_context()
    assert all(e["info_status"] == "DRAFT" for e in context["entries"])
    assert "usage_rules" in context
    # only stored facts are exposed: no performance/scalability/hardware or invented keys
    allowed = {
        "slug", "name", "category", "technology_type", "description", "info_status",
        "aliases", "advantages", "disadvantages", "limitations", "use_cases",
        "development_complexity", "license_type", "selection",
    }
    assert all(set(e) <= allowed for e in context["entries"])


def test_relations_are_returned_only_between_shown_entries(seeded) -> None:
    snap = _run(wk.KnowledgeMode.RETRIEVAL)
    shown = snap.slugs()
    assert snap.relations, "the seed has relations between common web technologies"
    assert all(r.source in shown and r.target in shown for r in snap.relations)
    assert {r.relation_type for r in snap.relations} <= {
        "COMPATIBLE_WITH", "ALTERNATIVE_TO", "REQUIRES", "INTEGRATES_WITH",
        "REPLACES", "INCOMPATIBLE_WITH",
    }


def test_requires_targets_are_pulled_in(seeded) -> None:
    snap = _run(
        wk.KnowledgeMode.RETRIEVAL,
        description="A web app built with Next.js.",
    )
    by_slug = {e.slug: e for e in snap.entries}
    requires = [r for r in snap.relations if r.relation_type == "REQUIRES" and r.source in by_slug]
    assert all(r.target in by_slug for r in requires)


def test_unmatched_project_uses_default_categories_and_records_the_gap(seeded) -> None:
    snap = _run(
        wk.KnowledgeMode.RETRIEVAL,
        analysis=_analysis(project_type="Thing", project_overview="Stuff.", purpose="Stuff.",
                           main_features=["Stuff"], functional_requirements=[]),
        description="Zzz qqq.",
    )
    assert snap.required_categories == ["Frontend", "Backend", "Databases"]
    assert any(g.reason == "no_category_rule" for g in snap.coverage_gaps)


def test_missing_category_and_empty_category_are_reported_not_hidden(seeded) -> None:
    snap = _run(
        wk.KnowledgeMode.RETRIEVAL,
        description="A mobile app using machine learning in the cloud.",
    )
    assert snap.entries  # still useful
    with session_scope() as session:
        from sqlalchemy import update

        from backend.app.db.models import Technology, TechnologyCategory

        mobile = session.query(TechnologyCategory).filter_by(name="Mobile").one()
        session.execute(
            update(Technology).where(Technology.category_id == mobile.id).values(is_active=False)
        )
    snap = _run(
        wk.KnowledgeMode.RETRIEVAL,
        description="A mobile app using machine learning in the cloud.",
    )
    assert any(g.category == "Mobile" and g.reason == "no_active_entries" for g in snap.coverage_gaps)
    assert not any(e.category == "Mobile" for e in snap.entries)


def test_category_missing_from_the_catalog_is_reported() -> None:
    mini = Catalog.model_validate(
        {
            "catalog_version": "t",
            "categories": [{"name": "Backend"}],
            "technologies": [
                {"slug": "alpha", "name": "Alpha", "category": "Backend",
                 "technology_type": "Framework", "description": "A web framework."}
            ],
            "relations": [],
        }
    )
    with session_scope() as session:
        import_catalog(session, mini)
    snap = _run(wk.KnowledgeMode.RETRIEVAL)
    reasons = {(g.category, g.reason) for g in snap.coverage_gaps}
    assert ("Frontend", "category_not_in_catalog") in reasons
    assert [e.slug for e in snap.entries] == ["alpha"]


def test_deprecated_and_inactive_entries_are_never_returned(seeded) -> None:
    from sqlalchemy import update

    from backend.app.db.models import Technology

    with session_scope() as session:
        session.execute(
            update(Technology).where(Technology.slug == "react").values(info_status="DEPRECATED")
        )
        session.execute(
            update(Technology).where(Technology.slug == "vue").values(is_active=False)
        )
    for mode in (wk.KnowledgeMode.RETRIEVAL, wk.KnowledgeMode.FULL_CATALOG):
        slugs = _run(mode).slugs()
        assert "react" not in slugs and "vue" not in slugs


def test_a_catalog_edit_changes_the_fingerprint_and_hash(seeded) -> None:
    before = _run(wk.KnowledgeMode.RETRIEVAL)
    from sqlalchemy import update

    from backend.app.db.models import Technology

    with session_scope() as session:
        session.execute(
            update(Technology).where(Technology.slug == "postgresql").values(description="Changed text.")
        )
    after = _run(wk.KnowledgeMode.RETRIEVAL)
    assert before.catalog_fingerprint != after.catalog_fingerprint
    assert before.content_sha256 != after.content_sha256


def test_budget_trims_instead_of_overflowing(seeded) -> None:
    tight = wk.RetrievalParams(block_token_budget=900)
    snap = _run(wk.KnowledgeMode.RETRIEVAL, params=tight)
    assert snap.truncated
    assert snap.token_estimate <= 900 or len(snap.entries) == len({e.category for e in snap.entries})


# --- full catalog --------------------------------------------------------


def test_full_catalog_contains_every_usable_technology(seeded) -> None:
    snap = _run(wk.KnowledgeMode.FULL_CATALOG)
    assert len(snap.entries) == 50
    assert snap.algorithm_version == wk.FULL_CATALOG_ALGORITHM_VERSION
    assert snap.token_estimate <= snap.params.full_catalog_token_budget
    assert snap.relations
    assert snap == _run(wk.KnowledgeMode.FULL_CATALOG)


def test_three_modes_differ_in_what_the_model_sees(seeded) -> None:
    retrieval = _run(wk.KnowledgeMode.RETRIEVAL)
    full = _run(wk.KnowledgeMode.FULL_CATALOG)
    assert retrieval.content_sha256 != full.content_sha256
    assert len(retrieval.entries) < len(full.entries)
    assert retrieval.to_context()["mode"] == "retrieval"
    assert full.to_context()["mode"] == "full_catalog"
