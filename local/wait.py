"""Readiness uses the generated CA, never a TLS verification bypass."""

import json
import ssl
import time
from pathlib import Path

import httpx


def main() -> None:
    settings = json.loads(Path(".context/local/settings.json").read_text())
    context = ssl.create_default_context(cafile=settings["ca_file"])
    with httpx.Client(verify=context, trust_env=False, timeout=3) as client:
        for _ in range(120):
            try:
                response = client.get(settings["oidc_issuer"] + "/.well-known/openid-configuration")
                if (
                    response.status_code == 200
                    and response.json()["issuer"] == settings["oidc_issuer"]
                ):
                    return
            except httpx.HTTPError:
                pass
            time.sleep(1)
    raise RuntimeError("Local identity provider did not become ready")


if __name__ == "__main__":
    main()
