"""Sources of the news feed, configured in configs/news/sources.json.  Three kinds:

  akshare   an AKShare function returning a DataFrame; ``fields`` maps its columns to NewsItem fields
  rss       an RSS 2.0 / RSS 1.0 (RDF) / Atom feed
  command   an external program printing a JSON list of items (the Jin10 page, read in a separate browser
            environment by scripts/news_jin10.py, so the platform's own environment needs no browser)

Every source only reads what the site publishes to any visitor, at the configured interval.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable

from .model import BEIJING, NewsItem, beijing_time, clean, content_id, split_headline

REPO = Path(__file__).resolve().parents[3]
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"


class SourceUnavailable(RuntimeError):
    """The source cannot run on this host (e.g. the browser environment for Jin10 is not installed)."""


@dataclass
class Source:
    id: str
    name: str
    kind: str
    interval_minutes: float = 10
    language: str = "zh"
    category: str | None = None
    enabled: bool = True
    timeout: float = 60
    options: dict[str, Any] = field(default_factory=dict)

    def fetch(self) -> list[NewsItem]:  # pragma: no cover - overridden
        raise NotImplementedError


# -- akshare ---------------------------------------------------------------------------------------------------------

@dataclass
class AkshareSource(Source):
    """``options``: function, kwargs, fields {title, content, time | date+time, url, category, symbols, id},
    date_param + dates ("today", "yesterday") for per-day functions, default_time for date-only rows."""

    loader: Callable[..., Any] | None = None   # tests inject a fake; default: getattr(akshare, function)

    def _call(self, **kwargs: Any) -> Any:
        if self.loader is not None:
            return self.loader(**kwargs)
        import akshare
        return getattr(akshare, self.options["function"])(**kwargs)

    def fetch(self) -> list[NewsItem]:
        kwargs = dict(self.options.get("kwargs") or {})
        date_param = self.options.get("date_param")
        days = [None]
        if date_param:
            today = today_beijing()
            offsets = {"today": 0, "yesterday": 1}
            days = [today - timedelta(days=offsets[d]) for d in self.options.get("dates", ["today"])]
        items: list[NewsItem] = []
        for day in days:
            if day is not None:
                kwargs[date_param] = day.strftime("%Y%m%d")
            frame = self._call(**kwargs)
            if frame is None or len(frame) == 0:
                continue
            items.extend(self._items(frame, day))
        return items

    def _items(self, frame: Any, day: date | None) -> list[NewsItem]:
        f = self.options["fields"]
        default_time = self.options.get("default_time", "00:00:00")
        out = []
        for row in frame.to_dict("records"):
            title = clean(row.get(f["title"])) if f.get("title") else None
            content = clean(row.get(f["content"])) if f.get("content") else None
            if "date" in f and "time" in f:
                when = beijing_time(f"{row.get(f['date'])} {row.get(f['time'])}")
            elif "time" in f:
                when = beijing_time(row.get(f["time"]), default_time)
            else:
                when = beijing_time(day, default_time) if day else None
            url = clean(row.get(f["url"])) if f.get("url") else None
            category = clean(row.get(f["category"])) if f.get("category") else self.category
            symbols = [s for s in [clean(row.get(f["symbols"]))] if s] if f.get("symbols") else []
            sid = clean(row.get(f["id"])) if f.get("id") else url
            if not sid:
                sid = content_id(when, title, content)
            if not (title or content):
                continue
            title, content = split_headline(title, content)   # after the id, which stays that of the raw text
            out.append(NewsItem(self.id, sid, when, title, content, url, self.language, category, False, symbols))
        return out


# -- rss ---------------------------------------------------------------------------------------------------------

def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child_text(node: ET.Element, *names: str) -> str | None:
    for child in node:
        if _local(child.tag) in names:
            if _local(child.tag) == "link" and child.get("href"):
                return child.get("href")
            text = "".join(child.itertext())
            if text and text.strip():
                return text.strip()
    return None


def parse_feed(xml_text: str | bytes, source: str, language: str, category: str | None) -> list[NewsItem]:
    """RSS 2.0 <item>, RSS 1.0 (RDF) <item>, Atom <entry>; namespaces ignored."""
    root = ET.fromstring(xml_text)
    items = []
    for node in root.iter():
        if _local(node.tag) not in ("item", "entry"):
            continue
        title = clean(_child_text(node, "title"))
        link = clean(_child_text(node, "link"))
        summary = _child_text(node, "description", "summary", "content", "encoded")
        if summary and "<" in summary:  # HTML in the summary: keep the text
            try:
                summary = "".join(ET.fromstring(f"<x>{summary}</x>").itertext())
            except ET.ParseError:
                summary = re.sub(r"<[^>]+>", " ", summary)
        when = beijing_time(_child_text(node, "pubDate", "published", "updated", "date", "issued"))
        guid = clean(_child_text(node, "guid", "id")) or link or content_id(when, title)
        if not (title or summary):
            continue
        items.append(NewsItem(source, guid, when, title, clean(summary), link, language, category))
    return items


@dataclass
class RssSource(Source):
    getter: Callable[[str, float], bytes] | None = None   # tests inject; default: requests

    def fetch(self) -> list[NewsItem]:
        url = self.options["url"]
        if self.getter is not None:
            body = self.getter(url, self.timeout)
        else:
            import requests
            r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=self.timeout)
            r.raise_for_status()
            body = r.content
        return parse_feed(body, self.id, self.language, self.category)


# -- command ---------------------------------------------------------------------------------------------------

def _expand(arg: str) -> str:
    return arg.replace("{repo}", str(REPO)).replace("{home}", str(Path.home()))


@dataclass
class CommandSource(Source):
    """Runs ``options.command`` (list; {repo} and {home} expanded); stdout must be a JSON list of objects with
    NewsItem fields (source_id, published_at, title, content, url, locked, category, extra)."""

    def fetch(self) -> list[NewsItem]:
        command = [_expand(a) for a in self.options["command"]]
        if not Path(command[0]).exists():
            raise SourceUnavailable(f"{command[0]} not found (see docs/guides/news-feed.md)")
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        done = subprocess.run(command, capture_output=True, timeout=self.timeout, env=env)
        if done.returncode != 0:
            raise RuntimeError(f"exit {done.returncode}: {done.stderr.decode('utf-8', 'replace')[-300:]}")
        rows = json.loads(done.stdout.decode("utf-8"))
        items = []
        for r in rows:
            items.append(NewsItem(
                self.id, str(r["source_id"]), beijing_time(r.get("published_at")), clean(r.get("title")),
                clean(r.get("content")), clean(r.get("url")), self.language, r.get("category") or self.category,
                bool(r.get("locked")), list(r.get("symbols") or []), dict(r.get("extra") or {})))
        return items


# -- configuration -----------------------------------------------------------------------------------------------

KINDS = {"akshare": AkshareSource, "rss": RssSource, "command": CommandSource}
COMMON = {"id", "name", "kind", "interval_minutes", "language", "category", "enabled", "timeout"}


def load_config(path: Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def build_sources(config: dict[str, Any]) -> list[Source]:
    sources = []
    for spec in config["sources"]:
        cls = KINDS[spec["kind"]]
        common = {k: spec[k] for k in COMMON if k in spec}
        options = {k: v for k, v in spec.items() if k not in COMMON}
        sources.append(cls(**common, options=options))
    ids = [s.id for s in sources]
    if len(ids) != len(set(ids)):
        raise ValueError(f"duplicate source ids in the news config: {ids}")
    return sources


def today_beijing() -> date:
    from datetime import datetime
    return datetime.now(BEIJING).date()
