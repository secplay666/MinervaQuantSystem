"""美国流动性面板 (macro/us_liquidity.py, app/api/macro.py): parsing FRED and the Treasury statement, the derived
series, keeping old data when a source fails, the tiles' thresholds and the endpoint."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pandas as pd
import pytest

from quant_system.macro import us_liquidity as ul

ROOT = Path(__file__).resolve().parents[1]


class Response:
    def __init__(self, text: str = "", body: dict | None = None, status: int = 200):
        self.text, self._body, self.status_code = text, body, status

    def json(self) -> dict:
        return self._body or {}

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def test_fred_csv_parses_and_drops_missing_days() -> None:
    seen = {}

    def get(url, params, headers, timeout):
        seen.update(params)
        return Response("observation_date,SOFR\n2026-11-24,3.92\n2026-11-25,.\n2026-11-26,3.95\n")

    frame = ul.fetch_fred("SOFR", "2026-01-01", get=get)
    assert seen == {"id": "SOFR", "cosd": "2026-01-01"}
    assert frame.to_dict("records") == [{"date": "2026-11-24", "value": 3.92}, {"date": "2026-11-26", "value": 3.95}]


def test_the_daily_tga_reads_both_statement_formats_year_by_year() -> None:
    calls = []

    def get(url, params, headers, timeout):
        calls.append(params["filter"])
        if "2022" in params["filter"]:
            data = [{"record_date": "2022-01-03", "account_type": "Treasury General Account (TGA)",
                     "open_today_bal": "406108", "close_today_bal": "366304"},
                    {"record_date": "2022-01-03", "account_type": "Supplementary Financing Program Account",
                     "open_today_bal": "0", "close_today_bal": "0"}]
        else:
            data = [{"record_date": "2026-11-25", "account_type": "Treasury General Account (TGA) Opening Balance",
                     "open_today_bal": "958390", "close_today_bal": "null"},
                    {"record_date": "2026-11-25", "account_type": "Treasury General Account (TGA) Closing Balance",
                     "open_today_bal": "923563", "close_today_bal": "null"}]
        return Response(body={"data": data, "meta": {"total-pages": 1}})

    frame = ul.fetch_tga_daily("2022-01-01", get=get)
    by_date = dict(zip(frame["date"], frame["value"]))
    assert by_date["2022-01-03"] == pytest.approx(366.304) and by_date["2026-11-25"] == pytest.approx(923.563)
    assert calls[0] == "record_date:gte:2022-01-01,record_date:lte:2022-12-31" and len(calls) >= 5


def test_net_liquidity_and_the_sofr_spread() -> None:
    series = {
        "WALCL": pd.DataFrame({"date": ["2026-11-18", "2026-11-25"], "value": [6.74, 6.73]}),
        "WTREGEN": pd.DataFrame({"date": ["2026-11-18", "2026-11-25"], "value": [0.88, 0.90]}),
        "RRPONTSYD": pd.DataFrame({"date": ["2026-11-17", "2026-11-24", "2026-11-26"], "value": [10.0, 2.0, 0.5]}),
        "SOFR": pd.DataFrame({"date": ["2026-11-24", "2026-11-25"], "value": [3.93, 3.95]}),
        "IORB": pd.DataFrame({"date": ["2026-11-24", "2026-11-25", "2026-11-26"], "value": [3.90, 3.90, 3.90]}),
    }
    out = ul.derive(series)
    net = dict(zip(out["NET_LIQUIDITY"]["date"], out["NET_LIQUIDITY"]["value"]))
    assert net["2026-11-18"] == pytest.approx(6.74 - 0.88 - 0.010)   # the reverse repo of the last day before
    assert net["2026-11-25"] == pytest.approx(6.73 - 0.90 - 0.002)
    assert out["SOFR_IORB"]["value"].tolist() == [3.0, 5.0]


def _root(tmp_path: Path) -> Path:
    root = tmp_path / "root"
    (root / "configs" / "macro").mkdir(parents=True)
    shutil.copy(ROOT / "configs" / "macro" / "us_liquidity.json", root / "configs" / "macro" / "us_liquidity.json")
    return root


def _fred(values: dict[str, float], fail: set[str] = frozenset()):
    def fred(series_id, start):
        if series_id in fail:
            raise RuntimeError("HTTP 503")
        days = pd.date_range("2026-10-01", "2026-11-25", freq="7D").date.astype(str)
        base = values.get(series_id, 1.0)
        return pd.DataFrame({"date": days, "value": [base] * len(days)})
    return fred


def test_update_scales_derives_and_keeps_old_data_when_a_series_fails(tmp_path: Path) -> None:
    root = _root(tmp_path)
    values = {"WALCL": 6_730_000, "WRESBAL": 2_960_000, "WTREGEN": 900_000, "RRPONTSYD": 0.4, "SOFR": 3.95, "IORB": 3.9}
    tga = lambda start: pd.DataFrame({"date": ["2026-11-24", "2026-11-25"], "value": [958.4, 923.6]})  # noqa: E731
    first = ul.update(root, fred=_fred(values), tga=tga, pause=0)
    assert first.failed == {} and "TGA_DAILY" in first.ok
    frame = pd.read_parquet(root / ul.FOLDER / "series.parquet")
    assert frame[frame["series"] == "WRESBAL"]["value"].iloc[-1] == pytest.approx(2.96)   # millions -> trillions
    assert frame[frame["series"] == "SOFR_IORB"]["value"].iloc[-1] == pytest.approx(5.0)
    second = ul.update(root, fred=_fred(values, fail={"WRESBAL"}), tga=lambda s: (_ for _ in ()).throw(RuntimeError("x")),
                       pause=0)
    assert set(second.failed) == {"WRESBAL", "TGA_DAILY"}
    frame = pd.read_parquet(root / ul.FOLDER / "series.parquet")
    assert not frame[frame["series"] == "WRESBAL"].empty and not frame[frame["series"] == "TGA_DAILY"].empty
    status = json.loads((root / ul.FOLDER / "status.json").read_text(encoding="utf-8"))
    assert set(status["failed"]) == {"WRESBAL", "TGA_DAILY"} and status["latest"]["WRESBAL"] == "2026-11-19"


def _frame(rows: dict[str, list[tuple[str, float]]]) -> pd.DataFrame:
    return pd.DataFrame([{"series": s, "date": d, "value": v} for s, pts in rows.items() for d, v in pts])


def test_tiles_apply_the_thresholds() -> None:
    config = json.loads((ROOT / "configs" / "macro" / "us_liquidity.json").read_text(encoding="utf-8"))
    frame = _frame({
        "WRESBAL": [("2026-10-28", 3.10), ("2026-11-18", 2.98), ("2026-11-25", 2.96)],
        "TGA_DAILY": [("2026-10-28", 700.0), ("2026-11-25", 923.6)],
        "RRPONTSYD": [("2026-11-25", 0.4)],
        "SOFR_IORB": [(f"2026-11-{d:02d}", v) for d, v in ((19, 0.0), (20, 1.0), (21, 2.0), (24, 30.0), (25, 30.0))],
        "STLFSI4": [("2026-11-20", 1.3)],
        "T10Y2Y": [("2026-11-27", 0.25)],
    })
    tiles = {t["id"]: t for t in ul.tiles(frame, config)}
    assert tiles["WRESBAL"]["status"] == "watch" and tiles["WRESBAL"]["change_4w"] == pytest.approx(-0.14)
    assert tiles["TGA_DAILY"]["status"] == "watch" and "四周增加" in tiles["TGA_DAILY"]["reason"]
    assert tiles["RRPONTSYD"]["status"] == "watch"
    assert tiles["SOFR_IORB"]["value"] == pytest.approx(12.6) and tiles["SOFR_IORB"]["status"] == "alert"
    assert tiles["STLFSI4"]["status"] == "alert" and tiles["T10Y2Y"]["status"] == "normal"
    assert tiles["BAMLH0A0HYM2"]["status"] == "missing"


def test_the_endpoint(tmp_path: Path) -> None:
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
    assert client.get("/api/v1/macro/us-liquidity").status_code == 401
    missing = client.get("/api/v1/macro/us-liquidity", headers=alice)
    assert missing.status_code == 404 and missing.json()["detail"]["code"] == "no_liquidity_data"
    (root / "configs" / "macro").mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "configs" / "macro" / "us_liquidity.json", root / "configs" / "macro" / "us_liquidity.json")
    today = pd.Timestamp.today().normalize()
    ul.update(root, fred=lambda sid, start: pd.DataFrame({"date": [(today - pd.Timedelta(days=k)).date().isoformat()
                                                                    for k in (14, 7, 0)], "value": [1.0, 2.0, 3.0]}),
              tga=lambda start: pd.DataFrame({"date": [today.date().isoformat()], "value": [900.0]}), pause=0)
    body = client.get("/api/v1/macro/us-liquidity", params={"years": 1}, headers=alice).json()
    assert len(body["tiles"]) == 10 and body["series"]["SOFR"]["points"][-1][1] == 3.0
    assert client.get("/api/v1/macro/us-liquidity", params={"years": 30}, headers=alice).status_code == 422
