"""Knowledge Base in Stage 2: baseline stays untouched, modes, gate, replay, invalidation."""

from __future__ import annotations

import hashlib
import json
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from backend import workflow_knowledge as wk
from backend.app.api.dependencies import get_llm_provider
from backend.app.db.models import (
    Technology,
    WorkflowRun,
    WorkflowStageExecution,
)
from backend.app.db.repositories import retrieval_snapshots as snapshots
from backend.app.db.session import session_scope
from backend.app.llm.fake_provider import FakeProvider
from backend.app.services.knowledge_import import DEFAULT_CATALOG_PATH, import_catalog, load_catalog
from backend.app.services.lifecycle_service import edit_stage_result, regenerate_stage
from backend.app.services.run_service import resume_run, start_run
from backend.test_workflow_architecture import RecordingProvider
from backend.tests.api_helpers import auth_headers, create_project, login_user, register_user
from backend.workflow_context import SubstageName, build_stage_context
from backend.workflow_definitions import (
    KNOWLEDGE_GENERATION_MAX_TOKENS,
    STAGES,
    stage_for_knowledge,
)
from backend.workflow_engine import _build_substage_prompt, run_workflow
from backend.workflow_models import (
    FindingSeverity,
    StageId,
    TechnologyChoice,
    TechnologySelectionOutput,
)

DESCRIPTION = "Online store for clothes with a web cart and checkout."
STAGE2 = "TECHNOLOGY_SELECTION"
# sha256 of the three Stage 2 prompts of a fake run, taken BEFORE retrieval existed.
BASELINE_STAGE2_PROMPTS_SHA256 = (
    "0feb4fdf6843f4698ffec067d856766466614c6c77b8b2f30b83013d79b7ebfa"
)


@pytest.fixture()
def seeded() -> None:
    with session_scope() as session:
        import_catalog(session, load_catalog(DEFAULT_CATALOG_PATH))


def _stage_status(run_id: uuid.UUID, key: str) -> str:
    with session_scope() as session:
        return session.scalar(
            select(WorkflowStageExecution.status).where(
                WorkflowStageExecution.workflow_run_id == run_id,
                WorkflowStageExecution.stage_key == key,
            )
        )


def _active(run_id: uuid.UUID):
    with session_scope() as session:
        record = snapshots.get_active(session, run_id, STAGE2)
        return None if record is None else (record.id, snapshots.to_snapshot(record))


def _stage2_prompts(provider: FakeProvider) -> list[str]:
    return [p for p in provider.prompts if "STAGE_ID: technology_selection" in p]


# --- baseline is byte-identical -------------------------------------------


def test_baseline_stage2_prompts_are_unchanged_by_the_knowledge_feature() -> None:
    provider = RecordingProvider()
    run_workflow(provider, "Users must be able to export reports.\nThe service must protect stored data.")
    prompts = [p for p in provider.prompts if "STAGE_ID: technology_selection" in p]
    assert len(prompts) == 3
    digest = hashlib.sha256("\n=====\n".join(prompts).encode()).hexdigest()
    assert digest == BASELINE_STAGE2_PROMPTS_SHA256
    assert all("KNOWLEDGE_BASE" not in p for p in prompts)
    assert all('"kb_slug"' not in p for p in prompts)


def test_baseline_schema_hides_kb_fields_and_kb_prompts_show_them() -> None:
    assert "kb_slug" not in wk.prompt_schema(TechnologySelectionOutput, False)["$defs"]["TechnologyChoice"]["properties"]
    assert "kb_slug" in wk.prompt_schema(TechnologySelectionOutput, True)["$defs"]["TechnologyChoice"]["properties"]


def test_context_has_no_knowledge_key_without_a_snapshot() -> None:
    stage = next(s for s in STAGES if s.id is StageId.TECHNOLOGY_SELECTION)
    provider = RecordingProvider()
    report = run_workflow(provider, DESCRIPTION)
    results = {r.stage_id: r for r in report.completed_stages}
    from backend.workflow_context import CaveatLedger, SourceRequirementLedger

    ledger = SourceRequirementLedger.from_description(DESCRIPTION).with_project_analysis(
        results[StageId.PROJECT_ANALYSIS].generated_result
    )
    plain = build_stage_context(stage, SubstageName.ANALYSIS, ledger,
                                {StageId.PROJECT_ANALYSIS: results[StageId.PROJECT_ANALYSIS]},
                                caveat_ledger=CaveatLedger())
    with_none = build_stage_context(stage, SubstageName.ANALYSIS, ledger,
                                    {StageId.PROJECT_ANALYSIS: results[StageId.PROJECT_ANALYSIS]},
                                    caveat_ledger=CaveatLedger(), knowledge_context=None)
    assert plain == with_none and "knowledge_base" not in plain
    kb = build_stage_context(stage, SubstageName.ANALYSIS, ledger,
                             {StageId.PROJECT_ANALYSIS: results[StageId.PROJECT_ANALYSIS]},
                             caveat_ledger=CaveatLedger(), knowledge_context={"mode": "retrieval"})
    assert kb["knowledge_base"] == {"mode": "retrieval"}
    assert {k: v for k, v in kb.items() if k != "knowledge_base"} == plain
    prompt = _build_substage_prompt(stage, stage.substages[0], kb)
    assert "KNOWLEDGE_BASE_JSON" in prompt and "KNOWLEDGE_BASE_INSTRUCTIONS" in prompt


