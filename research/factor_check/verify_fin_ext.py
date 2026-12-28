"""Verify the extended statement exports: coverage, duplicates, cross-check vs server data (2016+)."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
D4 = HERE / "data4"
PANEL_SYMBOLS = set(pd.read_csv(HERE / "data4" / "instruments.csv", dtype={"symbol": str})["symbol"])

for st in ("balance", "income", "cashflow"):
    df = pd.read_csv(D4 / f"fin_{st}_ext_q.csv", dtype={"symbol": str})
    print(f"\n=== {st}: {len(df)} rows, {df['symbol'].nunique()} symbols, "
          f"{df['report_date'].min()} .. {df['report_date'].max()}")
    print("  dup key:", int(df.duplicated(["symbol", "report_date", "company_type"]).sum()),
          "| company_type:", df["company_type"].value_counts().to_dict())
    print("  symbols not in instruments:", len(set(df["symbol"]) - PANEL_SYMBOLS))
    df["year"] = df["report_date"].str[:4].astype(int)
    per_year = df.groupby("year")["symbol"].nunique()
    print("  symbols/year:", {int(k): int(v) for k, v in per_year.items()})
    new_cols = [c for c in df.columns if c not in
                ("symbol", "report_date", "report_type", "company_type", "notice_date", "update_date", "year")]
    cov = df.groupby("year")[new_cols].apply(lambda g: g.notna().mean().round(2))
    print("  non-null rate by year (new cols):")
    print(cov.to_string())

# cross-check canonical fields against server export (2016+)
pairs = {"balance": ["total_assets", "total_liabilities", "total_equity", "parent_equity", "cash",
                     "accounts_receivable", "inventory", "goodwill", "current_assets", "current_liabilities",
                     "short_loans", "long_loans", "bonds_payable", "share_capital"],
         "income": ["revenue", "income_tax", "basic_eps", "net_profit"],
         "cashflow": ["operating_cash_flow", "investing_cash_flow", "financing_cash_flow", "capex",
                      "depreciation", "amortization"]}
for st, cols in pairs.items():
    ext = pd.read_csv(D4 / f"fin_{st}_ext_q.csv", dtype={"symbol": str})
    srv = pd.read_csv(D4 / f"fin_{st}_q.csv", dtype={"symbol": str})
    if "company_type" not in srv.columns:
        srv["company_type"] = "G"
    srv = srv.sort_values("version").drop_duplicates(["symbol", "report_date", "company_type"], keep="last")
    m = ext.merge(srv, on=["symbol", "report_date", "company_type"], suffixes=("_ext", "_srv"))
    print(f"\n{st} cross-check: ext 2016+ rows {len(ext[ext.report_date >= '2016-01-01'])}, "
          f"server rows {len(srv)}, matched {len(m)}")
    for c in cols:
        if f"{c}_ext" not in m.columns or f"{c}_srv" not in m.columns:
            continue
        a, b = m[f"{c}_ext"], m[f"{c}_srv"]
        both = a.notna() & b.notna()
        rel = (a[both] - b[both]).abs() / b[both].abs().clip(lower=1)
        print(f"  {c}: both {int(both.sum())}, |diff|<=1e-6 {int((rel <= 1e-6).sum())}, "
              f"max rel {rel.max():.2e}, only_ext {int((a.notna() & b.isna()).sum())}, "
              f"only_srv {int((a.isna() & b.notna()).sum())}")
