"""Migrations require explicitly supplied operator credentials, never the app URL."""

import os

from alembic import context
from sqlalchemy import create_engine

engine = create_engine(os.environ["KEEPTABS_MIGRATION_URL"], hide_parameters=True)
with engine.connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
