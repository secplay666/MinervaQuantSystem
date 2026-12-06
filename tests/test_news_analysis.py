"""消息面宏观多空 (news/events.py, news/analysis.py, app/news_macro.py): merging flashes into events, the model's
output contract, session attribution and daily scores, the queries and the API, the quiz reviews."""

from __future__ import annotations

import json
import shutil
import sqlite3
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

import pytest

from quant_system.news.analysis import (Analyzer, LLMClient, LLMError, LLMUnavailable, Taxonomy, closed_day_scores,
                                        daily_scores, is_session, part_of, previous_session, session_of,
                                        session_parts)
from quant_system.news.events import AnalysisStore, Item, grams, normalise, overlap
from quant_system.news.model import NewsItem
from quant_system.news.store import NewsStore

ROOT = Path(__file__).resolve().parents[1]


def taxonomy() -> Taxonomy:
    return Taxonomy.load(ROOT / "configs" / "news" / "analysis.json")


def item(i: int, at: str, text: str, source: str = "jin10", title: str | None = None) -> Item:
    return Item(i, source, at, title, text, "zh", False)


def test_reposts_normalise_to_the_same_core() -> None:
    a = normalise("财联社11月24日电，马斯克向员工表示SpaceX在AI开发方面正落后。")
    b = normalise("据华尔街日报：马斯克向员工表示SpaceX在AI开发方面正落后（财联社）")
    c = normalise("马斯克(SPCX.O)向员工表示，SpaceX在AI开发方面正落后！")
    assert a == b == "马斯克向员工表示spacex在ai开发方面正落后"
    assert overlap(grams(a), grams(c)) > 0.9
    assert overlap(grams(a), grams(normalise("英国首相：未经公投重返欧盟不可想象"))) < 0.2


def test_items_merge_into_events_within_the_window(tmp_path: Path) -> None:
    store = AnalysisStore(tmp_path / "a.sqlite")
    assigned, created = store.cluster([
        item(1, "2026-11-24 00:09:00", "美国参议院民主党领袖舒默：民主党将动用全部力量调查英伟达CEO黄仁勋。"),
        item(2, "2026-11-24 00:09:30", "舒默：民主党将动用全部力量调查英伟达CEO黄仁勋、政府以及英伟达其他高管。", "futu"),
        item(3, "2026-11-24 00:10:00", "英镑兑美元下跌0.5%，至2025年11月以来最低水平。", "sina"),
        item(4, "2026-11-24 04:30:00", "美国参议院民主党领袖舒默：民主党将动用全部力量调查英伟达CEO黄仁勋。", "cls"),
    ])
    assert (assigned, created) == (4, 3)     # the copy four hours later is outside the two-hour window
    with sqlite3.connect(tmp_path / "a.sqlite") as con:
        first = con.execute("SELECT n_items, sources, text, first_at, last_at FROM events WHERE id = 1").fetchone()
        assert first[0] == 2 and first[1] == "futu,jin10" and "其他高管" in first[2]   # the fuller wording kept
        assert first[3] == "2026-11-24 00:09:00" and first[4] == "2026-11-24 00:09:30"
    assert store.get_state("last_item_id") == "4"
    assert store.cluster([item(2, "2026-11-24 00:09:30", "again")]) == (0, 0)    # an item is assigned once


def test_the_output_contract_is_enforced() -> None:
    t = taxonomy()
    schema = t.schema()
    assert schema["properties"]["impacts"]["items"]["properties"]["direction"]["enum"] == [-1, 1]
    assert set(schema["required"]) >= {"event_type", "relevant", "hardness", "impacts", "reason"}
    assert {h["id"] for h in t.config["hardness"]} == set("ABCDEF")
    impacts = [{"target": "oil", "direction": 1, "strength": 2}, {"target": "oil", "direction": -1, "strength": 1},
               {"target": "nowhere", "direction": 1, "strength": 1}, {"target": "gold", "direction": 0, "strength": 1},
               {"target": "usd", "direction": -1, "strength": 7}]
    out = t.normalise({"event_type": "commodities", "relevant": True, "impacts": impacts, "topic": " OPEC "})
    assert out["impacts"] == [{"target": "oil", "direction": 1, "strength": 2}, {"target": "usd", "direction": -1, "strength": 3}]
    assert out["topic"] == "OPEC"
    assert t.normalise({"event_type": "price_report", "relevant": True, "impacts": impacts})["impacts"] == []
    assert t.normalise({"event_type": "trade", "relevant": False, "impacts": impacts})["impacts"] == []
    opinion = t.normalise({"event_type": "commodities", "relevant": True, "hardness": "F", "impacts": impacts})
    assert opinion["relevant"] is False and opinion["impacts"] == []


