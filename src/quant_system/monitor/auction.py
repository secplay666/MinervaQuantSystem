"""09:25 全市场集合竞价快照 (monitor/quotes.py): after the opening call auction matches at 09:25:00 and before
continuous trading starts at 09:30:00, Tencent's batch quotes carry the auction result — price = open = the
auction price, volume and amount = what matched in the auction.  Saved to
``data/monitor/auction/<day>/snapshot.parquet`` once every trading day (systemd timer quant-auction, Mon-Fri
09:25).

What the snapshot is for: 竞价量、竞价额、竞价涨幅、竞价涨停 were never stored before (the daily bars only keep the
open price).  Research 2026-12-20 (docs/research/bilibili-chenxiaoqun-2026-12.md): the auction gap alone strongly
predicts whether a stock closes limit-up that day (2-4%: 6%, 4-7%: 17%, >=7%: 26%, at the limit at the open: 61%)
and whether yesterday's first board makes a second (3% -> 72%).  The auction volume and the 9:15-9:25 orders, which
the videos also talk about, can only be judged after a few months of these snapshots.

The timer fires at 09:25:00; the command waits for the first quotes stamped today at or after 09:25:00 and gives up
after 09:27.  Started after 09:30 it does nothing: the volume is no longer the auction's.
"""

from __future__ import annotations

import json
import time as time_module
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Callable

import pandas as pd

from .quotes import MARKET_BOARDS, fetch_market_quotes, is_trading_day

READY = time(9, 25)
LATE = time(9, 27)          # no snapshot after this: the first trades of the session have begun
GIVE_UP = time(9, 30)       # volume is cumulative from here on
RETRY_SECONDS = 3.0
COLUMNS = ["day", "symbol", "name", "auction_price", "prev_close", "gap", "volume_shares", "amount", "limit_up",
           "limit_down", "open_at_limit", "fetched_at"]


def market_symbols(root: Path) -> list[str]:
    """The listed 沪深 A shares (the research universe; 北交所 is not in it)."""
    import duckdb

    boards = ", ".join(f"'{b}'" for b in MARKET_BOARDS)
    with duckdb.connect(str(root / "data" / "market.duckdb"), read_only=True) as con:
        rows = con.execute(f"SELECT symbol FROM security_master WHERE status = 'listed' AND board IN ({boards}) "
                           "ORDER BY symbol").fetchall()
    return [r[0] for r in rows]


def snapshot_frame(quotes: pd.DataFrame, day: date, fetched_at: datetime) -> pd.DataFrame:
    """The auction rows: the auction price (the open), its gap on the previous close, the matched volume and
    amount, and whether it opened at the limit-up price."""
    q = quotes.copy()
    q["auction_price"] = q["price"].where(q["price"] > 0, q["open"])
    q = q[q["auction_price"].notna() & (q["prev_close"] > 0)].copy()
    q["gap"] = q["auction_price"] / q["prev_close"] - 1.0
    q["open_at_limit"] = q["limit_up"].notna() & (q["auction_price"] >= q["limit_up"] * 0.9995)
    q["day"] = day
    q["fetched_at"] = fetched_at.isoformat(timespec="seconds")
    q["volume_shares"] = q["volume_shares"].where(q["volume_shares"] >= 0, 0.0)
    return q[COLUMNS].sort_values("symbol").reset_index(drop=True)


def ready(quotes: pd.DataFrame, day: date, now: datetime, min_volume_rows: int = 50) -> bool:
    """The quotes are today's auction result: stamped today at or after 09:25, fetched before the open, and at
    least ``min_volume_rows`` stocks matched something in the auction."""
    if quotes.empty or not (READY <= now.time() < GIVE_UP):
        return False
    at = quotes["at"].dropna()
    if at.empty:
        return False
    latest = at.max()
    if latest.date() != day or latest.time() < READY:
        return False
    return int((quotes["volume_shares"] > 0).sum()) >= min_volume_rows


def write_snapshot(root: Path, day: date, frame: pd.DataFrame, fetched_at: datetime, errors: int = 0) -> Path:
    out = Path(root) / "data" / "monitor" / "auction" / day.isoformat()
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / "snapshot.parquet.tmp"
    frame.to_parquet(tmp, index=False)
    tmp.replace(out / "snapshot.parquet")
    status = {"day": day.isoformat(), "fetched_at": fetched_at.isoformat(timespec="seconds"), "rows": int(len(frame)),
              "with_volume": int((frame["volume_shares"] > 0).sum()), "open_at_limit": int(frame["open_at_limit"].sum()),
              "errors": errors}
    (out / "status.json").write_text(json.dumps(status, ensure_ascii=False, indent=1), encoding="utf-8")
    return out / "snapshot.parquet"


def collect(root: Path, day: date, get: Callable[[str], str], clock: Callable[[], datetime],
            sleep: Callable[[float], None] = time_module.sleep, min_volume_rows: int = 50) -> tuple[bool, str]:
    """Wait for today's auction quotes and write the snapshot.  Returns (written, message)."""
    if not is_trading_day(root, day):
        return False, f"{day} 不是交易日"
    now = clock()
    if now.time() >= GIVE_UP:
        return False, f"已经过了 09:30（现在 {now:%H:%M:%S}），竞价量已经不是竞价量，今天不写"
    if now.time() < READY:
        sleep((datetime.combine(day, READY) - now).total_seconds() + 0.5)
    symbols = market_symbols(root)
    errors, message = 0, "没有拿到今天的竞价报价"
    while True:
        now = clock()
        if now.time() >= LATE:
            return False, f"等到 {now:%H:%M:%S} 仍没有拿到今天的竞价报价"
        try:
            quotes = fetch_market_quotes(symbols, get)
        except Exception as exc:  # noqa: BLE001 — one more try until LATE
            errors += 1
            message = f"报价请求失败：{exc}"
            sleep(RETRY_SECONDS)
            continue
        if ready(quotes, day, now, min_volume_rows):
            frame = snapshot_frame(quotes, day, now)
            if frame.empty:
                message = "报价里没有有效的竞价行"
                sleep(RETRY_SECONDS)
                continue
            path = write_snapshot(root, day, frame, now, errors)
            return True, (f"{day} 竞价快照 {len(frame)} 只（有成交量 {int((frame['volume_shares'] > 0).sum())} 只，"
                          f"竞价涨停 {int(frame['open_at_limit'].sum())} 只），{now:%H:%M:%S} 抓到 → {path}")
        message = "报价还不是今天的竞价结果"
        sleep(RETRY_SECONDS)
