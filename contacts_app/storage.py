"""
SQLite-backed contact database.

Stores contacts as JSON blobs with secondary indexed columns for fast
email/phone lookups and deduplication queries.

Schema
------
contacts         — one row per contact (JSON + indexed name/email/phone cols)
import_log       — history of imported files
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, List, Optional

from contacts_app.models import Contact

_DEFAULT_DB = Path.home() / ".contacts_master.db"


class ContactDatabase:
    def __init__(self, db_path: Optional[str] = None):
        self.db_path = Path(db_path) if db_path else _DEFAULT_DB
        self._init_db()

    # ------------------------------------------------------------------ #
    # Internal
    # ------------------------------------------------------------------ #

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._conn() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS contacts (
                    id          TEXT PRIMARY KEY,
                    data        TEXT NOT NULL,
                    display_name TEXT,
                    first_name  TEXT,
                    last_name   TEXT,
                    created_at  TEXT DEFAULT (datetime('now')),
                    updated_at  TEXT DEFAULT (datetime('now'))
                );

                CREATE TABLE IF NOT EXISTS contact_emails (
                    contact_id  TEXT NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
                    email       TEXT NOT NULL,
                    PRIMARY KEY (contact_id, email)
                );

                CREATE TABLE IF NOT EXISTS contact_phones (
                    contact_id  TEXT NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
                    phone       TEXT NOT NULL,
                    PRIMARY KEY (contact_id, phone)
                );

                CREATE TABLE IF NOT EXISTS import_log (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    source      TEXT,
                    filename    TEXT,
                    count       INTEGER,
                    imported_at TEXT DEFAULT (datetime('now'))
                );

                CREATE INDEX IF NOT EXISTS idx_contacts_last_name
                    ON contacts(last_name);
                CREATE INDEX IF NOT EXISTS idx_contact_emails
                    ON contact_emails(email);
                CREATE INDEX IF NOT EXISTS idx_contact_phones
                    ON contact_phones(phone);
            """)

    # ------------------------------------------------------------------ #
    # CRUD
    # ------------------------------------------------------------------ #

    def upsert(self, contact: Contact) -> None:
        """Insert or replace a contact and its index rows."""
        data_json = json.dumps(contact.to_dict())
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO contacts (id, data, display_name, first_name, last_name, updated_at)
                VALUES (?, ?, ?, ?, ?, datetime('now'))
                ON CONFLICT(id) DO UPDATE SET
                    data         = excluded.data,
                    display_name = excluded.display_name,
                    first_name   = excluded.first_name,
                    last_name    = excluded.last_name,
                    updated_at   = excluded.updated_at
                """,
                (contact.id, data_json, contact.display_name, contact.first_name, contact.last_name),
            )
            # Rebuild email index
            conn.execute("DELETE FROM contact_emails WHERE contact_id = ?", (contact.id,))
            for email in contact.email_values():
                if email:
                    conn.execute(
                        "INSERT OR IGNORE INTO contact_emails (contact_id, email) VALUES (?, ?)",
                        (contact.id, email),
                    )
            # Rebuild phone index
            conn.execute("DELETE FROM contact_phones WHERE contact_id = ?", (contact.id,))
            for phone in contact.phone_values():
                if phone:
                    conn.execute(
                        "INSERT OR IGNORE INTO contact_phones (contact_id, phone) VALUES (?, ?)",
                        (contact.id, phone),
                    )

    def upsert_many(self, contacts: List[Contact]) -> None:
        for c in contacts:
            self.upsert(c)

    def get(self, contact_id: str) -> Optional[Contact]:
        with self._conn() as conn:
            row = conn.execute("SELECT data FROM contacts WHERE id = ?", (contact_id,)).fetchone()
        if row:
            return Contact.from_dict(json.loads(row["data"]))
        return None

    def delete(self, contact_id: str) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM contacts WHERE id = ?", (contact_id,))

    def all(self) -> List[Contact]:
        with self._conn() as conn:
            rows = conn.execute("SELECT data FROM contacts ORDER BY last_name, first_name").fetchall()
        return [Contact.from_dict(json.loads(r["data"])) for r in rows]

    def count(self) -> int:
        with self._conn() as conn:
            return conn.execute("SELECT COUNT(*) FROM contacts").fetchone()[0]

    def clear(self) -> None:
        """Delete all contacts (use with caution)."""
        with self._conn() as conn:
            conn.execute("DELETE FROM contacts")

    # ------------------------------------------------------------------ #
    # Search
    # ------------------------------------------------------------------ #

    def search(self, query: str) -> List[Contact]:
        """Simple text search on name, email, and phone."""
        q = f"%{query.lower()}%"
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT DISTINCT c.data
                FROM contacts c
                LEFT JOIN contact_emails ce ON ce.contact_id = c.id
                LEFT JOIN contact_phones cp ON cp.contact_id = c.id
                WHERE lower(c.display_name) LIKE ?
                   OR lower(c.first_name)   LIKE ?
                   OR lower(c.last_name)    LIKE ?
                   OR ce.email              LIKE ?
                   OR cp.phone              LIKE ?
                ORDER BY c.last_name, c.first_name
                """,
                (q, q, q, q, q),
            ).fetchall()
        return [Contact.from_dict(json.loads(r["data"])) for r in rows]

    def find_by_email(self, email: str) -> Optional[Contact]:
        normalized = email.lower().strip()
        with self._conn() as conn:
            row = conn.execute(
                "SELECT c.data FROM contacts c JOIN contact_emails ce ON ce.contact_id = c.id WHERE ce.email = ?",
                (normalized,),
            ).fetchone()
        if row:
            return Contact.from_dict(json.loads(row["data"]))
        return None

    # ------------------------------------------------------------------ #
    # Import log
    # ------------------------------------------------------------------ #

    def log_import(self, source: str, filename: str, count: int) -> None:
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO import_log (source, filename, count) VALUES (?, ?, ?)",
                (source, filename, count),
            )

    def import_history(self) -> List[Dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT source, filename, count, imported_at FROM import_log ORDER BY imported_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------ #
    # Bulk replace (after dedup)
    # ------------------------------------------------------------------ #

    def replace_all(self, contacts: List[Contact]) -> None:
        """Replace entire database with a new contact list."""
        self.clear()
        self.upsert_many(contacts)
