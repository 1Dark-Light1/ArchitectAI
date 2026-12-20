"""Deterministic fake provider for tests and offline CLI runs.

It inspects ``EXPECTED_OUTPUT_MODEL`` in the user prompt and returns a minimal
but schema-valid JSON document for that model, so the whole seven-stage
workflow can be exercised without calling a paid API.
"""

from __future__ import annotations

import json
import re
from typing import Any

_MODEL_RE = re.compile(r"EXPECTED_OUTPUT_MODEL:\s*(\w+)")

_STAGE_ANALYSIS: dict[str, Any] = {
    "summary": "The project is a small web application with user accounts and a catalog.",
    "relevant_requirements": [
        "Users can register and sign in",
        "Users can browse and search products",
    ],
    "constraints": ["Runs in a web browser"],
    "missing_information": ["Expected traffic volume is not specified"],
    "assumptions": ["A single deployment region is acceptable"],
    "relevant_previous_stage_ids": [],
}

_VALIDATION: dict[str, Any] = {
    "summary": "No blocking issues were found in this result.",
    "checks": [
        {"area": "completeness", "status": "clear"},
        {"area": "requirements", "status": "clear"},
        {"area": "internal_consistency", "status": "clear"},
        {"area": "assumptions", "status": "clear"},
        {"area": "previous_stage_consistency", "status": "clear"},
    ],
    "findings": [],
    "unresolved_warnings": [],
    "unresolved_assumptions": [],
    "warnings": [],
}

