"""Build the Knowledge Base context for Technology Selection.

``baseline`` never touches the database: it returns ``None`` so a baseline run
cannot use the Knowledge Base by accident.  The other modes return an immutable
``RetrievalSnapshot`` that the caller persists and replays unchanged.
"""

from __future__ import annotations

import json

from sqlalchemy.orm import Session

from ... import workflow_knowledge as wk
from ... import workflow_retrieval_v2 as v2
from ...workflow_models import ProjectAnalysisOutput
from ..db.models import Technology, TechnologyRelation
from ..db.repositories import knowledge_retrieval as repo


def _entry(row: Technology, **extra) -> wk.KbEntry:
    return wk.KbEntry(
        slug=row.slug,
        name=row.name,
        category=row.category.name,
        technology_type=row.technology_type,
        description=row.description,
        info_status=row.info_status,
        managed_by=row.managed_by,
        updated_at=row.updated_at.isoformat(),
        aliases=[str(a) for a in row.aliases or []],
        advantages=[str(x) for x in row.advantages or []],
        disadvantages=[str(x) for x in row.disadvantages or []],
        limitations=[str(x) for x in row.limitations or []],
        use_cases=[str(x) for x in row.use_cases or []],
        development_complexity=row.development_complexity,
        license_type=row.license_type,
        source_url=row.source_url,
        **extra,
    )


def _relation(row: TechnologyRelation) -> wk.KbRelation:
    return wk.KbRelation(
        source=row.source_technology.slug,
        target=row.target_technology.slug,
        relation_type=row.relation_type,
        compatibility_level=row.compatibility_level,
        description=row.description,
    )


DEFAULT_ALGORITHM = v2.RETRIEVAL_V2_VERSION


def retrieve(
    session: Session,
    mode: wk.KnowledgeMode,
    analysis: ProjectAnalysisOutput,
    description: str,
    params: wk.RetrievalParams | wk.RetrievalParamsV2 | None = None,
    algorithm: str | None = None,
    token_counter=None,
) -> wk.RetrievalSnapshot | None:
    """Build the Knowledge Base context for Technology Selection.

    ``algorithm`` selects the retrieval scoring: ``kb-retrieval-2`` (default) or
    ``kb-retrieval-1``, kept so earlier experiments stay reproducible.
    """
    if mode is wk.KnowledgeMode.BASELINE:
        return None
    algorithm = algorithm or DEFAULT_ALGORITHM
    if algorithm not in (v2.RETRIEVAL_V2_VERSION, wk.RETRIEVAL_ALGORITHM_VERSION):
        raise ValueError(f"Unknown retrieval algorithm {algorithm!r}.")
    fingerprint = wk.catalog_fingerprint(repo.fingerprint_rows(session))
    if mode is wk.KnowledgeMode.FULL_CATALOG:
        return _full_catalog(session, params or wk.RetrievalParams(), fingerprint)
    if algorithm == wk.RETRIEVAL_ALGORITHM_VERSION:
        return _retrieval(session, analysis, description, params or wk.RetrievalParams(), fingerprint)
    return _retrieval_v2(
        session, analysis, description,
        params if isinstance(params, wk.RetrievalParamsV2) else wk.RetrievalParamsV2(),
        fingerprint, token_counter,
    )


def _measure(token_counter):
    """Token count of a context by the run model's tokenizer."""
    if token_counter is None:
        from backend.workflow_context import resolve_token_counter

        from ..config import get_settings

        token_counter = resolve_token_counter(get_settings().llm_model)

    def measure(context: dict) -> int:
        text = json.dumps(context, ensure_ascii=False, separators=(",", ":"))
        return token_counter.count_input_tokens("", text).count

    label = token_counter.count_input_tokens("a", "b").method
    return measure, label


