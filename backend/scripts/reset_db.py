"""Drop and recreate every table. DELETES ALL DATA in the configured database.

Usage: python -m scripts.reset_db [--hard]
"""

import argparse
import subprocess
import sys
from pathlib import Path

from sqlalchemy import text

from app.db.session import engine

BACKEND_DIR = Path(__file__).resolve().parents[1]


def run_alembic(*args: str) -> None:
    """Run an Alembic command from the backend folder, raising if it fails."""
    subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND_DIR, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Drop and recreate all Odie tables.")
    parser.add_argument(
        "--hard", action="store_true", help="also drop and recreate the vector extension"
    )
    args = parser.parse_args()

    # Shown without the password, so it is clear which database is being wiped.
    print(f"Resetting {engine.url.render_as_string(hide_password=True)}", flush=True)
    try:
        run_alembic("downgrade", "base")
        if args.hard:
            with engine.begin() as connection:
                connection.execute(text("DROP EXTENSION IF EXISTS vector"))
        run_alembic("upgrade", "head")
    except subprocess.CalledProcessError as error:
        print(f"Database reset failed (alembic exit code {error.returncode}).", file=sys.stderr)
        return 1
    print("Database reset complete.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
