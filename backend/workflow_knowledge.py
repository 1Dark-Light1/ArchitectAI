"""Knowledge Base retrieval for Technology Selection: pure logic, no database.

The database layer fetches rows; everything that decides *what the model is
shown* lives here so it is deterministic and testable without PostgreSQL:
query terms, required categories, ranking, limits, trimming, the context
payload and the content hash that makes a retrieval reproducible.

Nothing here invents facts: an entry carries only what the catalog stores, and
anything missing (versions, licences, benchmarks) is simply absent.
"""

from __future__ import annotations

import hashlib
import json
import re
from enum import Enum
from typing import Annotated, Any, Iterable, Sequence

from pydantic import BaseModel, ConfigDict, Field

from .workflow_models import (
    FindingCategory,
    FindingSeverity,
    PreliminaryReview,
    ProjectAnalysisOutput,
    ValidationFinding,
    WorkflowModel,
)

RETRIEVAL_ALGORITHM_VERSION = "kb-retrieval-1"
FULL_CATALOG_ALGORITHM_VERSION = "kb-full-catalog-1"


class KnowledgeMode(str, Enum):
    BASELINE = "baseline"  # no Knowledge Base at all
    RETRIEVAL = "retrieval"  # categories + full-text search
    FULL_CATALOG = "full_catalog"  # whole compact catalog (control mode)


class RetrievalParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    per_category: int = Field(default=5, ge=1)
    max_candidates: int = Field(default=24, ge=1)
    max_required_extra: int = Field(default=4, ge=0)
    max_query_terms: int = Field(default=40, ge=1)
    # Characters/4 is a provider-neutral approximation, not a tokenizer count.
    block_token_budget: int = Field(default=3500, ge=200)
    full_catalog_token_budget: int = Field(default=7000, ge=200)
    list_cap: int = Field(default=3, ge=1)