def test_knowledge_context_is_ignored_for_other_stages() -> None:
    stage = next(s for s in STAGES if s.id is StageId.ARCHITECTURE_DESIGN)
    provider = RecordingProvider()
    report = run_workflow(provider, DESCRIPTION)
    results = {r.stage_id: r for r in report.completed_stages}
    from backend.workflow_context import CaveatLedger, SourceRequirementLedger

    ledger = SourceRequirementLedger.from_description(DESCRIPTION).with_project_analysis(
        results[StageId.PROJECT_ANALYSIS].generated_result
    )
    context = build_stage_context(
        stage, SubstageName.ANALYSIS, ledger,
        {s: results[s] for s in stage.dependencies}, caveat_ledger=CaveatLedger(),
        knowledge_context={"mode": "retrieval"},
    )
    assert "knowledge_base" not in context


# --- schema and gate --------------------------------------------------------


def _choice(**kw) -> TechnologyChoice:
    base = dict(category="Backend", recommended="FastAPI", description="d", rationale="r")
    base.update(kw)
    return TechnologyChoice(**base)


def test_source_and_slug_are_optional_and_consistent() -> None:
    assert _choice().source is None  # stored results from before keep loading
    assert _choice(source="knowledge_base", kb_slug="fastapi").kb_slug == "fastapi"
    with pytest.raises(ValueError):
        _choice(source="knowledge_base")
    with pytest.raises(ValueError):
        _choice(source="general_knowledge", kb_slug="fastapi")
    with pytest.raises(ValueError):
        _choice(source="somewhere")


def _snapshot(*slugs: str) -> wk.RetrievalSnapshot:
    entries = [
        wk.KbEntry(slug=s, name=s.title(), category="Backend", technology_type="Framework",
                   description="d", info_status="DRAFT", managed_by="SEED", updated_at="x")
        for s in slugs
    ]
    return wk.finalize(wk.RetrievalSnapshot(
        mode=wk.KnowledgeMode.RETRIEVAL, algorithm_version="t", params=wk.RetrievalParams(),
        catalog_fingerprint="a" * 64, entries=entries))


def _output(*choices: TechnologyChoice) -> TechnologySelectionOutput:
    return TechnologySelectionOutput(technologies=list(choices), overall_justification="j")


def test_gate_findings() -> None:
    snap = _snapshot("fastapi")
    ok = wk.knowledge_findings(_output(_choice(source="knowledge_base", kb_slug="fastapi")), snap)
    assert ok == []
    unknown = wk.knowledge_findings(_output(_choice(source="knowledge_base", kb_slug="ghost")), snap)
    assert [f.severity for f in unknown] == [FindingSeverity.BLOCKING]
    general = wk.knowledge_findings(_output(_choice(source="general_knowledge")), snap)
    assert general == []
    unstated = wk.knowledge_findings(_output(_choice()), snap)
    assert [f.severity for f in unstated] == [FindingSeverity.NON_BLOCKING]
    mismatch = wk.knowledge_findings(
        _output(_choice(recommended="Django", source="knowledge_base", kb_slug="fastapi")), snap)
    assert [f.severity for f in mismatch] == [FindingSeverity.NON_BLOCKING]
    # no snapshot (baseline): any KB claim is blocking, silence is fine
    assert wk.knowledge_findings(_output(_choice()), None) == []
    claim = wk.knowledge_findings(_output(_choice(source="knowledge_base", kb_slug="fastapi")), None)
    assert [f.severity for f in claim] == [FindingSeverity.BLOCKING]


