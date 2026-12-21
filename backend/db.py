import json
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

from .config import Schema
from .domain import Problem, Ticket, clarifications, normalize

MIGRATIONS = (
    """
    CREATE TABLE drafts (
        id TEXT PRIMARY KEY, updated REAL NOT NULL, version INTEGER NOT NULL,
        source TEXT NOT NULL, ticket TEXT NOT NULL, evidence TEXT NOT NULL
    );
    CREATE TABLE submissions (
        id TEXT PRIMARY KEY, draft_id TEXT NOT NULL REFERENCES drafts(id) ON DELETE CASCADE,
        destination TEXT NOT NULL, fingerprint TEXT NOT NULL, status TEXT NOT NULL,
        reference TEXT, updated REAL NOT NULL, UNIQUE(draft_id, destination, fingerprint)
    );
    CREATE TABLE previews (
        id TEXT PRIMARY KEY, draft_id TEXT NOT NULL REFERENCES drafts(id) ON DELETE CASCADE,
        version INTEGER NOT NULL, destination TEXT NOT NULL, fingerprint TEXT NOT NULL,
        updated REAL NOT NULL
    );
    """,
    """
    CREATE TABLE unresolved_receipts (
        id TEXT PRIMARY KEY, destination TEXT NOT NULL, updated REAL NOT NULL
    );
    """,
)


def dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class Store:
    def __init__(self, directory: Path, schema: Schema):
        self.directory = directory
        self.path = directory / "tickets.sqlite3"
        self.schema = schema

    @contextmanager
    def connect(self, write: bool = False) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA secure_delete = ON")
        try:
            if write:
                connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self) -> None:
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.connect(write=True) as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version > len(MIGRATIONS):
                raise RuntimeError("Database format is newer than this application")
            for i, migration in enumerate(MIGRATIONS[version:], start=version + 1):
                for statement in migration.split(";"):
                    if statement.strip():
                        conn.execute(statement)
                conn.execute(f"PRAGMA user_version = {i}")
            conn.execute("UPDATE submissions SET status='unknown' WHERE status='pending'")

    def purge(self, days: int) -> None:
        with self.connect(write=True) as conn:
            if days:
                cutoff = time.time() - days * 86400
                expired = (
                    "updated < ? AND NOT EXISTS "
                    "(SELECT 1 FROM submissions WHERE draft_id=drafts.id AND status='pending')"
                )
                conn.execute(
                    "INSERT INTO unresolved_receipts (id, destination, updated) "
                    "SELECT id, destination, updated FROM submissions WHERE status='unknown' "
                    f"AND draft_id IN (SELECT id FROM drafts WHERE {expired})",
                    (cutoff,),
                )
                conn.execute(f"DELETE FROM drafts WHERE {expired}", (cutoff,))
            conn.execute("DELETE FROM previews WHERE updated < ?", (time.time() - 900,))

    def unresolved_receipts(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            return [
                dict(row)
                for row in conn.execute(
                    "SELECT id,destination,updated FROM unresolved_receipts "
                    "ORDER BY updated,id LIMIT 100"
                )
            ]

    def delete_receipt(self, receipt_id: str) -> None:
        with self.connect(write=True) as conn:
            conn.execute("DELETE FROM unresolved_receipts WHERE id=?", (receipt_id,))

    def row(self, conn: sqlite3.Connection, draft_id: str) -> sqlite3.Row:
        found = conn.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
        if found is None:
            raise Problem(404, "draft_not_found", "This draft is no longer available.")
        return found

    def render(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        ticket = Ticket.model_validate_json(row["ticket"])
        submissions = conn.execute(
            "SELECT destination,status,reference,updated FROM submissions "
            "WHERE draft_id=? ORDER BY updated DESC LIMIT 30",
            (row["id"],),
        )
        return {
            "id": row["id"],
            "updated": row["updated"],
            "version": row["version"],
            "source": json.loads(row["source"]),
            "ticket": ticket.model_dump(),
            "evidence": json.loads(row["evidence"]),
            "clarifications": clarifications(ticket, self.schema),
            "submissions": [dict(item) for item in submissions],
        }

    def get(self, draft_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            return self.render(conn, self.row(conn, draft_id))

    def history(self, before: float) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id,updated,ticket FROM drafts WHERE updated < ? "
                "ORDER BY updated DESC,id LIMIT 100",
                (before,),
            )
            return [
                {
                    "id": r["id"],
                    "updated": r["updated"],
                    "summary": json.loads(r["ticket"])["summary"],
                }
                for r in rows
            ]

    def create(self, source: dict[str, Any], ticket: Ticket, evidence: dict[str, Any]) -> str:
        draft_id = uuid4().hex
        with self.connect(write=True) as conn:
            conn.execute(
                "INSERT INTO drafts VALUES (?,?,?,?,?,?)",
                (draft_id, time.time(), 1, dump(source), ticket.model_dump_json(), dump(evidence)),
            )
        return draft_id

    def edit(self, draft_id: str, version: int, ticket: Ticket) -> dict[str, Any]:
        normalized = normalize(ticket, self.schema)
        with self.connect(write=True) as conn:
            current = self.row(conn, draft_id)
            if current["version"] != version:
                raise Problem(409, "stale_draft", "Reload the draft before saving your changes.")
            old_ticket = json.loads(current["ticket"])
            evidence = {
                key: value
                for key, value in json.loads(current["evidence"]).items()
                if getattr(normalized, key) == old_ticket.get(key)
            }
            conn.execute(
                "UPDATE drafts SET ticket=?, evidence=?, updated=?, version=version+1 WHERE id=?",
                (normalized.model_dump_json(), dump(evidence), time.time(), draft_id),
            )
            return self.render(conn, self.row(conn, draft_id))

    def delete(self, draft_id: str) -> None:
        with self.connect(write=True) as conn:
            self.row(conn, draft_id)
            if conn.execute(
                "SELECT 1 FROM submissions WHERE draft_id=? AND status='pending'", (draft_id,)
            ).fetchone():
                raise Problem(409, "submission_pending", "Wait for the submission before deleting.")
            conn.execute("DELETE FROM drafts WHERE id=?", (draft_id,))
