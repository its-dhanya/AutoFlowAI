from logging.config import fileConfig

from alembic import context

from backend.app.db.connection import get_engine, shutdown_database
from backend.app.db.metadata import target_metadata


config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)


def run_migrations_offline() -> None:
    context.configure(
        dialect_name="postgresql",
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
        compare_server_default=True,
        output_buffer=config.output_buffer,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = get_engine()
    try:
        with engine.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                compare_type=True,
                compare_server_default=True,
            )

            with context.begin_transaction():
                context.run_migrations()
    finally:
        shutdown_database()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
