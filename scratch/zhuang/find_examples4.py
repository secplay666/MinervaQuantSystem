import duckdb, pandas as pd
con = duckdb.connect("data/market.duckdb", read_only=True)
cands = [("300084","2026-06-24"),("600155","2017-06-08"),("300428","2024-06-14"),("000858","2015-12-14"),("000045","2025-02-28"),
 ("002025","2022-03-31"),("000920","2019-06-20"),("002057","2017-02-03"),("688255","2026-01-26"),("688022","2021-07-07"),
 ("300323","2025-11-12"),("920725","2026-01-08"),("600560","2024-01-09"),("000797","2016-12-07"),("002757","2020-04-13"),
 ("000979","2013-11-28"),("605167","2026-08-21"),("600628","2014-06-18"),("600846","2016-09-02"),("300223","2018-05-24"),
 ("300468","2019-06-14"),("600777","2016-05-04"),("002722","2016-08-11"),("603456","2016-01-22")]
for s, d in cands:
    b = con.execute(f"""select trade_date, hfq_close c, hfq_low l, hfq_high h from daily_bars_adjusted
      where symbol='{s}' and trade_date <= DATE '{d}' order by trade_date desc limit 251""").fetchdf().iloc[::-1].reset_index(drop=True)
    i_lo, i_hi = b["l"].idxmin(), b["h"].idxmax()
    n = len(b) - 1
    print(s, d, "max at", n - i_hi, "sessions back, min at", n - i_lo, "back; hi before lo by", i_lo - i_hi)
print("\n002907 华森制药 2022-08..2022-12 (qfq-like scale via hfq ratio):")
b = con.execute("""select trade_date, close, pct_change, volume_shares, turnover_rate_pct, qfq_close, qfq_low, qfq_high
  from daily_bars_adjusted where symbol='002907' and trade_date between DATE '2022-09-15' and DATE '2022-12-20' order by trade_date""").fetchdf()
print(b.round(2).to_string(index=False))
