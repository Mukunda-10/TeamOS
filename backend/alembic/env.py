"""Alembic environment bound to TeamOS SQLAlchemy metadata and settings."""

from logging.config import fileConfig
from pathlib import Path
import sys

from alembic import context
from alembic.autogenerate.api import AutogenContext
from sqlalchemy import engine_from_config, pool

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import settings  # noqa: E402
import app.models  # noqa: E402,F401 - registers all mapped tables on Base.metadata
from app.models.base import Base  # noqa: E402
from app.models.user import CurrentTimestamp6, UUIDBinary  # noqa: E402

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def render_item(type_: str, obj: object, autogen_context: AutogenContext) -> str | bool:
    """Render the custom UUID mapping as the schema's portable MySQL BINARY(16)."""
    if type_ == "type" and isinstance(obj, UUIDBinary):
        autogen_context.imports.add("from sqlalchemy.dialects import mysql")
        return "mysql.BINARY(length=16)"
    if type_ == "server_default" and isinstance(getattr(obj, "arg", None), CurrentTimestamp6):
        return "sa.text('CURRENT_TIMESTAMP(6)')"
    return False


def run_migrations_offline() -> None:
    url = settings.database_url.render_as_string(hide_password=False)
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        render_item=render_item,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = settings.database_url.render_as_string(hide_password=False)
    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            compare_server_default=True,
            render_item=render_item,
        )
        with context.begin_transaction():
            context.run_migrations()
    connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