class RetrievalParamsV2(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    scoring: str = "facets-v2"
    per_category: int = Field(default=4, ge=1)  # directly evidenced entries
    relational_per_category: int = Field(default=3, ge=0)  # alternatives / companions
    languages_cap: int = Field(default=5, ge=1)  # implied Programming Languages
    min_per_category: int = Field(default=3, ge=1)  # below this, fallback fills up
    fallback_cap: int = Field(default=8, ge=1)  # no evidence at all: show up to this many
    max_candidates: int = Field(default=30, ge=1)
    max_required_extra: int = Field(default=4, ge=0)
    max_query_terms: int = Field(default=40, ge=1)
    block_token_budget: int = Field(default=4500, ge=200)
    full_catalog_token_budget: int = Field(default=7000, ge=200)
    list_cap: int = Field(default=3, ge=1)


class KbEntry(BaseModel):
    """A catalog technology as shown to the model (and stored in the snapshot)."""

    model_config = ConfigDict(extra="forbid")

    slug: str
    name: str
    category: str
    technology_type: str
    description: str
    info_status: str
    managed_by: str
    updated_at: str
    aliases: list[str] = Field(default_factory=list)
    advantages: list[str] = Field(default_factory=list)
    disadvantages: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    use_cases: list[str] = Field(default_factory=list)
    development_complexity: str | None = None
    license_type: str | None = None
    source_url: str | None = None
    # How it got here: "ranked", "fallback" (no text match), "requires" (pulled in).
    selection: str = "ranked"
    score: float = 0.0
    # v2 only: why the entry was shown (kept in the snapshot, not sent to the model).
    matched_on: list[str] | None = None


class KbRelation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str
    target: str
    relation_type: str
    compatibility_level: str | None = None
    description: str | None = None


class CoverageGap(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str
    reason: str  # category_not_in_catalog | no_active_entries | no_text_match | no_category_rule
    detail: str = ""


class RetrievalSnapshot(BaseModel):
    """Everything needed to reproduce, audit and replay one retrieval."""

    model_config = ConfigDict(extra="forbid")

    mode: KnowledgeMode
    algorithm_version: str
    params: Annotated[
        RetrievalParams | RetrievalParamsV2, Field(union_mode="left_to_right")
    ]
    catalog_fingerprint: str
    query_terms: list[str] = Field(default_factory=list)
    required_categories: list[str] = Field(default_factory=list)
    entries: list[KbEntry] = Field(default_factory=list)
    relations: list[KbRelation] = Field(default_factory=list)
    coverage_gaps: list[CoverageGap] = Field(default_factory=list)
    truncated: bool = False
    token_estimate: int = 0
    # v2 only: count by the run model's tokenizer (token_estimate stays characters / 4).
    tokens: int | None = None
    token_counter: str | None = None
    # v2 only: active project facets and their strength.
    facets: dict[str, float] | None = None
    content_sha256: str = ""

    def slugs(self) -> set[str]:
        return {entry.slug for entry in self.entries}

    def to_context(self) -> dict[str, Any]:
        """The only part of the snapshot the model sees."""
        return {
            "mode": self.mode.value,
            "usage_rules": USAGE_RULES,
            "entries": [_entry_context(entry) for entry in self.entries],
            "relations": [
                {k: v for k, v in relation.model_dump().items() if v is not None}
                for relation in self.relations
            ],
            "coverage_gaps": [gap.model_dump() for gap in self.coverage_gaps],
        }


USAGE_RULES = (
    "Catalog entries are the only Knowledge Base evidence. Mark a recommendation "
    "source=knowledge_base with its kb_slug only when the entry supports it; "
    "otherwise use source=general_knowledge. Never state versions, licences, "
    "benchmarks or compatibility that an entry or relation does not contain. "
    "Entries with info_status DRAFT are unreviewed. A coverage gap means the "
    "catalog has no evidence for that category."
)

_STOPWORDS = frozenset(
    """a an and are as at be but by can for from has have how i if in into is it its
    may of on or our should so that the their them then there these they this to
    use used user users want we what when where which will with would you your
    able allow also each every need needs must not only other over some such than
    via per new create manage application applications system systems project
    ensure provide support supports based include including using""".split()
)
_TOKEN = re.compile(r"[a-z0-9][a-z0-9+#.\-]*[a-z0-9+#]|[a-z0-9]")
_TSQUERY_SAFE = re.compile(r"[^a-z0-9]")

# keyword -> categories it implies; matched against the lowercase query tokens.
_CATEGORY_RULES: tuple[tuple[frozenset[str], tuple[str, ...]], ...] = (
    (
        frozenset({"web", "website", "browser", "portal", "dashboard", "frontend", "spa", "page", "pages"}),
        ("Frontend", "Backend", "Databases", "Programming Languages"),
    ),
    (
        frozenset({"api", "backend", "server", "service", "services", "microservice", "microservices", "rest", "graphql"}),
        ("Backend", "Databases", "Programming Languages"),
    ),
    (frozenset({"mobile", "ios", "android", "smartphone"}), ("Mobile", "Backend", "Databases")),
    (
        frozenset({"ai", "ml", "machine", "learning", "llm", "neural", "prediction", "recommendation", "model", "models"}),
        ("AI/ML", "Programming Languages"),
    ),
    (frozenset({"cloud", "hosting", "deploy", "deployment", "scalable", "scalability"}), ("Cloud", "Infrastructure")),
    (
        frozenset({"docker", "container", "containers", "kubernetes", "pipeline", "cicd", "ci", "release", "monitoring"}),
        ("DevOps", "Infrastructure"),
    ),
    (frozenset({"test", "tests", "testing", "quality", "qa"}), ("Testing",)),
)
_DEFAULT_CATEGORIES = ("Frontend", "Backend", "Databases")
_STATUS_WEIGHT = {"VERIFIED": 0.30, "DRAFT": 0.20, "NEEDS_REVIEW": 0.10}
_EXACT_BOOST = 0.50


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


def _analysis_texts(analysis: ProjectAnalysisOutput, description: str) -> list[str]:
    texts = [description, analysis.project_type, analysis.project_overview, analysis.purpose]
    texts += analysis.main_features
    texts += [r.description for r in analysis.functional_requirements]
    texts += [r.description for r in analysis.non_functional_requirements]
    texts += analysis.technical_constraints
    texts += analysis.business_constraints
    texts += analysis.external_integrations
    return [text for text in texts if text]


def query_text(analysis: ProjectAnalysisOutput, description: str) -> str:
    return "\n".join(_analysis_texts(analysis, description)).lower()


def derive_query_terms(
    analysis: ProjectAnalysisOutput, description: str, params: RetrievalParams
) -> list[str]:
    """Distinct meaningful tokens in order of first appearance (deterministic)."""
    seen: dict[str, None] = {}
    for token in tokenize(query_text(analysis, description)):
        if len(token) < 3 or token in _STOPWORDS or token.isdigit():
            continue
        seen.setdefault(token, None)
        if len(seen) >= params.max_query_terms:
            break
    return list(seen)


def to_tsquery_string(terms: Iterable[str]) -> str:
    """OR-query safe for ``to_tsquery``: letters and digits only."""
    safe = []
    for term in terms:
        cleaned = _TSQUERY_SAFE.sub("", term)
        if len(cleaned) >= 3:
            safe.append(cleaned)
    return " | ".join(dict.fromkeys(safe))


def required_categories(terms: Sequence[str]) -> tuple[list[str], bool]:
    """Categories the project needs; second value is True when a rule matched."""
    token_set = set(terms)
    wanted: dict[str, None] = {}
    matched = False
    for keywords, categories in _CATEGORY_RULES:
        if keywords & token_set:
            matched = True
            for category in categories:
                wanted.setdefault(category, None)
    if not matched:
        return list(_DEFAULT_CATEGORIES), False
    return list(wanted), True


def exact_match(entry_names: Iterable[str], text: str) -> bool:
    """True when a technology name/alias/slug appears as a whole word in text."""
    for name in entry_names:
        cleaned = name.strip().lower()
        if len(cleaned) < 2:
            continue
        if re.search(rf"(?<![a-z0-9]){re.escape(cleaned)}(?![a-z0-9])", text):
            return True
    return False


def score_entry(fts_rank: float, exact: bool, info_status: str) -> float:
    value = (
        float(fts_rank)
        + (_EXACT_BOOST if exact else 0.0)
        + _STATUS_WEIGHT.get(info_status, 0.0)
    )
    return round(value, 6)


def _entry_context(entry: KbEntry) -> dict[str, Any]:
    data = entry.model_dump(
        exclude={"score", "updated_at", "managed_by", "source_url", "matched_on"}
    )
    data["info_status"] = entry.info_status
    return {k: v for k, v in data.items() if v not in (None, [], "")}


def _estimate_tokens(value: Any) -> int:
    return max(1, len(json.dumps(value, ensure_ascii=False, separators=(",", ":"))) // 4)


def select_candidates(
    rows: Sequence[tuple[KbEntry, float, bool]],
    required: Sequence[str],
    params: RetrievalParams,
) -> tuple[list[KbEntry], list[CoverageGap]]:
    """Top ``per_category`` per required category, then the global cap.

    ``rows`` are (entry, fts_rank, exact_name_match) for active, non-deprecated
    technologies of the required categories.
    """
    gaps: list[CoverageGap] = []
    by_category: dict[str, list[KbEntry]] = {}
    for entry, rank, exact in rows:
        selection = "ranked" if (rank > 0 or exact) else "fallback"
        scored = entry.model_copy(
            update={"score": score_entry(rank, exact, entry.info_status), "selection": selection}
        )
        by_category.setdefault(entry.category, []).append(scored)

    chosen: list[KbEntry] = []
    leftovers: list[KbEntry] = []
    for category in required:
        entries = sorted(by_category.get(category, []), key=lambda e: (-e.score, e.slug))
        if not entries:
            gaps.append(CoverageGap(category=category, reason="no_active_entries"))
            continue
        top = entries[: params.per_category]
        chosen.extend(top)
        leftovers.extend(entries[params.per_category :])
        if all(e.selection == "fallback" for e in top):
            gaps.append(
                CoverageGap(
                    category=category,
                    reason="no_text_match",
                    detail="Entries were added by status only, not by relevance.",
                )
            )
    if len(chosen) > params.max_candidates:
        keep_first = {}
        for entry in chosen:  # one best entry per category always stays
            keep_first.setdefault(entry.category, entry.slug)
        protected = set(keep_first.values())
        rest = sorted(
            (e for e in chosen if e.slug not in protected), key=lambda e: (-e.score, e.slug)
        )
        room = max(0, params.max_candidates - len(protected))
        chosen = [e for e in chosen if e.slug in protected] + rest[:room]
    order = {name: index for index, name in enumerate(required)}
    chosen.sort(key=lambda e: (order.get(e.category, len(order)), -e.score, e.slug))
    return chosen, gaps


def order_relations(relations: Iterable[KbRelation]) -> list[KbRelation]:
    """Deduplicate symmetric pairs and order deterministically."""
    result: dict[tuple[str, str, str], KbRelation] = {}
    for relation in relations:
        source, target = relation.source, relation.target
        if relation.relation_type in {"ALTERNATIVE_TO", "COMPATIBLE_WITH", "INCOMPATIBLE_WITH"}:
            source, target = sorted((source, target))
            relation = relation.model_copy(update={"source": source, "target": target})
        result.setdefault((source, target, relation.relation_type), relation)
    return [result[key] for key in sorted(result)]


def _trim_entry(entry: KbEntry, cap: int, drop_use_cases: bool) -> KbEntry:
    return entry.model_copy(
        update={
            "advantages": entry.advantages[:cap],
            "disadvantages": entry.disadvantages[:cap],
            "limitations": entry.limitations[:cap],
            "use_cases": [] if drop_use_cases else entry.use_cases[:cap],
        }
    )


def fit_budget(
    entries: list[KbEntry],
    relations: list[KbRelation],
    gaps: list[CoverageGap],
    mode: KnowledgeMode,
    budget: int,
    list_cap: int,
    can_drop: bool,
    measure: Any = None,
) -> tuple[list[KbEntry], list[KbRelation], bool]:
    """Shrink the payload until it fits; returns (entries, relations, truncated)."""

    def size(current: list[KbEntry], rels: list[KbRelation]) -> int:
        probe = RetrievalSnapshot.model_construct(
            mode=mode, entries=current, relations=rels, coverage_gaps=gaps
        )
        return (measure or _estimate_tokens)(probe.to_context())

    current = [_trim_entry(e, list_cap, False) for e in entries]
    truncated = current != entries
    if size(current, relations) <= budget:
        return current, relations, truncated
    truncated = True
    current = [_trim_entry(e, 2, True) for e in entries]
    if size(current, relations) <= budget:
        return current, relations, truncated
    # Relation prose is secondary to the relation type and endpoints.
    relations = [r.model_copy(update={"description": None}) for r in relations]
    if size(current, relations) <= budget:
        return current, relations, truncated
    current = [_trim_entry(e, 1, True) for e in entries]
    while can_drop and size(current, relations) > budget and len(current) > 1:
        # drop the weakest non-protected entry (never the best of its category)
        best = {}
        for e in current:
            if e.category not in best or (-e.score, e.slug) < (-best[e.category].score, best[e.category].slug):
                best[e.category] = e
        protected = {e.slug for e in best.values()}
        droppable = [e for e in current if e.slug not in protected]
        if not droppable:
            break
        victim = min(droppable, key=lambda e: (e.score, e.slug))
        current = [e for e in current if e.slug != victim.slug]
        kept = {e.slug for e in current}
        relations = [r for r in relations if r.source in kept and r.target in kept]
    return current, relations, truncated


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def content_hash(snapshot: RetrievalSnapshot) -> str:
    payload = snapshot.model_dump(mode="json", exclude={"content_sha256"})
    # Fields added by v2 are omitted while unset, so v1 snapshots keep the hash
    # they were stored with.
    for name in ("facets", "tokens", "token_counter"):
        if payload.get(name) is None:
            payload.pop(name, None)
    for entry in payload.get("entries", []):
        if entry.get("matched_on") is None:
            entry.pop("matched_on", None)
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def finalize(snapshot: RetrievalSnapshot, measure: Any = None, counter: str | None = None) -> RetrievalSnapshot:
    update: dict[str, Any] = {"token_estimate": _estimate_tokens(snapshot.to_context())}
    if measure is not None:
        update["tokens"] = measure(snapshot.to_context())
        update["token_counter"] = counter
    snapshot = snapshot.model_copy(update=update)
    return snapshot.model_copy(update={"content_sha256": content_hash(snapshot)})


def catalog_fingerprint(rows: Iterable[tuple[str, str, str, str]]) -> str:
    """Hash of (slug, updated_at, info_status, managed_by) of the whole catalog."""
    return hashlib.sha256(canonical_json(sorted(rows)).encode("utf-8")).hexdigest()


# --- prompt wiring and deterministic checks (used by the engine) -------------

KB_PROMPT_INSTRUCTIONS = (
    "For every item in technologies set source to knowledge_base (and kb_slug to "
    "the catalog entry's slug) only when that entry supports the recommendation; "
    "set source to general_knowledge otherwise and do not attribute catalog "
    "evidence to it. State no version, licence, benchmark or compatibility fact "
    "that the entries and relations below do not contain. Explain why each "
    "technology fits this project's requirements and mention relevant "
    "alternatives from the catalog."
)
HIDDEN_KB_FIELDS = ("source", "kb_slug")


def strip_empty_kb_fields(dumped: dict[str, Any]) -> dict[str, Any]:
    """Drop unset KB fields from a dumped Technology Selection result.

    Keeps the baseline prompt identical to the one built before the fields existed.
    """
    for technology in dumped.get("technologies", []) or []:
        for name in HIDDEN_KB_FIELDS:
            if technology.get(name) is None:
                technology.pop(name, None)
    return dumped


def prompt_schema(model: type[BaseModel], with_knowledge: bool) -> dict[str, Any]:
    """JSON schema shown to the model; KB fields only appear in KB runs."""
    schema = model.model_json_schema()
    if with_knowledge:
        return schema
    choice = schema.get("$defs", {}).get("TechnologyChoice")
    if choice is not None:
        for name in HIDDEN_KB_FIELDS:
            choice.get("properties", {}).pop(name, None)
    return schema


def knowledge_findings(
    generated_result: WorkflowModel, snapshot: RetrievalSnapshot | None
) -> list[ValidationFinding]:
    """Deterministic checks of a Technology Selection result against the snapshot."""
    technologies = getattr(generated_result, "technologies", None) or []
    findings: list[ValidationFinding] = []

    def finding(severity: FindingSeverity, text: str) -> None:
        findings.append(
            ValidationFinding(
                category=FindingCategory.OTHER, severity=severity, description=text
            )
        )

    entries = {} if snapshot is None else {e.slug: e for e in snapshot.entries}
    for choice in technologies:
        label = f"{choice.category}: {choice.recommended}"
        claims_kb = choice.source == "knowledge_base" or choice.kb_slug
        if snapshot is None:
            if claims_kb:
                finding(
                    FindingSeverity.BLOCKING,
                    f"{label} claims Knowledge Base evidence, but none was supplied.",
                )
            continue
        if choice.source is None:
            finding(
                FindingSeverity.NON_BLOCKING,
                f"{label} does not state its source (knowledge_base or general_knowledge).",
            )
            continue
        if choice.source != "knowledge_base":
            continue
        entry = entries.get(choice.kb_slug or "")
        if entry is None:
            finding(
                FindingSeverity.BLOCKING,
                f"{label} cites kb_slug '{choice.kb_slug}', which is not in the supplied "
                "Knowledge Base context.",
            )
            continue
        names = {entry.name.lower(), entry.slug, *(a.lower() for a in entry.aliases)}
        recommended = choice.recommended.lower()
        if not any(name in recommended for name in names):
            finding(
                FindingSeverity.NON_BLOCKING,
                f"{label} cites '{entry.slug}', whose name does not appear in the recommendation.",
            )
    return findings


def apply_knowledge_findings(
    review: PreliminaryReview,
    generated_result: WorkflowModel,
    snapshot: RetrievalSnapshot | None,
) -> PreliminaryReview:
    """Add the deterministic findings; the unchanged gate then decides the outcome."""
    extra = knowledge_findings(generated_result, snapshot)
    if not extra:
        return review
    return review.model_copy(update={"findings": [*review.findings, *extra]})