def test_only_knowledge_runs_get_the_larger_generation_limit() -> None:
    stage = next(s for s in STAGES if s.id is StageId.TECHNOLOGY_SELECTION)
    assert stage_for_knowledge(stage, False) is stage
    boosted = stage_for_knowledge(stage, True)
    assert boosted.substages[1].max_tokens == KNOWLEDGE_GENERATION_MAX_TOKENS
    assert stage.substages[1].max_tokens == 3200
    other = next(s for s in STAGES if s.id is StageId.ARCHITECTURE_DESIGN)
    assert stage_for_knowledge(other, True) is other


# --- end to end with the fake provider -------------------------------------


def test_baseline_run_never_uses_the_knowledge_base(seeded) -> None:
    provider = FakeProvider()
    outcome = start_run(description=DESCRIPTION, provider=provider)
    assert outcome.status == "COMPLETED"
    assert all("KNOWLEDGE_BASE" not in p for p in provider.prompts)
    with session_scope() as session:
        assert session.get(WorkflowRun, outcome.run_id).knowledge_mode == "baseline"
        assert snapshots.list_for_run(session, outcome.run_id) == []


@pytest.mark.parametrize("mode", ["retrieval", "full_catalog"])
def test_knowledge_run_stores_a_snapshot_and_shows_it_only_to_stage2(seeded, mode) -> None:
    provider = FakeProvider()
    outcome = start_run(description=DESCRIPTION, provider=provider, knowledge_mode=mode)
    assert outcome.status == "COMPLETED"
    prompts = _stage2_prompts(provider)
    assert len(prompts) == 3 and all("KNOWLEDGE_BASE_JSON" in p for p in prompts)
    assert not [p for p in provider.prompts if p not in prompts and "KNOWLEDGE_BASE" in p]
    _, snap = _active(outcome.run_id)
    assert snap.mode.value == mode
    assert snap.content_sha256 == wk.content_hash(snap)
    # the model saw exactly the stored snapshot
    for prompt in prompts:
        shown = json.loads(prompt.split("KNOWLEDGE_BASE_JSON:\n", 1)[1].split("\n\n", 1)[0])
        assert shown == snap.to_context()
    with session_scope() as session:
        run = session.get(WorkflowRun, outcome.run_id)
        assert run.knowledge_mode == mode and run.config_snapshot["knowledge_mode"] == mode
        stage_result = session.scalars(select(WorkflowStageExecution)
                                       .where(WorkflowStageExecution.workflow_run_id == outcome.run_id,
                                              WorkflowStageExecution.stage_key == STAGE2)).one()
        assert stage_result.status == "COMPLETED"


def test_cited_slugs_exist_in_the_snapshot(seeded) -> None:
    from backend.app.db.repositories import results as results_repo

    outcome = start_run(description=DESCRIPTION, provider=FakeProvider(), knowledge_mode="retrieval")
    _, snap = _active(outcome.run_id)
    with session_scope() as session:
        stage = session.scalars(select(WorkflowStageExecution).where(
            WorkflowStageExecution.workflow_run_id == outcome.run_id,
            WorkflowStageExecution.stage_key == STAGE2)).one()
        content = results_repo.current_version(session, stage).content["generated_result"]
    cited = [t["kb_slug"] for t in content["technologies"] if t.get("source") == "knowledge_base"]
    assert cited and set(cited) <= snap.slugs()


def test_unknown_slug_blocks_the_result(seeded) -> None:
    outcome = start_run(description=DESCRIPTION, provider=FakeProvider(knowledge_behavior="unknown_slug"),
                        knowledge_mode="retrieval")
    assert outcome.status == "FAILED"
    assert _stage_status(outcome.run_id, STAGE2) == "FAILED"


def test_baseline_run_cannot_claim_knowledge_base_evidence(seeded) -> None:
    outcome = start_run(description=DESCRIPTION, provider=FakeProvider(knowledge_behavior="claim_always"))
    assert outcome.status == "FAILED"
    assert _stage_status(outcome.run_id, STAGE2) == "FAILED"


def test_regeneration_and_replay_reuse_the_stored_snapshot(seeded) -> None:
    outcome = start_run(description=DESCRIPTION, provider=FakeProvider(knowledge_behavior="unknown_slug"),
                        knowledge_mode="retrieval")
    assert outcome.status == "FAILED"
    first_id, first = _active(outcome.run_id)
    # the catalog changes after the snapshot was taken
    with session_scope() as session:
        session.execute(update(Technology).where(Technology.slug == "postgresql")
                        .values(description="Edited after the snapshot."))
    provider = FakeProvider()
    regenerate_stage(outcome.run_id, STAGE2, provider=provider)
    second_id, second = _active(outcome.run_id)
    assert second_id == first_id and second == first
    assert _stage_status(outcome.run_id, STAGE2) == "COMPLETED"
    assert all("Edited after the snapshot." not in p for p in provider.prompts)
    with session_scope() as session:
        assert len(snapshots.list_for_run(session, outcome.run_id)) == 1


