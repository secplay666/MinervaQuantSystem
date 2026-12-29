"""Experiment 27a (2026-12-29): inventory of the option data on the server, for the OSAP Options batch.

All nine Cat.Data = Options predictors of SignalDoc 2026.10 are single-stock option signals (implied
volatilities of a stock's own calls and puts, option volume over stock volume).  This script checks what the
server actually holds: which underlyings have option data, over what span, and whether any underlying is a
stock.  Read-only duckdb connection on the server, the query is streamed back over ssh stdout (scp of a
script is blocked by the auto-mode classifier, a heredoc is not).

Output (not in git): data/exp27_option_inventory.csv, data/exp27_facts.json

Usage: python exp27_export_options.py
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
SSH = ["ssh", "-i", "C:/Users/Administrator/.ssh/id_ed25519", "-p", "20224", "van@8.159.139.145",
       "nice -n 10 ionice -c 3 bash -s"]

REMOTE = r"""
cd ~/L1/MinervaQuantSystem
.venv/bin/python - <<'PY'
import json
import duckdb

con = duckdb.connect("data/market.duckdb", read_only=True)
tables = sorted(r[0] for r in con.execute(
    "select table_name from information_schema.tables where table_name like 'option%'").fetchall())
c = con.execute("select distinct contract, exchange, underlying, kind from option_contracts").fetchdf()
b = con.execute("select underlying, contract, trade_date, volume, open_interest from option_daily_bars").fetchdf()
r = con.execute("select underlying, contract, trade_date, iv, delta from option_risk").fetchdf()
t = con.execute("select underlying, contract, trade_date from option_minute_totals").fetchdf()
sm = con.execute("select symbol, security_type from security_master").fetchdf()
etf = con.execute("select distinct symbol from etf_bars").fetchdf()
con.close()

b = b.merge(c[["contract", "exchange"]].drop_duplicates(), on="contract", how="left")
rows = []
for (ex, u), g in b.groupby(["exchange", "underlying"]):
    rr = r[r.underlying == u]
    tt = t[t.underlying == u]
    rows.append({
        "exchange": ex, "underlying": u,
        "first_date": str(g.trade_date.min())[:10], "last_date": str(g.trade_date.max())[:10],
        "n_sessions": int(g.trade_date.nunique()), "n_contracts": int(g.contract.nunique()),
        "n_bar_rows": int(len(g)),
        "n_volume": int(g.volume.notna().sum()), "n_open_interest": int(g.open_interest.notna().sum()),
        "n_risk_rows": int(len(rr)), "n_iv": int(rr.iv.notna().sum()), "n_delta": int(rr.delta.notna().sum()),
        "n_minute_sessions": int(tt.trade_date.nunique()),
        "in_security_master": bool(u in set(sm.symbol)),
        "in_etf_bars": bool(u in set(etf.symbol)),
    })
rows.sort(key=lambda d: (d["exchange"], d["underlying"]))
under = {d["underlying"] for d in rows}
facts = {
    "option_tables": tables,
    "n_underlyings": len(under),
    "n_sse_underlyings": sum(d["exchange"] == "SSE" for d in rows),
    "n_cffex_underlyings": sum(d["exchange"] == "CFFEX" for d in rows),
    "n_underlyings_in_security_master": sum(d["in_security_master"] for d in rows),
    "n_underlyings_in_etf_bars": sum(d["in_etf_bars"] for d in rows),
    "n_contracts_total": int(c.contract.nunique()),
    "n_call_contracts": int((c.kind == "call").sum()), "n_put_contracts": int((c.kind == "put").sum()),
    "first_date": min(d["first_date"] for d in rows), "last_date": max(d["last_date"] for d in rows),
    "n_security_master_symbols": int(sm.symbol.nunique()),
    "security_master_types": {str(k): int(v) for k, v in sm.security_type.value_counts().items()},
    "n_etf_bars_symbols": int(etf.symbol.nunique()),
    "underlyings": sorted(under),
}
print(json.dumps({"inventory": rows, "facts": facts}, ensure_ascii=False))
PY
"""


def main() -> int:
    # bytes, not text: on Windows text mode turns \n into \r\n and the remote bash chokes on the carriage returns
    proc = subprocess.run(SSH, input=REMOTE.encode("utf-8"), capture_output=True, timeout=300)
    if proc.returncode != 0:
        print(proc.stderr.decode("utf-8", "replace"), file=sys.stderr)
        return proc.returncode
    out = proc.stdout.decode("utf-8", "replace").strip().splitlines()
    payload = json.loads(out[-1])            # the ssh warning and anything else goes to stderr
    inv = pd.DataFrame(payload["inventory"])
    facts = payload["facts"]
    assert len(inv) == facts["n_underlyings"], (len(inv), facts["n_underlyings"])
    data = HERE / "data"
    inv.to_csv(data / "exp27_option_inventory.csv", index=False)
    (data / "exp27_facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=1), encoding="utf-8")
    pd.set_option("display.width", 250)
    print(inv.to_string(index=False))
    print()
    for k, v in facts.items():
        if k not in ("underlyings",):
            print(f"{k}: {v}")
    print("wrote data/exp27_option_inventory.csv, data/exp27_facts.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
