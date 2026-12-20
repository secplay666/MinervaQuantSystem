"""09:25 竞价快照 and 实时首板 (monitor/quotes.py, monitor/auction.py, monitor/first_board.py, app/monitor.py)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest

from quant_system.app.monitor import FirstBoardMissing, FirstBoardQueries
from quant_system.monitor.auction import collect, ready, snapshot_frame
from quant_system.monitor.first_board import (
    FirstBoardMonitor,
    alert_text,
    limit_ratio,
    load_history,
    tags_of,
)
from quant_system.monitor.quotes import fetch_market_quotes, parse_market_quotes, tencent_code

DAY = date(2026, 12, 21)          # a Monday


def line(symbol: str, price: float, prev: float, *, open_: float | None = None, lots: float = 1000,
         amount_wan: float = 100.0, stamp: str = "20261221092503", limit_up: float = 0.0, limit_down: float = 0.0,
         vol_ratio: float = 1.0, name: str = "测试", high: float | None = None, low: float | None = None) -> str:
    f = [""] * 88
    code = tencent_code(symbol)
    f[0], f[1], f[2] = "1", name, symbol
    f[3], f[4], f[5] = str(price), str(prev), str(price if open_ is None else open_)
    f[6] = str(lots)
    f[30] = stamp
    f[33], f[34] = str(price if high is None else high), str(price if low is None else low)
    f[37] = str(amount_wan)
    f[47], f[48], f[49], f[51] = str(limit_up), str(limit_down), str(vol_ratio), str(price)
    return f'v_{code}="' + "~".join(f) + '";\n'


def market_root(tmp_path: Path) -> Path:
    root = tmp_path
    (root / "data").mkdir(parents=True, exist_ok=True)
    path = root / "data" / "market.duckdb"
    dates = pd.bdate_range(end=DAY - timedelta(days=3), periods=260)
    rows = []

    def bars(symbol: str, close: float, high: float, volume: float, amount: float, pct: float, n: int = 250):
        for i, d in enumerate(dates[-n:]):
            rows.append({"symbol": symbol, "trade_date": d.date(), "hfq_close": close, "pct_change": pct,
                         "volume_shares": volume, "hfq_high": high if i == 0 else max(close, 1.0),
                         "turnover_cny": amount})

    bars("600001", 4.4, 10.0, 1e6, 5e7, 1.0)
    bars("600002", 10.0, 10.5, 1e6, 5e7, 1.0)
    bars("600003", 10.0, 10.5, 1e6, 5e7, 10.0)
    bars("600004", 10.0, 10.5, 1e6, 5e7, 1.0)
    bars("600005", 10.0, 10.5, 1e6, 1e7, 1.0)
    frame = pd.DataFrame(rows)
    with duckdb.connect(str(path)) as con:
        con.execute("CREATE TABLE security_master (symbol VARCHAR, name VARCHAR, board VARCHAR, status VARCHAR)")
        con.execute("INSERT INTO security_master VALUES ('600001','超跌股','SSE_MAIN','listed'),"
                    "('600002','普通股','SSE_MAIN','listed'),('600003','昨板股','SSE_MAIN','listed'),"
                    "('600004','ST股','SSE_MAIN','listed'),('600005','冷门股','SSE_MAIN','listed')")
        con.execute("CREATE TABLE daily_bars_adjusted AS SELECT * FROM frame")
        con.execute("CREATE TABLE risk_warning_intervals (symbol VARCHAR, start_date DATE, end_date DATE)")
        con.execute("INSERT INTO risk_warning_intervals VALUES ('600004', DATE '2026-12-01', NULL)")
    return root


def test_parse_quotes_and_batches() -> None:
    text = line("600001", 4.84, 4.4, open_=4.8, lots=5000, amount_wan=240.0, limit_up=4.84, limit_down=3.96,
                vol_ratio=2.5, name="超跌股") + line("000002", 10.0, 10.1, stamp="20261221100000")
    rows = parse_market_quotes(text)
    a = rows[0]
    assert a["symbol"] == "600001" and a["name"] == "超跌股" and a["price"] == 4.84 and a["prev_close"] == 4.4
    assert a["open"] == 4.8 and a["volume_shares"] == 5000 * 100 and a["amount"] == pytest.approx(2.4e6)
    assert a["limit_up"] == 4.84 and a["vol_ratio"] == 2.5 and a["at"] == datetime(2026, 12, 21, 9, 25, 3)
    assert rows[1]["at"] == datetime(2026, 12, 21, 10, 0, 0)
    calls: list[str] = []

    def get(url: str) -> str:
        calls.append(url)
        codes = url.split("q=")[1].split(",")
        return "".join(line(c[2:], 1.0, 1.0) for c in codes)

    frame = fetch_market_quotes(["600001", "000002", "600001"], get, batch=2)
    assert len(calls) == 2 and calls[0].startswith("http://qt.gtimg.cn/q=sh600001,sz000002")
    assert sorted(frame["symbol"]) == ["000002", "600001", "600001"]
    assert tencent_code("510300") == "sh510300" and tencent_code("300750") == "sz300750"


def test_auction_snapshot_gap_and_open_at_limit() -> None:
    q = pd.DataFrame(parse_market_quotes(
        line("600001", 10.5, 10.0, open_=10.5, lots=4000, amount_wan=420.0, limit_up=11.0, limit_down=9.0) +
        line("600002", 11.0, 10.0, open_=11.0, lots=800, amount_wan=88.0, limit_up=11.0, limit_down=9.0)))
    frame = snapshot_frame(q, DAY, datetime(2026, 12, 21, 9, 25, 4))
    assert list(frame.columns) == ["day", "symbol", "name", "auction_price", "prev_close", "gap", "volume_shares",
                                   "amount", "limit_up", "limit_down", "open_at_limit", "fetched_at"]
    row = frame.set_index("symbol")
    assert row.loc["600001", "gap"] == pytest.approx(0.05) and not bool(row.loc["600001", "open_at_limit"])
    assert row.loc["600002", "gap"] == pytest.approx(0.10) and bool(row.loc["600002", "open_at_limit"])
    assert row.loc["600001", "volume_shares"] == 400000


def test_auction_ready_and_collect(tmp_path: Path) -> None:
    root = market_root(tmp_path)
    quotes = pd.DataFrame(parse_market_quotes(line("600001", 4.84, 4.4, stamp="20261221092502", limit_up=4.84) +
                                               line("600002", 10.1, 10.0, stamp="20261221092502")))
    assert not ready(quotes, DAY, datetime(2026, 12, 21, 9, 25, 1))    # 只有 2 只有量，不足 50
    q = pd.concat([quotes] * 30, ignore_index=True)
    assert ready(q, DAY, datetime(2026, 12, 21, 9, 25, 2))
    assert not ready(q, DAY, datetime(2026, 12, 21, 9, 30, 1))          # 开盘后不是竞价量
    old = q.assign(at=datetime(2026, 12, 18, 15, 0, 0))
    assert not ready(old, DAY, datetime(2026, 12, 21, 9, 25, 2))        # 还是上一个交易日的报价

    # collect: wait until 09:25, fetch, write
    clock = {"now": datetime(2026, 12, 21, 9, 24, 58)}
    sleeps: list[float] = []

    def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        clock["now"] = clock["now"] + timedelta(seconds=seconds)

    def get(url: str) -> str:
        codes = url.split("q=")[1].split(",")
        return "".join(line(c[2:], 4.84 if c.endswith("600001") else 10.1,
                            4.4 if c.endswith("600001") else 10.0, stamp="20261221092503",
                            limit_up=4.84 if c.endswith("600001") else 11.0) for c in codes)

    written, message = collect(root, DAY, get, lambda: clock["now"], sleep, min_volume_rows=1)
    assert written and "竞价快照" in message
    out = root / "data" / "monitor" / "auction" / "2026-12-21"
    snap = pd.read_parquet(out / "snapshot.parquet")
    assert len(snap) == 5 and set(snap["symbol"]) == {"600001", "600002", "600003", "600004", "600005"}
    assert "09:25" in (out / "status.json").read_text(encoding="utf-8")


def test_limit_ratio_rules() -> None:
    assert limit_ratio("SSE_MAIN", False, DAY) == 0.10 and limit_ratio("SSE_MAIN", True, DAY) == 0.05
    assert limit_ratio("STAR", False, DAY) == 0.20 and limit_ratio("CHINEXT", False, DAY) == 0.20
    assert limit_ratio("CHINEXT", False, date(2020, 1, 2)) == 0.10


def test_history_and_the_first_board_monitor(tmp_path: Path) -> None:
    root = market_root(tmp_path)
    history = load_history(root, DAY)
    assert history["600002"].prev_lu is False and history["600003"].prev_lu is True
    assert history["600004"].st_today is True and history["600001"].hi250 == 10.0
    assert history["600001"].avg20_volume == pytest.approx(1e6) and history["600001"].sessions == 250
    monitor = FirstBoardMonitor(root, DAY, history, pd.Series(np.arange(1, 241) / 240.0,
                                                              index=_minutes()), "linear", lambda url: "")
    assert "600004" not in monitor.symbols and "600005" not in monitor.symbols and "600001" in monitor.symbols
    alerted: list[dict] = []
    monitor.on_alert = alerted.append

    def quotes(rows: list[tuple]) -> pd.DataFrame:
        return pd.DataFrame(parse_market_quotes("".join(line(r[0], r[1], r[2], **r[3]) for r in rows)))

    t1 = datetime(2026, 12, 21, 10, 0, 0)
    monitor.clock = lambda: t1
    q = quotes([("600001", 4.84, 4.4, {"open_": 4.8, "lots": 500, "limit_up": 4.84}),
                ("600002", 11.0, 10.0, {"open_": 10.5, "lots": 2000, "limit_up": 11.0}),
                ("600003", 11.0, 10.0, {"open_": 11.0, "lots": 1000, "limit_up": 11.0}),
                ("600004", 5.5, 5.0, {"open_": 5.5, "lots": 100, "limit_up": 5.5})])
    new = monitor.poll(q)
    assert {r["symbol"] for r in new} == {"600001", "600002"}       # 600003 昨天已涨停, 600004 是 ST
    rec = monitor.boards["600001"]
    assert rec["deep"] is True and rec["drawdown"] == pytest.approx(4.84 / 10.0 - 1)
    assert rec["shrink_est"] is True                                   # 500 手 at 10:00 → 全天约 0.39 倍 20 日均量
    assert monitor.boards["600002"]["shrink_est"] is False
    assert tags_of(rec) == ["超跌首板", "缩量首板"] and "超跌首板" in alert_text(rec)[0]
    assert len(alerted) == 2

    # a second poll does not alert again; 600002 drops off the limit → 开板 1 次
    t2 = datetime(2026, 12, 21, 10, 0, 30)
    monitor.clock = lambda: t2
    q2 = quotes([("600001", 4.84, 4.4, {"open_": 4.8, "lots": 500, "limit_up": 4.84}),
                 ("600002", 10.8, 10.0, {"open_": 10.5, "lots": 1200, "limit_up": 11.0})])
    assert monitor.poll(q2) == []
    assert monitor.boards["600002"]["at_limit"] is False and monitor.boards["600002"]["breaks"] == 1
    assert len(alerted) == 2

    # after the close the 缩量 tag uses the actual volume
    t3 = datetime(2026, 12, 21, 15, 0, 30)
    monitor.clock = lambda: t3
    monitor.poll(quotes([("600001", 4.84, 4.4, {"open_": 4.8, "lots": 9000, "limit_up": 4.84})]))
    rec = monitor.boards["600001"]
    assert rec["shrink"] is False and rec["shrink_est"] is False
    monitor.write(final=True)
    state = FirstBoardQueries(root).day()
    assert state["day"] == "2026-12-21" and state["final"] is True and state["counts"]["boards"] == 2
    assert [b["symbol"] for b in state["boards"]] == ["600001", "600002"]
    assert state["boards"][0]["deep"] is True and state["live"] is False
    with pytest.raises(FirstBoardMissing):
        FirstBoardQueries(tmp_path / "nothing").day()


def _minutes() -> list[str]:
    from quant_system.monitor.big_money import session_minutes

    return session_minutes()
