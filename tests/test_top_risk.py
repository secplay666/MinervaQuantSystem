"""B 组 见顶离场提醒 (position/top_risk.py): the signal arithmetic on hand-made bars, then the reminder,
the setting and the 见顶信号 tag through the position manager API."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from quant_system.position.top_risk import STATS, Alert, alerts, message


def bars(n: int = 300, *, base: float = 10.0, rise: float = 0.0,
         start: int | None = None) -> tuple[list[date], np.ndarray]:
    """n sessions, flat at base for the first ``start`` bars (default: all), then rising by ``rise`` a session."""
    dates = [date(2025, 1, 6) + timedelta(days=i) for i in range(n)]
    close = np.full(n, base)
    for t in range(n if start is None else start, n):
        close[t] = close[t - 1] * (1 + rise)
    return dates, close


def run_inputs(n: int = 300, *, rise: float = 0.01, start: int = 0):
    """A quiet run-up: close rises 1% a session from ``start``; uniform volume; turnover 1%."""
    dates, close = bars(n, rise=rise, start=start)
    open_ = np.concatenate([[close[0]], close[:-1]]) * 0.998   # body ~1.2%: not a 十字星
    high = np.maximum(open_, close) * 1.002
    low = np.minimum(open_, close) * 0.998
    volume = np.full(n, 1e6)
    turnover = np.full(n, 1.0)
    change = np.concatenate([[0.0], close[1:] / close[:-1] - 1]) * 100
    limit = np.full(n, 0.10)
    return dates, close, dict(open_=open_, high=high, low=low, close=close, volume=volume, turnover=turnover,
                              change=change, limit=limit)


def test_quiet_bars_raise_no_alert() -> None:
    dates, _, kw = run_inputs()
    kw["turnover"][:] = 3.0
    kw["volume"][-10] = 1.3e6          # the last bar is not the 20-day volume high
    kw["volume"][-1] = 0.9e6
    assert alerts(dates, **kw) == []


def test_death_turnover_alone() -> None:
    dates, _, kw = run_inputs(rise=0.0)
    kw["turnover"][-1] = 75.0
    found = alerts(dates, **kw)
    assert [a.day for a in found] == [dates[-1]]
    assert found[0].names == ("death_turnover",)
    assert "死亡换手率" in message(found[0]) and "25.0%" in message(found[0])


def test_high_turnover_yin_needs_the_run_up() -> None:
    dates, _, kw = run_inputs(rise=0.008, start=240)   # +61% over the last 60 sessions
    kw["turnover"][-1] = 26.0
    kw["open_"][-1] = kw["close"][-1] * 1.02            # closes below the open
    kw["high"][-1] = kw["open_"][-1] * 1.002
    kw["low"][-1] = kw["close"][-1] * 0.998
    found = alerts(dates, **kw)
    assert found and found[-1].day == dates[-1] and found[-1].names[0] == "high_turnover_yin"
    # the same candle without the run-up is not a top signal
    dates2, _, kw2 = run_inputs(rise=0.008, start=300)
    kw2["turnover"][-1] = 26.0
    kw2["open_"][-1] = kw2["close"][-1] * 1.02
    kw2["high"][-1] = kw2["open_"][-1] * 1.002
    assert alerts(dates2, **kw2) == []


def test_record_volume_needs_the_20_day_rise_the_250_day_volume_and_turnover() -> None:
    dates, _, kw = run_inputs(rise=0.022, start=0)      # +54% over the last 20 sessions
    kw["volume"][-1] = 4e6
    kw["turnover"][-1] = 31.0
    kw["close"][-1] = kw["close"][-2] * 1.06
    kw["open_"][-1] = kw["close"][-2] * 1.01
    kw["high"][-1] = kw["close"][-1] * 1.001
    kw["low"][-1] = kw["open_"][-1] * 0.999
    kw["change"][-1] = 6.0
    found = alerts(dates, **kw)
    assert found[-1].day == dates[-1] and found[-1].names[0] == "record_volume"
    kw["turnover"][-1] = 20.0                              # too little turnover for 天量见天价
    assert all("record_volume" not in a.names for a in alerts(dates, **kw))


def test_broken_board_touches_the_limit_without_closing_there() -> None:
    dates, _, kw = run_inputs(rise=0.008, start=240)
    prev = kw["close"][-2]
    kw["open_"][-1] = prev * 1.08
    kw["high"][-1] = prev * 1.10                          # the 10% limit was touched
    kw["close"][-1] = prev * 1.096                        # but not held
    kw["low"][-1] = prev * 1.07
    kw["volume"][-1] = 3e6
    kw["change"][-1] = 9.6
    found = alerts(dates, **kw)
    assert found[-1].day == dates[-1] and found[-1].names == ("broken_board",)
    kw["close"][-1] = prev * 1.10                         # closed at the limit: a limit-up, not a broken board
    kw["change"][-1] = 10.0
    assert all("broken_board" not in a.names for a in alerts(dates, **kw))


def test_names_are_ordered_strongest_first_and_stats_exist() -> None:
    a = Alert(date(2026, 1, 5), ("death_turnover", "high_volume_yin"), 10.0)
    assert STATS["death_turnover"][1] == -25.0
    text = message(a)
    assert text.startswith("见顶风险（死亡换手率>70%、高位巨量阴）") and "60 天 25.0%" in text


# -- the reminder, its setting and the tag through the API --------------------------------------------

pytest.importorskip("fastapi")

import duckdb  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from quant_system.app.db import open_database  # noqa: E402
from quant_system.app.db.models import PmSettings, PmSignal  # noqa: E402
from quant_system.app.main import create_app  # noqa: E402
from quant_system.app.settings import AppSettings  # noqa: E402
from test_api import add_user, auth, login  # noqa: E402
from test_api_pm import DAYS, add, market_db  # noqa: E402
from test_decision import make_root  # noqa: E402


@pytest.fixture
def pm_top(tmp_path):
    root = make_root(tmp_path / "root")
    market_db(root)  # 600000: a long base, then +80% over the last 70 sessions
    path = root / "data" / "market.duckdb"
    with duckdb.connect(str(path)) as con:
        frame = con.execute("SELECT symbol, trade_date, hfq_open, hfq_high, hfq_low, hfq_close, volume_shares, "
                            "hfq_factor FROM daily_bars_adjusted ORDER BY trade_date").fetchdf()
        frame["pct_change"] = frame["hfq_close"].pct_change().fillna(0.0) * 100
        frame["turnover_rate_pct"] = 1.0
        frame.loc[frame.index[-1], "turnover_rate_pct"] = 75.0   # 死亡换手率 on the last session
        con.execute("CREATE OR REPLACE TABLE daily_bars_adjusted AS SELECT * FROM frame")
    settings = AppSettings(root=root, db_path=root / "data" / "app" / "app.sqlite", secret_key="s" * 48)
    client = TestClient(create_app(settings))
    _, sessions = open_database(settings.db_path)
    add_user(sessions, "alice", ["viewer"])
    return client, sessions, auth(login(client, "alice"))


def _start(client, alice, sessions):
    add(client, alice, "600000")
    client.get("/api/v1/pm/settings", headers=alice)  # creates the settings row
    with sessions() as session:
        session.scalar(select(PmSettings)).evaluated_through = DAYS[-10].date()
        session.commit()
    assert client.get("/api/v1/pm/board", headers=alice).status_code == 200


def test_the_reminder_fires_on_death_turnover_and_tags_the_item(pm_top) -> None:
    client, sessions, alice = pm_top
    _start(client, alice, sessions)
    with sessions() as session:
        signals = session.scalars(select(PmSignal).where(PmSignal.rule == "top_risk")).all()
        last = [s for s in signals if s.trade_date == DAYS[-1].date()]
        assert len(last) == 1 and last[0].priority == 4 and "死亡换手率" in last[0].message
    row = next(i for i in client.get("/api/v1/pm/items", headers=alice).json()["items"] if i["symbol"] == "600000")
    assert row["top_risk"]["date"] == DAYS[-1].date().isoformat()
    assert "death_turnover" in row["top_risk"]["names"]


def test_the_reminder_can_be_switched_off(pm_top) -> None:
    client, sessions, alice = pm_top
    settings = client.get("/api/v1/pm/settings", headers=alice).json()
    assert settings["top_alert"] is True
    changed = client.put("/api/v1/pm/settings", json={"top_alert": False}, headers=alice)
    assert changed.status_code == 200 and changed.json()["top_alert"] is False
    _start(client, alice, sessions)
    with sessions() as session:
        assert session.scalars(select(PmSignal).where(PmSignal.rule == "top_risk")).all() == []
    row = next(i for i in client.get("/api/v1/pm/items", headers=alice).json()["items"] if i["symbol"] == "600000")
    assert row["top_risk"] is None
