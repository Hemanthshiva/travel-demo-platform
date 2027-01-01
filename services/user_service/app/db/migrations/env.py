"""Alembic environment for the User Service database."""

from logging.config import fileConfig
from typing import Literal

from alembic import context
from sqlalchemy import Table, engine_from_config, pool
from sqlalchemy.schema import SchemaItem

from services.user_service.app.core.config import get_settings
from services.user_service.app.db.models import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)
config.set_main_option("sqlalchemy.url", get_settings().database_url.replace("%", "%%"))
target_metadata = Base.metadata


def include_object(
    obj: SchemaItem,
    _name: str | None,
    type_: Literal[
        "schema",
        "table",
        "column",
        "index",
        "unique_constraint",
        "foreign_key_constraint",
        "check_constraint",
    ],
    reflected: bool,
    compare_to: SchemaItem | None,
) -> bool:
    """Keep Auth-owned tables out of User Service migration ownership."""
    if type_ != "table":
        return True
    metadata_table = compare_to if reflected else obj
    return not (
        isinstance(metadata_table, Table)
        and metadata_table.info.get("external") is True
    )


def run_migrations_offline() -> None:
    """Run migrations without opening a DB connection."""
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        include_object=include_object,
        version_table="user_alembic_version",
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations with a live database connection."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            include_object=include_object,
            version_table="user_alembic_version",
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
