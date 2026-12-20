"""实时首板监测 (research docs/research/bilibili-chenxiaoqun-2026-12.md §5, C 组):

During the session, every ``poll_seconds`` fetch the whole market's Tencent quotes (monitor/quotes.py) and
keep the stocks that are at their limit-up price today and were not at it on their last session before today
(首板).  Each is tagged, live:

* 超跌首板: the price is at least 50% below the highest high of the 250 sessions before today (回测: 20-day
  excess +1.2%, 回撤>=60%: +2.0%; ordinary first boards 20-day -1.1%);
* 缩量首板: today's volume, projected to the full session with the average cumulative volume share of the
  minute (index-ETF 1-minute bars of the last sessions; linear when there are none), is at most 0.8 times the
  mean volume of the 20 sessions before today (回测: 5-day excess +3.2%, next-day second board 27.9% vs 15.2%;
  27.6% of them open at the limit and cannot be bought).  After the close the tag uses the actual volume.

The population is the backtest's universe: 沪深 A 股 (no 北交所), not ST today, at least 120 sessions of bars in
the last 3 years, mean turnover of the 20 sessions before today at least 30 million yuan.  Written to
data/monitor/first_board/<day>/: state.json (the live list), snapshots.parquet (every poll's rows).  Every stock
listed raises one event in the notification centre (``firstboard-<day>-<symbol>``).
"""

from __future__ import annotations

import json
import logging
import time as time_module
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

from .big_money import minute_of, session_minutes
from .quotes import fetch_market_quotes, is_trading_day

LOGGER = logging.getLogger("first_board")
POLL_SECONDS = 30
SHRINK_RATIO = 0.8          # 缩量首板: 全天量 <= 0.8 x 20 日均量
DEEP_RATIO = 0.50           # 超跌首板: 距 250 日高点回撤 >= 50%
DEEP60_RATIO = 0.60
MIN_AGE = 120               # sessions of bars in the last 3 years
MIN_AMOUNT20 = 3e7          # 20 日均成交额
HISTORY_DAYS = 1095
SNAP_COLUMNS = ["day", "time", "symbol", "price", "at_limit", "volume_shares", "amount", "est_ratio", "deep",
                "shrink_est"]
BOARD_KEYS = ["symbol", "name", "first_seen", "at_limit", "breaks", "open_at_limit", "price", "pct", "limit_up",
              "open", "amount", "volume_shares", "avg20_volume", "vol_ratio_20d", "est_ratio", "vol_ratio_tx",
              "hi250", "drawdown", "deep", "deep60", "shrink_est", "shrink"]


@dataclass(frozen=True)
class History:
    symbol: str
    name: str
    prev_close: float
    prev_lu: bool
    avg20_volume: float
    avg20_amount: float
    hi250: float
    sessions: int
    st_today: bool

    @property
    def tradeable(self) -> bool:
        return (not self.st_today) and self.sessions >= MIN_AGE and self.avg20_amount >= MIN_AMOUNT20 \
            and self.avg20_volume > 0 and self.hi250 > 0


def limit_ratio(board: str, st: bool, when: date) -> float:
    """The day's price limit of a stock (same rule as the research: ST 5%, STAR and ChiNext 20%, else 10%)."""
    if st:
        return 0.05
    if board == "STAR":
        return 0.20
    if board == "CHINEXT" and when >= date(2020, 8, 24):
        return 0.20
    return 0.10