def test_the_prompt_carries_the_event() -> None:
    t = taxonomy()
    system = t.system_prompt()
    assert "price_report" in system and "a_share" in system and "示例 6" in system
    user = t.user_prompt({"first_at": "2026-11-24 00:09:00", "sources": "jin10,futu", "n_items": 3, "title": "标题",
                          "text": "正" * 2000, "locked": 1}, {"jin10": "金十快讯"})
    assert "金十快讯、futu（共 3 条转发）" in user and "付费消息" in user and "标题：标题" in user
    assert len(user) < 1000


class FakeResponse:
    def __init__(self, status: int, body: dict | str):
        self.status_code, self._body = status, body
        self.text = body if isinstance(body, str) else json.dumps(body)

    def json(self) -> dict:
        return self._body  # type: ignore[return-value]


def test_the_client_asks_for_the_schema_and_reports_errors() -> None:
    sent = {}

    def post(url, json, headers, timeout):  # noqa: A002 - mirrors requests.post
        sent.update(url=url, body=json)
        return FakeResponse(200, {"choices": [{"message": {"content": '{"event_type": "other"}'}}]})

    client = LLMClient({"base_url": "http://x/v1/", "model": "m", "chat_template_kwargs": {"enable_thinking": False}},
                       {"type": "object"}, post=post)
    result, raw = client.complete("sys", "user")
    assert result == {"event_type": "other"} and sent["url"] == "http://x/v1/chat/completions"
    assert sent["body"]["response_format"]["json_schema"]["schema"] == {"type": "object"}
    assert sent["body"]["chat_template_kwargs"] == {"enable_thinking": False}
    with pytest.raises(LLMError):
        LLMClient({"base_url": "http://x", "model": "m"}, {}, post=lambda *a, **k: FakeResponse(503, "busy")).complete("s", "u")
    with pytest.raises(LLMError):
        LLMClient({"base_url": "http://x", "model": "m"}, {}, post=lambda *a, **k: FakeResponse(
            200, {"choices": [{"message": {"content": "not json"}}]})).complete("s", "u")


class FakeClient:
    def __init__(self, fail_on: str | None = None):
        self.fail_on, self.calls = fail_on, 0

    def complete(self, system: str, user: str):
        self.calls += 1
        if self.fail_on and self.fail_on in user:
            raise LLMError("HTTP 500")
        result = {"event_type": "monetary", "relevant": True, "hardness": "B", "scheduled": False, "speaker": "央行",
                  "speaker_role": "政策制定者", "surprise": "部分意外", "topic": "降准", "reason": "释放流动性",
                  "impacts": [{"target": "a_share", "direction": 1, "strength": 2}], "horizon": "短期", "confidence": "高"}
        return result, json.dumps(result, ensure_ascii=False)


def _feed(tmp_path: Path) -> Path:
    news = NewsStore(tmp_path / "news.sqlite")
    news.save([NewsItem("jin10", "1", "2026-11-24 09:00:00", None, "中国人民银行宣布下调存款准备金率0.5个百分点。"),
               NewsItem("cls", "2", "2026-11-24 09:01:00", None, "财联社11月24日电，中国人民银行宣布下调存款准备金率0.5个百分点。"),
               NewsItem("jin10", "3", "2026-11-24 09:30:00", None, "美国10月CPI同比上涨3.1%，预期2.9%。"),
               NewsItem("em_notices", "4", "2026-11-24 09:40:00", "某公司公告", None),
               NewsItem("jin10", "5", "2026-11-24 09:58:00", None, "伊朗革命卫队宣布扣押一艘油轮。")])
    return tmp_path / "news.sqlite"


