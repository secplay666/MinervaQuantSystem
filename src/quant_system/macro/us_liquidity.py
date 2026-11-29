"""美国流动性面板 (configs/macro/us_liquidity.json): public series from FRED (fredgraph.csv, no key) and the US
Treasury's Daily Treasury Statement (the TGA every business day), stored in data/macro/us_liquidity/.

Why these: the Fed's balance sheet liabilities are where dollar liquidity moves — bank reserves, the Treasury's
account (TGA) and the overnight reverse repo (ON RRP) add up with the other liabilities to the Fed's assets, so a
rising TGA or a shrinking balance sheet drains reserves once the ON RRP buffer is gone.  Money-market rates (SOFR
against the interest paid on reserves, use of the standing repo facility) show when that becomes scarce; the
curve, the term premium, stress indices and high-yield spreads show whether markets feel it.

Thresholds in the config are rules of thumb, not signals; the page shows each with its reason.
"""

from __future__ import annotations

import io
import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import pandas as pd
import requests

log = logging.getLogger("quant_system.macro.us_liquidity")
CONFIG = Path("configs") / "macro" / "us_liquidity.json"
FOLDER = Path("data") / "macro" / "us_liquidity"
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
DTS_URL = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/dts/operating_cash_balance"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; MinervaQuantSystem research)"}
DERIVED = {
    "NET_LIQUIDITY": {"name": "净流动性（总资产 − TGA − 逆回购）", "unit": "万亿美元", "freq": "周"},
    "SOFR_IORB": {"name": "SOFR − 准备金利率", "unit": "基点", "freq": "日"},
    "TGA_DAILY": {"name": "财政部存款（TGA，每日）", "unit": "十亿美元", "freq": "日"},
}


def load_config(root: Path) -> dict[str, Any]:
    return json.loads((Path(root) / CONFIG).read_text(encoding="utf-8"))


# -- fetching --------------------------------------------------------------------------------------------------------

def fetch_fred(series_id: str, start: str, get: Callable[..., Any] = requests.get) -> pd.DataFrame:
    """One FRED series as (date, value); FRED marks missing days with "."."""
    r = get(FRED_URL, params={"id": series_id, "cosd": start}, headers=HEADERS, timeout=60)
    r.raise_for_status()
    frame = pd.read_csv(io.StringIO(r.text))
    if frame.shape[1] < 2:
        raise ValueError(f"{series_id}: unexpected response {r.text[:80]!r}")
    frame = frame.iloc[:, :2]
    frame.columns = ["date", "value"]
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    frame["date"] = pd.to_datetime(frame["date"]).dt.date.astype(str)
    return frame.dropna().reset_index(drop=True)


def fetch_tga_daily(start: str, get: Callable[..., Any] = requests.get) -> pd.DataFrame:
    """The TGA closing balance of every business day (billions of dollars) from the Daily Treasury Statement.
    Since 2022 the closing balance is its own row ("... Closing Balance", amount in open_today_bal); earlier
    statements have one TGA row with close_today_bal."""
    rows = []
    first = int(start[:4])
    for year in range(first, datetime.now().year + 1):   # one year per request: large pages time out
        lo = start if year == first else f"{year}-01-01"
        page = 1
        while True:
            r = get(DTS_URL, params={"filter": f"record_date:gte:{lo},record_date:lte:{year}-12-31",
                                     "page[size]": 2000, "page[number]": page,
                                     "fields": "record_date,account_type,open_today_bal,close_today_bal",
                                     "sort": "record_date"}, headers=HEADERS, timeout=120)
            r.raise_for_status()
            body = r.json()
            rows += body.get("data") or []
            if page >= int((body.get("meta") or {}).get("total-pages") or 1):
                break
            page += 1
    out = []
    for row in rows:
        kind = row.get("account_type") or ""
        if kind == "Treasury General Account (TGA) Closing Balance":
            raw = row.get("open_today_bal")
        elif kind == "Treasury General Account (TGA)":
            raw = row.get("close_today_bal")
        else:
            continue
        try:
            out.append({"date": row["record_date"], "value": float(raw) / 1000})   # millions -> billions
        except (TypeError, ValueError):
            continue
    return pd.DataFrame(out, columns=["date", "value"]).drop_duplicates("date", keep="last")