_RESPONSES: dict[str, dict[str, Any]] = {
    "StageAnalysis": _STAGE_ANALYSIS,
    "PreliminaryReview": _VALIDATION,
    "ProjectAnalysisOutput": {
        "project_overview": "An e-commerce web application for selling clothes.",
        "project_type": "Web application",
        "purpose": "Let customers browse and buy clothes online.",
        "target_users": ["Customers", "Store administrator"],
        "functional_requirements": [
            {
                "description": "Users can register and sign in",
                "priority": "high",
                "source": "project description",
            },
            {
                "description": "Users can browse and search products",
                "priority": "high",
                "source": "project description",
            },
        ],
        "non_functional_requirements": [
            {
                "description": "Pages load in under two seconds on a typical connection",
                "priority": "medium",
                "source": "assumption",
            }
        ],
        "main_features": ["Registration", "Product catalog", "Shopping cart"],
        "technical_constraints": ["Browser-based client"],
        "business_constraints": ["Small initial budget"],
        "external_integrations": ["Payment provider"],
        "complexity_assessment": "Medium",
        "missing_information": ["The payment provider is not specified"],
        "assumptions": ["A single currency is used"],
    },
    "TechnologySelectionOutput": {
        "technologies": [
            {
                "category": "Frontend",
                "recommended": "React",
                "description": "Component-based UI library",
                "rationale": "Mature ecosystem and a good fit for a catalog UI.",
                "advantages": ["Large ecosystem", "Reusable components"],
                "disadvantages": ["Requires build tooling"],
                "limitations": ["Client-side rendering needs care for SEO"],
                "alternatives": [
                    {
                        "name": "Vue",
                        "advantages": ["Gentle learning curve"],
                        "disadvantages": ["Smaller hiring pool"],
                        "reason_not_selected": "The team already knows React.",
                    }
                ],
                "compatibility_notes": ["Works with Vite and TypeScript"],
            },
            {
                "category": "Backend",
                "recommended": "FastAPI",
                "description": "Python web framework",
                "rationale": "Typed request/response models match the requirements.",
                "advantages": ["Async support", "OpenAPI generation"],
                "disadvantages": ["Smaller ecosystem than Django"],
                "limitations": [],
                "alternatives": [],
                "compatibility_notes": ["Pairs with PostgreSQL and SQLAlchemy"],
            },
            {
                "category": "Database",
                "recommended": "PostgreSQL",
                "description": "Relational database",
                "rationale": "Strong integrity guarantees for orders and payments.",
                "advantages": ["ACID transactions", "Rich indexing"],
                "disadvantages": ["More operational effort than SQLite"],
                "limitations": [],
                "alternatives": [],
                "compatibility_notes": ["Used through SQLAlchemy"],
            },
        ],
        "overall_justification": "A conventional web stack covers the stated requirements.",
    },
    "ArchitectureDesignOutput": {
        "architectural_style": "Layered client-server",
        "components": [
            {
                "id": "web_client",
                "name": "Web client",
                "responsibility": "Renders the catalog and sends API requests.",
                "technologies": ["React"],
            },
            {
                "id": "api_service",
                "name": "API service",
                "responsibility": "Handles business logic and data access.",
                "technologies": ["FastAPI"],
            },
        ],
        "connections": [
            {
                "source_component_id": "web_client",
                "target_component_id": "api_service",
                "communication": "HTTPS / JSON",
                "data_flow": "Catalog queries and order submissions",
            }
        ],
        "external_integrations": ["Payment provider"],
        "scalability_considerations": ["Stateless API allows horizontal scaling"],
        "maintainability_considerations": ["Layered structure isolates UI from data access"],
    },
    "DatabaseDesignOutput": {
        "database_technology": "PostgreSQL",
        "entities": [
            {
                "name": "users",
                "purpose": "Stores customer accounts.",
                "fields": [
                    {
                        "name": "id",
                        "data_type": "uuid",
                        "nullable": False,
                        "primary_key": True,
                        "constraints": ["default gen_random_uuid()"],
                    },
                    {
                        "name": "email",
                        "data_type": "varchar(255)",
                        "nullable": False,
                        "primary_key": False,
                        "constraints": ["unique"],
                    },
                    {
                        "name": "password_hash",
                        "data_type": "text",
                        "nullable": False,
                        "primary_key": False,
                        "constraints": [],
                    },
                ],
            }
        ],
        "relationships": [],
        "indexes": ["unique index on lower(email)"],
        "data_integrity_rules": ["Email must be unique"],
    },
    "ApiDesignOutput": {
        "style": "REST",
        "base_path": "/api/v1",
        "endpoints": [
            {
                "method": "POST",
                "path": "/users",
                "purpose": "Register a new customer.",
                "parameters": {},
                "request_schema": {
                    "email": "string",
                    "password": "string",
                },
                "response_schema": {"id": "uuid", "email": "string"},
                "status_codes": [201, 400, 409],
                "authentication": "none",
                "authorization": "none",
            },
            {
                "method": "GET",
                "path": "/products",
                "purpose": "List products in the catalog.",
                "parameters": {"page": "integer"},
                "request_schema": {},
                "response_schema": {"items": "array"},
                "status_codes": [200],
                "authentication": "none",
                "authorization": "none",
            },
        ],
        "documentation_requirements": ["OpenAPI 3.1 document"],
        "not_applicable_reason": None,
    },
    "SecurityAnalysisOutput": {
        "assessment_summary": "The main risks are credential handling and payment data.",
        "risks": [
            {
                "title": "Weak password storage",
                "classification": "potential",
                "severity": "high",
                "impact": "Credential theft if hashes are reversible.",
                "mitigation": "Use Argon2id with per-user salts.",
                "related_components": ["api_service"],
            },
            {
                "title": "Missing rate limiting on login",
                "classification": "recommendation",
                "severity": "medium",
                "impact": "Brute-force attacks.",
                "mitigation": "Add per-IP and per-account rate limits.",
                "related_components": ["api_service"],
            },
        ],
        "authentication_recommendations": ["JWT access tokens with short lifetime"],
        "authorization_recommendations": ["Role checks on administrative routes"],
        "data_protection_recommendations": ["TLS everywhere, encrypt backups"],
        "security_monitoring_recommendations": ["Log authentication failures"],
    },
    "DevelopmentPlanOutput": {
        "phases": [
            {
                "name": "Foundation",
                "outcome": "Project skeleton with authentication.",
                "tasks": [
                    {
                        "title": "Set up repository and CI",
                        "description": "Initialize the monorepo and test pipeline.",
                        "depends_on": [],
                        "estimated_days": 2,
                    },
                    {
                        "title": "Implement registration and login",
                        "description": "API endpoints and UI forms.",
                        "depends_on": ["Set up repository and CI"],
                        "estimated_days": 4,
                    },
                ],
            }
        ],
        "recommended_implementation_order": ["Foundation", "Catalog", "Checkout"],
        "testing_strategy": ["Unit tests for services", "End-to-end checkout test"],
        "development_tools": ["pytest", "Playwright"],
        "deployment_requirements": ["Container hosting", "Managed PostgreSQL"],
        "infrastructure_requirements": ["1 application instance", "1 database instance"],
        "minimum_hardware": {
            "cpu": "2 vCPU",
            "memory": "2 GB RAM",
            "storage": "20 GB SSD",
            "notes": ["Suitable for development and low traffic"],
        },
        "recommended_hardware": {
            "cpu": "4 vCPU",
            "memory": "8 GB RAM",
            "storage": "80 GB SSD",
            "notes": ["Headroom for growth; no GPU required"],
        },
        "estimates_assumptions": ["One full-time developer"],
    },
}


