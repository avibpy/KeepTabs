"""Enforce the existing reference-image exception expiry before local startup."""

import argparse
import json
import re
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def verify(today: date, review: dict[str, Any], compose: str) -> None:
    images = re.findall(r"^\s*image:\s+(quay\.io/keycloak/keycloak:\S+)\s*$", compose, re.MULTILINE)
    if images != [review["selected_image"]]:
        raise ValueError("Reference identity image differs from its reviewed immutable selection")
    exception = review["exception"]
    if exception["active"] and today > date.fromisoformat(exception["expires"]):
        raise ValueError(
            "Java vulnerability exception expired; stop the reference environment "
            "and review a patched image. No extension is authorized."
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--describe", action="store_true")
    args = parser.parse_args()
    review = json.loads((ROOT / "docs/security/slice5-container-review.json").read_text())
    try:
        verify(datetime.now(UTC).date(), review, (ROOT / "local/compose.yaml").read_text())
    except ValueError as error:
        parser.exit(2, str(error) + "\n")
    if args.describe:
        sys.stdout.write(
            json.dumps(
                {
                    "scope": "loopback / synthetic data only",
                    "identity_image": review["selected_image"],
                    "exception": review["exception"],
                    "settings_generated": (ROOT / ".context/local/settings.json").is_file(),
                    "provider_credentials_required": False,
                },
                indent=2,
            )
            + "\n"
        )


if __name__ == "__main__":
    main()
