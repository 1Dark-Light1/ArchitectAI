"""Retrieval v2: relevance on different projects, gap semantics, v1 stays reproducible."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from backend import workflow_knowledge as wk
from backend import workflow_retrieval_v2 as v2
from backend.app.db.session import session_scope
from backend.app.services.knowledge_import import DEFAULT_CATALOG_PATH, import_catalog, load_catalog
from backend.app.services.knowledge_retrieval import retrieve
from backend.workflow_models import ProjectAnalysisOutput

FIXTURES = Path(__file__).parent / "fixtures"
CONTROL_DESCRIPTION = (
    "I want to create a web application for students where users can create events, "
    "register for events, communicate with organizers, receive notifications and "
    "manage their personal calendars."
)
CASES = json.loads((FIXTURES / "retrieval_cases.json").read_text(encoding="utf8"))


def _control() -> ProjectAnalysisOutput:
    return ProjectAnalysisOutput(**json.loads((FIXTURES / "control_web_analysis.json").read_text(encoding="utf8")))


@pytest.fixture()
def seeded() -> None:
    with session_scope() as session:
        import_catalog(session, load_catalog(DEFAULT_CATALOG_PATH))


def _get(name: str, algorithm: str | None = None) -> wk.RetrievalSnapshot:
    if name == "control":
        analysis, description = _control(), CONTROL_DESCRIPTION
    else:
        analysis = ProjectAnalysisOutput(**CASES[name]["analysis"])
        description = CASES[name]["description"]
    with session_scope() as session:
        return retrieve(session, wk.KnowledgeMode.RETRIEVAL, analysis, description, algorithm=algorithm)


def _slugs(snap, category=None, selection=None) -> list[str]:
    return [e.slug for e in snap.entries
            if (category is None or e.category == category)
            and (selection is None or e.selection == selection)]


def _gap(snap, category, reason=None):
    return [g for g in snap.coverage_gaps if g.category == category and (reason is None or g.reason == reason)]


# --- facets ------------------------------------------------------------------


def test_facets_come_from_technical_cues_not_from_domain_words() -> None:
    active = v2.facet_hits(_control(), CONTROL_DESCRIPTION)
    assert {"web", "data_records", "messaging"} <= set(active)
    assert "mobile" not in active and "ai_ml" not in active
    # domain nouns of this project mean nothing to the catalog
    assert all(cue not in {"event", "student", "organizer"} for h in active.values() for cue in h["cues"])


def test_technology_facing_fields_weigh_more_than_prose() -> None:
    analysis = ProjectAnalysisOutput(**CASES["minimal"]["analysis"])
    prose = v2.facet_hits(analysis, "A mobile thing.")
    typed = v2.facet_hits(analysis.model_copy(update={"project_type": "Mobile application"}), "A thing.")
    assert typed["mobile"]["strength"] > prose["mobile"]["strength"]


def test_ambiguous_words_are_not_technology_mentions() -> None:
    def entry(slug, name, aliases=()):
        return wk.KbEntry(slug=slug, name=name, category="X", technology_type="T", description="d",
                          info_status="DRAFT", managed_by="SEED", updated_at="x", aliases=list(aliases))
    text = "we will go live next spring and keep it swift and elastic."
    for slug, name, aliases in (("go", "Go", ["golang"]), ("nextjs", "Next.js", ["next", "next.js"]),
                                ("spring-boot", "Spring Boot", ["spring"]), ("swift", "Swift", ["swiftui"]),
                                ("elasticsearch", "Elasticsearch", ["elastic"])):
        assert not v2.mentioned(entry(slug, name, aliases), text), slug
    assert v2.mentioned(entry("go", "Go", ["golang"]), "services written in golang")
    assert v2.mentioned(entry("nextjs", "Next.js", ["next", "next.js"]), "built with next.js")
    assert v2.mentioned(entry("spring-boot", "Spring Boot", ["spring"]), "a spring boot service")


# --- relevance on different projects ----------------------------------------


def test_mobile_ml_project_gets_mobile_and_ml_candidates_not_web_ones(seeded) -> None:
    snap = _get("mobile_ml")
    assert {"react-native", "flutter"} <= set(_slugs(snap, "Mobile", "direct"))
    assert {"scikit-learn", "pytorch"} <= set(_slugs(snap, "AI/ML"))
    assert "python" in _slugs(snap, "Programming Languages")
    categories = {e.category for e in snap.entries}
    assert "Testing" not in categories
    # react-native requires react: it may appear, but only as a dependency
    assert {e.selection for e in snap.entries if e.category == "Frontend"} <= {"requires"}
    assert not {"angular", "vue", "svelte", "nginx", "kubernetes"} & snap.slugs()
    assert snap.facets["mobile"] > 0 and snap.facets["ai_ml"] > 0


def test_devops_api_project_gets_services_pipelines_and_orchestration(seeded) -> None:
    snap = _get("devops_api")
    backend = _slugs(snap, "Backend")
    assert {"spring-boot", "fastapi", "express", "nestjs"} <= set(backend)  # REST APIs / microservices
    assert {"github-actions", "gitlab-ci", "prometheus", "grafana"} <= set(_slugs(snap, "DevOps"))
    infrastructure = _slugs(snap, "Infrastructure")
    assert infrastructure[0] == "kubernetes"  # named in the project type
    assert "docker" in infrastructure
    assert "Frontend" not in {e.category for e in snap.entries}
    assert "explicit_mention" in next(e for e in snap.entries if e.slug == "kubernetes").matched_on


def test_explicit_mentions_lead_their_category_and_bring_companions(seeded) -> None:
    snap = _get("explicit")
    assert _slugs(snap, "Backend")[0] == "django"
    assert _slugs(snap, "Databases")[0] == "postgresql"
    assert "python" in _slugs(snap, "Programming Languages")
    assert {"flask", "fastapi"} & snap.slugs()  # alternatives of the named framework
    assert "explicit_mention" in next(e for e in snap.entries if e.slug == "django").matched_on


def test_idioms_do_not_pull_in_technologies(seeded) -> None:
    snap = _get("idiom")
    assert not {"go", "swift", "spring-boot", "elasticsearch"} & {
        e.slug for e in snap.entries if "explicit_mention" in (e.matched_on or [])
    }


def test_control_project_keeps_the_candidates_v1_dropped_and_says_why(seeded) -> None:
    snap = _get("control")
    assert {"nestjs", "spring-boot", "typescript"} <= snap.slugs()
    # why: nothing singles them out, so the categories are shown whole and flagged
    for category in ("Frontend", "Backend", "Databases"):
        assert _gap(snap, category, "weak_match"), category
    assert "typescript" in _slugs(snap, "Programming Languages", "relational")
    nest = next(e for e in snap.entries if e.slug == "nestjs")
    assert any(tag.startswith("alternative_of:") for tag in nest.matched_on)


def test_selection_does_not_depend_on_alphabet_or_input_order(seeded) -> None:
    first = _get("control")
    again = _get("control")
    assert first.content_sha256 == again.content_sha256
    rows, relations, active = _rows_for_pure_test()
    baseline = v2.select_v2(rows, relations, active, wk.RetrievalParamsV2())
    shuffled = list(rows)
    random.Random(7).shuffle(shuffled)
    other = v2.select_v2(shuffled, list(reversed(relations)), active, wk.RetrievalParamsV2())
    assert [e.slug for e in other.entries] == [e.slug for e in baseline.entries]


def _rows_for_pure_test():
    def row(slug, category, explicit=False, hit=False):
        entry = wk.KbEntry(slug=slug, name=slug.title(), category=category, technology_type="T",
                           description="d", info_status="DRAFT", managed_by="SEED", updated_at="x")
        return v2.Row(entry=entry, explicit=explicit, facets={"api_backend": (0.1, hit)})
    rows = [row("aaa", "Backend"), row("bbb", "Backend", hit=True), row("ccc", "Backend"),
            row("ddd", "Backend", hit=True), row("eee", "Backend"), row("zzz", "Backend"),
            row("py", "Programming Languages")]
    relations = [wk.KbRelation(source="bbb", target="ddd", relation_type="ALTERNATIVE_TO"),
                 wk.KbRelation(source="zzz", target="py", relation_type="REQUIRES")]
    return rows, relations, {"api_backend": {"strength": 1.0, "cues": ["api"]}}


# --- gap semantics -------------------------------------------------------------


def test_a_category_with_records_but_no_relevant_match_is_flagged(seeded) -> None:
    snap = _get("devops_api")
    databases = _gap(snap, "Databases")
    assert databases and databases[0].reason in {"no_relevant_match", "weak_match"}
    assert _slugs(snap, "Databases"), "records are still shown, just not claimed relevant"
    assert all(e.selection in {"fallback", "direct"} for e in snap.entries if e.category == "Databases")


def test_underspecified_input_and_missing_rules_are_visible(seeded) -> None:
    snap = _get("minimal")
    reasons = {g.reason for g in snap.coverage_gaps}
    assert {"no_category_rule", "underspecified_input"} <= reasons
    assert snap.required_categories[:3] == ["Frontend", "Backend", "Databases"]
    control = _get("control")
    assert _gap(control, "*", "underspecified_input")  # empty NFR / integrations in Stage 1


def test_zero_evidence_category_is_shown_whole_and_flagged() -> None:
    rows, relations, active = _rows_for_pure_test()
    for row in rows:
        row.facets = {"api_backend": (0.0, False)}
    result = v2.select_v2(rows, relations, active, wk.RetrievalParamsV2())
    backend = [e for e in result.entries if e.category == "Backend"]
    assert len(backend) == 6 and all(e.selection in {"fallback", "requires"} for e in backend)
    assert [g.reason for g in result.gaps if g.category == "Backend"] == ["no_relevant_match"]


# --- v1 stays reproducible -------------------------------------------------------


def test_v1_hash_definition_is_unchanged() -> None:
    entry = wk.KbEntry(slug="alpha", name="Alpha", category="Backend", technology_type="Framework",
                       description="A framework.", info_status="DRAFT", managed_by="SEED",
                       updated_at="2026-12-19T00:00:00+00:00", aliases=["a"], advantages=["x"])
    snap = wk.RetrievalSnapshot(
        mode=wk.KnowledgeMode.RETRIEVAL, algorithm_version=wk.RETRIEVAL_ALGORITHM_VERSION,
        params=wk.RetrievalParams(), catalog_fingerprint="a" * 64, query_terms=["web"],
        required_categories=["Backend"], entries=[entry],
        relations=[wk.KbRelation(source="alpha", target="beta", relation_type="REQUIRES")],
        coverage_gaps=[wk.CoverageGap(category="Mobile", reason="no_active_entries")])
    # computed with the code from before v2 existed
    assert wk.finalize(snap).content_sha256 == "15d7ede55037c5098bcfd919cc76f6093873d53d88e915a95def369e4cb05d67"


def test_stored_snapshots_of_both_versions_round_trip() -> None:
    v1 = {"mode": "retrieval", "algorithm_version": "kb-retrieval-1", "params": wk.RetrievalParams().model_dump(),
          "catalog_fingerprint": "a" * 64}
    assert isinstance(wk.RetrievalSnapshot.model_validate(v1).params, wk.RetrievalParams)
    v2_json = {**v1, "algorithm_version": "kb-retrieval-2", "params": wk.RetrievalParamsV2().model_dump()}
    assert isinstance(wk.RetrievalSnapshot.model_validate(v2_json).params, wk.RetrievalParamsV2)


def test_algorithm_one_can_still_be_run_and_is_deterministic(seeded) -> None:
    first = _get("control", algorithm="kb-retrieval-1")
    again = _get("control", algorithm="kb-retrieval-1")
    assert first.algorithm_version == "kb-retrieval-1" and first.params == wk.RetrievalParams()
    assert first.content_sha256 == again.content_sha256
    assert len(first.entries) == 20
    assert not {"nestjs", "spring-boot", "typescript"} & first.slugs()  # what v2 fixes
    assert _get("control").algorithm_version == "kb-retrieval-2"
    with session_scope() as session:
        with pytest.raises(ValueError):
            retrieve(session, wk.KnowledgeMode.RETRIEVAL, _control(), "x", algorithm="kb-retrieval-9")


# --- real token counts --------------------------------------------------------


def _counter():
    from backend.app.config import get_settings
    from backend.workflow_context import resolve_token_counter

    return resolve_token_counter(get_settings().llm_model)


def _tokens(counter, context: dict) -> int:
    text = json.dumps(context, ensure_ascii=False, separators=(",", ":"))
    return counter.count_input_tokens("", text).count


def test_retrieval_snapshot_records_tokens_counted_by_the_run_models_tokenizer(seeded) -> None:
    counter = _counter()
    snap = _get("control")
    assert snap.token_counter == counter.count_input_tokens("a", "b").method
    assert snap.tokens == _tokens(counter, snap.to_context())
    assert snap.tokens <= snap.params.block_token_budget
    # characters / 4 over-estimates here; it is only a trimming proxy for v1
    assert snap.token_estimate > snap.tokens


def test_full_catalog_fits_its_budget_by_real_token_count(seeded) -> None:
    with session_scope() as session:
        snap = retrieve(session, wk.KnowledgeMode.FULL_CATALOG, _control(), CONTROL_DESCRIPTION)
    assert len(snap.entries) == 50
    assert _tokens(_counter(), snap.to_context()) <= snap.params.full_catalog_token_budget


def test_a_tight_token_budget_trims_by_real_count(seeded) -> None:
    with session_scope() as session:
        snap = retrieve(session, wk.KnowledgeMode.RETRIEVAL, _control(), CONTROL_DESCRIPTION,
                        params=wk.RetrievalParamsV2(block_token_budget=1800))
    assert snap.truncated and snap.tokens <= 1800
