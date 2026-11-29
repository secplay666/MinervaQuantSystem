"""Probe the AKShare macro release tables (Jin10-based: 今值 / 预测值 / 前值) used by the event study."""
import time

import akshare as ak

FUNCS = ["macro_usa_cpi_monthly", "macro_usa_core_cpi_monthly", "macro_usa_cpi_yoy", "macro_usa_non_farm",
         "macro_usa_unemployment_rate", "macro_bank_usa_interest_rate", "macro_usa_ism_pmi",
         "macro_china_cpi_yearly", "macro_china_ppi_yearly", "macro_china_pmi_yearly", "macro_china_cx_pmi_yearly",
         "macro_china_cx_services_pmi_yearly", "macro_china_non_man_pmi", "macro_china_gdp_yearly",
         "macro_china_exports_yoy", "macro_euro_cpi_yoy", "macro_bank_euro_interest_rate"]
for name in FUNCS:
    fn = getattr(ak, name, None)
    if fn is None:
        print(f"{name}: missing")
        continue
    try:
        df = fn()
        cols = list(df.columns)
        date_col = next((c for c in cols if "日期" in c or c == "date"), cols[0])
        valid = df.dropna(subset=[c for c in cols if "今值" in c][:1]) if any("今值" in c for c in cols) else df
        print(f"{name}: rows {len(df)} cols {cols} first {df[date_col].min()} last {df[date_col].max()} "
              f"last-with-actual {valid[date_col].max() if len(valid) else None}")
    except Exception as e:  # noqa: BLE001
        print(f"{name}: error {type(e).__name__}: {str(e)[:120]}")
    time.sleep(1)
