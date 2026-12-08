from __future__ import annotations

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.core.config import settings
from app.db.base import Base
from app import models  # noqa: F401  # Ensures all models are registered.

config = context.config
config.set_main_option("sqlalchemy.url", settings.async_database_url)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=settings.async_database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


VERSION_NUM_LENGTH = 255


def ensure_wide_version_table(connection: Connection) -> None:
    """Alembic's default alembic_version.version_num is VARCHAR(32), but some
    revision ids here (e.g. 0005_locked_identity_subscription_documents) are
    longer. Create/widen the column up front so fresh databases can migrate.
    Idempotent: does nothing on a database that is already wide enough."""
    if connection.dialect.name != "postgresql":
        return
    connection.execute(
        text(
            f"CREATE TABLE IF NOT EXISTS alembic_version ("
            f"version_num VARCHAR({VERSION_NUM_LENGTH}) NOT NULL, "
            f"CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num))"
        )
    )
    current_length = connection.execute(
        text(
            "SELECT character_maximum_length FROM information_schema.columns "
            "WHERE table_schema = current_schema() AND table_name = 'alembic_version' "
            "AND column_name = 'version_num'"
        )
    ).scalar()
    if current_length is not None and current_length < VERSION_NUM_LENGTH:
        connection.execute(
            text(f"ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR({VERSION_NUM_LENGTH})")
        )
    connection.commit()


def do_run_migrations(connection: Connection) -> None:
    ensure_wide_version_table(connection)
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = settings.async_database_url
    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args={"statement_cache_size": 0},
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