def test_the_analyzer_merges_waits_for_settling_and_retries_failures(tmp_path: Path) -> None:
    client = FakeClient(fail_on="CPI")
    analyzer = Analyzer(ROOT, taxonomy(), AnalysisStore(tmp_path / "a.sqlite"), _feed(tmp_path), client=client,
                        clock=lambda: datetime(2026, 11, 24, 10, 0, 0))
    assert analyzer.cluster_new() == (4, 3)              # announcements are not a macro source
    ok, failed = analyzer.analyze_pending()
    assert (ok, failed) == (1, 1)                         # the 09:58 event has not settled (5 minutes)
    with sqlite3.connect(tmp_path / "a.sqlite") as con:
        rows = con.execute("SELECT event_id, ok, error FROM analyses ORDER BY event_id").fetchall()
    assert rows[0][1] == 1 and rows[1][1] == 0 and "HTTP 500" in rows[1][2]
    assert analyzer.analyze_pending() == (0, 0)          # failures are not retried at once
    assert analyzer.store.delete_failed(analyzer.taxonomy.analyzer) == 1
    client.fail_on = None
    assert analyzer.analyze_pending() == (1, 0)


def test_an_unreachable_model_server_leaves_events_pending(tmp_path: Path) -> None:
    import requests

    def down(*_, **__):
        raise requests.exceptions.ConnectionError("refused")

    t = taxonomy()
    analyzer = Analyzer(ROOT, t, AnalysisStore(tmp_path / "a.sqlite"), _feed(tmp_path),
                        client=LLMClient(t.config["llm"], t.schema(), post=down),
                        clock=lambda: datetime(2026, 11, 24, 12, 0, 0))
    analyzer.cluster_new()
    with pytest.raises(LLMUnavailable):
        analyzer.analyze_pending()
    with sqlite3.connect(tmp_path / "a.sqlite") as con:
        assert con.execute("SELECT count(*) FROM analyses").fetchone()[0] == 0     # nothing recorded as failed
    loading = LLMClient(t.config["llm"], t.schema(), post=lambda *a, **k: FakeResponse(503, "Loading model"))
    with pytest.raises(LLMUnavailable):
        loading.complete("s", "u")


def test_sessions_and_scores() -> None:
    sessions = {date(2026, 11, 27), date(2026, 11, 30), date(2026, 12, 1)}
    assert session_of(datetime(2026, 11, 27, 14, 59), sessions) == date(2026, 11, 27)
    assert session_of(datetime(2026, 11, 27, 15, 1), sessions) == date(2026, 11, 30)      # Friday evening -> Monday
    assert session_of(datetime(2026, 11, 29, 10, 0), sessions) == date(2026, 11, 30)
    assert session_of(datetime(2026, 12, 3, 16, 0), sessions) == date(2026, 12, 4)        # past the calendar: weekdays
    assert session_of(datetime(2026, 11, 28, 9, 0), None) == date(2026, 11, 30)
    assert previous_session(date(2026, 11, 30), sessions) == date(2026, 11, 27)
    assert is_session(date(2026, 11, 28), sessions) is False and is_session(date(2026, 12, 7), sessions) is True
    t = taxonomy()
    rows = [
        {"first_at": "2026-11-27 10:00:00", "relevant": 1, "event_type": "monetary", "hardness": "B", "confidence": "高",
         "impacts": json.dumps([{"target": "a_share", "direction": 1, "strength": 2}])},
        {"first_at": "2026-11-27 11:00:00", "relevant": 1, "event_type": "trade", "hardness": "E", "confidence": "中",
         "impacts": [{"target": "a_share", "direction": -1, "strength": 1}, {"target": "gold", "direction": 1, "strength": 3}]},
        {"first_at": "2026-11-27 12:00:00", "relevant": 1, "event_type": "price_report", "hardness": "A", "confidence": "高",
         "impacts": [{"target": "a_share", "direction": 1, "strength": 3}]},
        {"first_at": "2026-11-27 16:00:00", "relevant": 0, "event_type": "other", "hardness": "A", "confidence": "高",
         "impacts": [{"target": "a_share", "direction": 1, "strength": 3}]},
    ]
    scores = daily_scores(rows, t, sessions)
    a = scores["2026-11-27"]["a_share"]
    assert a == {"score": round(2 - 0.3 * 0.7, 2), "bull": 2.0, "bear": 0.21, "events": 2, "topics": 2}
    assert scores["2026-11-27"]["gold"]["score"] == round(0.3 * 0.7 * 4, 2)
    assert "2026-11-30" not in scores
    # thirty follow-ups of one story count once: the strongest of the topic
    saga = [{"id": k, "first_at": "2026-11-27 10:00:00", "topic": "霍尔木兹 局势", "relevant": 1, "event_type": "geopolitics",
             "hardness": "A", "confidence": "高", "impacts": [{"target": "oil", "direction": 1, "strength": 2 if k else 3}]}
            for k in range(30)]
    oil = daily_scores(saga + [{**saga[1], "id": 99, "topic": "OPEC"}], t, sessions)["2026-11-27"]["oil"]
    assert oil == {"score": 4.0 + 2.0, "bull": 6.0, "bear": 0.0, "events": 31, "topics": 2}


