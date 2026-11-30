"""SQLite storage for the collector.

Tables
------
raw_items      untouched source payloads, one row per (source, source_id)
items          normalized, analysis-ready rows with a deterministic id
manual_review  sources that could not be fetched automatically (never faked)

Idempotency
-----------
* ``UNIQUE(source, source_id)`` — the same notice is never stored twice.
* ``UNIQUE(content_hash)`` — a normalized title+published_date digest stops the
  same event arriving twice under different ids (e.g. TED vs Doffin).
* Every insert uses ``INSERT OR IGNORE`` and reports what happened, so a second
  identical run adds zero rows and yields byte-identical candidate ids.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from typing import Iterable

SCHEMA = """
CREATE TABLE IF NOT EXISTS raw_items (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    source       TEXT NOT NULL,
    source_id    TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    fetched_at   TEXT NOT NULL,
    week         TEXT,
    UNIQUE (source, source_id)
);

CREATE TABLE IF NOT EXISTS items (
    id             TEXT PRIMARY KEY,
    source         TEXT NOT NULL,
    source_id      TEXT NOT NULL,
    title          TEXT NOT NULL,
    summary_raw    TEXT NOT NULL DEFAULT '',
    source_url     TEXT NOT NULL,
    published_date TEXT NOT NULL DEFAULT '',
    country        TEXT NOT NULL DEFAULT '',
    category_hint  TEXT NOT NULL,
    content_hash   TEXT NOT NULL,
    retrieved_at   TEXT NOT NULL,
    week           TEXT,
    UNIQUE (source, source_id),
    UNIQUE (content_hash)
);

CREATE INDEX IF NOT EXISTS items_published_date ON items (published_date);
CREATE INDEX IF NOT EXISTS items_week ON items (week);

CREATE TABLE IF NOT EXISTS manual_review (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    source     TEXT NOT NULL,
    source_url TEXT NOT NULL,
    reason     TEXT NOT NULL,
    detail     TEXT NOT NULL DEFAULT '',
    week       TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (source, source_url, reason)
);
"""

ITEM_FIELDS = (
    "id",
    "source",
    "source_id",
    "title",
    "summary_raw",
    "source_url",
    "published_date",
    "country",
    "category_hint",
    "content_hash",
    "retrieved_at",
    "week",
)

#: Field order written to candidates.json (the downstream contract).
CANDIDATE_FIELDS = (
    "id",
    "source",
    "source_url",
    "published_date",
    "title",
    "summary_raw",
    "country",
    "category_hint",
    "retrieved_at",
)


def connect(path: str) -> sqlite3.Connection:
    """Open (and create) the SQLite database at ``path``."""
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def normalize_text(value: str) -> str:
    return " ".join((value or "").split()).casefold()


def content_hash(title: str, published_date: str) -> str:
    """Stable digest over normalized title + publication date."""
    seed = f"{normalize_text(title)}|{(published_date or '').strip()}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()


def item_id(source: str, source_id: str) -> str:
    """Deterministic candidate id: same notice -> same id, every run."""
    seed = f"{source}:{source_id}"
    return "nmb-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]


def insert_raw(
    conn: sqlite3.Connection,
    *,
    source: str,
    source_id: str,
    payload: dict | list | str,
    fetched_at: str,
    week: str | None = None,
) -> bool:
    """Store the untouched payload. Returns True when a row was inserted."""
    if not isinstance(payload, str):
        payload_json = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    else:
        payload_json = payload
    cur = conn.execute(
        "INSERT OR IGNORE INTO raw_items "
        "(source, source_id, payload_json, fetched_at, week) VALUES (?, ?, ?, ?, ?)",
        (source, source_id, payload_json, fetched_at, week),
    )
    return cur.rowcount == 1


def insert_item(
    conn: sqlite3.Connection,
    *,
    source: str,
    source_id: str,
    title: str,
    summary_raw: str,
    source_url: str,
    published_date: str,
    country: str,
    category_hint: str,
    retrieved_at: str,
    week: str | None = None,
) -> str:
    """Insert a normalized item with INSERT OR IGNORE.

    Returns ``"inserted"``, ``"duplicate_source"`` (same source+source_id) or
    ``"duplicate_content"`` (same normalized title+date from another id).
    """
    row = {
        "id": item_id(source, source_id),
        "source": source,
        "source_id": source_id,
        "title": (title or "").strip(),
        "summary_raw": (summary_raw or "").strip(),
        "source_url": source_url,
        "published_date": (published_date or "").strip(),
        "country": (country or "").strip().upper(),
        "category_hint": category_hint,
        "content_hash": content_hash(title, published_date),
        "retrieved_at": retrieved_at,
        "week": week,
    }
    placeholders = ", ".join("?" for _ in ITEM_FIELDS)
    cur = conn.execute(
        f"INSERT OR IGNORE INTO items ({', '.join(ITEM_FIELDS)}) "
        f"VALUES ({placeholders})",
        tuple(row[field] for field in ITEM_FIELDS),
    )
    if cur.rowcount == 1:
        return "inserted"
    exists = conn.execute(
        "SELECT 1 FROM items WHERE source = ? AND source_id = ?",
        (source, source_id),
    ).fetchone()
    return "duplicate_source" if exists else "duplicate_content"


def add_manual_review(
    conn: sqlite3.Connection,
    *,
    source: str,
    source_url: str,
    reason: str,
    detail: str = "",
    week: str | None = None,
    created_at: str,
) -> bool:
    """Queue a source URL a human must open manually. Returns True if new."""
    cur = conn.execute(
        "INSERT OR IGNORE INTO manual_review "
        "(source, source_url, reason, detail, week, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (source, source_url, reason, detail[:2000], week, created_at),
    )
    return cur.rowcount == 1


def week_items(conn: sqlite3.Connection, start_date: str, end_date: str) -> list[dict]:
    """Every normalized item published inside ``[start_date, end_date]``.

    Ordered deterministically so repeated runs serialize identically.
    """
    rows = conn.execute(
        "SELECT * FROM items "
        "WHERE published_date >= ? AND published_date <= ? "
        "ORDER BY published_date DESC, source, source_id, id",
        (start_date, end_date),
    ).fetchall()
    return [dict(row) for row in rows]


def candidate_payload(rows: Iterable[dict]) -> list[dict]:
    return [{field: row.get(field, "") for field in CANDIDATE_FIELDS} for row in rows]


def count_rows(conn: sqlite3.Connection, table: str) -> int:
    return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
