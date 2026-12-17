"""Wait advice for the real local login limiter; never reset or bypass it."""

import json
import sys
from pathlib import Path

from sqlalchemy import create_engine, text

from keeptabs.auth.browser import digest


def main() -> None:
    operator = json.loads(Path(".context/local/operator.json").read_text())
    engine = create_engine(operator["migration_url"], hide_parameters=True)
    try:
        with engine.connect() as connection:
            row = connection.execute(
                text(
                    "SELECT coalesce((SELECT requests FROM auth.request_limits "
                    "WHERE source_hash=:s "
                    "AND operation='login' "
                    "AND bucket=floor(extract(epoch FROM clock_timestamp())/60)),0), "
                    "60-mod(extract(epoch FROM clock_timestamp()),60)"
                ),
                {"s": digest("127.0.0.1")},
            ).one()
            # Each UI case needs up to four real OIDC logins. Pace the harness,
            # preserving the runtime's unchanged ten-per-minute limit.
            wait = float(row[1]) + 0.2 if row[0] >= 5 else 0
            sys.stdout.write(str(wait))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
