"""Read side of the news feed for the API and the CLI (data/news/news.sqlite, written by the collector)."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from ..news.model import BEIJING

CONFIG = Path("configs") / "news" / "sources.json"


class NewsMissing(LookupError):
    pass


class NewsQueries:
    def __init__(self, root: Path):
        self.root = Path(root)
        self._config: tuple[float, dict[str, Any]] | None = None

    # -- helpers ------------------------------------------------------------------------------------------------

    def config(self) -> dict[str, Any]:
        path = self.root / CONFIG
        if not path.is_file():
            return {"sources": []}
        mtime = path.stat().st_mtime
        if self._config is None or self._config[0] != mtime:
            self._config = (mtime, json.loads(path.read_text(encoding="utf-8")))
        return self._config[1]

    @property
    def db_path(self) -> Path:
        return self.root / self.config().get("database", "data/news/news.sqlite")

    def _connect(self) -> sqlite3.Connection:
        if not self.db_path.is_file():
            raise NewsMissing("还没有采集到消息（采集服务 quant-news 未运行过）")
        con = sqlite3.connect(f"file:{self.db_path.as_posix()}?mode=ro", uri=True, timeout=10)
        con.row_factory = sqlite3.Row
        return con

    def _names(self) -> dict[str, str]:
        return {s["id"]: s.get("name", s["id"]) for s in self.config().get("sources", [])}

    @staticmethod
    def _now() -> datetime:
        return datetime.now(BEIJING).replace(tzinfo=None)

    # -- queries -----------------------------------------------------------------------------------------------

    def items(self, sources: list[str] | None = None, q: str | None = None, language: str | None = None,
              before: str | None = None, limit: int = 100, unlocked_only: bool = False) -> dict[str, Any]:
        """Newest first.  ``before`` is the cursor returned as ``next_before`` ("published_at|id")."""
        where, params = ["published_at IS NOT NULL"], []
        if sources:
            where.append(f"source IN ({','.join('?' * len(sources))})")
            params += sources
        if language:
            where.append("language = ?")
            params.append(language)
        if unlocked_only:
            where.append("locked = 0")
        if q:
            where.append("(title LIKE ? OR content LIKE ?)")
            params += [f"%{q}%", f"%{q}%"]
        if before:
            at, _, ident = before.partition("|")
            where.append("(published_at < ? OR (published_at = ? AND id < ?))")
            params += [at, at, int(ident or 0)]
        limit = max(1, min(int(limit), 500))
        names = self._names()
        with closing(self._connect()) as con:
            rows = con.execute(
                f"SELECT id, source, source_id, published_at, title, content, url, language, category, locked, "
                f"symbols, extra FROM items WHERE {' AND '.join(where)} "
                f"ORDER BY published_at DESC, id DESC LIMIT ?", params + [limit + 1]).fetchall()
        out = []
        for r in rows[:limit]:
            extra = json.loads(r["extra"]) if r["extra"] else {}
            out.append({"id": r["id"], "source": r["source"], "source_name": names.get(r["source"], r["source"]),
                        "published_at": r["published_at"], "title": r["title"], "content": r["content"],
                        "url": r["url"], "language": r["language"], "category": r["category"],
                        "locked": bool(r["locked"]), "symbols": r["symbols"].split(",") if r["symbols"] else [],
                        "tags": extra.get("tags") or [], "important": bool(extra.get("important")),
                        "column": extra.get("column")})
        last = rows[limit - 1] if len(rows) > limit else None
        return {"items": out, "next_before": f"{last['published_at']}|{last['id']}" if last else None}

    def status(self) -> dict[str, Any]:
        """Every configured source with its item counts and its last fetch."""
        now = self._now()
        today = now.strftime("%Y-%m-%d")
        since = (now - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
        with closing(self._connect()) as con:
            counts = {r["source"]: dict(r) for r in con.execute(
                "SELECT source, count(*) AS items, sum(published_at >= ?) AS today, sum(published_at >= ?) AS last_24h, "
                "max(published_at) AS latest FROM items GROUP BY source", (today, since))}
            fetches = {r["source"]: dict(r) for r in con.execute(
                "SELECT f.source, f.started_at, f.ok, f.new_items, f.error FROM fetches f JOIN "
                "(SELECT source, max(id) AS id FROM fetches GROUP BY source) last ON f.id = last.id")}
            fails = {r["source"]: r["n"] for r in con.execute(
                "SELECT source, count(*) AS n FROM fetches WHERE ok = 0 AND started_at >= ? GROUP BY source", (since,))}
        sources = []
        for spec in self.config().get("sources", []):
            sid = spec["id"]
            c, f = counts.get(sid, {}), fetches.get(sid)
            sources.append({
                "id": sid, "name": spec.get("name", sid), "kind": spec["kind"], "language": spec.get("language", "zh"),
                "category": spec.get("category"), "interval_minutes": spec.get("interval_minutes"),
                "enabled": spec.get("enabled", True), "items": c.get("items", 0), "today": c.get("today") or 0,
                "last_24h": c.get("last_24h") or 0, "latest": c.get("latest"),
                "last_fetch": {"at": f["started_at"], "ok": bool(f["ok"]), "new": f["new_items"], "error": f["error"]}
                if f else None,
                "failures_24h": fails.get(sid, 0)})
        return {"now": now.strftime("%Y-%m-%d %H:%M:%S"), "sources": sources,
                "total": sum(s["items"] for s in sources), "today": sum(s["today"] for s in sources)}
