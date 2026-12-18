"""Best-effort credential patterns shared by plain-text fields."""

import re

SECRET = re.compile(
    r"-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED |PGP )?PRIVATE KEY(?: BLOCK)?-----"
    r"|AKIA[A-Z0-9]{16}"
)
