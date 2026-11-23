"""消息面 news feed (src/quant_system/news, app/news.py, scripts/news_jin10.py): time normalisation, the three source
kinds, the store's insert/update rules, the collector's schedule and failure isolation, the Jin10 page parser and
the API."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import sys
import time
from pathlib import Path

import pandas as pd
import pytest

from quant_system.news.collector import Collector
from quant_system.news.model import NewsItem, beijing_time, content_id, split_headline
from quant_system.news.sources import (AkshareSource, CommandSource, RssSource, Source, SourceUnavailable,
                                       build_sources, parse_feed)
from quant_system.news.store import NewsStore

ROOT = Path(__file__).resolve().parents[1]


def test_times_are_normalised_to_beijing() -> None:
    assert beijing_time("Sun, 22 Nov 2026 18:00:00 GMT") == "2026-11-23 02:00:00"
    assert beijing_time("2026-11-22T21:30:00Z") == "2026-11-23 05:30:00"
    assert beijing_time("2026-11-23T09:15:00+08:00") == "2026-11-23 09:15:00"
    assert beijing_time("2026-11-23 01:00:53") == "2026-11-23 01:00:53"
    assert beijing_time("20261120", "19:00:00") == "2026-11-20 19:00:00"
    assert beijing_time("2026-11-3") == "2026-11-03 00:00:00"
    assert beijing_time(None) is None and beijing_time("nan") is None and beijing_time("not a date") is None


def test_an_akshare_source_maps_columns_and_makes_stable_ids() -> None:
    frame = pd.DataFrame({"标题": ["央行开展逆回购", "美联储讲话"], "内容": ["4995亿元", "鲍威尔：……"],
                          "发布日期": ["2026-11-23", "2026-11-23"], "发布时间": ["09:23:07", "01:00:00"]})
    source = AkshareSource("cls", "财联社", "akshare", options={"fields": {
        "title": "标题", "content": "内容", "date": "发布日期", "time": "发布时间"}}, loader=lambda **_: frame)
    items = source.fetch()
    assert [i.published_at for i in items] == ["2026-11-23 09:23:07", "2026-11-23 01:00:00"]
    assert items[0].title == "央行开展逆回购" and items[0].source == "cls"
    assert items[0].source_id == source.fetch()[0].source_id      # same content, same id
    assert items[0].source_id != items[1].source_id


def test_a_leading_headline_becomes_the_title_or_is_dropped_when_it_repeats_it() -> None:
    assert split_headline(None, "【俄船只遇袭】联合国机构严重关切。") == ("俄船只遇袭", "联合国机构严重关切。")
    assert split_headline("海军舰机亮相航展", "【海军舰机亮相航展】财联社11月23日电") == ("海军舰机亮相航展", "财联社11月23日电")
    assert split_headline("别的标题", "【小标题】正文") == ("别的标题", "【小标题】正文")
    assert split_headline(None, "没有标题的快讯") == (None, "没有标题的快讯")
    frame = pd.DataFrame({"内容": ["【标题甲】正文甲"], "时间": ["2026-11-23 10:16:31"]})
    source = AkshareSource("sina", "新浪", "akshare", options={"fields": {"content": "内容", "time": "时间"}},
                           loader=lambda **_: frame)
    item = source.fetch()[0]
    assert (item.title, item.content) == ("标题甲", "正文甲")
    assert item.source_id == content_id("2026-11-23 10:16:31", None, "【标题甲】正文甲")   # the raw text's id


def test_a_per_day_source_asks_for_each_configured_day() -> None:
    calls = []

    def loader(**kwargs):
        calls.append(kwargs)
        return pd.DataFrame({"公告标题": [f"公告{kwargs['date']}"], "网址": [f"https://x/{kwargs['date']}"],
                             "公告类型": ["其他"], "代码": ["600000"]})

    source = AkshareSource("em_notices", "公告", "akshare", options={
        "kwargs": {"symbol": "全部"}, "date_param": "date", "dates": ["today", "yesterday"],
        "fields": {"title": "公告标题", "url": "网址", "category": "公告类型", "symbols": "代码"}}, loader=loader)
    items = source.fetch()
    assert len(calls) == 2 and all(c["symbol"] == "全部" for c in calls) and calls[0]["date"] != calls[1]["date"]
    assert items[0].source_id.startswith("https://x/") and items[0].symbols == ["600000"]
    assert items[0].category == "其他" and items[0].published_at.endswith("00:00:00")


RSS2 = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>Fed</title>
<item><title>FOMC statement</title><link>https://www.federalreserve.gov/a.htm</link>
<description><![CDATA[<p>The Committee <b>decided</b> to maintain the target range.</p>]]></description>
<pubDate>Wed, 18 Nov 2026 19:00:00 GMT</pubDate><guid>https://www.federalreserve.gov/a.htm</guid></item>
</channel></rss>"""
ATOM = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>ECB</title>
<entry><title>Monetary policy decisions</title><link href="https://www.ecb.europa.eu/p.html"/>
<id>tag:ecb,2026:1</id><updated>2026-11-20T13:15:00Z</updated><summary>Rates unchanged.</summary></entry></feed>"""
RDF = b"""<?xml version="1.0"?><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
xmlns="http://purl.org/rss/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/">
<item rdf:about="https://www.boj.or.jp/x.htm"><title>Statement on Monetary Policy</title>
<link>https://www.boj.or.jp/x.htm</link><dc:date>2026-11-20T12:00:00+09:00</dc:date></item></rdf:RDF>"""


