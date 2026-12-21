"""LLM model/configuration catalog: several models can coexist in one database.

Regression: ``uq_llm_configurations_default`` allows one active default for the
whole catalog, so a second model used to fail the run with a UniqueViolation
before any LLM request was made.
"""

from __future__ import annotations

from sqlalchemy import select

from backend.app.db.models import LlmConfiguration
from backend.app.db.repositories import llm
from backend.app.db.session import session_scope
from backend.app.llm.fake_provider import FakeProvider
from backend.app.services.run_service import start_run

DESCRIPTION = "An online store with a catalog, a shopping cart and checkout."


class OtherModelProvider(FakeProvider):
    model = "other-fake-model"


def _configuration(session, model) -> LlmConfiguration:
    return llm.get_or_create_default_configuration(session, model)


def test_second_model_gets_a_non_default_configuration() -> None:
    with session_scope() as session:
        first = llm.get_or_create_model(session, provider="fake", identifier="model-a")
        second = llm.get_or_create_model(session, provider="openai", identifier="model-b")
        first_config = _configuration(session, first)
        second_config = _configuration(session, second)
        assert first_config.is_default is True  # the first model owns the default
        assert second_config.is_default is False
        assert second_config.is_active is True
        assert second_config.model_id == second.id


def test_configuration_lookup_is_idempotent_per_model() -> None:
    with session_scope() as session:
        first = llm.get_or_create_model(session, provider="fake", identifier="model-a")
        second = llm.get_or_create_model(session, provider="openai", identifier="model-b")
        ids = [
            _configuration(session, model).id for model in (first, second, first, second)
        ]
        assert ids[0] == ids[2] and ids[1] == ids[3] and ids[0] != ids[1]
        defaults = list(
            session.scalars(
                select(LlmConfiguration).where(
                    LlmConfiguration.is_default.is_(True),
                    LlmConfiguration.is_active.is_(True),
                )
            )
        )
        assert [config.id for config in defaults] == [ids[0]]


def test_a_new_default_is_allowed_when_the_old_default_is_inactive() -> None:
    with session_scope() as session:
        first = llm.get_or_create_model(session, provider="fake", identifier="model-a")
        old = _configuration(session, first)
        old.is_active = False
        session.flush()
        second = llm.get_or_create_model(session, provider="openai", identifier="model-b")
        assert _configuration(session, second).is_default is True


def test_an_existing_non_default_configuration_is_reused() -> None:
    with session_scope() as session:
        first = llm.get_or_create_model(session, provider="fake", identifier="model-a")
        second = llm.get_or_create_model(session, provider="openai", identifier="model-b")
        _configuration(session, first)
        created = _configuration(session, second)
        assert _configuration(session, second).id == created.id


def test_runs_with_two_different_models_complete_in_one_database() -> None:
    first = start_run(description=DESCRIPTION, provider=FakeProvider(), project_name="First model")
    second = start_run(
        description=DESCRIPTION, provider=OtherModelProvider(), project_name="Second model"
    )
    assert first.status == "COMPLETED"
    assert second.status == "COMPLETED"
    with session_scope() as session:
        configs = list(session.scalars(select(LlmConfiguration)))
        assert len(configs) == 2
        assert sum(1 for config in configs if config.is_default and config.is_active) == 1
