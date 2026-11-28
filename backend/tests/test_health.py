"""Health route tests using an isolated in-memory relational database."""

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.v1.health import database_health_check, health_check
from app.core.config import Settings
from app.main import app


def test_application_configuration_and_openapi_startup() -> None:
    # Importing and building the schema verifies app construction without binding a port.
    schema = app.openapi()
    assert app.title == "TeamOS API"
    assert app.version == "1.0.0"
    assert "/api/v1/health" in schema["paths"]
    assert "/api/v1/health/db" in schema["paths"]


def test_general_health_endpoint() -> None:
    assert health_check() == {"status": "ok", "application": "TeamOS API"}


def test_database_health_executes_select_one() -> None:
    # Execute the route's actual SQL against an isolated database; this is not a MySQL test.
    engine = create_engine("sqlite:///:memory:")
    try:
        with Session(engine) as session:
            assert database_health_check(session) == {"status": "ok", "database": "ok"}
    finally:
        engine.dispose()


def test_database_health_hides_connection_error_details() -> None:
    class BrokenSession:
        def execute(self, statement):
            raise SQLAlchemyError("sensitive driver details")

    try:
        database_health_check(BrokenSession())  # type: ignore[arg-type]
    except HTTPException as exc:
        assert exc.status_code == 503
        assert exc.detail == "Database unavailable"
    else:
        raise AssertionError("Expected unavailable database response")


def test_ollama_model_defaults_and_environment_override(monkeypatch) -> None:
    monkeypatch.delenv("OLLAMA_CHAT_MODEL", raising=False)
    monkeypatch.delenv("OLLAMA_EMBEDDING_MODEL", raising=False)
    defaults = Settings(_env_file=None)
    assert defaults.ollama_chat_model == "llama3.2:3b"
    assert defaults.ollama_embedding_model == "embeddinggemma"

    monkeypatch.setenv("OLLAMA_CHAT_MODEL", "qwen3:4b-instruct")
    configured = Settings(_env_file=None)
    assert configured.ollama_chat_model == "qwen3:4b-instruct"
    assert configured.ollama_embedding_model == "embeddinggemma"
