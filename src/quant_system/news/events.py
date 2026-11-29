"""消息面 events: the flashes of several sources about the same thing merged into one event, and the analysis store
(data/news/analysis.sqlite: events, their items, the model's analyses, quiz sets and reviews).

Separate from news.sqlite, which only the collector writes: the analyzer writes events and analyses, the API writes
reviews.  Items join an event when their normalised text overlaps an event seen in the last ``window_minutes``
(character 3-grams, overlap / the shorter text >= ``similarity``).  An event is analysed once, ``settle_minutes``
after its first item, so most re-posts have joined by then.
"""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

from .model import now_text

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY,
  first_at TEXT NOT NULL,
  last_at TEXT NOT NULL,
  title TEXT,
  text TEXT,
  language TEXT,
  sources TEXT NOT NULL,
  n_items INTEGER NOT NULL,
  locked INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_first ON events (first_at);
CREATE TABLE IF NOT EXISTS event_items (
  item_id INTEGER PRIMARY KEY,
  event_id INTEGER NOT NULL,
  source TEXT NOT NULL,
  published_at TEXT
);
CREATE INDEX IF NOT EXISTS event_items_event ON event_items (event_id);
CREATE TABLE IF NOT EXISTS analyses (
  id INTEGER PRIMARY KEY,
  event_id INTEGER NOT NULL,
  analyzer TEXT NOT NULL,
  created_at TEXT NOT NULL,
  ok INTEGER NOT NULL,
  relevant INTEGER,
  event_type TEXT,
  hardness TEXT,
  scheduled INTEGER,
  surprise TEXT,
  speaker TEXT,
  speaker_role TEXT,
  topic TEXT,
  horizon TEXT,
  confidence TEXT,
  reason TEXT,
  impacts TEXT,
  raw TEXT,
  seconds REAL,
  error TEXT,
  UNIQUE (event_id, analyzer)
);
CREATE INDEX IF NOT EXISTS analyses_analyzer ON analyses (analyzer, event_id);
CREATE TABLE IF NOT EXISTS quiz (
  quiz TEXT NOT NULL,
  position INTEGER NOT NULL,
  event_id INTEGER NOT NULL,
  PRIMARY KEY (quiz, event_id)
);
CREATE TABLE IF NOT EXISTS reviews (
  id INTEGER PRIMARY KEY,
  event_id INTEGER NOT NULL,
  reviewer TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  verdict TEXT NOT NULL,
  answer TEXT,
  comment TEXT,
  UNIQUE (event_id, reviewer)
);
CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT);
"""

TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
# Lead-ins that differ between re-posts of the same flash.
_PREFIX = re.compile(r"^(财联社\d+月\d+日电[，,]|金十数据\d+月\d+日讯[，,]|据[^：:，,]{1,14}[：:，,]|市场资讯[：:]|"
                     r"市场消息[：:]|消息人士[：:]?|知情人士[：:]?|【[^】]*】)")
_TRAILING_SOURCE = re.compile(r"[（(][^）)]{1,14}[）)]$")
_TICKER = re.compile(r"\([A-Z0-9.]{1,12}\)")
_PUNCT = re.compile(r"[\s，。、：:；;！!？?“”\"'‘’（）()《》〈〉·—\-…,.]")


def normalise(text: str | None) -> str:
    """The comparable core of a flash: no source lead-in, trailing source, tickers, spaces or punctuation."""
    t = (text or "").strip()
    for _ in range(3):
        t = _PREFIX.sub("", t).strip()
    t = _TRAILING_SOURCE.sub("", t)
    t = _TICKER.sub("", t)
    return _PUNCT.sub("", t).lower()


def grams(text: str, n: int = 3) -> frozenset[str]:
    text = text[:160]
    if len(text) <= n:
        return frozenset([text]) if text else frozenset()
    return frozenset(text[i:i + n] for i in range(len(text) - n + 1))


def overlap(a: frozenset[str], b: frozenset[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


@dataclass
class OpenEvent:
    id: int
    first_at: datetime
    last_at: datetime
    grams: frozenset[str]
    text_len: int
    sources: set[str] = field(default_factory=set)


@dataclass
class Item:
    id: int
    source: str
    published_at: str
    title: str | None
    content: str | None
    language: str | None
    locked: bool

    @property
    def text(self) -> str:
        return self.content or self.title or ""


def _parse(value: str) -> datetime:
    return datetime.strptime(value[:19], TIME_FORMAT)


class AnalysisStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as con:
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript(SCHEMA)

    def connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path, timeout=30)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA busy_timeout=30000")
        return con

    # -- state ----------------------------------------------------------------------------------------------------

    def get_state(self, key: str, default: str | None = None) -> str | None:
        with closing(self.connect()) as con:
            row = con.execute("SELECT value FROM state WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default

    def set_state(self, con: sqlite3.Connection, key: str, value: str) -> None:
        con.execute("INSERT INTO state (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                    (key, value))

    # -- clustering -------------------------------------------------------------------------------------------------

    def cluster(self, items: Iterable[Item], window_minutes: int = 120, similarity: float = 0.6,
                max_text: int = 1500) -> tuple[int, int]:
        """Assign items (in id order) to events; returns (items assigned, events created)."""
        items = sorted(items, key=lambda i: i.id)
        if not items:
            return 0, 0
        window = timedelta(minutes=window_minutes)
        earliest = min(_parse(i.published_at) for i in items) - window
        assigned = created = 0
        with closing(self.connect()) as con, con:
            open_events = [
                OpenEvent(r["id"], _parse(r["first_at"]), _parse(r["last_at"]), grams(normalise(r["text"] or r["title"])),
                          len(r["text"] or ""), set((r["sources"] or "").split(",")))
                for r in con.execute("SELECT id, first_at, last_at, title, text, sources FROM events WHERE last_at >= ?",
                                     (earliest.strftime(TIME_FORMAT),))]
            for item in items:
                if con.execute("SELECT 1 FROM event_items WHERE item_id = ?", (item.id,)).fetchone():
                    continue
                at = _parse(item.published_at)
                g = grams(normalise(item.text))
                best, best_score = None, 0.0
                for ev in open_events:
                    if abs((at - ev.last_at).total_seconds()) > window.total_seconds() and \
                            abs((at - ev.first_at).total_seconds()) > window.total_seconds():
                        continue
                    score = overlap(g, ev.grams)
                    if score > best_score:
                        best, best_score = ev, score
                text = (item.content or item.title or "")[:max_text]
                if best is not None and best_score >= similarity:
                    best.sources.add(item.source)
                    best.first_at, best.last_at = min(best.first_at, at), max(best.last_at, at)
                    params: dict[str, Any] = {"id": best.id, "first": best.first_at.strftime(TIME_FORMAT),
                                              "last": best.last_at.strftime(TIME_FORMAT),
                                              "sources": ",".join(sorted(best.sources)), "now": now_text()}
                    con.execute("UPDATE events SET first_at = :first, last_at = :last, sources = :sources, "
                                "n_items = n_items + 1, updated_at = :now WHERE id = :id", params)
                    if len(text) > best.text_len:   # keep the fullest wording (a later re-post often adds detail)
                        con.execute("UPDATE events SET text = ?, title = coalesce(title, ?) WHERE id = ?",
                                    (text, item.title, best.id))
                        best.text_len, best.grams = len(text), best.grams | g
                    event_id = best.id
                else:
                    cur = con.execute(
                        "INSERT INTO events (first_at, last_at, title, text, language, sources, n_items, locked, "
                        "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?)",
                        (item.published_at[:19], item.published_at[:19], item.title, text, item.language, item.source,
                         int(item.locked), now_text(), now_text()))
                    event_id = cur.lastrowid
                    open_events.append(OpenEvent(event_id, at, at, g, len(text), {item.source}))
                    created += 1
                con.execute("INSERT INTO event_items (item_id, event_id, source, published_at) VALUES (?, ?, ?, ?)",
                            (item.id, event_id, item.source, item.published_at))
                assigned += 1
            self.set_state(con, "last_item_id", str(max(i.id for i in items)))
        return assigned, created

    # -- analyses ---------------------------------------------------------------------------------------------------

    def pending(self, analyzer: str, settled_before: str, limit: int = 200, since: str | None = None) -> list[sqlite3.Row]:
        """Events without an analysis by ``analyzer`` whose first item is older than ``settled_before``; newest
        first, so a backlog never delays today's events."""
        sql = ("SELECT e.* FROM events e WHERE e.first_at <= ? AND NOT EXISTS "
               "(SELECT 1 FROM analyses a WHERE a.event_id = e.id AND a.analyzer = ?)")
        params: list[Any] = [settled_before, analyzer]
        if since:
            sql += " AND e.first_at >= ?"
            params.append(since)
        sql += " ORDER BY e.first_at DESC LIMIT ?"
        params.append(limit)
        with closing(self.connect()) as con:
            return con.execute(sql, params).fetchall()

    def save_analysis(self, event_id: int, analyzer: str, result: dict[str, Any] | None, raw: str | None,
                      seconds: float | None, error: str | None) -> None:
        r = result or {}
        row = {
            "event_id": event_id, "analyzer": analyzer, "created_at": now_text(), "ok": int(result is not None),
            "relevant": None if not r else int(bool(r.get("relevant"))), "event_type": r.get("event_type"),
            "hardness": r.get("hardness"), "scheduled": None if not r else int(bool(r.get("scheduled"))),
            "surprise": r.get("surprise"), "speaker": r.get("speaker") or None, "speaker_role": r.get("speaker_role"),
            "topic": r.get("topic") or None, "horizon": r.get("horizon"), "confidence": r.get("confidence"),
            "reason": r.get("reason"), "impacts": json.dumps(r.get("impacts") or [], ensure_ascii=False) if r else None,
            "raw": raw, "seconds": seconds, "error": error,
        }
        cols = ", ".join(row)
        with closing(self.connect()) as con, con:
            con.execute(f"INSERT INTO analyses ({cols}) VALUES ({', '.join(':' + k for k in row)}) "
                        f"ON CONFLICT (event_id, analyzer) DO UPDATE SET "
                        + ", ".join(f"{k} = excluded.{k}" for k in row if k not in ("event_id", "analyzer")), row)

    def delete_failed(self, analyzer: str) -> int:
        """Failed analyses are retried: drop them so the events are pending again."""
        with closing(self.connect()) as con, con:
            return con.execute("DELETE FROM analyses WHERE analyzer = ? AND ok = 0", (analyzer,)).rowcount
