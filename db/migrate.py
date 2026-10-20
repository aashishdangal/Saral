"""Small forward-only migration runner.

    python -m db.migrate            apply every pending migration
    python -m db.migrate --status   show applied / pending / modified, change nothing
    python -m db.migrate --target hosted --status   same, against the hosted Neon database

Forward-only: there are no "down" scripts. To undo something, write a new migration.
Each migration runs in its own transaction, so a failure leaves the database as it was.
Consequence: statements that cannot run inside a transaction block (CREATE INDEX
CONCURRENTLY, VACUUM) cannot be used in a migration.

There is no advisory lock for concurrent runs: with one developer, a second process just
hits a primary-key violation on schema_migrations and rolls back cleanly.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"

# Created by the runner itself, not by a migration file (it has to exist to track them).
_CREATE_TRACKING = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    filename   TEXT PRIMARY KEY,
    checksum   TEXT NOT NULL,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""


class MigrationChecksumError(Exception):
    """An already-applied migration file was edited afterwards."""


# Which env var holds the connection URL for each database we can point the tools at.
# Shared by migrate, load_chunks and check_db so the strings live in exactly one place.
TARGET_ENV_VARS = {"local": "DATABASE_URL", "hosted": "HOSTED_DATABASE_URL"}


def get_database_url(env_var: str = "DATABASE_URL") -> str:
    load_dotenv()
    url = os.getenv(env_var, "").strip()
    if not url:
        sys.exit(f"{env_var} is not set. Copy .env.example to .env and fill it in.")
    return url


def check_target_host(url: str, target: str) -> None:
    """Refuse (SystemExit) if the URL's host does not fit the chosen target.

    Why: load_chunks TRUNCATEs. Neon's free plan cannot restore past 6 hours, so pointing
    the wrong flag at the wrong database must fail BEFORE any connection is made.
    The messages name only the host and the target: never the URL, so the password
    cannot leak into a log or terminal."""
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        host = ""  # unparsable URL; do not echo any of it
    shown = host or "(no host found)"
    is_neon = host.endswith(".neon.tech")

    if target == "hosted":
        if not is_neon:
            sys.exit(f"Refusing target 'hosted': host '{shown}' does not end with .neon.tech.")
        if "-pooler" in host:
            # PgBouncer in transaction mode drops session-level SET, so the HNSW build
            # would silently run with the 64 MB default maintenance_work_mem.
            sys.exit(f"Refusing target 'hosted': host '{shown}' is the -pooler endpoint "
                     "(PgBouncer rejects session SET). Use the direct connection string.")
    elif target == "local":
        if is_neon:
            sys.exit(f"Refusing target 'local': host '{shown}' is a Neon (hosted) database. "
                     "Use --target hosted if that is intended.")
    else:
        sys.exit(f"Unknown target '{target}'.")


def get_target_url(target: str) -> str:
    """Resolve the URL for a --target value and run the host guard before returning it."""
    url = get_database_url(TARGET_ENV_VARS[target])
    check_target_host(url, target)
    return url


def migration_files(directory: Path = MIGRATIONS_DIR) -> list[Path]:
    # Zero-padded names (001_, 002_) make plain filename order the application order.
    return sorted(directory.glob("*.sql"), key=lambda p: p.name)


def file_checksum(path: Path) -> str:
    # Normalize CRLF -> LF first: git on Windows may check the same file out with different
    # line endings on different machines, which must not look like an edit.
    data = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def applied_migrations(conn) -> dict[str, str]:
    """Return {filename: checksum} for everything already applied."""
    conn.execute(_CREATE_TRACKING)
    conn.commit()
    return dict(conn.execute("SELECT filename, checksum FROM schema_migrations").fetchall())


def modified_migrations(done: dict[str, str], directory: Path) -> list[str]:
    return [
        p.name
        for p in migration_files(directory)
        if p.name in done and done[p.name] != file_checksum(p)
    ]


def apply_pending(conn, directory: Path = MIGRATIONS_DIR) -> list[str]:
    """Apply pending migrations in order. Returns the filenames applied.

    Raises MigrationChecksumError (before applying anything) if an applied file was edited,
    and re-raises the first SQL failure after rolling that migration back.
    """
    done = applied_migrations(conn)
    changed = modified_migrations(done, directory)
    if changed:
        raise MigrationChecksumError(
            f"Already-applied migration(s) were edited: {', '.join(changed)}. "
            "Never edit an applied migration: databases would silently diverge. "
            "Revert the edit and put the change in a new, higher-numbered migration."
        )
    applied: list[str] = []
    for path in migration_files(directory):
        if path.name in done:
            continue
        # utf-8 explicitly: the SQL comments contain Devanagari and Windows defaults corrupt it.
        sql = path.read_text(encoding="utf-8")
        try:
            # The SQL and the bookkeeping row commit together or not at all.
            conn.execute(sql)
            conn.execute(
                "INSERT INTO schema_migrations (filename, checksum) VALUES (%s, %s)",
                (path.name, file_checksum(path)),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            print(f"FAILED  {path.name} (rolled back)")
            raise
        print(f"applied {path.name}")
        applied.append(path.name)
    return applied


def print_status(conn, directory: Path = MIGRATIONS_DIR) -> None:
    done = applied_migrations(conn)
    changed = set(modified_migrations(done, directory))
    files = migration_files(directory)
    for path in files:
        if path.name in changed:
            state = "MODIFIED"  # applied, but the file no longer matches what was applied
        else:
            state = "applied" if path.name in done else "pending"
        print(f"{state:9}{path.name}")
    if not files:
        print("No migration files found.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Apply Saral database migrations.")
    parser.add_argument("--status", action="store_true", help="show status only; apply nothing")
    parser.add_argument("--target", choices=sorted(TARGET_ENV_VARS), default="local",
                        help="which database to use (default: local)")
    args = parser.parse_args(argv)

    import psycopg  # deferred, like the other heavy imports in this repo

    url = get_target_url(args.target)  # guard runs before any connection
    if args.target != "local":  # local output stays exactly as before
        print(f"Target: {args.target}")
    try:
        with psycopg.connect(url) as conn:
            if args.status:
                print_status(conn)
                return 0
            applied = apply_pending(conn)
            print(f"Done: {len(applied)} migration(s) applied." if applied else "Up to date.")
            return 0
    except MigrationChecksumError as exc:
        print(f"ERROR: {exc}")
        return 1
    except psycopg.OperationalError as exc:
        print(f"Could not connect to the database: {str(exc).splitlines()[0]}")
        return 1
    except psycopg.Error as exc:
        print(f"Migration failed: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