def test_rss_atom_and_rdf_feeds_parse() -> None:
    fed = parse_feed(RSS2, "fed", "en", "央行")[0]
    assert fed.title == "FOMC statement" and fed.published_at == "2026-11-19 03:00:00"
    assert fed.content == "The Committee decided to maintain the target range." and fed.language == "en"
    ecb = parse_feed(ATOM, "ecb", "en", None)[0]
    assert ecb.url == "https://www.ecb.europa.eu/p.html" and ecb.published_at == "2026-11-20 21:15:00"
    assert ecb.source_id == "tag:ecb,2026:1"
    boj = parse_feed(RDF, "boj", "en", None)[0]
    assert boj.published_at == "2026-11-20 11:00:00" and boj.source_id == "https://www.boj.or.jp/x.htm"
    rss = RssSource("fed", "美联储", "rss", options={"url": "https://x"}, getter=lambda url, timeout: RSS2)
    assert rss.fetch()[0].title == "FOMC statement"


def test_the_store_inserts_once_and_updates_only_with_more_content(tmp_path: Path) -> None:
    store = NewsStore(tmp_path / "news.sqlite")
    item = NewsItem("jin10", "1", "2026-11-23 09:00:00", "标题", "短")
    assert store.save([item]).new == 1
    again = store.save([item])
    assert (again.new, again.updated) == (0, 0)
    longer = store.save([NewsItem("jin10", "1", "2026-11-23 09:00:00", "标题", "短讯补充了全文")])
    assert (longer.new, longer.updated) == (0, 1)
    placeholder = store.save([NewsItem("jin10", "1", "2026-11-23 09:00:00", "标题", "锁", locked=True)])
    assert placeholder.updated == 0
    with sqlite3.connect(tmp_path / "news.sqlite") as con:
        assert con.execute("SELECT content, locked FROM items").fetchone() == ("短讯补充了全文", 0)


class FakeSource(Source):
    def __init__(self, id, items=None, error=None, delay=0.0, interval=5, timeout=10):
        super().__init__(id, id, "fake", interval_minutes=interval, timeout=timeout)
        self.items, self.error, self.delay, self.calls = items or [], error, delay, 0

    def fetch(self):
        self.calls += 1
        if self.delay:
            time.sleep(self.delay)
        if self.error:
            raise self.error
        return self.items


def test_the_collector_keeps_going_when_a_source_fails_and_respects_intervals(tmp_path: Path) -> None:
    now = [1000.0]
    good = FakeSource("good", [NewsItem("good", "a", "2026-11-23 09:00:00", "x")], interval=5)
    bad = FakeSource("bad", error=RuntimeError("HTTP 500"), interval=10)
    missing = FakeSource("missing", error=SourceUnavailable("no browser"), interval=5)
    collector = Collector(NewsStore(tmp_path / "n.sqlite"), [good, bad, missing], clock=lambda: now[0])
    outcomes = collector.step()
    assert [o.ok for o in outcomes] == [True, False, False] and "HTTP 500" in outcomes[1].error
    now[0] += 5 * 60
    collector.step()
    assert (good.calls, bad.calls, missing.calls) == (2, 1, 1)       # bad waits 10 min, missing an hour
    now[0] += 5 * 60
    collector.step()
    assert (good.calls, bad.calls, missing.calls) == (3, 2, 1)
    with sqlite3.connect(tmp_path / "n.sqlite") as con:
        assert con.execute("SELECT count(*), sum(ok) FROM fetches").fetchone() == (6, 3)


