"""LangChain orchestration tests that do not call an external model service."""
from uuid import uuid4

from langchain_core.runnables import RunnableLambda

from app.services import ai
from app.services.rag import RetrievedSource


def test_query_copilot_passes_only_authorized_sources_to_local_chain(monkeypatch) -> None:
    organization_id, source_id, chunk_id = uuid4(), uuid4(), uuid4()
    source = RetrievedSource(chunk_id, "document", source_id, "approved content", 0.8)
    monkeypatch.setattr(ai, "retrieve_authorized_sources", lambda *args, **kwargs: [source])
    seen: dict = {}

    def local_fake(prompt):
        seen["prompt"] = prompt.to_string()
        return "Answer [document:" + str(source_id) + "]"

    result = ai.query_copilot(None, None, organization_id, "question", object(),
        model=RunnableLambda(local_fake))
    assert "approved content" in seen["prompt"]
    assert "question" in seen["prompt"]
    assert result.answer.endswith(str(source_id) + "]")
    assert result.sources == [source]


def test_query_copilot_does_not_call_model_without_permitted_sources(monkeypatch) -> None:
    monkeypatch.setattr(ai, "retrieve_authorized_sources", lambda *args, **kwargs: [])
    called = False

    def forbidden_model(_):
        nonlocal called
        called = True
        return "should never run"

    result = ai.query_copilot(None, None, uuid4(), "question", object(),
        model=RunnableLambda(forbidden_model))
    assert result.sources == []
    assert not called