def test_editing_stage_one_invalidates_stage_two_and_supersedes_its_snapshot(seeded) -> None:
    from backend.app.db.repositories import results as results_repo

    outcome = start_run(description=DESCRIPTION, provider=FakeProvider(), knowledge_mode="retrieval")
    old_id, old = _active(outcome.run_id)
    with session_scope() as session:
        stage = session.scalars(select(WorkflowStageExecution).where(
            WorkflowStageExecution.workflow_run_id == outcome.run_id,
            WorkflowStageExecution.stage_key == "PROJECT_ANALYSIS")).one()
        payload = json.loads(json.dumps(results_repo.current_version(session, stage).content["generated_result"]))
    payload["project_type"] = "Mobile application with machine learning in the cloud"
    payload["main_features"] = ["Mobile client", "Machine learning recommendations"]
    edit_stage_result(outcome.run_id, "PROJECT_ANALYSIS", payload, provider=FakeProvider())
    assert _stage_status(outcome.run_id, STAGE2) == "INVALIDATED"
    assert _active(outcome.run_id) is None  # retired, not rewritten
    resume_run(outcome.run_id, FakeProvider())
    new_id, new = _active(outcome.run_id)
    assert new_id != old_id and new.content_sha256 != old.content_sha256
    assert "Mobile" in new.required_categories
    with session_scope() as session:
        rows = snapshots.list_for_run(session, outcome.run_id)
        assert [r.superseded_at is not None for r in rows] == [True, False]
        assert rows[0].content_sha256 == old.content_sha256  # history untouched


def test_editing_stage_two_in_a_knowledge_run_keeps_the_gate(seeded) -> None:
    from backend.app.db.repositories import results as results_repo

    outcome = start_run(description=DESCRIPTION, provider=FakeProvider(), knowledge_mode="retrieval")
    with session_scope() as session:
        stage = session.scalars(select(WorkflowStageExecution).where(
            WorkflowStageExecution.workflow_run_id == outcome.run_id,
            WorkflowStageExecution.stage_key == STAGE2)).one()
        payload = json.loads(json.dumps(results_repo.current_version(session, stage).content["generated_result"]))
    payload["technologies"][0]["source"] = "knowledge_base"
    payload["technologies"][0]["kb_slug"] = "not-in-the-catalog"
    edited = edit_stage_result(outcome.run_id, STAGE2, payload, provider=FakeProvider())
    assert edited.validation_outcome.value == "failed"


# --- API ---------------------------------------------------------------------


def test_api_exposes_mode_and_snapshot_with_ownership(client: TestClient, seeded) -> None:
    client.app.dependency_overrides[get_llm_provider] = lambda: FakeProvider()
    register_user(client, "kb@example.com")
    token = login_user(client, "kb@example.com")["access_token"]
    register_user(client, "other-kb@example.com")
    other = login_user(client, "other-kb@example.com")["access_token"]
    project = create_project(client, token)
    response = client.post(
        f"/api/v1/projects/{project['id']}/runs",
        json={"approval_mode": "AUTOMATIC", "description": DESCRIPTION, "knowledge_mode": "retrieval"},
        headers=auth_headers(token),
    )
    assert response.status_code == 202, response.text
    run_id = response.json()["run_id"]
    assert client.app.state.execution_manager.wait(uuid.UUID(run_id), timeout=90)
    detail = client.get(f"/api/v1/runs/{run_id}", headers=auth_headers(token)).json()
    assert detail["knowledge_mode"] == "retrieval" and detail["config"]["knowledge_mode"] == "retrieval"
    body = client.get(f"/api/v1/runs/{run_id}/knowledge-snapshot", headers=auth_headers(token)).json()
    assert body["knowledge_mode"] == "retrieval" and len(body["snapshots"]) == 1
    assert body["snapshots"][0]["content_sha256"] == body["snapshots"][0]["snapshot"]["content_sha256"]
    assert client.get(f"/api/v1/runs/{run_id}/knowledge-snapshot", headers=auth_headers(other)).status_code == 404
    bad = client.post(
        f"/api/v1/projects/{project['id']}/runs",
        json={"knowledge_mode": "everything"}, headers=auth_headers(token))
    assert bad.status_code == 422