def test_weekends_on_their_own_and_the_parts_of_a_session() -> None:
    sessions = {date(2026, 11, 27), date(2026, 11, 30), date(2026, 12, 1)}
    assert part_of(datetime(2026, 11, 27, 14, 0), sessions) == (date(2026, 11, 27), "day")
    assert part_of(datetime(2026, 11, 27, 21, 30), sessions) == (date(2026, 11, 30), "after")   # Friday's 非农
    assert part_of(datetime(2026, 11, 29, 22, 0), sessions) == (date(2026, 11, 30), "closed")
    assert part_of(datetime(2026, 11, 30, 16, 0), sessions) == (date(2026, 12, 1), "after")
    t = taxonomy()

    def row(at: str, topic: str, target: str, direction: int, strength: int) -> dict:
        return {"first_at": at, "topic": topic, "relevant": 1, "event_type": "geopolitics", "hardness": "A",
                "confidence": "高", "impacts": [{"target": target, "direction": direction, "strength": strength}]}

    rows = [row("2026-11-27 21:30:00", "非农", "a_share", -1, 1), row("2026-11-28 09:00:00", "冲突", "gold", 1, 3),
            row("2026-11-29 22:00:00", "冲突", "gold", 1, 1), row("2026-11-30 09:30:00", "数据", "a_share", 1, 2)]
    closed = closed_day_scores(rows, t, sessions)
    assert sorted(closed) == ["2026-11-28", "2026-11-29"]
    assert closed["2026-11-28"]["gold"]["score"] == 4.0 and closed["2026-11-29"]["gold"]["score"] == 1.0
    monday = daily_scores(rows, t, sessions)["2026-11-30"]
    assert monday["gold"]["score"] == 4.0 and monday["a_share"]["score"] == 1.0      # the weekend counts on Monday
    assert session_parts(rows, t, sessions)["2026-11-30"] == {"a_share": {"after": -1.0, "day": 2.0},
                                                              "gold": {"closed": 4.0}}


def _root_with_analysis(tmp_path: Path) -> Path:
    root = tmp_path / "root"
    (root / "configs" / "news").mkdir(parents=True)
    for name in ("analysis.json", "sources.json"):
        shutil.copy(ROOT / "configs" / "news" / name, root / "configs" / "news" / name)
    (root / "data" / "news").mkdir(parents=True)
    shutil.copy(_feed(tmp_path), root / "data" / "news" / "news.sqlite")
    analyzer = Analyzer(root, taxonomy(), AnalysisStore(root / "data" / "news" / "analysis.sqlite"),
                        root / "data" / "news" / "news.sqlite", client=FakeClient(),
                        clock=lambda: datetime(2026, 11, 24, 12, 0, 0))
    analyzer.cluster_new()
    analyzer.analyze_pending()
    with sqlite3.connect(root / "data" / "news" / "analysis.sqlite") as con:
        con.executemany("INSERT INTO quiz (quiz, position, event_id) VALUES ('q1', ?, ?)", [(1, 2), (2, 1)])
    return root