class FakeProvider:
    """LLM provider returning deterministic, schema-valid JSON."""

    provider_name = "fake"
    model = "fake-model"

    def __init__(
        self, fail_on: str | None = None, knowledge_behavior: str = "honest"
    ) -> None:
        self.fail_on = fail_on
        # honest: cite catalog entries that exist in the prompt;
        # unknown_slug / claim_always: misbehaviours used to test the gate.
        self.knowledge_behavior = knowledge_behavior
        self.calls: list[str] = []
        self.prompts: list[str] = []

    def complete(self, system_prompt: str, user_prompt: str, *, max_tokens: int) -> str:
        match = _MODEL_RE.search(user_prompt)
        if match is None:
            raise RuntimeError("FakeProvider could not determine the output model.")
        model_name = match.group(1)
        self.calls.append(model_name)
        self.prompts.append(user_prompt)
        if self.fail_on and model_name == self.fail_on:
            raise RuntimeError(f"FakeProvider injected failure for {model_name}.")
        try:
            payload = _RESPONSES[model_name]
        except KeyError as error:
            raise RuntimeError(f"FakeProvider has no fixture for {model_name}.") from error
        if model_name == "TechnologySelectionOutput":
            payload = self._with_knowledge_sources(payload, user_prompt)
        return json.dumps(payload)

    def _with_knowledge_sources(self, payload: dict, user_prompt: str) -> dict:
        marker = "KNOWLEDGE_BASE_JSON:\n"
        slugs: dict[str, str] = {}
        if marker in user_prompt:
            raw = user_prompt.split(marker, 1)[1].split("\n\n", 1)[0]
            for entry in json.loads(raw).get("entries", []):
                slugs[entry["name"].lower()] = entry["slug"]
                slugs[entry["slug"]] = entry["slug"]
        if not slugs and self.knowledge_behavior != "claim_always":
            return payload
        payload = json.loads(json.dumps(payload))
        for technology in payload["technologies"]:
            slug = slugs.get(technology["recommended"].lower())
            if self.knowledge_behavior == "unknown_slug":
                technology["source"], technology["kb_slug"] = "knowledge_base", "no-such-entry"
            elif self.knowledge_behavior == "claim_always":
                technology["source"], technology["kb_slug"] = "knowledge_base", slug or "react"
            elif slug:
                technology["source"], technology["kb_slug"] = "knowledge_base", slug
            else:
                technology["source"] = "general_knowledge"
        return payload
