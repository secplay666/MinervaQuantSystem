import duckdb
con = duckdb.connect("data/market.duckdb", read_only=True)
con.execute("""create temp table m as
select symbol, trade_date, hfq_close c, hfq_low l, hfq_high h,
  avg(hfq_close) over (partition by symbol order by trade_date rows between 4 preceding and current row) ma5,
  avg(hfq_close) over (partition by symbol order by trade_date rows between 14 preceding and current row) ma15,
  min(hfq_low) over (partition by symbol order by trade_date rows between 250 preceding and current row) mn,
  max(hfq_high) over (partition by symbol order by trade_date rows between 250 preceding and current row) mx,
  min(hfq_low) over (partition by symbol order by trade_date rows between 120 preceding and current row) mn120,
  max(hfq_high) over (partition by symbol order by trade_date rows between 120 preceding and current row) mx120
from daily_bars_adjusted where trade_date >= DATE '2012-01-01'""")
for ma5, ma15, lo, hi in ((27.08, 25.22, 10.82, 31.42), (16.32, 16.47, 10.86, 22.28)):
    r1, r2, r3 = ma5 / ma15, lo / ma5, hi / ma5
    for a, b in (("mn", "mx"), ("mn120", "mx120")):
        q = f"""select symbol, trade_date, ma5/ma15 r1, {a}/ma5 r2, {b}/ma5 r3 from m
        where abs(ma5/ma15 - {r1}) < 0.0006 and abs({a}/ma5 - {r2}) < 0.003 and abs({b}/ma5 - {r3}) < 0.004"""
        print(ma5, ma15, lo, hi, a, b); print(con.execute(q).fetchdf().to_string())
