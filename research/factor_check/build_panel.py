"""Shared setup for the first batch (2026-12-26): the 27 factors on the production universe, monthly.

Uses the production code (research data, universe, factor processing) read-only, so the factors are exactly
the strategy's own.  Builds one panel and saves it; every experiment in the batch loads it.

    cd ~/L1/MinervaQuantSystem && PYTHONPATH=src .venv/bin/python ~/L1/research/factor_check/build_panel.py \
        data/market.duckdb ~/L1/research/factor_check/data

What is saved (one .npz, float32 unless noted):
  sessions        [T]      'YYYY-MM-DD' of every trading session in the database
  symbols         [N]      every symbol in the database
  rows            [M]      the session rows (month ends) at which factors are computed
  values          [M,N,F]  processed factor values (direction applied, higher = better), NaN outside the universe
  universe        [M,N]    bool, the strategy's 1800-name liquidity universe
  float_cap       [M,N]    float market cap at the row, yuan
  ret_next_open   [M,N]    adjusted open of the session after the row / adjusted close of the row - 1
                            (the overnight gap; NaN when there is no bar at that open)
  ret_1m_oo       [M,N]    adjusted open after the next month end / adjusted open after the row - 1
  ret_2m_oo       [M,N]    the same over two months
  ret_1m_oc       [M,N]    adjusted close of the next month end / adjusted open after the row - 1
                            (only the first month of a holding; later months are close to close)
  factors         [F]      factor ids in registry order
  families        [F]      family of each factor

The strategy rebalances at the open of the session after each month end and trades again at the next such open,
so ret_1m_oo[k] is the return of a position chosen from the factors of row k and held for one month.  Fills
assume every name in the universe can be traded at that open; the engine's limit-up / T+1 locks are not applied
here (they matter for daily trading, not for a monthly cross-section).
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

from quant_system.backtest.market_data import load_market_data
from quant_system.features.context import FactorContext
from quant_system.features.processing import ProcessingSpec
from quant_system.features.registry import all_factors, get
from quant_system.features.store import FactorCache, build_factor_panel
from quant_system.research.data import load_research_data
from quant_system.strategy.multifactor import WARMUP_ROWS
from quant_system.universe.liquidity import UniverseSpec, universe_masks

UNIVERSE = UniverseSpec(size=1800, boards=("SSE_MAIN", "SZSE_MAIN", "CHINEXT", "STAR"), min_listing_sessions=250,
                        coverage_window=60, min_coverage=0.8, min_price=2.0, turnover_window=20,
                        turnover_weight=0.5, exclude_risk_warning=True)
PROCESSING = ProcessingSpec(winsorize_k=3.0, neutralize=True, min_names=30)


def month_end_rows(sessions) -> np.ndarray:
    """Row index of the last session of each month; the very last session is not a month end."""
    rows = [i for i in range(len(sessions) - 1)
            if (sessions[i].year, sessions[i].month) != (sessions[i + 1].year, sessions[i + 1].month)]
    return np.array(rows, dtype=np.int64)


def main() -> None:
    database, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    started = time.time()
    market = load_market_data("duckdb", database)
    research = load_research_data("duckdb", database, market)
    sessions = market.sessions
    print(f"market: {market.shape[0]} sessions {sessions[0]}..{sessions[-1]}, {market.shape[1]} symbols, "
          f"{time.time() - started:.0f}s", flush=True)

    rows = month_end_rows(sessions)
    rows = rows[rows >= WARMUP_ROWS]          # the strategy needs 250 sessions of history before its first rebalance
    ctx = FactorContext(research)
    universe, diagnostics = universe_masks(ctx, rows, UNIVERSE)
    print(f"universe: {len(rows)} month ends {sessions[rows[0]]}..{sessions[rows[-1]]}, "
          f"names per month {diagnostics['universe'].min()}..{diagnostics['universe'].max()}", flush=True)

    specs = all_factors()
    cache = FactorCache(out_dir / "cache")
    panel = build_factor_panel(research, rows, [s.id for s in specs], universe, PROCESSING, cache=cache, ctx=ctx)
    values = np.stack([panel.values[s.id] for s in specs], axis=2).astype(np.float32)
    print(f"factors: {len(specs)} x {len(rows)} rows, cache hits {cache.hits}, misses {cache.misses}, "
          f"{time.time() - started:.0f}s", flush=True)

    # -- forward returns -------------------------------------------------------------------------------------
    adj_open = np.where(market.has_bar, market.open.astype(np.float64) / 100.0 * market.hfq, np.nan)
    adj_close = np.where(market.has_bar, market.close.astype(np.float64) / 100.0 * market.hfq, np.nan)

    def open_to_open(row_from: int, row_to: int) -> np.ndarray:
        if row_from + 1 >= len(sessions) or row_to + 1 >= len(sessions):
            return np.full(market.shape[1], np.nan)
        with np.errstate(invalid="ignore", divide="ignore"):
            return adj_open[row_to + 1] / adj_open[row_from + 1] - 1.0

    def open_to_close(row_from: int, row_to: int) -> np.ndarray:
        """Adjusted open of the session after row_from -> adjusted close of row_to (what the engine's open-price
        execution really earns in month k: the month-end mark is the close, not the next open)."""
        if row_from + 1 >= len(sessions) or row_to >= len(sessions):
            return np.full(market.shape[1], np.nan)
        with np.errstate(invalid="ignore", divide="ignore"):
            return adj_close[row_to] / adj_open[row_from + 1] - 1.0

    m, n = len(rows), market.shape[1]
    ret_next_open = np.full((m, n), np.nan, dtype=np.float32)   # close of row -> open after row (the gap)
    ret_1m_oc = np.full((m, n), np.nan, dtype=np.float32)       # open after row -> close of next month end
    ret_1m_oo = np.full((m, n), np.nan, dtype=np.float32)       # open after row -> open after next month end
    ret_2m_oo = np.full((m, n), np.nan, dtype=np.float32)       # open after row -> open after two month ends
    for k in range(m):
        r = int(rows[k])
        if r + 1 < len(sessions):
            with np.errstate(invalid="ignore", divide="ignore"):
                ret_next_open[k] = adj_open[r + 1] / adj_close[r] - 1.0
        if k + 1 < m:
            ret_1m_oc[k] = open_to_close(r, int(rows[k + 1]))
            ret_1m_oo[k] = open_to_open(r, int(rows[k + 1]))
        if k + 2 < m:
            ret_2m_oo[k] = open_to_open(r, int(rows[k + 2]))
    float_cap = ctx.float_mcap()[rows].astype(np.float32)

    np.savez_compressed(
        out_dir / "panel.npz", sessions=np.array([f"{s:%Y-%m-%d}" for s in sessions]), symbols=np.array([str(s) for s in market.symbols]),
        rows=rows, values=values, universe=universe, float_cap=float_cap,
        ret_next_open=ret_next_open, ret_1m_oc=ret_1m_oc, ret_1m_oo=ret_1m_oo, ret_2m_oo=ret_2m_oo,
        factors=np.array([s.id for s in specs]), families=np.array([s.family for s in specs]))
    meta = {"database": str(database), "sessions": len(sessions), "first_session": f"{sessions[0]}",
            "last_session": f"{sessions[-1]}", "symbols": n, "month_ends": m,
            "first_month_end": f"{sessions[rows[0]]}", "last_month_end": f"{sessions[rows[-1]]}",
            "factors": [s.id for s in specs], "universe": UNIVERSE.to_payload(),
            "processing": {"winsorize_k": PROCESSING.winsorize_k, "neutralize": PROCESSING.neutralize,
                           "min_names": PROCESSING.min_names},
            "seconds": round(time.time() - started)}
    (out_dir / "panel.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"saved {out_dir / 'panel.npz'}: {m} months x {n} symbols x {len(specs)} factors, "
          f"{time.time() - started:.0f}s", flush=True)


if __name__ == "__main__":
    main()
