"""SQLite store of the news feed (data/news/news.sqlite): items, and one row per fetch of a source.

Separate from the business database (data/app/app.sqlite, alembic-managed): this is collected data, written by
the collector process only and read by the API.  WAL mode lets the API read while the collector writes.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from .model import NewsItem, now_text

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
  id INTEGER PRIMARY KEY,
  source TEXT NOT NULL,
  source_id TEXT NOT NULL,
  published_at TEXT,
  fetched_at TEXT NOT NULL,
  title TEXT,
  content TEXT,
  url TEXT,
  language TEXT,
  category TEXT,
  locked INTEGER NOT NULL DEFAULT 0,
  symbols TEXT,
  extra TEXT,
  UNIQUE (source, source_id)
);
CREATE INDEX IF NOT EXISTS items_published ON items (published_at);
CREATE INDEX IF NOT EXISTS items_source_published ON items (source, published_at);
CREATE TABLE IF NOT EXISTS fetches (
  id INTEGER PRIMARY KEY,
  source TEXT NOT NULL,
  started_at TEXT NOT NULL,
  seconds REAL,
  ok INTEGER NOT NULL,
  items INTEGER,
  new_items INTEGER,
  updated_items INTEGER,
  error TEXT
);
CREATE INDEX IF NOT EXISTS fetches_source ON fetches (source, started_at);
"""

INSERT_NEW = """
INSERT OR IGNORE INTO items (source, source_id, published_at, fetched_at, title, content, url, language, category,
                             locked, symbols, extra)
VALUES (:source, :source_id, :published_at, :fetched_at, :title, :content, :url, :language, :category, :locked,
        :symbols, :extra)
"""
UPDATE_CHANGED = """
UPDATE items SET title = :title, content = :content, locked = :locked, extra = :extra
WHERE source = :source AND source_id = :source_id
  AND coalesce(:content, '') <> coalesce(content, '')
  AND length(coalesce(:content, '')) >= length(coalesce(content, ''))
"""


@dataclass
class SaveResult:
    items: int
    new: int
    updated: int


class NewsStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as con:
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript(SCHEMA)

    def connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path, timeout=30)
        con.row_factory = sqlite3.Row
        return con

    def save(self, items: Iterable[NewsItem]) -> SaveResult:
        """Insert new items; an item already stored is updated only when its content changed and did not shrink
        (sources edit flashes; a paid item never replaces its earlier free text with a placeholder)."""
        fetched = now_text()
        rows = [dict(i.row(), fetched_at=fetched) for i in items]
        new = updated = 0
        with closing(self.connect()) as con, con:
            for row in rows:
                if con.execute(INSERT_NEW, row).rowcount == 1:
                    new += 1
                else:
                    updated += con.execute(UPDATE_CHANGED, row).rowcount
        return SaveResult(len(rows), new, updated)

    def log_fetch(self, source: str, started_at: str, seconds: float, ok: bool, result: SaveResult | None,
                  error: str | None) -> None:
        with closing(self.connect()) as con, con:
            con.execute("INSERT INTO fetches (source, started_at, seconds, ok, items, new_items, updated_items, error) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (source, started_at, round(seconds, 2), int(ok), result.items if result else None,
                         result.new if result else None, result.updated if result else None,
                         error[:500] if error else None))

    def prune_fetches(self, keep_days: int = 90) -> int:
        with closing(self.connect()) as con, con:
            cur = con.execute("DELETE FROM fetches WHERE started_at < datetime('now', ?)", (f"-{keep_days} days",))
            return cur.rowcount

    def counts(self) -> list[dict[str, Any]]:
        with closing(self.connect()) as con:
            return [dict(r) for r in con.execute(
                "SELECT source, count(*) AS items, max(published_at) AS latest FROM items GROUP BY source")]
