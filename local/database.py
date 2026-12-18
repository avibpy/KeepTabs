"""Migrate and enroll only synthetic local accounts; never call Keycloak admin APIs."""

import json
import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text


def main() -> None:
    operator = json.loads(Path(".context/local/operator.json").read_text())
    for key in ("migration_url", "test_migration_url"):
        url = operator[key]
        os.environ["KEEPTABS_MIGRATION_URL"] = url
        command.upgrade(Config("alembic.ini"), "head")
        engine = create_engine(url, hide_parameters=True)
        with engine.begin() as connection:
            settings = json.loads(Path(".context/local/settings.json").read_text())
            for client in settings.get("mcp", {}).get("public_client_ids", []):
                connection.execute(
                    text(
                        "INSERT INTO auth.mcp_clients(client_id) VALUES(:client) ON CONFLICT "
                        "DO NOTHING"
                    ),
                    {"client": client},
                )
            for subject in (
                "11111111-1111-4111-8111-111111111111",
                "22222222-2222-4222-8222-222222222222",
            ):
                connection.execute(
                    text(
                        "INSERT INTO auth.users(id, workspace_id, issuer, subject) "
                        "VALUES (gen_random_uuid(), gen_random_uuid(), :issuer, :subject) "
                        "ON CONFLICT (issuer, subject) DO NOTHING"
                    ),
                    {"issuer": operator["issuer"], "subject": subject},
                )
            connection.execute(
                text(
                    "INSERT INTO auth.events(actor_kind, operation, request_id) "
                    "VALUES ('operator', 'local.accounts_enrolled', gen_random_uuid())"
                )
            )
        engine.dispose()


if __name__ == "__main__":
    main()
