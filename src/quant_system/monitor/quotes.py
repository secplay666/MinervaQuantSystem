"""Tencent batch quotes for the whole A-share market: the shared source of the 09:25 auction snapshot
(monitor/auction.py) and the real-time first-board monitor (monitor/first_board.py).

``http://qt.gtimg.cn/q=sh600000,sz000001`` answers one ``v_sh600000="1~name~code~price~..."`` line per code,
200 codes per request (checked on the server 2026-12-20: 200 codes in 0.1 s, ~5,200 codes in 3-4 s).
Fields used (0-based): 3 price, 4 previous close, 5 open, 6 volume (lots of 100 shares), 30 time
(YYYYMMDDHHMMSS), 33 high, 34 low, 37 amount (10,000 yuan), 47 limit-up price, 48 limit-down price,
49 volume ratio, 51 average price.  Responses are parsed as text, never evaluated.
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

QUOTE_URL = "http://qt.gtimg.cn/q="
BATCH = 200
MARKET_BOARDS = ("SSE_MAIN", "SZSE_MAIN", "CHINEXT", "STAR")   # the research universe: 沪深 A 股, 北交所不在内
COLUMNS = ["code", "symbol", "name", "price", "prev_close", "open", "volume_shares", "high", "low", "amount",
           "limit_up", "limit_down", "vol_ratio", "avg_price", "at"]


def tencent_code(symbol: str) -> str:
    """sh600000 / sz000001 / sh510300: the prefix by the first digit (5/6/9 -> Shanghai)."""
    return ("sh" if symbol.startswith(("5", "6", "9")) else "sz") + symbol


def parse_market_quotes(text: str) -> list[dict]:
    """Every ``v_code="..."`` line of a Tencent quote response, with the fields above (NaN when missing)."""
    out: list[dict] = []
    for chunk in (text or "").split(";"):
        m = re.search(r'v_(\w+)="(.*)"', chunk, re.S)
        if not m:
            continue
        f = m.group(2).split("~")
        if len(f) < 52:
            continue

        def num(i: int) -> float:
            try:
                return float(f[i]) if i < len(f) and f[i] not in ("", "-") else float("nan")
            except ValueError:
                return float("nan")

        stamp = f[30]
        at = datetime.strptime(stamp, "%Y%m%d%H%M%S") if re.fullmatch(r"\d{14}", stamp) else None
        code = m.group(1)
        out.append({"code": code, "symbol": code[2:], "name": f[1], "price": num(3), "prev_close": num(4),
                    "open": num(5), "volume_shares": num(6) * 100, "high": num(33), "low": num(34),
                    "amount": num(37) * 1e4, "limit_up": num(47), "limit_down": num(48), "vol_ratio": num(49),
                    "avg_price": num(51), "at": at})
    return out


def fetch_market_quotes(symbols: list[str], get: Callable[[str], str], batch: int = BATCH) -> pd.DataFrame:
    """Quotes of ``symbols`` in batches of ``batch`` codes; symbols without a line are left out."""
    rows: list[dict] = []
    for i in range(0, len(symbols), batch):
        rows.extend(parse_market_quotes(get(QUOTE_URL + ",".join(tencent_code(s) for s in symbols[i:i + batch]))))
    frame = pd.DataFrame(rows, columns=COLUMNS)
    wanted = set(symbols)
    return frame[frame["symbol"].isin(wanted)].reset_index(drop=True)


def trading_calendar(root: Path) -> set | None:
    """The open dates of the latest raw trading calendar (Sina runs to the end of the year), if present."""
    files = sorted((Path(root) / "data" / "raw").glob("*/trading_calendar/run_id=*/cn_open_dates.parquet"),
                   key=lambda p: p.parent.name)
    if not files:
        return None
    dates = set(pd.to_datetime(pd.read_parquet(files[-1], use_threads=False)["trade_date"]).dt.date)
    return dates or None


def is_trading_day(root, day) -> bool:
    """From the latest raw trading calendar; a weekday when the calendar does not reach ``day``."""
    dates = trading_calendar(root)
    if dates and max(dates) >= day:
        return day in dates
    return day.weekday() < 5


__all__ = ["BATCH", "COLUMNS", "MARKET_BOARDS", "QUOTE_URL", "fetch_market_quotes", "is_trading_day",
           "parse_market_quotes", "tencent_code"]
