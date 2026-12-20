"""How dense are the between-quarter 股东户数 counts in our Eastmoney data?"""
import duckdb

con = duckdb.connect()
con.execute("""create view s as
select *, (month(end_date) in (3,6,9,12) and day(end_date)=day(last_day(end_date))) as qe
from read_parquet('data/canonical/shareholder_counts/data.parquet')""")


def q(title, sql):
    print("\n##", title)
    print(con.execute(sql).fetchdf().to_string())


q("by year", """
select year(end_date) y, count(*) n, sum(qe::int) qe_rows, sum((not qe)::int) mid_rows,
       count(distinct case when not qe then symbol end) mid_syms, count(distinct symbol) syms
from s where end_date >= DATE '2012-01-01' group by 1 order by 1""")

for year in (2024, 2025):
    q(f"{year}: between-quarter counts per stock", f"""
    with c as (select symbol, sum((not qe)::int) mid from s
               where year(end_date) = {year} group by 1)
    select case when mid=0 then 'a 0' when mid<=2 then 'b 1-2' when mid<=6 then 'c 3-6'
                when mid<=12 then 'd 7-12' when mid<=24 then 'e 13-24' else 'f 25+' end b,
           count(*) syms from c group by 1 order by 1""")

q("2025 between-quarter: day of month", """
select day(end_date) d, count(*) n from s where year(end_date)=2025 and not qe
group by 1 order by n desc limit 10""")

q("2025 lag end_date -> notice_date (days)", """
select qe, count(*) n, median(date_diff('day', end_date, notice_date)) lag_med,
       quantile_cont(date_diff('day', end_date, notice_date), 0.9) lag_p90
from s where year(end_date)=2025 group by 1""")

q("2025 gap between consecutive count dates, stocks with >=12 mid counts", """
with m as (select symbol from s where year(end_date)=2025 and not qe group by 1 having count(*)>=12),
g as (select symbol, end_date, date_diff('day', lag(end_date) over (partition by symbol order by end_date), end_date) gap
      from s where year(end_date)=2025 and symbol in (select symbol from m))
select count(distinct symbol) syms, median(gap) gap_med, quantile_cont(gap,0.9) gap_p90 from g where gap is not null""")

q("2025 approximate flag", """
select qe, approximate, count(*) n from s where year(end_date)=2025 group by 1,2 order by 1,2""")

q("intraday_trades coverage", """
select count(*) n, count(distinct symbol) syms, min(trade_date) mn, max(trade_date) mx
from read_parquet('data/canonical/intraday_trades/**/*.parquet', union_by_name=true)""")