def test_the_queries_and_reviews(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from quant_system.app import news_macro
    from quant_system.app.news_macro import MacroMissing, MacroQueries

    monkeypatch.setattr(news_macro, "beijing_now", lambda: datetime(2026, 11, 24, 12, 0))
    queries = MacroQueries(_root_with_analysis(tmp_path))
    daily = queries.daily(10)
    assert daily["sessions"] == ["2026-11-24"] and daily["scores"]["2026-11-24"]["a_share"]["events"] == 3
    page = queries.events(session="2026-11-24", target="a_share", min_strength=2)
    assert [e["id"] for e in page["items"]] == [3, 2, 1] and page["items"][2]["n_items"] == 2
    assert queries.events(session="2026-11-25")["items"] == []
    detail = queries.event(1)
    assert [i["source"] for i in detail["items"]] == ["jin10", "cls"] and detail["analysis"]["impacts"][0]["target"] == "a_share"
    quiz = queries.quiz("q1", "alice")
    assert [q["event"]["id"] for q in quiz["questions"]] == [2, 1] and quiz["done"] == 0 and quiz["questions"][0]["second"] is None
    saved = queries.save_review(1, "alice", "disagree", {"relevant": False, "impacts": [
        {"target": "a_share", "direction": -1, "strength": 1}, {"target": "bogus", "direction": 1}], "extra": 1}, "看错了")
    assert saved["answer"] == {"relevant": False, "impacts": [{"target": "a_share", "direction": -1, "strength": 1}]}
    queries.save_review(1, "alice", "agree", None, None)                       # a second save replaces the first
    quiz = queries.quiz("q1", "alice")
    assert quiz["done"] == 1 and quiz["questions"][1]["review"]["verdict"] == "agree"
    assert queries.quiz("q1", "bob")["done"] == 0
    with pytest.raises(ValueError):
        queries.save_review(1, "alice", "maybe", None, None)
    with pytest.raises(MacroMissing):
        queries.save_review(99, "alice", "agree", None, None)


def test_the_heatmap_columns_follow_the_calendar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from quant_system.app import news_macro

    root = tmp_path / "root"
    (root / "configs" / "news").mkdir(parents=True)
    shutil.copy(ROOT / "configs" / "news" / "analysis.json", root / "configs" / "news" / "analysis.json")
    t = taxonomy()
    store = AnalysisStore(root / "data" / "news" / "analysis.sqlite")
    events = [("2026-11-20 10:00:00", "旧消息", "a_share", 1, 3),    # before the heatmap's start
              ("2026-11-27 10:00:00", "降准", "a_share", 1, 2), ("2026-11-27 20:00:00", "非农", "a_share", -1, 1),
              ("2026-11-28 09:00:00", "冲突", "gold", 1, 3), ("2026-11-29 22:00:00", "冲突", "gold", 1, 1),
              ("2026-11-30 09:30:00", "数据", "a_share", 1, 1)]
    with closing(store.connect()) as con, con:
        for i, (at, topic, *_) in enumerate(events, 1):
            con.execute("INSERT INTO events (id, first_at, last_at, text, language, sources, n_items, locked, created_at, "
                        "updated_at) VALUES (?, ?, ?, ?, 'zh', 'jin10', 1, 0, ?, ?)", (i, at, at, topic, at, at))
    for i, (_, topic, target, direction, strength) in enumerate(events, 1):
        store.save_analysis(i, t.analyzer, {"relevant": True, "event_type": "geopolitics", "hardness": "A",
                                            "confidence": "高", "topic": topic,
                                            "impacts": [{"target": target, "direction": direction, "strength": strength}]},
                            "{}", 1.0, None)
    monkeypatch.setattr(news_macro, "beijing_now", lambda: datetime(2026, 11, 30, 12, 0))
    queries = news_macro.MacroQueries(root)                       # no trading calendar here: weekdays
    daily = queries.daily(10)
    assert daily["columns"] == [{"day": "2026-11-27", "session": True},
                                {"day": "2026-11-28", "session": False, "counts_for": "2026-11-30"},
                                {"day": "2026-11-29", "session": False, "counts_for": "2026-11-30"},
                                {"day": "2026-11-30", "session": True}]
    assert daily["sessions"] == ["2026-11-27", "2026-11-30"]
    assert daily["shades"] == t.config["heatmap"]["shades"] and daily["since"] == "2026-11-24"
    assert daily["scores"]["2026-11-27"]["a_share"]["score"] == 2.0              # the 11-20 event is left out
    assert daily["scores"]["2026-11-28"]["gold"]["score"] == 4.0 and daily["scores"]["2026-11-29"]["gold"]["score"] == 1.0
    assert daily["scores"]["2026-11-30"]["gold"]["score"] == 4.0                 # one topic over the weekend: once
    assert daily["parts"]["2026-11-30"] == {"a_share": {"after": -1.0, "day": 1.0}, "gold": {"closed": 4.0}}
    assert [e["id"] for e in queries.events(session="2026-11-28")["items"]] == [4]
    assert [e["id"] for e in queries.events(session="2026-11-30")["items"]] == [6, 5, 4, 3]


def test_the_macro_endpoints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from quant_system.app import news_macro

    from quant_system.app.db import open_database
    from quant_system.app.main import create_app
    from quant_system.app.settings import AppSettings
    from test_api import add_user, auth, login
    from test_decision import make_root

    monkeypatch.setattr(news_macro, "beijing_now", lambda: datetime(2026, 11, 24, 12, 0))
    root = make_root(tmp_path / "plain")
    settings = AppSettings(root=root, db_path=root / "data" / "app" / "app.sqlite", secret_key="s" * 48)
    client = TestClient(create_app(settings))
    _, sessions = open_database(settings.db_path)
    add_user(sessions, "alice", ["viewer"])
    alice = auth(login(client, "alice"))
    assert client.get("/api/v1/news/macro/daily").status_code == 401
    missing = client.get("/api/v1/news/macro/daily", headers=alice)             # no analysis database yet
    assert missing.status_code == 404 and missing.json()["detail"]["code"] == "no_macro_data"
    full = _root_with_analysis(tmp_path)
    for sub in ("configs/news", "data/news"):
        shutil.copytree(full / sub, root / sub, dirs_exist_ok=True)
    meta = client.get("/api/v1/news/macro/meta", headers=alice).json()
    assert len(meta["targets"]) == 14 and meta["analyzer"].endswith("@" + taxonomy().config["prompt_version"])
    assert client.get("/api/v1/news/macro/daily", params={"days": 5}, headers=alice).json()["sessions"] == ["2026-11-24"]
    events = client.get("/api/v1/news/macro/events", params={"hardness": "B", "target": "a_share"}, headers=alice).json()
    assert len(events["items"]) == 3
    assert client.get("/api/v1/news/macro/events", params={"session": "24-11-2026"}, headers=alice).status_code == 422
    assert client.get("/api/v1/news/macro/events/1", headers=alice).json()["items"][0]["source"] == "jin10"
    put = client.put("/api/v1/news/macro/quiz/2", json={"verdict": "partly", "answer": {"hardness": "C"}, "comment": "x"},
                     headers=alice)
    assert put.status_code == 200 and put.json()["answer"] == {"hardness": "C"}
    assert client.put("/api/v1/news/macro/quiz/2", json={"verdict": "nope"}, headers=alice).status_code == 422
    quiz = client.get("/api/v1/news/macro/quiz", headers=alice).json()
    assert quiz["done"] == 1 and quiz["questions"][0]["review"]["comment"] == "x"
