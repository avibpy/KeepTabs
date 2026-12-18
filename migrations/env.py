"""Migrations require explicitly supplied operator credentials, never the app URL."""

import os

from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

engine = create_engine(
    os.environ["KEEPTABS_MIGRATION_URL"], hide_parameters=True, poolclass=NullPool
)
try:
    with engine.connect() as connection:
        context.configure(connection=connection)
        with context.begin_transaction():
            context.run_migrations()
finally:
    engine.dispose()