# -- derived series --------------------------------------------------------------------------------------------------

def derive(series: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    out: dict[str, pd.DataFrame] = {}
    if {"WALCL", "WTREGEN", "RRPONTSYD"} <= set(series):
        assets = series["WALCL"].set_index("date")["value"]                    # trillions, Wednesday levels
        tga = series["WTREGEN"].set_index("date")["value"]
        rrp = series["RRPONTSYD"].set_index("date")["value"].sort_index() / 1000   # billions -> trillions
        rows = []
        for day, value in assets.items():
            if day not in tga.index:
                continue
            prior = rrp[rrp.index <= day]
            rows.append({"date": day, "value": value - tga[day] - (float(prior.iloc[-1]) if len(prior) else 0.0)})
        out["NET_LIQUIDITY"] = pd.DataFrame(rows, columns=["date", "value"])
    if {"SOFR", "IORB"} <= set(series):
        merged = series["SOFR"].merge(series["IORB"], on="date", suffixes=("_s", "_i"))
        out["SOFR_IORB"] = pd.DataFrame({"date": merged["date"],
                                         "value": ((merged["value_s"] - merged["value_i"]) * 100).round(1)})
    return out


# -- update ----------------------------------------------------------------------------------------------------------

@dataclass
class UpdateResult:
    ok: list[str]
    failed: dict[str, str]
    rows: int


def update(root: Path, fred: Callable[[str, str], pd.DataFrame] = fetch_fred,
           tga: Callable[[str], pd.DataFrame] = fetch_tga_daily, pause: float = 1.0) -> UpdateResult:
    """Fetch every series, keep the previous data of a series that fails, write series.parquet and status.json."""
    root = Path(root)
    config = load_config(root)
    folder = root / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    store = folder / "series.parquet"
    previous = pd.read_parquet(store) if store.is_file() else pd.DataFrame(columns=["series", "date", "value"])
    series: dict[str, pd.DataFrame] = {}
    ok, failed = [], {}
    for spec in config["fred"]:
        try:
            frame = fred(spec["id"], config.get("start", "2015-01-01"))
            frame["value"] = frame["value"] * float(spec.get("scale", 1))
            series[spec["id"]] = frame
            ok.append(spec["id"])
        except Exception as exc:  # noqa: BLE001 - one series failing keeps its old data
            failed[spec["id"]] = f"{type(exc).__name__}: {exc}"[:200]
            log.warning("%s failed: %s", spec["id"], exc)
            old = previous[previous["series"] == spec["id"]][["date", "value"]]
            if not old.empty:
                series[spec["id"]] = old.reset_index(drop=True)
        if pause:
            time.sleep(pause)
    daily = config.get("tga_daily")
    if daily:
        try:
            series["TGA_DAILY"] = tga(daily.get("start", "2022-01-01"))
            ok.append("TGA_DAILY")
        except Exception as exc:  # noqa: BLE001
            failed["TGA_DAILY"] = f"{type(exc).__name__}: {exc}"[:200]
            old = previous[previous["series"] == "TGA_DAILY"][["date", "value"]]
            if not old.empty:
                series["TGA_DAILY"] = old.reset_index(drop=True)
    series.update(derive(series))
    frame = pd.concat([f.assign(series=sid) for sid, f in series.items() if not f.empty], ignore_index=True)
    frame = frame[["series", "date", "value"]].sort_values(["series", "date"]).reset_index(drop=True)
    tmp = store.with_suffix(".tmp")
    frame.to_parquet(tmp, index=False)
    tmp.replace(store)
    status = {"updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "ok": ok, "failed": failed,
              "latest": {sid: f["date"].max() for sid, f in series.items() if not f.empty}}
    (folder / "status.json").write_text(json.dumps(status, ensure_ascii=False, indent=1), encoding="utf-8")
    return UpdateResult(ok, failed, len(frame))


# -- the panel -------------------------------------------------------------------------------------------------------

def _value_before(points: pd.Series, day: pd.Timestamp) -> float | None:
    before = points[points.index <= day]
    return float(before.iloc[-1]) if len(before) else None


def tiles(frame: pd.DataFrame, config: dict[str, Any]) -> list[dict[str, Any]]:
    """The headline numbers: latest value, change over one and four weeks, and a status with its reason."""
    names = {s["id"]: s for s in config["fred"]} | DERIVED
    out = []
    for spec in config["tiles"]:
        sid = spec["id"]
        data = frame[frame["series"] == sid]
        meta = names.get(sid, {})
        tile: dict[str, Any] = {"id": sid, "name": spec.get("name") or meta.get("name", sid), "unit": meta.get("unit"),
                                "hint": spec.get("hint"), "digits": spec.get("digits", 2), "freq": meta.get("freq")}
        if data.empty:
            out.append(tile | {"value": None, "status": "missing", "reason": "还没有数据"})
            continue
        points = pd.Series(data["value"].values, index=pd.to_datetime(data["date"])).sort_index()
        last_day = points.index[-1]
        value = float(points.iloc[-1])
        shown = value
        if spec.get("avg_days"):
            shown = float(points.iloc[-int(spec["avg_days"]):].mean())
        week = _value_before(points, last_day - pd.Timedelta(days=7))
        month = _value_before(points, last_day - pd.Timedelta(days=28))
        status, reasons = "normal", []
        unit = meta.get("unit") or ""
        if "alert_below" in spec and shown < spec["alert_below"]:
            status, reasons = "alert", [f"低于 {spec['alert_below']} {unit} 警戒线"]
        elif "watch_below" in spec and shown < spec["watch_below"]:
            status, reasons = "watch", [f"低于 {spec['watch_below']} {unit} 关注线"]
        if "alert_above" in spec and shown > spec["alert_above"]:
            status, reasons = "alert", [f"高于 {spec['alert_above']} {unit} 警戒线"]
        elif "watch_above" in spec and shown > spec["watch_above"] and status == "normal":
            status, reasons = "watch", [f"高于 {spec['watch_above']} {unit} 关注线"]
        if "watch_rise_4w" in spec and month is not None and value - month > spec["watch_rise_4w"]:
            status = "watch" if status == "normal" else status
            reasons.append(f"四周增加 {value - month:.0f} {unit}，超过 {spec['watch_rise_4w']}")
        if "watch_drop_4w" in spec and month is not None and month - value > spec["watch_drop_4w"]:
            status = "watch" if status == "normal" else status
            reasons.append(f"四周减少 {month - value:.2f} {unit}，超过 {spec['watch_drop_4w']}")
        tile.update({
            "value": round(shown, 4), "latest": round(value, 4), "date": last_day.date().isoformat(),
            "averaged_days": spec.get("avg_days"),
            "change_1w": None if week is None else round(value - week, 4),
            "change_4w": None if month is None else round(value - month, 4),
            "status": status, "reason": "；".join(reasons) or "在正常范围内",
        })
        out.append(tile)
    return out


def panel(root: Path, years: int = 3) -> dict[str, Any]:
    root = Path(root)
    store = root / FOLDER / "series.parquet"
    if not store.is_file():
        raise FileNotFoundError("还没有美国流动性数据（quant-app macro us-liquidity 还没运行过）")
    config = load_config(root)
    frame = pd.read_parquet(store)
    status_path = root / FOLDER / "status.json"
    status = json.loads(status_path.read_text(encoding="utf-8")) if status_path.is_file() else {}
    since = (pd.Timestamp.today() - pd.DateOffset(years=years)).date().isoformat()
    names = {s["id"]: s for s in config["fred"]} | DERIVED
    series = {}
    for sid, group in frame[frame["date"] >= since].groupby("series"):
        meta = names.get(sid, {})
        series[sid] = {"name": meta.get("name", sid), "unit": meta.get("unit"), "freq": meta.get("freq"),
                       "points": [[d, round(float(v), 4)] for d, v in zip(group["date"], group["value"])]}
    return {"updated": status.get("updated"), "failed": status.get("failed") or {}, "tiles": tiles(frame, config),
            "series": series, "since": since}
