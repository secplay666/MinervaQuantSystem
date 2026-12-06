"""海外市场日线 (macro/global_markets.py): parsing Sina's forex bars, cleaning bars, merging into the store without
losing history, keeping a failed series, the status, and the config."""

from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from quant_system.macro import global_markets as gm

ROOT = Path(__file__).resolve().parents[1]


class Response:
    def __init__(self, text: str, status: int = 200):
        self.text, self.status_code = text, status

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def test_the_dollar_index_parses_from_sina_forex() -> None:
    seen = {}

    def get(url, params, headers, timeout):
        seen.update(url=url, params=params)
        return Response("/*<script>location.href='//sina.com';</script>*/\nvar _DINIW=(\"2026-12-03,105.0510,104.6670,"
                        "105.3072,104.9478,|2026-12-04,104.9478,104.5000,105.1000,105.0200,|\")")

    bars = gm.fetch_sina_forex("DINIW", get=get)
    assert "DINIW" in seen["url"] and seen["params"] == {"symbol": "DINIW"}
    assert bars[["date", "open", "low", "high", "close"]].to_dict("records") == [
        {"date": "2026-12-03", "open": 105.051, "low": 104.667, "high": 105.3072, "close": 104.9478},
        {"date": "2026-12-04", "open": 104.9478, "low": 104.5, "high": 105.1, "close": 105.02}]
    assert bars["volume"].isna().all()
    # high and low swapped: the field order is not what we think, so it is refused
    with pytest.raises(ValueError, match="not date, open, low, high, close"):
        gm.fetch_sina_forex("DINIW", get=lambda *a, **k: Response('var _DINIW=("2026-12-03,105.0,105.3,104.6,104.9,")'))
    with pytest.raises(ValueError, match="unexpected response"):
        gm.fetch_sina_forex("DINIW", get=lambda *a, **k: Response("<html>busy</html>"))


def test_bars_are_cleaned_but_a_negative_oil_price_is_kept() -> None:
    raw = pd.DataFrame({"date": pd.to_datetime(["2020-04-21", "2020-04-20", "2020-04-17", "2020-04-17", "2020-04-16"]),
                        "open": [10.0, 17.7, 19.9, 19.9, 20.0], "high": [13.9, 17.9, 20.2, 20.2, 20.1],
                        "low": [-16.7, -40.3, 17.3, 17.3, 19.2], "close": [10.0, -37.63, 18.27, 18.27, 0.0],
                        "volume": [0, 0, 0, 0, 0]})
    bars = gm.bars_of(raw)
    assert bars["date"].tolist() == ["2020-04-17", "2020-04-20", "2020-04-21"]     # sorted, no repeat, no zero
    assert bars["close"].tolist() == [18.27, -37.63, 10.0] and bars["volume"].isna().all()


def _root(tmp_path: Path) -> Path:
    root = tmp_path / "root"
    (root / "configs" / "macro").mkdir(parents=True)
    shutil.copy(ROOT / gm.CONFIG, root / gm.CONFIG)
    return root


def _bars(days: list[str], start: float) -> pd.DataFrame:
    close = [start + k for k in range(len(days))]
    return gm.bars_of(pd.DataFrame({"date": days, "open": close, "high": close, "low": close, "close": close,
                                    "volume": [1000.0] * len(days)}))


def test_update_merges_keeps_failed_series_and_never_shrinks(tmp_path: Path) -> None:
    root = _root(tmp_path)
    ids = [s["id"] for s in gm.load_config(root)["series"]]
    first = {"sina_us_index": lambda s: _bars(["2026-12-02", "2026-12-03"], 100),
             "sina_futures": lambda s: _bars(["2026-12-02", "2026-12-03"], 50),
             "sina_forex": lambda s: _bars(["2026-12-02", "2026-12-03"], 105)}
    result = gm.update(root, fetchers=first, pause=0, today=date(2026, 12, 4))
    assert result.ok == ids and not result.failed and result.rows == 2 * len(ids) and not result.stale

    def broken(symbol: str) -> pd.DataFrame:
        raise ConnectionError("refused")

    # the next morning: the indices bring a new day but only that day; the forex source is down
    second = {"sina_us_index": lambda s: _bars(["2026-12-03", "2026-12-04"], 200),
              "sina_futures": lambda s: _bars(["2026-12-04"], 60), "sina_forex": broken}
    result = gm.update(root, fetchers=second, pause=0, today=date(2026, 12, 10))
    assert result.failed == {"DXY": "ConnectionError: refused"} and "DXY" not in result.ok
    frame = gm.load_bars(root)
    spx = frame[frame["series"] == "SPX"].set_index("date")["close"].to_dict()
    assert spx == {"2026-12-02": 100.0, "2026-12-03": 200.0, "2026-12-04": 201.0}     # kept, overwritten, added
    assert frame[frame["series"] == "GOLD"]["date"].tolist() == ["2026-12-02", "2026-12-03", "2026-12-04"]
    assert frame[frame["series"] == "DXY"]["close"].tolist() == [105.0, 106.0]        # the old bars stay
    status = json.loads((root / gm.FOLDER / "status.json").read_text(encoding="utf-8"))
    assert status["series"]["SPX"]["last"] == "2026-12-04" and status["series"]["SPX"]["change"] == 0.005
    assert status["series"]["SPX"]["jumps"] == ["2026-12-03"]                         # +100% from 100 to 200
    assert status["series"]["DXY"]["stale"] is True and result.stale == ["DXY"]       # 7 days old, the rest 6
    assert gm.load_bars(root, ["WTI"])["series"].unique().tolist() == ["WTI"]


def test_the_config_names_known_sources() -> None:
    config = json.loads((ROOT / gm.CONFIG).read_text(encoding="utf-8"))
    ids = [s["id"] for s in config["series"]]
    assert len(ids) == len(set(ids)) and {"SPX", "IXIC", "DJI", "GOLD", "WTI", "DXY"} <= set(ids)
    assert {s["source"] for s in config["series"]} <= set(gm.FETCHERS)
