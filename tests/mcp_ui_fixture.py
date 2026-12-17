"""Synthetic-only UI fixture, using live OIDC and the shared proposal service."""

import json
import sys
import time
from pathlib import Path
from uuid import UUID, uuid4

from keeptabs.config import Settings
from keeptabs.db.store import create_db
from keeptabs.mcp.authorization import MCPAuthority
from keeptabs.mcp.tokens import Introspector
from keeptabs.records.proposals import ProposalService
from keeptabs.records.service import RecordService
from tests.security.mcp_oidc_helpers import live_oauth


def main() -> None:
    settings = Settings.model_validate_json(Path(".context/local/settings.json").read_text())
    if not settings.database_url.get_secret_value().endswith("/keeptabs"):
        raise RuntimeError("Only the generated synthetic local database is permitted")
    # AS iat has second precision; a token must postdate exact browser consent.
    time.sleep(1.05)
    target = None
    version = None
    if len(sys.argv) > 1:
        if len(sys.argv) != 4 or sys.argv[1] != "update":
            raise RuntimeError("Only a synthetic exact-version update fixture is supported")
        target, version = UUID(sys.argv[2]), int(sys.argv[3])
    with live_oauth(
        settings, "keeptabs-claude-2-1-351", "memory:read propose:memory offline_access"
    ) as (_, token):
        engine = create_db(settings)
        try:
            authority = MCPAuthority(Introspector(settings), token["access_token"])
            title = "Synthetic proposal " + str(uuid4())
            proposal = ProposalService(RecordService(engine)).submit(
                authority,
                title,
                ""
                if target
                else "<script>untrusted()</script>\n![image](https://invalid.example/x)",
                uuid4(),
                target=target,
                version=version,
            )
            sys.stdout.write(json.dumps({"id": str(proposal.id), "title": proposal.title}))
        finally:
            engine.dispose()


if __name__ == "__main__":
    main()