def load_history(root: Path, day: date) -> dict[str, History]:
    """Every listed 沪深 A share with its state before ``day`` (closes and bars strictly before today)."""
    import duckdb

    from .quotes import MARKET_BOARDS

    boards = ", ".join(f"'{b}'" for b in MARKET_BOARDS)
    start = day - timedelta(days=HISTORY_DAYS)
    with duckdb.connect(str(Path(root) / "data" / "market.duckdb"), read_only=True) as con:
        master = con.execute(f"SELECT symbol, name, board FROM security_master WHERE status = 'listed' "
                             f"AND board IN ({boards})").fetchdf()
        bars = con.execute("""
            WITH ranked AS (
                SELECT symbol, trade_date, hfq_close, pct_change, volume_shares, hfq_high, turnover_cny,
                       row_number() OVER (PARTITION BY symbol ORDER BY trade_date DESC) AS rn
                FROM daily_bars_adjusted WHERE trade_date < ? AND trade_date >= ?)
            SELECT symbol,
                   max(CASE WHEN rn = 1 THEN hfq_close END) AS prev_close,
                   max(CASE WHEN rn = 1 THEN pct_change END) AS prev_pct,
                   max(CASE WHEN rn = 1 THEN trade_date END) AS prev_date,
                   avg(CASE WHEN rn <= 20 THEN volume_shares END) AS avg20_volume,
                   avg(CASE WHEN rn <= 20 THEN turnover_cny END) AS avg20_amount,
                   max(CASE WHEN rn <= 250 THEN hfq_high END) AS hi250,
                   count(*) AS sessions
            FROM ranked GROUP BY symbol""", [day, start]).fetchdf()
        risks = con.execute("SELECT symbol, start_date, end_date FROM risk_warning_intervals").fetchdf()

    st: dict[str, list[tuple[date, date | None]]] = {}
    for r in risks.itertuples(index=False):
        s = pd.Timestamp(r.start_date).date()
        e = None if pd.isna(r.end_date) else pd.Timestamp(r.end_date).date()
        st.setdefault(r.symbol, []).append((s, e))

    def in_st(symbol: str, when: date) -> bool:
        return any(s <= when and (e is None or when <= e) for s, e in st.get(symbol, []))

    info = master.set_index("symbol").to_dict("index")
    out: dict[str, History] = {}
    for r in bars.itertuples(index=False):
        meta = info.get(r.symbol)
        if meta is None or not np.isfinite(r.prev_close) or not np.isfinite(r.prev_pct):
            continue
        prev_date = pd.Timestamp(r.prev_date).date()
        ratio = limit_ratio(str(meta["board"]), in_st(r.symbol, prev_date), prev_date)
        out[r.symbol] = History(symbol=r.symbol, name=str(meta["name"]),
                                prev_close=float(r.prev_close), prev_lu=float(r.prev_pct) / 100.0 >= ratio - 0.003,
                                avg20_volume=float(r.avg20_volume) if np.isfinite(r.avg20_volume) else 0.0,
                                avg20_amount=float(r.avg20_amount) if np.isfinite(r.avg20_amount) else 0.0,
                                hi250=float(r.hi250) if np.isfinite(r.hi250) else 0.0,
                                sessions=int(r.sessions), st_today=in_st(r.symbol, day))
    return out


def volume_profile(root: Path, day: date, sessions: int = 20) -> tuple[pd.Series, str]:
    """Average cumulative share of a session's volume traded by each minute (index-ETF 1-minute bars of the
    ``sessions`` complete sessions before ``day``); linear when there are none."""
    minutes = session_minutes()
    linear = pd.Series(np.arange(1, 241) / 240.0, index=minutes)
    base = Path(root) / "data" / "canonical" / "intraday_bars"
    parts = sorted((p for p in base.glob("trade_date=*") if p.name.split("=", 1)[1] < day.isoformat()),
                   key=lambda p: p.name)[-sessions:] if base.is_dir() else []
    curves = []
    for part in parts:
        try:
            b = pd.read_parquet(part / "data.parquet", columns=["trade_date", "symbol", "time", "volume"],
                            use_threads=False)
        except Exception:  # noqa: BLE001 — a missing or partial partition is skipped
            continue
        b = b[b["symbol"].str.fullmatch(r"\d{6}")]
        for _, g in b.groupby(["trade_date", "symbol"]):
            v = g.groupby("time")["volume"].sum().reindex(minutes).fillna(0.0)
            if v.sum() <= 0 or (v > 0).sum() < 200:
                continue
            curves.append(v.cumsum() / v.sum())
    if not curves:
        return linear, "linear"
    prof = pd.concat(curves, axis=1).mean(axis=1)
    prof = prof.clip(lower=0.0, upper=1.0)
    return prof, "etf-volume"


def in_session(now: datetime) -> bool:
    t = now.time()
    return time(9, 25) <= t <= time(11, 31) or time(13, 0) <= t <= time(15, 1)


