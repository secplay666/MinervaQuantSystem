"""消息面 (news feed): items collected from news flashes, announcements and official sources.

One item = one message from one source.  The same event reported by several sources stays as several items here;
merging them is a later processing step (the framework only collects and stores).  Times are Beijing time,
naive ISO strings ("YYYY-MM-DD HH:MM:SS"), the convention of the rest of the data platform.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from typing import Any
from zoneinfo import ZoneInfo

BEIJING = ZoneInfo("Asia/Shanghai")
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


@dataclass
class NewsItem:
    source: str                     # source id from configs/news/sources.json
    source_id: str                  # the source's own id (link, flash id) or a content hash
    published_at: str | None        # Beijing time, "YYYY-MM-DD HH:MM:SS"
    title: str | None = None
    content: str | None = None
    url: str | None = None
    language: str = "zh"
    category: str | None = None     # the source's own category (公告类型, feed name ...)
    locked: bool = False            # paid content shown as a title or a placeholder only
    symbols: list[str] = field(default_factory=list)   # securities the source tags the item with
    extra: dict[str, Any] = field(default_factory=dict)

    def row(self) -> dict[str, Any]:
        r = asdict(self)
        r["locked"] = int(self.locked)
        r["symbols"] = ",".join(self.symbols) if self.symbols else None
        r["extra"] = json.dumps(self.extra, ensure_ascii=False) if self.extra else None
        return r


def clean(text: Any) -> str | None:
    """Collapse whitespace; None for empty values (NaN included)."""
    if text is None:
        return None
    s = str(text)
    if s.lower() in ("nan", "none", "nat"):
        return None
    s = re.sub(r"[ \t　\xa0]+", " ", s).strip()
    s = re.sub(r"\s*\n\s*", "\n", s)
    return s or None


def split_headline(title: str | None, content: str | None) -> tuple[str | None, str | None]:
    """Flashes often open with "【headline】": it becomes the title when there is none (新浪) and is dropped when it
    only repeats the title (财联社)."""
    m = re.match(r"【([^】]{2,100})】\s*", content or "")
    if not m:
        return title, content
    head, rest = m.group(1).strip(), content[m.end():].strip() or None
    if title is None:
        return head, rest
    if re.sub(r"\s+", "", head) == re.sub(r"\s+", "", title):
        return title, rest
    return title, content


def content_id(*parts: Any) -> str:
    """A stable id from the item's content, for sources without one."""
    joined = "\x1f".join("" if p is None else str(p)[:300] for p in parts)
    return hashlib.sha1(joined.encode("utf-8")).hexdigest()[:20]


def beijing_time(value: Any, default_time: str = "00:00:00") -> str | None:
    """Normalise the time formats the sources use to Beijing "YYYY-MM-DD HH:MM:SS".

    Handles datetime/date objects, "2026-11-23 01:00:53", "2026-11-23T01:00:53Z" (converted from UTC), "20261123",
    RFC 822 ("Sun, 22 Nov 2026 18:00:00 GMT", converted) and date-only values (``default_time`` added)."""
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, date):
        return f"{value.isoformat()} {default_time}"
    else:
        s = str(value).strip()
        if not s or s.lower() in ("nan", "nat", "none"):
            return None
        if re.fullmatch(r"\d{8}", s):
            return f"{s[:4]}-{s[4:6]}-{s[6:]} {default_time}"
        if re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", s):
            y, m, d = s.split("-")
            return f"{int(y):04d}-{int(m):02d}-{int(d):02d} {default_time}"
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00").replace("/", "-"))
        except ValueError:
            try:
                dt = parsedate_to_datetime(s)
            except (TypeError, ValueError):
                return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(BEIJING).replace(tzinfo=None)
    return dt.strftime(TIME_FORMAT)


def now_text() -> str:
    return datetime.now(BEIJING).strftime(TIME_FORMAT)
