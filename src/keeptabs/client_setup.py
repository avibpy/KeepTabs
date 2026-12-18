"""Print public native-client configuration; never launch or configure an agent."""

import argparse
import json
import shlex
import sys
from urllib.parse import urlsplit

from keeptabs.config import Settings, load_settings

CLIENTS = {
    "claude": ("keeptabs-claude-2-1-351", "2.1.351"),
    "codex": ("keeptabs-codex-0-164-0", "0.164.0"),
}


def render(settings: Settings, client: str, *, proposals: bool = False) -> str:
    if client not in CLIENTS or settings.mcp is None:
        raise ValueError("Choose a supported client after local setup")
    if urlsplit(settings.app_origin).hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("Personal alpha configuration requires a loopback application")
    client_id, version = CLIENTS[client]
    if client_id not in settings.mcp.public_client_ids:
        raise ValueError("This reviewed client registration is not configured")
    callback = settings.mcp.public_client_redirects[client_id]
    if client == "claude" and urlsplit(callback).hostname != "localhost":
        raise ValueError("The reviewed Claude profile requires its exact localhost callback")
    port = urlsplit(callback).port
    resource = settings.app_origin + "/mcp"
    scopes = ["memory:read", "offline_access", *(["propose:memory"] if proposals else [])]
    header = (
        f"# {client} {version}; public registration only, executable identity is unverified.\n"
        "# This prints configuration only. It changes no client, policy, consent or grants.\n"
        "# Browser consent and exact record-version grants are still required.\n"
    )
    if client == "claude":
        public = {
            "type": "http",
            "url": resource,
            "oauth": {"clientId": client_id, "callbackPort": port, "scopes": " ".join(scopes)},
        }
        return (
            header
            + f"claude mcp add-json --scope local keeptabs {shlex.quote(json.dumps(public))}\n"
            + "claude mcp login keeptabs --no-browser\n"
        )
    return header + (
        "# Add this block to your existing Codex configuration; preserve unrelated settings.\n"
        "[mcp_servers.keeptabs]\n"
        f"url = {json.dumps(resource)}\nrequired = true\nscopes = {json.dumps(scopes)}\n"
        "[mcp_servers.keeptabs.oauth]\n"
        f"client_id = {json.dumps(client_id)}\ncallback_url = {json.dumps(callback)}\n"
        f"callback_port = {port}\n\n"
        f"# Then: codex mcp login keeptabs --no-browser --scopes {','.join(scopes)}\n"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("client", choices=CLIENTS)
    parser.add_argument(
        "--proposals",
        action="store_true",
        help="Request proposal scope; browser/tenant consent still required",
    )
    args = parser.parse_args()
    try:
        result = render(load_settings(), args.client, proposals=args.proposals)
    except (RuntimeError, ValueError) as error:
        parser.exit(2, str(error) + "\n")
    sys.stdout.write(result)


if __name__ == "__main__":
    main()