class FirstBoardMonitor:
    """Polls the market during one session and writes ``data/monitor/first_board/<day>/``."""

    def __init__(self, root: Path, day: date, history: dict[str, History], profile: pd.Series, profile_kind: str,
                 get: Callable[[str], str], clock: Callable[[], datetime] = datetime.now,
                 poll_seconds: int = POLL_SECONDS,
                 on_alert: Callable[[dict[str, Any]], None] | None = None) -> None:
        self.root, self.day, self.history = Path(root), day, history
        self.profile, self.profile_kind = profile, profile_kind
        self.get, self.clock, self.poll_seconds, self.on_alert = get, clock, poll_seconds, on_alert
        self.symbols = sorted(s for s, h in history.items() if h.tradeable)
        self.boards: dict[str, dict[str, Any]] = {}
        self.snapshots: list[dict[str, Any]] = []
        self.errors = 0
        self.out = Path(root) / "data" / "monitor" / "first_board" / day.isoformat()

    def fraction(self, now: datetime) -> float:
        """The expected share of the day's volume traded by now (0..1)."""
        label = minute_of(now.strftime("%H:%M:%S"))
        frac = float(self.profile.get(label, np.nan))
        if not np.isfinite(frac) or frac <= 0.02:
            return 0.02
        return min(1.0, frac)

    def poll(self, quotes: pd.DataFrame | None = None) -> list[dict[str, Any]]:
        """One round: the market quotes, then the first-board list, its tags and the events of new stocks."""
        now = self.clock()
        if quotes is None:
            quotes = fetch_market_quotes(self.symbols, self.get)
        q = quotes[quotes["at"].notna() & (quotes["at"].dt.date == self.day)
                   & quotes["symbol"].isin(self.symbols)]
        t_str = now.strftime("%H:%M:%S")
        frac = self.fraction(now)
        closed = now.time() >= time(15, 0)
        new: list[dict[str, Any]] = []
        for row in q.itertuples(index=False):
            h = self.history.get(row.symbol)
            if h is None:
                continue
            price = float(row.price) if np.isfinite(row.price) and row.price > 0 else float(row.open)
            if not np.isfinite(price) or price <= 0:
                continue
            limit_up = float(row.limit_up) if np.isfinite(row.limit_up) else float("nan")
            at_limit = np.isfinite(limit_up) and limit_up > 0 and price >= limit_up * 0.9995
            rec = self.boards.get(row.symbol)
            if rec is None:
                if not at_limit or h.prev_lu:
                    continue
                rec = {"symbol": row.symbol, "name": row.name if isinstance(row.name, str) and row.name else h.name,
                       "first_seen": t_str, "at_limit": True, "breaks": 0,
                       "open": float(row.open) if np.isfinite(row.open) else float("nan"),
                       "limit_up": limit_up,
                       "open_at_limit": bool(np.isfinite(row.open) and np.isfinite(limit_up)
                                             and row.open >= limit_up * 0.9995)}
                self.boards[row.symbol] = rec
                new.append(rec)
            elif rec["at_limit"] and not at_limit:
                rec["breaks"] += 1
            rec["at_limit"] = bool(at_limit)
            vol = float(row.volume_shares) if np.isfinite(row.volume_shares) else 0.0
            amount = float(row.amount) if np.isfinite(row.amount) else float("nan")
            tx_ratio = float(row.vol_ratio) if np.isfinite(row.vol_ratio) else float("nan")
            est_ratio = (vol / h.avg20_volume / frac) if h.avg20_volume > 0 else float("nan")
            exact_ratio = vol / h.avg20_volume if h.avg20_volume > 0 else float("nan")
            dd = price / h.hi250 - 1.0 if h.hi250 > 0 else float("nan")
            rec.update({"price": price, "pct": price / h.prev_close - 1.0, "amount": amount, "volume_shares": vol,
                        "avg20_volume": h.avg20_volume, "vol_ratio_20d": exact_ratio, "est_ratio": est_ratio,
                        "vol_ratio_tx": tx_ratio, "hi250": h.hi250, "drawdown": dd,
                        "deep": bool(np.isfinite(dd) and dd <= -DEEP_RATIO),
                        "deep60": bool(np.isfinite(dd) and dd <= -DEEP60_RATIO),
                        "shrink_est": bool(closed and exact_ratio <= SHRINK_RATIO
                                           or (not closed and np.isfinite(est_ratio) and est_ratio <= SHRINK_RATIO)),
                        "shrink": bool(closed and exact_ratio <= SHRINK_RATIO)})
            self.snapshots.append({"day": self.day, "time": t_str, "symbol": row.symbol, "price": price,
                                   "at_limit": bool(at_limit), "volume_shares": vol, "amount": amount,
                                   "est_ratio": est_ratio, "deep": rec["deep"], "shrink_est": rec["shrink_est"]})
        for rec in new:
            if self.on_alert:
                self.on_alert(rec)
        self.write()
        return new

    def boards_list(self) -> list[dict[str, Any]]:
        rows = []
        for rec in sorted(self.boards.values(), key=lambda r: (r["first_seen"], r["symbol"])):
            rows.append({k: (None if isinstance(rec.get(k), float) and not np.isfinite(rec.get(k)) else rec.get(k))
                         for k in BOARD_KEYS})
        return rows

    def write(self, final: bool = False) -> None:
        self.out.mkdir(parents=True, exist_ok=True)
        rows = self.boards_list()
        counts = {"boards": len(rows), "deep": sum(1 for r in rows if r["deep"]),
                  "shrink": sum(1 for r in rows if r["shrink_est"]), "deep_or_shrink": sum(
                      1 for r in rows if r["deep"] or r["shrink_est"])}
        status = {"day": self.day.isoformat(), "updated": self.clock().isoformat(timespec="seconds"), "final": final,
                  "poll_seconds": self.poll_seconds, "errors": self.errors, "profile": self.profile_kind,
                  "counts": counts, "boards": rows}
        tmp = self.out / "state.json.tmp"
        tmp.write_text(json.dumps(status, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.out / "state.json")
        if self.snapshots:
            pd.DataFrame(self.snapshots, columns=SNAP_COLUMNS).to_parquet(self.out / "snapshots.parquet",
                                                                          index=False)

    def run(self, sleep: Callable[[float], None] = time_module.sleep) -> None:
        while True:
            now = self.clock()
            if now.time() > time(15, 2):
                break
            if in_session(now):
                try:
                    self.poll()
                except Exception as exc:  # one bad round must not end the session
                    self.errors += 1
                    LOGGER.warning("first-board poll failed: %s", exc)
            elapsed = (self.clock() - now).total_seconds()
            sleep(max(5.0, self.poll_seconds - elapsed))
        try:  # the closing quotes: the exact volume for the 缩量 tag
            self.poll()
        except Exception as exc:  # noqa: BLE001
            self.errors += 1
            LOGGER.warning("first-board final poll failed: %s", exc)
        self.write(final=True)


def tags_of(rec: dict[str, Any]) -> list[str]:
    tags = []
    if rec.get("deep60"):
        tags.append("超跌首板·回撤≥60%")
    elif rec.get("deep"):
        tags.append("超跌首板")
    if rec.get("shrink_est") or rec.get("shrink"):
        tags.append("缩量首板")
    return tags


def alert_text(rec: dict[str, Any]) -> tuple[str, str]:
    """The notification title and body of a new first board."""
    tags = tags_of(rec)
    suffix = f"（{'、'.join(tags)}）" if tags else ""
    title = f"实时首板：{rec['name']} {rec['symbol']}{suffix}"
    dd = rec.get("drawdown")
    est = rec.get("est_ratio")
    volr = rec.get("vol_ratio_20d")
    parts = [f"{rec['first_seen']} 封板", f"现价 {rec['price']:.2f}（{rec.get('pct', float('nan')):+.0%}）"]
    if dd is not None and np.isfinite(dd):
        parts.append(f"距 250 日高点 {dd:+.0%}")
    if volr is not None and np.isfinite(volr):
        parts.append(f"当前量 {volr:.2f} 倍 20 日均量" + (f"，预计全天 {est:.2f} 倍" if est is not None
                                                          and np.isfinite(est) else "") + ("（缩量）" if rec.get("shrink_est") else ""))
    if rec.get("open_at_limit"):
        parts.append("竞价涨停（开盘就在涨停价，多半买不到）")
    body = "；".join(parts) + "。回测（2016–2026）：缩量首板次日连板 27.9%（基准 15.2%）、5 天超额 +3.2%；" \
        "超跌首板（回撤≥50%）20 天超额 +1.2%。只是提示，不是买卖指令。"
    return title, body


def prepare(root: Path, day: date) -> tuple[dict[str, History], pd.Series, str]:
    if not is_trading_day(root, day):
        raise RuntimeError(f"{day} 不是交易日")
    history = load_history(root, day)
    profile, kind = volume_profile(root, day)
    return history, profile, kind