def _retrieval_v2(session, analysis, description, params, fingerprint, token_counter=None) -> wk.RetrievalSnapshot:
    measure, counter_label = _measure(token_counter)
    text = wk.query_text(analysis, description)
    active = v2.facet_hits(analysis, description)
    queries = {name: v2.facet_tsquery(v2.FACET_BY_NAME[name]) for name in active}
    if queries:
        ranked = repo.facet_ranked_technologies(session, queries)
    else:  # nothing to rank by: the catalog is still needed for the default categories
        ranked = [(row, {}) for row, _ in repo.ranked_technologies(
            session, sorted(repo.category_names(session)), "")]
    rows = []
    for technology, facets in ranked:
        entry = _entry(technology)
        rows.append(v2.Row(entry=entry, explicit=v2.mentioned(entry, text), facets=facets))
    relations = [_relation(r) for r in repo.relations_among_usable(session)]
    result = v2.select_v2(rows, relations, active, params, v2.input_signal_gaps(analysis))
    existing = repo.category_names(session)
    gaps = list(result.gaps)
    for category in result.required_categories:
        if category not in existing:
            gaps.append(wk.CoverageGap(category=category, reason="category_not_in_catalog"))
    shown = {e.slug for e in result.entries}
    shown_relations = wk.order_relations(
        r for r in relations if r.source in shown and r.target in shown
    )
    entries, shown_relations, truncated = wk.fit_budget(
        result.entries, shown_relations, gaps, wk.KnowledgeMode.RETRIEVAL,
        params.block_token_budget, params.list_cap, can_drop=True, measure=measure,
    )
    return wk.finalize(
        wk.RetrievalSnapshot(
            mode=wk.KnowledgeMode.RETRIEVAL,
            algorithm_version=v2.RETRIEVAL_V2_VERSION,
            params=params,
            catalog_fingerprint=fingerprint,
            query_terms=sorted(active),
            required_categories=result.required_categories,
            entries=entries,
            relations=shown_relations,
            coverage_gaps=gaps,
            truncated=truncated,
            facets=result.facets,
        ),
        measure,
        counter_label,
    )


def _retrieval(session, analysis, description, params, fingerprint) -> wk.RetrievalSnapshot:
    terms = wk.derive_query_terms(analysis, description, params)
    required, rule_matched = wk.required_categories(terms)
    gaps: list[wk.CoverageGap] = []
    if not rule_matched:
        gaps.append(
            wk.CoverageGap(
                category="*",
                reason="no_category_rule",
                detail="No project keyword matched; default categories were used.",
            )
        )
    existing = repo.category_names(session)
    for category in required:
        if category not in existing:
            gaps.append(wk.CoverageGap(category=category, reason="category_not_in_catalog"))
    searchable = [c for c in required if c in existing]

    text = wk.query_text(analysis, description)
    rows = []
    row_ids = {}
    for row, rank in repo.ranked_technologies(
        session, searchable, wk.to_tsquery_string(terms)
    ):
        row_ids[row.slug] = row.id
        exact = wk.exact_match([row.name, row.slug, *(row.aliases or [])], text)
        rows.append((_entry(row), rank, exact))
    entries, select_gaps = wk.select_candidates(rows, searchable, params)
    gaps.extend(select_gaps)

    ids = {row_ids[e.slug] for e in entries}
    touching = repo.relations_touching(session, ids)
    # Pull in what a chosen technology REQUIRES, so the model sees the dependency.
    have = {e.slug for e in entries}
    required_targets = {
        r.target_technology_id
        for r in touching
        if r.relation_type == "REQUIRES" and r.source_technology.slug in have
        and r.target_technology.slug not in have
    }
    extras = [
        _entry(row, selection="requires")
        for row in repo.technologies_by_ids(session, required_targets)
    ][: params.max_required_extra]
    entries = entries + extras
    final = {e.slug for e in entries}
    relation_ids = {
        r.id for r in touching
        if r.source_technology.slug in final and r.target_technology.slug in final
    }
    relations = wk.order_relations(
        _relation(r) for r in touching if r.id in relation_ids
    )
    entries, relations, truncated = wk.fit_budget(
        entries, relations, gaps, wk.KnowledgeMode.RETRIEVAL,
        params.block_token_budget, params.list_cap, can_drop=True,
    )
    return wk.finalize(
        wk.RetrievalSnapshot(
            mode=wk.KnowledgeMode.RETRIEVAL,
            algorithm_version=wk.RETRIEVAL_ALGORITHM_VERSION,
            params=params,
            catalog_fingerprint=fingerprint,
            query_terms=terms,
            required_categories=required,
            entries=entries,
            relations=relations,
            coverage_gaps=gaps,
            truncated=truncated,
        )
    )


def _full_catalog(session, params, fingerprint) -> wk.RetrievalSnapshot:
    rows = repo.all_usable_technologies(session)
    entries = sorted(
        (_entry(row, selection="catalog") for row in rows),
        key=lambda e: (e.category, e.name.lower(), e.slug),
    )
    ids = {row.id for row in rows}
    relations = wk.order_relations(_relation(r) for r in repo.relations_touching(session, ids)
                                   if r.source_technology_id in ids and r.target_technology_id in ids)
    entries, relations, truncated = wk.fit_budget(
        entries, relations, [], wk.KnowledgeMode.FULL_CATALOG,
        params.full_catalog_token_budget, 2, can_drop=False,
    )
    return wk.finalize(
        wk.RetrievalSnapshot(
            mode=wk.KnowledgeMode.FULL_CATALOG,
            algorithm_version=wk.FULL_CATALOG_ALGORITHM_VERSION,
            params=params,
            catalog_fingerprint=fingerprint,
            entries=entries,
            relations=relations,
            truncated=truncated,
        )
    )