def test_a_hanging_source_is_abandoned_after_its_timeout(tmp_path: Path) -> None:
    slow = FakeSource("slow", delay=2.0, timeout=0.1)
    collector = Collector(NewsStore(tmp_path / "n.sqlite"), [slow])
    collector.join_grace = 0.1
    started = time.monotonic()
    outcome = collector.run_source(slow)
    assert not outcome.ok and "timed out" in outcome.error and time.monotonic() - started < 1.5


def test_a_command_source_reads_a_json_list(tmp_path: Path) -> None:
    script = tmp_path / "emit.py"
    script.write_text("import json; print(json.dumps([{'source_id': '20261123090934508800', "
                      "'published_at': '2026-11-23 09:09:34', 'content': '现货黄金突破3600美元', 'locked': False, "
                      "'extra': {'important': True, 'tags': ['现货黄金']}}], ensure_ascii=False))", encoding="utf-8")
    source = CommandSource("jin10", "金十", "command", options={"command": [sys.executable, str(script)]})
    item = source.fetch()[0]
    assert item.source_id == "20261123090934508800" and item.extra["tags"] == ["现货黄金"]
    with pytest.raises(SourceUnavailable):
        CommandSource("x", "x", "command", options={"command": [str(tmp_path / "nope"), "a"]}).fetch()


