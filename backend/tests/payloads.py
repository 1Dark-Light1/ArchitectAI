"""Reusable JSON payloads for API tests."""

from __future__ import annotations


def technology_selection_payload(frontend: str = "Vue") -> dict:
    return {
        "technologies": [
            {
                "category": "Frontend",
                "recommended": frontend,
                "description": "UI framework",
                "rationale": "Chosen for the demo.",
                "advantages": ["Simple"],
                "disadvantages": ["Fewer options"],
                "limitations": [],
                "alternatives": [],
                "compatibility_notes": ["Works with Vite"],
            },
            {
                "category": "Backend",
                "recommended": "FastAPI",
                "description": "Python framework",
                "rationale": "Typed models.",
                "advantages": ["Async"],
                "disadvantages": [],
                "limitations": [],
                "alternatives": [],
                "compatibility_notes": [],
            },
            {
                "category": "Database",
                "recommended": "PostgreSQL",
                "description": "Relational database",
                "rationale": "Integrity.",
                "advantages": ["ACID"],
                "disadvantages": [],
                "limitations": [],
                "alternatives": [],
                "compatibility_notes": [],
            },
        ],
        "overall_justification": "Demo stack.",
    }
