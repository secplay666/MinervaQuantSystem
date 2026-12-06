"""海外市场日线 (configs/macro/global_markets.json): the three US stock indices, COMEX gold, WTI and Brent crude and
the US dollar index as daily bars from Sina, stored in data/macro/global_markets/ and refreshed by the morning
catch-up (scripts/catchup_update.sh, Tuesday to Saturday, after the US close).

Each run fetches the whole history the source offers and merges it into the store: a date already stored is
overwritten by the new bar, a date the source no longer returns is kept, so the history never shrinks; a series
whose source fails keeps its previous bars.  Dates are each market's own trading days (US time), not Beijing time.
Gold and crude are Sina's continuous futures, which jump on the roll day: the status lists the days that moved more
than ``jump`` so a study can leave them out.  WTI's negative close of 2020-04-20 is a real price and is kept.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable

import pandas as pd
import requests

log = logging.getLogger("quant_system.macro.global_markets")
CONFIG = Path("configs") / "macro" / "global_markets.json"
FOLDER = Path("data") / "macro" / "global_markets"
COLUMNS = ["series", "date", "open", "high", "low", "close", "volume"]
FOREX_URL = "https://vip.stock.finance.sina.com.cn/forex/api/jsonp.php/var%20_{symbol}=/NewForexService.getDayKLine"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; MinervaQuantSystem research)"}


def load_config(root: Path) -> dict[str, Any]:
    return json.loads((Path(root) / CONFIG).read_text(encoding="utf-8"))


# -- fetching --------------------------------------------------------------------------------------------------------

def bars_of(frame: pd.DataFrame) -> pd.DataFrame:
    """date (text), open, high, low, close, volume (missing when the source has none); rows without a close or with a
    zero close, and repeated dates, are dropped."""
    out = pd.DataFrame({"date": pd.to_datetime(frame["date"]).dt.date.astype(str)})
    for col in ("open", "high", "low", "close", "volume"):
        out[col] = pd.to_numeric(frame[col], errors="coerce").astype(float) if col in frame else float("nan")
    out.loc[~(out["volume"] > 0), "volume"] = float("nan")
    out = out[out["close"].notna() & (out["close"] != 0)]
    return out.drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)


def fetch_sina_us_index(symbol: str) -> pd.DataFrame:
    import akshare as ak

    return bars_of(ak.index_us_stock_sina(symbol=symbol))


def fetch_sina_futures(symbol: str) -> pd.DataFrame:
    import akshare as ak

    return bars_of(ak.futures_foreign_hist(symbol=symbol))


def fetch_sina_forex(symbol: str, get: Callable[..., Any] = requests.get) -> pd.DataFrame:
    """Sina's forex day bars (the dollar index is DINIW): a JSONP string of "date,open,low,high,close," records
    separated by "|".  The column order is checked against the bars themselves."""
    r = get(FOREX_URL.format(symbol=symbol), params={"symbol": symbol}, headers=HEADERS, timeout=30)
    r.raise_for_status()
    text = r.text
    start, end = text.find('("'), text.rfind('")')
    if start < 0 or end <= start:
        raise ValueError(f"{symbol}: unexpected response {text[:80]!r}")
    rows = [line.split(",")[:5] for line in text[start + 2:end].split("|")]
    frame = pd.DataFrame([r for r in rows if len(r) == 5], columns=["date", "open", "low", "high", "close"])
    bars = bars_of(frame)
    if bars.empty:
        raise ValueError(f"{symbol}: no bars")
    body = bars[["open", "close"]]
    misfit = (bars["low"] > body.min(axis=1) + 1e-9) | (bars["high"] < body.max(axis=1) - 1e-9)
    if misfit.mean() > 0.01:
        raise ValueError(f"{symbol}: the fields are not date, open, low, high, close ({int(misfit.sum())} bars do not fit)")
    return bars


FETCHERS: dict[str, Callable[[str], pd.DataFrame]] = {
    "sina_us_index": fetch_sina_us_index, "sina_futures": fetch_sina_futures, "sina_forex": fetch_sina_forex}


# -- update ----------------------------------------------------------------------------------------------------------

@dataclass
class UpdateResult:
    ok: list[str]
    failed: dict[str, str]
    rows: int
    stale: list[str] = field(default_factory=list)
    latest: dict[str, str] = field(default_factory=dict)


def series_status(bars: pd.DataFrame, spec: dict[str, Any], config: dict[str, Any], today: date) -> dict[str, Any]:
    change = bars["close"].pct_change()
    recent = bars.assign(change=change).tail(250)
    last = bars.iloc[-1]
    return {"name": spec["name"], "unit": spec.get("unit"), "rows": len(bars), "first": bars["date"].iloc[0],
            "last": last["date"], "close": round(float(last["close"]), 4),
            "change": None if pd.isna(change.iloc[-1]) else round(float(change.iloc[-1]), 5),
            "stale": (today - date.fromisoformat(last["date"])).days > int(config.get("stale_days", 6)),
            "jumps": recent[recent["change"].abs() > float(config.get("jump", 0.12))]["date"].tolist()}


def update(root: Path, fetchers: dict[str, Callable[[str], pd.DataFrame]] | None = None, pause: float = 1.0,
           today: date | None = None) -> UpdateResult:
    """Fetch every series, merge it into bars.parquet (a failed series keeps its bars), write status.json."""
    root = Path(root)
    config = load_config(root)
    fetch = {**FETCHERS, **(fetchers or {})}
    today = today or date.today()
    folder = root / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    store = folder / "bars.parquet"
    previous = pd.read_parquet(store) if store.is_file() else pd.DataFrame(columns=COLUMNS)
    frames, ok, failed, status = [], [], {}, {}
    for spec in config["series"]:
        sid = spec["id"]
        old = previous[previous["series"] == sid].drop(columns="series")
        try:
            new = fetch[spec["source"]](spec["symbol"])
            if new.empty:
                raise ValueError("no bars")
            merged = new if old.empty else pd.concat([old, new], ignore_index=True)
            merged = merged.drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)
            ok.append(sid)
        except Exception as exc:  # noqa: BLE001 - one series failing keeps its old bars
            failed[sid] = f"{type(exc).__name__}: {exc}"[:200]
            log.warning("%s failed: %s", sid, exc)
            merged = old.reset_index(drop=True)
        if not merged.empty:
            frames.append(merged.assign(series=sid))
            status[sid] = series_status(merged, spec, config, today)
        if pause:
            time.sleep(pause)
    frame = pd.concat(frames, ignore_index=True)[COLUMNS] if frames else pd.DataFrame(columns=COLUMNS)
    tmp = store.with_suffix(".tmp")
    frame.to_parquet(tmp, index=False)
    tmp.replace(store)
    (folder / "status.json").write_text(json.dumps(
        {"updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "ok": ok, "failed": failed, "series": status},
        ensure_ascii=False, indent=1), encoding="utf-8")
    return UpdateResult(ok, failed, len(frame), [s for s, v in status.items() if v["stale"]],
                        {s: v["last"] for s, v in status.items()})


def load_bars(root: Path, series: list[str] | None = None) -> pd.DataFrame:
    """The stored bars (series, date, open, high, low, close, volume), optionally only some series."""
    store = Path(root) / FOLDER / "bars.parquet"
    if not store.is_file():
        raise FileNotFoundError("还没有海外市场日线（quant-app macro global-markets 还没运行过）")
    frame = pd.read_parquet(store)
    return frame if series is None else frame[frame["series"].isin(series)].reset_index(drop=True)