def _jin10():
    spec = importlib.util.spec_from_file_location("news_jin10", ROOT / "scripts" / "news_jin10.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_jin10_parser_keeps_free_text_marks_paid_items_and_drops_ads() -> None:
    entries = [
        {"id": "flash20261123090934508800", "cls": "jin-flash-item flash is-important", "title": "",
         "text": "现货黄金突破3600美元/盎司，日内涨1.82%。", "tags": ["现货黄金", "相关链接"], "links": []},
        {"id": "flash20261123091638198800", "cls": "jin-flash-item flash is-vip", "title": "",
         "text": "VIP盛宝银行：黄金基本面并未改变解锁VIP快讯", "tags": [], "links": []},
        {"id": "flash20261123091246969800", "cls": "jin-flash-item flash is-plus", "title": "",
         "text": "PLUS【A股温度计】换手率回升解锁PLUS快讯", "tags": [], "links": []},
        {"id": "flash20261123091124345800", "cls": "jin-flash-item flash", "title": "黄金投资者周报上新！", "ad": True,
         "text": "广告", "tags": [], "links": []},
        {"id": "flash20261123091650002800", "cls": "jin-flash-item flash", "title": "邮轮首航抵达香港",
         "text": "金十数据11月23日讯，……（央视新闻）", "tags": [], "links": ["https://cctv.example/x"]},
        {"id": "flash20261123090934508800", "cls": "jin-flash-item flash", "title": "", "text": "重复", "tags": []},
        {"id": "flash20261123100845564800", "cls": "jin-flash-item article is-important", "badges": ["市场热点"],
         "title": "罕见一周！铜铝锡接连逼仓后又集体暴跌", "text": "全球金属市场经历反常一周。点击查看", "tags": ["查看更多"],
         "links": [], "remarks": [{"href": "https://xnews.jin10.com/details/235764", "title": "查看更多"}]},
        {"id": "flash20261123100341969800", "cls": "jin-flash-item article is-important", "badges": ["VIP"],
         "vip_badge": True, "title": "3500将成为黄金重要防守", "text": "黄金基本面尚未动摇。", "tags": ["盯盘神器"],
         "remarks": [{"href": "https://www.jin10.com/app", "title": "盯盘神器"}]},
    ]
    items = _jin10().parse_entries(entries)
    assert [i["source_id"] for i in items] == ["20261123090934508800", "20261123091638198800",
                                               "20261123091246969800", "20261123091650002800",
                                               "20261123100845564800", "20261123100341969800"]
    gold, vip, plus, cruise, article, vip_article = items
    assert gold["published_at"] == "2026-11-23 09:09:34" and gold["extra"] == {"important": True, "tags": ["现货黄金"]}
    assert vip["locked"] and vip["title"] == "盛宝银行：黄金基本面并未改变" and vip["content"] is None
    assert plus["locked"] and plus["title"] == "A股温度计" and plus["content"] == "换手率回升"
    assert cruise["title"] == "邮轮首航抵达香港" and cruise["url"] == "https://cctv.example/x" and not cruise["locked"]
    assert article["title"] == "罕见一周！铜铝锡接连逼仓后又集体暴跌" and article["content"] == "全球金属市场经历反常一周。"
    assert article["url"] == "https://xnews.jin10.com/details/235764" and article["category"] == "文章"
    assert article["extra"] == {"important": True, "column": "市场热点"} and not article["locked"]
    assert vip_article["locked"] and vip_article["content"] == "黄金基本面尚未动摇。" and vip_article["url"] is None
    assert vip_article["extra"] == {"tier": "vip", "important": True}


def test_the_shipped_config_builds() -> None:
    config = json.loads((ROOT / "configs" / "news" / "sources.json").read_text(encoding="utf-8"))
    sources = build_sources(config)
    assert {"jin10", "cls", "sina", "fed", "ecb"} <= {s.id for s in sources}
    assert all(s.interval_minutes >= 3 for s in sources)
    assert {type(s).__name__ for s in sources} == {"AkshareSource", "RssSource", "CommandSource"}


def _root_with_news(tmp_path: Path) -> Path:
    root = tmp_path / "root"
    (root / "configs" / "news").mkdir(parents=True)
    (root / "configs" / "news" / "sources.json").write_text(json.dumps({"sources": [
        {"id": "jin10", "name": "金十快讯", "kind": "command", "command": ["x"]},
        {"id": "fed", "name": "美联储", "kind": "rss", "language": "en", "url": "https://x"}]}), encoding="utf-8")
    store = NewsStore(root / "data" / "news" / "news.sqlite")
    store.save([NewsItem("jin10", str(i), f"2026-11-23 09:{i:02d}:00", None, f"快讯{i} 黄金" if i % 2 else f"快讯{i}",
                         extra={"tags": ["现货黄金"]} if i == 3 else {}) for i in range(10)])
    store.save([NewsItem("fed", "f1", "2026-11-23 03:00:00", "FOMC statement", "rates", language="en")])
    store.log_fetch("jin10", "2026-11-23 09:10:00", 4.2, True, store.save([]), None)
    store.log_fetch("fed", "2026-11-23 09:00:00", 0.5, False, None, "ReadTimeout")
    return root


def test_the_queries_page_filter_and_report_status(tmp_path: Path) -> None:
    from quant_system.app.news import NewsQueries

    queries = NewsQueries(_root_with_news(tmp_path))
    first = queries.items(limit=4)
    assert [i["content"] for i in first["items"]] == ["快讯9 黄金", "快讯8", "快讯7 黄金", "快讯6"]
    second = queries.items(limit=4, before=first["next_before"])
    assert second["items"][0]["content"] == "快讯5 黄金" and first["items"][0]["source_name"] == "金十快讯"
    assert len(queries.items(q="黄金")["items"]) == 5
    assert [i["source"] for i in queries.items(language="en")["items"]] == ["fed"]
    assert queries.items(sources=["jin10"], limit=500)["next_before"] is None
    assert [i for i in queries.items(limit=500)["items"] if i["tags"]][0]["content"] == "快讯3 黄金"
    status = {s["id"]: s for s in queries.status()["sources"]}
    assert status["jin10"]["items"] == 10 and status["jin10"]["last_fetch"]["ok"]
    assert status["fed"]["last_fetch"] == {"at": "2026-11-23 09:00:00", "ok": False, "new": None, "error": "ReadTimeout"}


def test_the_news_endpoints(tmp_path: Path) -> None:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from quant_system.app.db import open_database
    from quant_system.app.main import create_app
    from quant_system.app.settings import AppSettings
    from test_api import add_user, auth, login
    from test_decision import make_root

    root = make_root(tmp_path / "plain")
    settings = AppSettings(root=root, db_path=root / "data" / "app" / "app.sqlite", secret_key="s" * 48)
    client = TestClient(create_app(settings))
    _, sessions = open_database(settings.db_path)
    add_user(sessions, "alice", ["viewer"])
    alice = auth(login(client, "alice"))
    assert client.get("/api/v1/news/items").status_code == 401
    missing = client.get("/api/v1/news/items", headers=alice)
    assert missing.status_code == 404 and missing.json()["detail"]["code"] == "no_news_data"

    news_root = _root_with_news(tmp_path)
    for path in (news_root / "configs" / "news").iterdir():
        (root / "configs" / "news").mkdir(parents=True, exist_ok=True)
        (root / "configs" / "news" / path.name).write_bytes(path.read_bytes())
    (root / "data" / "news").mkdir(parents=True, exist_ok=True)
    (root / "data" / "news" / "news.sqlite").write_bytes((news_root / "data" / "news" / "news.sqlite").read_bytes())
    page = client.get("/api/v1/news/items", params={"sources": "jin10", "limit": 3}, headers=alice).json()
    assert len(page["items"]) == 3 and page["next_before"]
    status = client.get("/api/v1/news/status", headers=alice).json()
    assert [s["id"] for s in status["sources"]] == ["jin10", "fed"] and status["total"] == 11
