"""Operator-only enrollment, account disablement and session revocation.

This CLI requires migration credentials; no administrative HTTP route exists.
"""

import argparse
import json
import os
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import create_engine, text


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=["enroll", "disable", "revoke-sessions", "enable-mcp", "disable-mcp"]
    )
    parser.add_argument("--issuer", required=True)
    parser.add_argument("--subject", required=True)
    parser.add_argument("--test-database", action="store_true")
    parser.add_argument("--allow-proposals", action="store_true")
    args = parser.parse_args()
    url = os.environ.get("KEEPTABS_MIGRATION_URL")
    if url is None:
        operator = json.loads(Path(".context/local/operator.json").read_text())
        url = str(operator["test_migration_url" if args.test_database else "migration_url"])
    engine = create_engine(
        url,
        hide_parameters=True,
        connect_args={
            "connect_timeout": 5,
            "application_name": "keeptabs-operator",
            "options": "-c lock_timeout=3000 -c statement_timeout=10000",
        },
    )
    with engine.begin() as connection:
        # Account/policy revocation can wait for an in-flight MCP final decision.
        connection.exec_driver_sql("SET LOCAL lock_timeout = '7s'")
        if args.action == "enroll":
            identifier = connection.execute(
                text(
                    "INSERT INTO auth.users(id, workspace_id, issuer, subject) "
                    "VALUES (:id, :workspace, :issuer, :subject) "
                    "ON CONFLICT (issuer, subject) DO NOTHING RETURNING id"
                ),
                {
                    "id": uuid4(),
                    "workspace": uuid4(),
                    "issuer": args.issuer,
                    "subject": args.subject,
                },
            ).scalar_one_or_none()
            if identifier is not None:
                connection.execute(
                    text(
                        "INSERT INTO auth.events(actor_kind, target_user_id, "
                        "operation, request_id) "
                        "VALUES ('operator', :id, 'account.enrolled', :request)"
                    ),
                    {"id": identifier, "request": uuid4()},
                )
        elif args.action in {"enable-mcp", "disable-mcp"}:
            user = connection.execute(
                text(
                    "SELECT id,workspace_id FROM auth.users WHERE issuer=:i AND subject=:s "
                    "AND active FOR SHARE"
                ),
                {"i": args.issuer, "s": args.subject},
            ).one_or_none()
            if user is None:
                parser.exit(2, "Active enrolled identity not found.\n")
            connection.execute(
                text(
                    "SELECT set_config('keeptabs.tenant_id',:t,true), "
                    "set_config('keeptabs.user_id',:u,true)"
                ),
                {"t": str(user[1]), "u": str(user[0])},
            )
            # Provisioning stays in authenticated login; policy setup must not
            # create a second workspace-provisioning path or expose a raw FK error.
            if (
                connection.execute(
                    text(
                        "SELECT id FROM public.workspaces WHERE id=:t AND owner_id=:u "
                        "AND active FOR SHARE"
                    ),
                    {"t": user[1], "u": user[0]},
                ).one_or_none()
                is None
            ):
                parser.exit(
                    2,
                    "Sign in once to provision an active private workspace "
                    "before setting MCP policy.\n",
                )
            connection.execute(
                text(
                    "INSERT INTO auth.mcp_policies(tenant_id,enabled,allow_proposals) "
                    "VALUES(:t,:e,:p) "
                    "ON CONFLICT(tenant_id) DO UPDATE SET enabled=EXCLUDED.enabled,"
                    "allow_proposals=EXCLUDED.allow_proposals"
                ),
                {"t": user[1], "e": args.action == "enable-mcp", "p": args.allow_proposals},
            )
            connection.execute(
                text(
                    "INSERT INTO auth.events(actor_kind,target_user_id,tenant_id,operation,"
                    "request_id) "
                    "VALUES('operator',:u,:t,:op,:r)"
                ),
                {"u": user[0], "t": user[1], "op": "policy." + args.action, "r": uuid4()},
            )
        else:
            identifier = connection.execute(
                text(
                    "SELECT id FROM auth.users WHERE issuer = :issuer "
                    "AND subject = :subject FOR NO KEY UPDATE"
                ),
                {"issuer": args.issuer, "subject": args.subject},
            ).scalar_one()
            user_id = UUID(str(identifier))
            if args.action == "disable":
                connection.execute(
                    text("UPDATE auth.users SET active = false WHERE id = :id"), {"id": user_id}
                )
            connection.execute(
                text(
                    "UPDATE auth.sessions SET revoked_at = clock_timestamp() "
                    "WHERE user_id = :id AND revoked_at IS NULL"
                ),
                {"id": user_id},
            )
            connection.execute(
                text(
                    "INSERT INTO auth.events(actor_kind, target_user_id, "
                    "operation, request_id) "
                    "VALUES ('operator', :id, :operation, :request)"
                ),
                {
                    "id": user_id,
                    "operation": "account.disabled"
                    if args.action == "disable"
                    else "account.sessions_revoked",
                    "request": uuid4(),
                },
            )
    engine.dispose()


if __name__ == "__main__":
    main()
