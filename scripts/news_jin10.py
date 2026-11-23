"""Read the latest Jin10 (金十数据) flashes from its public home page, as any visitor sees them, and print them as a
JSON list (the news collector's "command" source, configs/news/sources.json).

Runs in a separate environment with Playwright (the page renders its flash list in the browser; the platform's
own environment needs no browser):
    ~/L1/tools/pwenv/bin/python scripts/news_jin10.py            (setup: docs/guides/news-feed.md)

Only the free part is read: VIP flashes carry their title only, PLUS flashes a teaser at most, VIP articles a public
intro; all of them are marked locked.
Jin10's terms forbid using its content for AI training or commercial use: keep the text for this personal tool.
"""

from __future__ import annotations

import json
import re
import sys

URL = "https://www.jin10.com/"
LOCK_MARKERS = ("解锁VIP快讯", "解锁PLUS快讯", "PLUS专享快讯，解锁直达", "PLUS专享快讯")
# textContent, not innerText: items below the fold are not laid out yet and their innerText is empty.
# Article items (class "article") carry a headline with badges (.jin-tag: a column name such as 市场热点, or VIP),
# a public intro, and the article link under "查看更多".
EXTRACT = r"""() => [...document.querySelectorAll('.jin-flash-item-container')].map(c => {
  const item = c.querySelector('.jin-flash-item');
  const q = s => c.querySelector(s);
  const text = q('.flash-text') || q('.right-content_intro') || q('.article-content') || q('.right-article-content');
  const titleEl = q('.right-common-title') || q('.right-content_title') || q('.article-title') || q('.right-article-title');
  let title = '', badges = [], vipBadge = false;
  if (titleEl) {
    const copy = titleEl.cloneNode(true);
    const tags = [...copy.querySelectorAll('.jin-tag')];
    badges = tags.map(b => b.textContent.trim());
    vipBadge = tags.some(b => b.classList.contains('is-vip'));
    tags.forEach(b => b.remove());
    title = copy.textContent.trim();
  }
  return {id: c.id, cls: item ? item.className : '', title, badges, vip_badge: vipBadge,
          text: text ? text.textContent : '',
          ad: !!q('.ad-tag'),
          tags: [...c.querySelectorAll('.remark-item-title')].map(e => e.textContent.trim()),
          links: [...c.querySelectorAll('.flash-text a[href]')].map(a => a.href).slice(0, 3),
          remarks: [...c.querySelectorAll('.flash-remark a[href]')].map(a => ({
            href: a.href, title: (a.querySelector('.remark-item-title') || a).textContent.trim()})),
          whole: item ? item.textContent.replace(/\s+/g, ' ').trim().slice(0, 400) : ''};
})"""
NOT_TAGS = ("相关链接", "盯盘神器", "查看更多")   # remark captions, not topics
PROMOTIONS = ("盯盘神器",)                        # remark links that advertise Jin10's own products


def _strip(text: str) -> str:
    for marker in LOCK_MARKERS:
        text = text.replace(marker, " ")
    text = re.sub(r"^\s*(\d\d:\d\d:\d\d)?\s*(VIP|PLUS)?\s*", "", text)
    text = re.sub(r"[ \t\xa0]+", " ", text)
    return re.sub(r"\s*\n\s*", "\n", text).strip()


def parse_entries(entries: list[dict]) -> list[dict]:
    """Page entries -> news items (source_id, published_at, title, content, locked, url, category, extra).
    Advertisements are dropped; VIP items keep their title, PLUS items their teaser, both marked locked."""
    items, seen = [], set()
    for e in entries:
        m = re.fullmatch(r"flash(\d{14})\d*", e.get("id") or "")
        if not m or e["id"] in seen or e.get("ad"):
            continue
        seen.add(e["id"])
        stamp = m.group(1)
        published = f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]} {stamp[8:10]}:{stamp[10:12]}:{stamp[12:14]}"
        cls = e.get("cls") or ""
        tier = "plus" if "is-plus" in cls else "vip" if "is-vip" in cls or e.get("vip_badge") else None
        article = "article" in cls.split()
        title = _strip(e.get("title") or "") or None
        text = re.sub(r"\s*点击查看$", "", _strip(e.get("text") or ""))
        if not (title or text) and article:
            text = _strip(e.get("whole") or "")
        t = re.match(r"^【([^】]{2,80})】\s*(.*)$", text, re.S)
        if t and not title:
            title, text = t.group(1).strip(), t.group(2).strip()
        if tier == "vip" and not title:
            title, text = text or None, ""
        if not (title or text):
            continue
        tags = [g for g in (e.get("tags") or []) if g and not any(s in g for s in NOT_TAGS)]
        links = list(e.get("links") or []) + [r["href"] for r in e.get("remarks") or []
                                              if r.get("href") and not any(s in (r.get("title") or "") for s in PROMOTIONS)]
        column = next((b for b in e.get("badges") or [] if b and b not in ("VIP", "PLUS")), None)
        extra = {"tier": tier, "important": "is-important" in cls or None, "tags": tags or None, "column": column}
        items.append({
            "source_id": e["id"][len("flash"):], "published_at": published, "title": title,
            "content": text or None, "locked": tier is not None, "url": links[0] if links else None,
            "category": "文章" if article else None, "extra": {k: v for k, v in extra.items() if v},
        })
    return items


def main() -> int:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--disable-gpu", "--no-sandbox"])
        page = browser.new_context(locale="zh-CN", viewport={"width": 1400, "height": 1000}).new_page()
        page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_selector(".jin-flash-item-container", timeout=45_000)
        page.wait_for_timeout(3000)
        entries = page.evaluate(EXTRACT)
        browser.close()
    json.dump(parse_entries(entries), sys.stdout, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
