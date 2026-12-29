"""Store current consent decisions for the local synthetic demo."""

import argparse
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from time import time
from typing import Literal, NoReturn

DB_PATH_ENV = "DPDP_CONSENT_DB_PATH"
DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "consent.sqlite3"
PURPOSES = ("support_summary", "feedback_analysis")
SUBJECT_ID = re.compile(r"demo_[0-9]{3}")
Decision = Literal["granted", "withdrawn"]


def valid_context(subject_id: str, purpose: str) -> bool:
    return SUBJECT_ID.fullmatch(subject_id) is not None and purpose in PURPOSES


def database_path() -> Path:
    configured = os.getenv(DB_PATH_ENV)
    if configured is None:
        return DEFAULT_DB_PATH
    if not configured.strip() or configured == ":memory:" or configured.startswith("file:"):
        raise ValueError("Expected a persistent consent database path.")
    return Path(configured).resolve()


def _connect(path: Path, *, mode: str) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.as_uri()}?mode={mode}", uri=True, timeout=0.25)


def initialize_database(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(_connect(path, mode="rwc")) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS consent_records (
                subject_id TEXT NOT NULL CHECK (
                    subject_id GLOB 'demo_[0-9][0-9][0-9]' AND instr(subject_id, char(0)) = 0
                ),
                purpose TEXT NOT NULL CHECK (purpose IN ('support_summary', 'feedback_analysis')),
                decision TEXT NOT NULL CHECK (decision IN ('granted', 'withdrawn')),
                updated_at INTEGER NOT NULL CHECK (typeof(updated_at) = 'integer'),
                PRIMARY KEY (subject_id, purpose)
            )
        """)
        connection.execute(
            "SELECT subject_id, purpose, decision, updated_at FROM consent_records LIMIT 0"
        )


def set_decision(path: Path, subject_id: str, purpose: str, decision: Decision) -> None:
    if not valid_context(subject_id, purpose) or decision not in ("granted", "withdrawn"):
        raise ValueError("Invalid consent record.")
    with closing(_connect(path, mode="rw")) as connection, connection:
        connection.execute("""
            INSERT INTO consent_records (subject_id, purpose, decision, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT (subject_id, purpose) DO UPDATE SET
                decision = excluded.decision, updated_at = excluded.updated_at
        """, (subject_id, purpose, decision, int(time())))


def lookup_decision(path: Path, subject_id: str, purpose: str) -> Decision | None:
    with closing(_connect(path, mode="ro")) as connection:
        rows = connection.execute("""
            SELECT subject_id, purpose, decision, updated_at FROM consent_records
            WHERE subject_id = ? AND purpose = ?
        """, (subject_id, purpose)).fetchmany(2)

    if not rows:
        return None
    stored_subject, stored_purpose, decision, updated_at = rows[0]
    if (
        len(rows) != 1
        or (stored_subject, stored_purpose) != (subject_id, purpose)
        or decision not in ("granted", "withdrawn")
        or type(updated_at) is not int
    ):
        raise ValueError("Invalid stored consent record.")
    return decision


class _ConsentParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # Argparse's default errors can include submitted argument values.
        self.exit(2, "Invalid arguments. Run python -m app.consent --help.\n")


def main() -> None:
    parser = _ConsentParser(prog="python -m app.consent", description=__doc__)
    parser.add_argument("action", choices=("grant", "withdraw"))
    parser.add_argument("subject_id", help="Synthetic subject in the format demo_[0-9]{3}")
    parser.add_argument("purpose", help="One of: " + ", ".join(PURPOSES))
    args = parser.parse_args()
    if not valid_context(args.subject_id, args.purpose):
        parser.error("Invalid consent context.")

    try:
        path = database_path()
        initialize_database(path)
        decision: Decision = "granted" if args.action == "grant" else "withdrawn"
        set_decision(path, args.subject_id, args.purpose, decision)
    except Exception:
        parser.exit(1, "Could not update consent.\n")


if __name__ == "__main__":
    main()
