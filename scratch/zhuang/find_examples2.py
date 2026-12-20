import duckdb
con = duckdb.connect("data/market.duckdb", read_only=True)
con.execute("""create temp table m as
select symbol, trade_date, qfq_close, qfq_low, qfq_high,
  avg(qfq_close) over (partition by symbol order by trade_date rows between 4 preceding and current row) ma5,
  avg(qfq_close) over (partition by symbol order by trade_date rows between 14 preceding and current row) ma15
from daily_bars_adjusted where trade_date >= DATE '2010-01-01'""")
for ma5, ma15, lo, hi in ((27.08, 25.22, 10.82, 31.42), (16.32, 16.47, 10.86, 22.28)):
    q = f"""
    with e as (select symbol, trade_date end_date from m where abs(ma5 - {ma5}) < 0.006 and abs(ma15 - {ma15}) < 0.006)
    select e.symbol, e.end_date,
      (select min(qfq_low) from m where m.symbol = e.symbol and m.trade_date between e.end_date - INTERVAL 300 DAY and e.end_date) mn,
      (select max(qfq_high) from m where m.symbol = e.symbol and m.trade_date between e.end_date - INTERVAL 300 DAY and e.end_date) mx
    from e"""
    r = con.execute(q).fetchdf()
    r = r[(r["mn"] - lo).abs().lt(0.03) & (r["mx"] - hi).abs().lt(0.03)]
    print(ma5, ma15, lo, hi); print(r.to_string())
