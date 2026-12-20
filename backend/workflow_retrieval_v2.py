"""Retrieval scoring v2 (``kb-retrieval-2``): pure logic, no database.

Why v1 failed (see ``docs/retrieval-v2.md``): it ranked technologies by how well
the *domain words* of the project ("events", "students", "calendars") matched
catalog prose.  Those words say nothing about which technology fits, so the
scores were noise, ties were broken alphabetically and the per-category cut
dropped whatever came last (nestjs, spring-boot, typescript).

v2 separates three questions:

1. What does the project technically need?  Cue words in the Stage 1 result
   switch on *facets* (web, mobile, api, data records, search, ...).  A facet
   knows which catalog categories it concerns and which technology-side terms
   describe a fit.  Nothing here names a technology.
2. Which technologies show evidence for it?  Explicit mentions (name, slug,
   non-ambiguous alias), full-text matches of the facet terms against the
   catalog's ``search_vector`` (the SQL layer computes one rank per facet), and
   relations to technologies that already have direct evidence: alternatives
   (same category, so choices can be compared) and compatible/required
   technologies (so a framework brings its language).
3. Where is the evidence missing?  A required category without any directly
   relevant candidate is reported as a coverage gap even if it has records, and
   is then shown in full (up to a cap) instead of being cut arbitrarily.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

from .workflow_knowledge import (
    CoverageGap,
    KbEntry,
    KbRelation,
    RetrievalParamsV2,
    tokenize,
)
from .workflow_models import ProjectAnalysisOutput

RETRIEVAL_V2_VERSION = "kb-retrieval-2"


@dataclass(frozen=True)
class Facet:
    name: str
    cues: frozenset[str]  # stemmed tokens that switch the facet on
    tech_terms: tuple[str, ...]  # technology-side terms for the full-text query
    categories: tuple[str, ...]  # catalog categories the facet concerns


def _stem(token: str) -> str:
    if len(token) > 3 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _cues(*words: str) -> frozenset[str]:
    return frozenset(_stem(word) for word in words)


FACETS: tuple[Facet, ...] = (
    Facet(
        "web",
        _cues("web", "website", "browser", "portal", "webapp", "online", "frontend",
              "spa", "page", "dashboard", "webpage"),
        ("web", "browser", "page", "single", "site", "interactive", "frontend"),
        ("Frontend", "Backend", "Databases", "Programming Languages"),
    ),
    Facet(
        "mobile",
        _cues("mobile", "ios", "android", "smartphone", "tablet", "iphone"),
        ("mobile", "ios", "android"),
        ("Mobile", "Backend", "Databases", "Programming Languages"),
    ),
    Facet(
        "api_backend",
        _cues("api", "rest", "graphql", "backend", "server", "service", "microservice",
              "endpoint", "webhook"),
        ("api", "rest", "service", "microservice", "backend", "server"),
        ("Backend", "Databases", "Programming Languages"),
    ),
    Facet(
        "data_records",
        _cues("registration", "register", "account", "order", "payment", "booking",
              "reservation", "inventory", "invoice", "transaction", "schedule",
              "calendar", "appointment", "ticket", "enrollment", "profile", "customer"),
        ("transactional", "relational", "sql"),
        ("Databases",),
    ),
    Facet(
        "search",
        _cues("search", "find", "discover", "filter", "lookup", "index", "full-text",
              "fulltext"),
        ("search", "full", "text", "index"),
        ("Databases",),
    ),
    Facet(
        "messaging",
        _cues("notification", "notify", "email", "sms", "push", "alert", "message",
              "messaging", "chat", "queue", "background", "async", "reminder",
              "communicate", "communication", "realtime", "real-time", "live"),
        ("queue", "cache", "session", "async", "messaging", "realtime"),
        ("Databases", "Backend"),
    ),
    Facet(
        "ai_ml",
        _cues("ai", "ml", "machine", "learning", "llm", "nlp", "neural", "prediction",
              "recommendation", "classification", "chatbot", "gpt", "inference",
              "training", "deep"),
        ("model", "training", "inference", "classification", "learning", "deep",
         "pretrained", "text"),
        ("AI/ML", "Programming Languages"),
    ),
    Facet(
        "cloud_hosting",
        _cues("cloud", "hosting", "host", "deploy", "deployment", "scalable",
              "scalability", "autoscaling", "serverless", "saas"),
        ("hosting", "cloud", "scalable", "infrastructure", "deploy"),
        ("Cloud", "Infrastructure"),
    ),
    Facet(
        "containers_devops",
        _cues("docker", "container", "kubernetes", "k8s", "pipeline", "ci", "cd", "cicd",
              "release", "monitoring", "observability", "metric", "alerting", "devops",
              "orchestration"),
        ("continuous", "container", "pipeline", "metric", "observability",
         "orchestration", "delivery", "dashboard", "automation"),
        ("DevOps", "Infrastructure"),
    ),
    Facet(
        "testing",
        _cues("test", "testing", "qa", "quality", "e2e", "regression", "coverage"),
        ("test", "unit", "end", "automation"),
        ("Testing",),
    ),
    Facet(
        "enterprise_scale",
        _cues("enterprise", "large", "scale", "microservices", "high-load", "million",
              "mission-critical", "compliance", "long-lived"),
        ("enterprise", "large", "microservice", "long", "scalable"),
        ("Backend",),
    ),
    Facet(
        "rapid_prototype",
        _cues("prototype", "mvp", "quick", "rapid", "startup", "simple", "lightweight",
              "hackathon"),
        ("prototype", "rapid", "small", "lightweight"),
        ("Backend",),
    ),
    Facet(
        "content",
        _cues("content", "blog", "cms", "article", "media", "publishing"),
        ("content", "site", "server", "rendered"),
        ("Frontend", "Backend"),
    ),
    Facet(
        "analytics",
        _cues("analytics", "report", "reporting", "statistics", "insight", "aggregation"),
        ("analytical", "analytics", "log", "aggregation"),
        ("Databases",),
    ),
)
FACET_BY_NAME = {facet.name: facet for facet in FACETS}
_LANGUAGE_CATEGORY = "Programming Languages"
_LANGUAGE_DRIVERS = {"Frontend", "Backend", "Mobile", "AI/ML"}
# Single words that are also ordinary English: only a longer form counts as a mention.
_AMBIGUOUS_NAMES = frozenset(
    {"go", "next", "nest", "spring", "elastic", "swift", "rust", "moby", "azure", "ts", "js", "py", "rn", "tf"}
)
_SOURCE_WEIGHT = {"primary": 2.0, "secondary": 1.0}
_EXPLICIT_SCORE = 3.0
_STATUS_WEIGHT = {"VERIFIED": 0.15, "DRAFT": 0.05, "NEEDS_REVIEW": 0.02}


def _weighted_texts(analysis: ProjectAnalysisOutput, description: str) -> list[tuple[str, str]]:
    """(text, weight class): technology-facing fields count double."""
    primary = [analysis.project_type, *analysis.technical_constraints,
               *(r.description for r in analysis.non_functional_requirements),
               *analysis.external_integrations, *analysis.business_constraints]
    secondary = [description, analysis.project_overview, analysis.purpose,
                 *analysis.main_features,
                 *(r.description for r in analysis.functional_requirements)]
    return [(t, "primary") for t in primary if t] + [(t, "secondary") for t in secondary if t]


def facet_hits(
    analysis: ProjectAnalysisOutput, description: str
) -> dict[str, dict[str, Any]]:
    """Active facets with their strength (0-1) and the cue words that triggered them."""
    best: dict[tuple[str, str], float] = {}
    for text, klass in _weighted_texts(analysis, description):
        for token in tokenize(text):
            pieces = {token, *token.split("-")} if "-" in token else {token}
            for piece in pieces:
                stem = _stem(piece)
                for facet in FACETS:
                    if stem in facet.cues:
                        key = (facet.name, stem)
                        best[key] = max(best.get(key, 0.0), _SOURCE_WEIGHT[klass])
    hits: dict[str, dict[str, Any]] = {}
    for (name, cue), weight in best.items():
        entry = hits.setdefault(name, {"weight": 0.0, "cues": []})
        entry["weight"] += weight
        entry["cues"].append(cue)
    result = {}
    for name in (f.name for f in FACETS):  # stable order
        if name in hits:
            total = hits[name]["weight"]
            result[name] = {"strength": round(min(1.0, total / 3.0), 4), "cues": sorted(hits[name]["cues"])}
    return result


def facet_tsquery(facet: Facet) -> str:
    return " | ".join(dict.fromkeys(re.sub(r"[^a-z0-9]", "", t) for t in facet.tech_terms if t))


def explicit_names(entry: KbEntry) -> list[str]:
    names = [entry.name, entry.slug, *entry.aliases]
    return [
        name.strip().lower()
        for name in names
        if len(name.strip()) >= 2 and name.strip().lower() not in _AMBIGUOUS_NAMES
    ]


def mentioned(entry: KbEntry, text: str) -> bool:
    return any(
        re.search(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", text)
        for name in explicit_names(entry)
    )


@dataclass
class Row:
    entry: KbEntry
    explicit: bool
    # facet name -> (rank, matched) from the catalog search_vector
    facets: dict[str, tuple[float, bool]] = field(default_factory=dict)
    base: float = 0.0
    direct: bool = False
    matched_on: list[str] = field(default_factory=list)
    relational: float = 0.0
    degree: int = 0


@dataclass
class V2Result:
    entries: list[KbEntry]
    gaps: list[CoverageGap]
    required_categories: list[str]
    facets: dict[str, float]


def required_categories_v2(active: dict[str, dict[str, Any]]) -> tuple[list[str], list[str], bool]:
    """(required categories, implied-only categories, whether any facet was active)."""
    wanted: dict[str, None] = {}
    for name in active:
        for category in FACET_BY_NAME[name].categories:
            if category != _LANGUAGE_CATEGORY:
                wanted.setdefault(category, None)
    implied: list[str] = []
    if not wanted:
        for category in ("Frontend", "Backend", "Databases"):
            wanted.setdefault(category, None)
        wanted_list = list(wanted)
        used = False
    else:
        wanted_list = list(wanted)
        used = True
    if _LANGUAGE_DRIVERS & set(wanted_list):
        wanted_list.append(_LANGUAGE_CATEGORY)
        implied.append(_LANGUAGE_CATEGORY)
    return wanted_list, implied, used


def _gated(facet: Facet, category: str) -> bool:
    return category in facet.categories


def select_v2(
    rows: Sequence[Row],
    relations: Iterable[KbRelation],
    active: dict[str, dict[str, Any]],
    params: RetrievalParamsV2,
    input_gaps: Sequence[CoverageGap] = (),
) -> V2Result:
    """Deterministic selection; ``rows`` must cover every usable catalog entry."""
    relations = list(relations)
    by_slug = {row.entry.slug: row for row in rows}
    required, implied, facets_used = required_categories_v2(active)
    gaps: list[CoverageGap] = list(input_gaps)
    if not facets_used:
        gaps.append(
            CoverageGap(
                category="*",
                reason="no_category_rule",
                detail="No project cue matched a facet; default categories were used.",
            )
        )

    degree: dict[str, int] = {}
    for relation in relations:
        for slug in (relation.source, relation.target):
            degree[slug] = degree.get(slug, 0) + 1
    for row in rows:
        row.degree = degree.get(row.entry.slug, 0)

    # 1. direct evidence
    for row in rows:
        score = 0.0
        matched: list[str] = []
        if row.explicit:
            score += _EXPLICIT_SCORE
            matched.append("explicit_mention")
        for name, hit in active.items():
            facet = FACET_BY_NAME[name]
            rank, ok = row.facets.get(name, (0.0, False))
            if ok and _gated(facet, row.entry.category):
                score += hit["strength"] * (1.0 + rank)
                matched.append(f"facet:{name}")
        row.direct = bool(matched)
        row.base = round(score + _STATUS_WEIGHT.get(row.entry.info_status, 0.0), 6)
        row.matched_on = matched

    # 2. leaders per required category (directly evidenced, best first)
    leaders: list[Row] = []
    for category in required:
        direct = sorted(
            (r for r in rows if r.entry.category == category and r.direct),
            key=lambda r: (-r.base, r.entry.slug),
        )
        leaders.extend(direct[: params.per_category])
    leader_slugs = {r.entry.slug for r in leaders}

    # 3. relational evidence from leaders (alternatives, companions, requirements)
    for relation in sorted(relations, key=lambda r: (r.source, r.target, r.relation_type)):
        a, b = by_slug.get(relation.source), by_slug.get(relation.target)
        if a is None or b is None:
            continue
        pairs: list[tuple[Row, Row, str]] = []
        if relation.relation_type == "ALTERNATIVE_TO":
            if a.entry.category == b.entry.category:
                pairs = [(a, b, "alternative_of"), (b, a, "alternative_of")]
        elif relation.relation_type == "COMPATIBLE_WITH":
            pairs = [(a, b, "compatible_with"), (b, a, "compatible_with")]
        elif relation.relation_type == "REQUIRES":
            pairs = [(a, b, "required_by")]  # the dependency of a leader
        for leader, other, label in pairs:
            if leader.entry.slug not in leader_slugs or other.entry.slug in leader_slugs:
                continue
            weight = 0.5 if label == "alternative_of" else 0.7
            other.relational = max(other.relational, round(weight * leader.base, 6))
            tag = f"{label}:{leader.entry.slug}"
            if tag not in other.matched_on:
                other.matched_on.append(tag)
            other.matched_on.sort()

    # 4. choose per category
    chosen: dict[str, tuple[Row, str]] = {}

    def pick(row: Row, selection: str) -> None:
        chosen.setdefault(row.entry.slug, (row, selection))

    for category in required:
        in_cat = [r for r in rows if r.entry.category == category]
        is_implied = category in implied
        direct = sorted((r for r in in_cat if r.direct), key=lambda r: (-r.base, r.entry.slug))
        explicit = [r for r in direct if r.explicit]
        if not in_cat:
            gaps.append(CoverageGap(category=category, reason="no_active_entries"))
            continue
        # A cue that matches most of a category does not single anything out, so
        # cutting by score would be arbitrary: show the whole category and say so.
        diffuse = (
            not is_implied
            and not explicit
            and bool(direct)
            and len(direct) * 2 > len(in_cat)
        )
        if diffuse:
            for row in direct:
                pick(row, "direct")
            for row in sorted(
                (r for r in in_cat if not r.direct), key=lambda r: (-r.degree, r.entry.slug)
            )[: max(0, params.fallback_cap - len(direct))]:
                pick(row, "fallback")
            gaps.append(
                CoverageGap(
                    category=category,
                    reason="weak_match",
                    detail=(
                        f"Project cues match {len(direct)} of {len(in_cat)} entries, so they do "
                        "not single any out; the category is shown in full."
                    ),
                )
            )
            continue
        kept = direct[: params.per_category]
        if kept:  # never cut inside a near-tie
            floor = 0.8 * kept[-1].base
            kept += [r for r in direct[params.per_category :] if r.base >= floor]
        for row in kept:
            pick(row, "direct")
        cap = params.languages_cap if is_implied else params.relational_per_category
        related = sorted(
            (r for r in in_cat if not r.direct and r.relational > 0),
            key=lambda r: (-r.relational, r.entry.slug),
        )
        for row in related[:cap]:
            pick(row, "relational")
        if is_implied:
            continue  # languages follow the frameworks; no relevance claim to make
        have = [s_ for s_, (r, _) in chosen.items() if r.entry.category == category]
        if not direct:
            gaps.append(
                CoverageGap(
                    category=category,
                    reason="no_relevant_match",
                    detail=(
                        "No project cue singles out an entry in this category; entries are "
                        "shown without a relevance ranking."
                    ),
                )
            )
            target = params.fallback_cap
        elif len(direct) < params.min_per_category:
            gaps.append(
                CoverageGap(
                    category=category,
                    reason="weak_match",
                    detail=f"Only {len(direct)} entr{'y' if len(direct) == 1 else 'ies'} matched the project cues.",
                )
            )
            target = params.min_per_category
        else:
            target = 0
        if len(have) < target:
            filler = sorted(
                (r for r in in_cat if r.entry.slug not in chosen),
                key=lambda r: (-r.degree, r.entry.slug),
            )
            for row in filler[: target - len(have)]:
                pick(row, "fallback")

    # 4b. a language that a shown framework, library or tool is built on or works with
    if implied:
        language_category = implied[0]
        support: dict[str, set[str]] = {}
        for relation in relations:
            if relation.relation_type == "REQUIRES":
                pairs = [(relation.source, relation.target)]
            elif relation.relation_type == "COMPATIBLE_WITH":
                pairs = [(relation.source, relation.target), (relation.target, relation.source)]
            else:
                continue
            for owner, language in pairs:
                row = by_slug.get(language)
                if (
                    row is not None
                    and row.entry.category == language_category
                    and language not in chosen
                    and owner in chosen
                    and chosen[owner][0].entry.category != language_category
                ):
                    support.setdefault(language, set()).add(owner)
        shown_languages = sum(
            1 for r, _ in chosen.values() if r.entry.category == language_category
        )
        for language in sorted(support, key=lambda slug: (-len(support[slug]), slug)):
            if shown_languages >= params.languages_cap:
                break
            row = by_slug[language]
            row.matched_on = sorted({*row.matched_on, *(f"compatible_with:{o}" for o in support[language])})
            row.relational = max(row.relational, 0.1 * len(support[language]))
            pick(row, "relational")
            shown_languages += 1

    # 5. what chosen entries REQUIRE (outside the required categories too)
    extras = 0
    for relation in sorted(relations, key=lambda r: (r.source, r.target)):
        if relation.relation_type != "REQUIRES" or extras >= params.max_required_extra:
            continue
        if relation.source in chosen and relation.target not in chosen:
            target_row = by_slug.get(relation.target)
            if target_row is not None:
                tag = f"required_by:{relation.source}"
                if tag not in target_row.matched_on:
                    target_row.matched_on.append(tag)
                pick(target_row, "requires")
                extras += 1

    # 6. global cap; the best entry of each category is protected
    selected = list(chosen.values())
    if len(selected) > params.max_candidates:
        protected: set[str] = set()
        for category in required:
            best = sorted(
                (r for r, _ in selected if r.entry.category == category),
                key=lambda r: (-(r.base or r.relational), r.entry.slug),
            )
            if best:
                protected.add(best[0].entry.slug)
        rank = {"direct": 0, "relational": 1, "requires": 2, "fallback": 3}
        rest = sorted(
            (item for item in selected if item[0].entry.slug not in protected),
            key=lambda item: (rank[item[1]], -(item[0].base or item[0].relational), item[0].entry.slug),
        )
        room = max(0, params.max_candidates - len(protected))
        keep = protected | {item[0].entry.slug for item in rest[:room]}
        selected = [item for item in selected if item[0].entry.slug in keep]

    order = {name: i for i, name in enumerate(required)}
    kind = {"direct": 0, "relational": 1, "requires": 2, "fallback": 3}
    selected.sort(
        key=lambda item: (
            order.get(item[0].entry.category, len(order)),
            kind[item[1]],
            -(item[0].base or item[0].relational),
            item[0].entry.slug,
        )
    )
    entries = [
        row.entry.model_copy(
            update={
                "selection": selection,
                "score": round(row.base if row.direct else row.relational, 6),
                "matched_on": list(row.matched_on),
            }
        )
        for row, selection in selected
    ]
    return V2Result(
        entries=entries,
        gaps=gaps,
        required_categories=required,
        facets={name: hit["strength"] for name, hit in active.items()},
    )


def input_signal_gaps(analysis: ProjectAnalysisOutput) -> list[CoverageGap]:
    """Say so when Stage 1 gave retrieval little to work with."""
    missing = []
    if not analysis.non_functional_requirements:
        missing.append("non-functional requirements")
    if not analysis.external_integrations:
        missing.append("external integrations")
    if len(analysis.technical_constraints) == 0:
        missing.append("technical constraints")
    if len(missing) < 2:
        return []
    return [
        CoverageGap(
            category="*",
            reason="underspecified_input",
            detail="Project Analysis has no " + ", ".join(missing)
            + "; technology evidence is limited to the project type and features.",
        )
    ]
