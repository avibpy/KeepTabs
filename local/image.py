"""Bind Compose to the locally built content-addressed image, never a floating tag."""

import re
from pathlib import Path

image = Path(".context/local/postgres-image.id").read_text().strip()
if not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
    raise RuntimeError("Invalid locally built PostgreSQL image ID")
path = Path(".context/local/compose.env")
lines = [line for line in path.read_text().splitlines() if not line.startswith("POSTGRES_IMAGE=")]
path.write_text("\n".join([*lines, "POSTGRES_IMAGE=" + image]) + "\n")
path.chmod(0o600)
