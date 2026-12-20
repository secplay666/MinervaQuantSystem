import duckdb
con = duckdb.connect("data/market.duckdb", read_only=True)
for lo, hi in ((10.82, 31.42), (10.86, 22.28)):
    q = f"""
    with b as (select symbol, trade_date, qfq_low, qfq_high from daily_bars_adjusted where trade_date >= DATE '2024-06-01'),
    lows as (select symbol, trade_date lo_date from b where abs(qfq_low - {lo}) < 0.015),
    highs as (select symbol, trade_date hi_date from b where abs(qfq_high - {hi}) < 0.015)
    select l.symbol, l.lo_date, h.hi_date, date_diff('day', l.lo_date, h.hi_date) as gap_days
    from lows l join highs h on l.symbol = h.symbol
    where abs(date_diff('day', l.lo_date, h.hi_date)) <= 200 order by gap_days"""
    print(lo, hi); print(con.execute(q).fetchdf().to_string())
