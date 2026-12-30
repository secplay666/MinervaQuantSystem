"""Experiment 29g (2026-12-30): what is still untested in SignalDoc 2026.10, reconciled item by item with the
tables of docs/research/factor-check-data-supplement-2026-12.md, plus how deep the local statement history is
for the production pool (so that "can be built" is not confused with "has enough history to be evaluated").

Writes data/exp29_inventory.json, which exp29_report.py reads. The only hand-written lists here are which
untested signal is the OSAP original of one of our 27 factors (OWN_FACTOR), which is a variant of something
already tested or of one of our factors (VARIANT_OF), which input decides when each signal can start
(SAMPLE_KEY) and which industries stand in for the "sin" industries; everything else is parsed from the
supplement or computed from the vendor files.

Usage: python exp29_inventory.py
"""
from __future__ import annotations

import glob
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
D = HERE / "data"
SUPPLEMENT = ROOT / "docs" / "research" / "factor-check-data-supplement-2026-12.md"
MIN_POOL = 200            # same threshold as the backtests (exp29_osap_misc.MIN_POOL)
PROBE_YEARS = (2012, 2016, 2020, 2024)

# (file, column, annual?, consecutive periods needed, when is a row usable?)
#   notice        the vendor notice date as given
#   notice<=120d  notice date as given, but rows whose notice date is more than 120 days after the period end are
#                 dropped; for quarterly series only the non-December rows are dropped that way, because the
#                 December row is the annual report (its notice date is the statutory ~4 month lag) and dropping
#                 it would break every chain at the year boundary
#   calendar      annual rows only: fiscal year y is usable from the June month end of y+1 (two months after the
#                 April 30 deadline), the rule exp29 uses for Herf, because the vendor notice dates of the
#                 extended files are about a year late for most FY2005-FY2009 rows. Implemented with June 15, so
#                 that the June month end (whose last session can be before the 30th) is the first usable month
# The income and cash-flow files carry notice dates that are more than 120 days after the period end for most
# pre-2010 non-December rows, the balance sheet does not, so quarterly income / cash-flow series start in 2010.
DEPTH = [
    ("fin_income_ext_q.csv", "revenue", True, (1, 2, 3, 6), "calendar"),
    ("fin_income_ext_q.csv", "net_profit", True, (1, 6), "calendar"),
    ("fin_income_ext_q.csv", "sale_expense", True, (2, 3), "calendar"),
    ("fin_income_ext_q.csv", "research_expense", True, (1, 2, 5), "calendar"),
    ("fin_balance_ext_q.csv", "parent_equity", True, (1, 2, 6), "calendar"),
    ("fin_balance_ext_q.csv", "total_assets", True, (1, 2), "calendar"),
    ("fin_balance_ext_q.csv", "total_liabilities", True, (1,), "calendar"),
    ("fin_balance_ext_q.csv", "inventory", True, (2, 3), "calendar"),
    ("fin_balance_ext_q.csv", "current_liabilities", True, (2,), "calendar"),
    ("fin_balance_ext_q.csv", "short_loans", True, (2,), "calendar"),
    ("fin_balance_ext_q.csv", "invest_realestate", True, (1,), "notice"),
    ("fin_balance_ext_q.csv", "treasury_shares", True, (1,), "notice"),
    ("fin_cashflow_ext_q.csv", "capex", True, (3, 4), "calendar"),
    ("fin_cashflow_ext_q.csv", "operating_cash_flow", True, (1,), "calendar"),
    ("fin_balance_ext_q.csv", "cash", False, (1,), "notice<=120d"),
    ("fin_balance_ext_q.csv", "total_assets", False, (2,), "notice<=120d"),
    ("fin_income_ext_q.csv", "net_profit", False, (2, 8, 9), "notice<=120d"),
    ("fin_income_ext_q.csv", "basic_eps", False, (24,), "notice<=120d"),
    ("fin_cashflow_ext_q.csv", "capex", False, (12,), "notice<=120d"),
]
NOTICE_FILES = ["fin_income_ext_q.csv", "fin_balance_ext_q.csv", "fin_cashflow_ext_q.csv"]

# OSAP original of one of our 27 factors (docs/research/factor-check4-2026-12.md §5.4) -> our factor
OWN_FACTOR = {"BM": "bp", "BMdec": "bp", "CF": "cfp_ttm", "cfp": "cfp_ttm", "DivYieldST": "dy_ttm", "EP": "ep_ttm",
              "GP": "gross_margin_ttm", "Leverage": "leverage", "roaq": "roa_ttm", "RoE": "roe_ttm", "SP": "sp_ttm"}
# variant of a signal that has already been tested ("已测") or of one of our 27 factors ("现有因子")
VARIANT_OF = {
    "AM": "Leverage + BM（现有因子）之和：总资产 = 负债 + 权益",
    "AbnormalAccruals": "Accruals（已测）的截面回归残差",
    "AccrualsBM": "Accruals（已测）× BM（现有因子）的交互",
    "BookLeverage": "leverage（现有因子）的账面口径",
    "Cash": "tang（已测）的现金分量",
    "ChEQ": "DelEqu（已测）的比率口径",
    "ChInvIA": "grcapx（已测）的行业调整版",
    "DebtIssuance": "CompositeDebtIssuance（已测）的二值版",
    "DelCOL": "DelCOA（已测）的负债侧",
    "EarnSupBig": "EarningsSurprise（已测）的行业大市值均值",
    "EarningsConsistency": "ni_yoy（现有因子）的 48 个月均值",
    "Frontier": "bp（现有因子）的截面回归残差",
    "GrSaleToGrInv": "rev_yoy（现有因子）− 存货增速",
    "GrSaleToGrOverhead": "rev_yoy（现有因子）− 费用增速",
    "IntanBM": "bp（现有因子）的 5 年滞后残差",
    "IntanCFP": "cfp_ttm（现有因子）的 5 年滞后残差",
    "IntanEP": "ep_ttm（现有因子）的 5 年滞后残差",
    "IntanSP": "sp_ttm（现有因子）的 5 年滞后残差",
    "InvGrowth": "ChInv（已测）",
    "MeanRankRevGrowth": "rev_yoy（现有因子）的 5 年排名均值",
    "RDcap": "RD（已测，候选）的 5 年递延资本化",
    "SurpriseRD": "RD（已测，候选）的二值版",
    "VarCF": "cfp_ttm（现有因子）的滚动方差",
    "grcapx3y": "grcapx（已测）",
}
# no obvious relative among the tested signals and our factors (judged from the SignalDoc definitions)
NEW_DEFINITION = ["Investment", "NumEarnIncrease", "OrgCap", "RDAbility", "ShareRepurchase"]
NEW_NOTE = {
    "Investment": "capex / 营收 ÷ 自身 36 个月均值；和 grcapx 同属投资类，公式是新口径",
    "NumEarnIncrease": "连续 4 个季度单季利润同比上升的次数（最多 8）",
    "OrgCap": "销售 + 管理费用的递归资本化（0.85 × 上年 + 本年）÷ 总资产",
    "RDAbility": "销售增速对研发强度 1–5 年滞后的 5 个回归系数均值",
    "ShareRepurchase": "近 12 个月股本变动原因是回购（现金流表的回购金额我们没有，是代理）",
}
# which input decides when each buildable signal can start: (file, input, period, periods needed, rule), or
# "dividend" / "buyback" / "earnings_surprise" for the event-based ones
SAMPLE_KEY = {
    "AM": ("fin_balance_ext_q.csv", "total_assets", "annual", 1, "calendar"),
    "AbnormalAccruals": ("fin_income_ext_q.csv", "revenue", "annual", 2, "calendar"),
    "AccrualsBM": ("fin_balance_ext_q.csv", "total_assets", "annual", 2, "calendar"),
    "BM": ("fin_balance_ext_q.csv", "parent_equity", "annual", 1, "calendar"),
    "BMdec": ("fin_balance_ext_q.csv", "parent_equity", "annual", 1, "calendar"),
    "BookLeverage": ("fin_balance_ext_q.csv", "parent_equity", "annual", 1, "calendar"),
    "CF": ("fin_income_ext_q.csv", "net_profit", "annual", 1, "calendar"),
    "Cash": ("fin_balance_ext_q.csv", "cash", "quarter", 1, "notice<=120d"),
    "ChEQ": ("fin_balance_ext_q.csv", "parent_equity", "annual", 2, "calendar"),
    "ChInvIA": ("fin_cashflow_ext_q.csv", "capex", "annual", 3, "calendar"),
    "DebtIssuance": ("fin_balance_ext_q.csv", "short_loans", "annual", 2, "calendar"),
    "DelCOL": ("fin_balance_ext_q.csv", "current_liabilities", "annual", 2, "calendar"),
    "DivYieldST": "dividend",
    "EP": ("fin_income_ext_q.csv", "net_profit", "annual", 1, "calendar"),
    "EarnSupBig": "earnings_surprise",
    "EarningsConsistency": ("fin_income_ext_q.csv", "basic_eps", "quarter", 24, "notice<=120d"),
    "Frontier": ("fin_income_ext_q.csv", "research_expense", "annual", 1, "calendar"),
    "GP": ("fin_income_ext_q.csv", "revenue", "annual", 1, "calendar"),
    "GrSaleToGrInv": ("fin_balance_ext_q.csv", "inventory", "annual", 3, "calendar"),
    "GrSaleToGrOverhead": ("fin_income_ext_q.csv", "sale_expense", "annual", 3, "calendar"),
    "IntanBM": ("fin_balance_ext_q.csv", "parent_equity", "annual", 6, "calendar"),
    "IntanCFP": ("fin_income_ext_q.csv", "net_profit", "annual", 6, "calendar"),
    "IntanEP": ("fin_income_ext_q.csv", "net_profit", "annual", 6, "calendar"),
    "IntanSP": ("fin_income_ext_q.csv", "revenue", "annual", 6, "calendar"),
    "Investment": ("fin_cashflow_ext_q.csv", "capex", "quarter", 12, "notice<=120d"),
    "InvGrowth": ("fin_balance_ext_q.csv", "inventory", "annual", 2, "calendar"),
    "Leverage": ("fin_balance_ext_q.csv", "total_liabilities", "annual", 1, "calendar"),
    "MeanRankRevGrowth": ("fin_income_ext_q.csv", "revenue", "annual", 6, "calendar"),
    "NumEarnIncrease": ("fin_income_ext_q.csv", "net_profit", "quarter", 9, "notice<=120d"),
    "OrgCap": ("fin_income_ext_q.csv", "sale_expense", "annual", 2, "calendar"),
    "RDAbility": ("fin_income_ext_q.csv", "research_expense", "annual", 5, "calendar"),
    "RDcap": ("fin_income_ext_q.csv", "research_expense", "annual", 5, "calendar"),
    "RoE": ("fin_income_ext_q.csv", "net_profit", "annual", 1, "calendar"),
    "SP": ("fin_income_ext_q.csv", "revenue", "annual", 1, "calendar"),
    "ShareRepurchase": "buyback",
    "SurpriseRD": ("fin_income_ext_q.csv", "research_expense", "annual", 2, "calendar"),
    "VarCF": ("fin_income_ext_q.csv", "net_profit", "quarter", 8, "notice<=120d"),
    "cfp": ("fin_cashflow_ext_q.csv", "operating_cash_flow", "annual", 1, "calendar"),
    "grcapx3y": ("fin_cashflow_ext_q.csv", "capex", "annual", 4, "calendar"),      # capx_t / (capx_t-1 + capx_t-2 + capx_t-3)
    "roaq": ("fin_income_ext_q.csv", "net_profit", "quarter", 2, "notice<=120d"),
}
# untested signals of the "not buildable" list for which an approximate source exists today (the numbers are
# filled in from the data in main())
APPROX_SOURCE = {
    "ConvDebt": "有：东财可转债清单（`fetch_conv_bonds.py` → `data7/conv_bonds/conv_bonds.csv`）：{rows:,} 只转债、"
                "{underlyings:,} 只正股（面板内 {underlyings_in_panel:,} 只），申购日 {first_issue_date}..{last_issue_date}；"
                "但清单没有到期日，“存续”要靠假设（发行后 N 年内算存续）",
    "realestate": "有近似字段：资产负债表的投资性房地产 `invest_realestate`（池内非空 {p2012:,} 只 → {p2024:,} 只），"
                  "口径比原文的自用房地产窄",
    "PayoutYield": "只有分红金额（`data5/em_dividends.csv`，2003 起）和股本变动原因（回购 / 增发），没有回购 / 增发的现金金额；"
                   "只剩分红项就退化成现有 dy_ttm",
    "NetPayoutYield": "同 PayoutYield",
}
# Shenwan level-3 industries that stand in for the "sin" industries of Hong & Kacperczyk (alcohol; A-shares have
# no tobacco or gambling companies in the Shenwan classification)
SIN_L3 = ["白酒Ⅲ", "啤酒", "其他酒类"]


def tested_names() -> set[str]:
    out: set[str] = set()
    for fn in glob.glob(str(D / "exp*_summary.csv")):
        d = pd.read_csv(fn)
        if "signal" in d.columns:
            out |= set(d.signal.astype(str))
    return out


def supplement_tables() -> tuple[dict[str, str], dict[str, str]]:
    """{acronym: how to build it} for table 2.1 and {acronym: missing field} for table 2.3 of the supplement."""
    doable: dict[str, str] = {}
    impossible: dict[str, str] = {}
    section = None
    for ln in SUPPLEMENT.read_text(encoding="utf-8").split("\n"):
        if ln.startswith("### 2.1"):
            section = doable
        elif ln.startswith("### 2.3"):
            section = impossible
        elif ln.startswith("### ") or ln.startswith("## "):
            section = None
        elif section is not None and ln.startswith("|"):
            c = [x.strip() for x in ln.strip("|").split("|")]
            if len(c) >= 2 and c[0] != "信号" and "---" not in c[0]:
                for n in re.split(r"[、/]", c[0]):
                    n = re.sub(r"（.*?）", "", n.strip().strip("`"))      # e.g. PayoutYield（精确版）
                    if n:
                        section[n] = c[-1]
    return doable, impossible


def load_panel() -> tuple[np.ndarray, np.ndarray, np.ndarray, dict[str, int], np.ndarray]:
    p = np.load(D / "panel.npz", allow_pickle=True)
    syms = np.array([str(s) for s in p["symbols"]])
    univ = p["universe"]
    sessions = np.array([str(s) for s in p["sessions"]])
    rows = p["rows"]
    months = np.array([s[:7] for s in sessions[rows]])
    mend = pd.to_datetime(sessions[rows]).to_numpy("datetime64[ns]")
    pos = {s: i for i, s in enumerate(syms)}
    return syms, univ, months, pos, mend


def first_month(count: np.ndarray, months: np.ndarray, threshold: int) -> str | None:
    ok = np.flatnonzero(count >= threshold)
    return str(months[ok[0]]) if len(ok) else None


def availability(notice: pd.Series, mend: np.ndarray) -> np.ndarray:
    """Month index at which a statement becomes usable: the first month end on or after its notice date
    (the convention of the earlier batches, exp21: a statement whose notice date is <= the month end is usable
    at that month end). T means never within the panel."""
    return np.searchsorted(mend, notice.to_numpy("datetime64[ns]"), side="left")


def run_depth(d: pd.DataFrame, col: str, annual: bool, ns: tuple[int, ...], pos: dict[str, int],
              univ: np.ndarray, mend: np.ndarray) -> dict[int, np.ndarray]:
    """Pool stocks that have n consecutive periods (fiscal years, or quarters) whose statements are all known at
    the month end. Availability is monotone, so each stock contributes from the first month at which such a
    chain exists: with a[p] the month at which period p becomes usable (T + 1 if the period is missing or is
    announced after the panel ends), that month is min over p of max(a[p .. p + n - 1])."""
    T = univ.shape[0]
    out = {n: np.zeros(T, dtype=int) for n in ns}
    d = d[d[col].notna()]
    d = d.assign(per=d.rd.dt.year if annual else d.rd.dt.year * 4 + d.rd.dt.month // 3,
                 j=availability(d.nd, mend))
    d = d[d.j < T]
    first = d.groupby(["symbol", "per"]).j.min().reset_index()
    for sym, g in first.groupby("symbol", sort=False):
        per = g.per.to_numpy()
        dense = np.full(per.max() - per.min() + 1, T + 1, dtype=np.int64)
        dense[per - per.min()] = g.j.to_numpy()
        i = pos[sym]
        for n in ns:
            if len(dense) < n:
                continue
            t0 = int(np.lib.stride_tricks.sliding_window_view(dense, n).max(axis=1).min())
            if t0 <= T:
                out[n][t0:] += univ[t0:, i]
    return out


def first_fiscal_year(d: pd.DataFrame, col: str, pos: dict[str, int], univ: np.ndarray, mend: np.ndarray,
                      threshold: int) -> int | None:
    """Smallest fiscal year y for which at least `threshold` pool stocks report `col` (calendar rule: the
    statement is counted at the June month end of y+1, i.e. the first month end on or after June 15)."""
    a = d[(d.rd.dt.month == 12) & d[col].notna()].copy()
    for y, g in a.groupby(a.rd.dt.year):
        t = int(np.searchsorted(mend, np.datetime64(f"{int(y) + 1}-06-15"), side="left"))
        if t >= univ.shape[0]:
            continue
        idx = [pos[s] for s in g.symbol.unique()]
        if int(univ[t, idx].sum()) >= threshold:
            return int(y)
    return None


def event_depth(d: pd.DataFrame, pos: dict[str, int], univ: np.ndarray, mend: np.ndarray,
                window: int = 12) -> np.ndarray:
    """Pool stocks with at least one event in the trailing `window` months (including the current month)."""
    T = univ.shape[0]
    tgrid = np.arange(T)
    cnt = np.zeros(T, dtype=int)
    d = d.assign(j=availability(d.nd, mend))
    d = d[d.j < T]
    for sym, g in d.groupby("symbol", sort=False):
        js = np.sort(g.j.to_numpy())
        lo = np.searchsorted(js, tgrid - window + 1, side="left")
        hi = np.searchsorted(js, tgrid, side="right")
        cnt += univ[:, pos[sym]] * (hi > lo)
    return cnt


def usable_periods(d: pd.DataFrame, col: str, annual: bool, rule: str, mend: np.ndarray) -> pd.DataFrame:
    """(symbol, period, month index at which it becomes usable) under the stated rule."""
    d = d[d[col].notna()].copy()
    if rule == "notice<=120d":
        late = (d.nd - d.rd).dt.days > 120
        d = d[~late] if annual else d[~(late & (d.rd.dt.month != 12))]
    elif rule == "calendar":
        d = d[d.rd.dt.month == 12].copy()
        d["nd"] = pd.to_datetime((d.rd.dt.year + 1).astype(str) + "-06-15")
    if annual:
        d = d[d.rd.dt.month == 12]
        d["per"] = d.rd.dt.year
    else:
        d["per"] = d.rd.dt.year * 4 + d.rd.dt.month // 3
    j = np.searchsorted(mend, d.nd.to_numpy("datetime64[ns]"), side="left")
    d = d.assign(j=j)
    return d[d.j < len(mend)].groupby(["symbol", "per"]).j.min().reset_index()


def count_at(first: pd.DataFrame, k: int, n: int, pos: dict[str, int], univ: np.ndarray) -> int:
    """Pool stocks at month k with n consecutive usable periods. Deliberately written the slow, obvious way
    (sort, mark the breaks, take the longest run per stock) so that it does not share code with run_depth."""
    sub = first[first.j <= k]
    if not len(sub):
        return 0
    sub = sub.sort_values(["symbol", "per"])
    s = sub.symbol.to_numpy()
    p = sub.per.to_numpy()
    brk = np.concatenate([[True], (s[1:] != s[:-1]) | (p[1:] != p[:-1] + 1)])
    starts = np.flatnonzero(brk)
    lens = np.diff(np.concatenate([starts, [len(sub)]]))
    best = pd.DataFrame({"s": s[starts], "l": lens}).groupby("s").l.max()
    idx = [pos[x] for x in best.index]
    return int((univ[k, idx] & (best.to_numpy() >= n)).sum())


def count_events(d: pd.DataFrame, k: int, pos: dict[str, int], syms: np.ndarray, univ: np.ndarray,
                 window: int = 12) -> int:
    hit = set(d[(d.j >= k - window + 1) & (d.j <= k)].symbol)
    return int(sum(bool(univ[k, pos[s]]) for s in hit))


def notice_facts(raw: pd.DataFrame, revenue: pd.Series | None = None) -> dict:
    d = raw.drop_duplicates(["symbol", "rd"]).copy()
    d["lag"] = (d.nd - d.rd).dt.days
    q = d[d.rd.dt.month != 12]
    a = d[d.rd.dt.month == 12]
    late_a = a.nd > pd.to_datetime((a.rd.dt.year + 1).astype(str) + "-04-30")
    key = d.set_index(["symbol", "rd"]).nd
    nxt = key.reindex(pd.MultiIndex.from_arrays([q.symbol, q.rd + pd.DateOffset(years=1)])).to_numpy()
    early = q.rd.dt.year.between(2005, 2009)
    late = q.lag > 120
    out = {
        "rows": int(len(raw)), "symbol_periods": int(len(d)),
        "notice_missing": int(raw.nd.isna().sum()),
        "notice_sentinel_1900": int((d.nd.dt.year < 1990).sum()),
        "notice_before_period_end_excl_sentinel": int(((d.lag < 0) & (d.nd.dt.year >= 1990)).sum()),
        "quarter_rows_2005_2009": int(early.sum()),
        "quarter_late_rows_2005_2009": int((late & early).sum()),
        "quarter_late_share_2005_2009": float((late & early).sum() / max(int(early.sum()), 1)),
        "quarter_late_share_2010_2026": float((late & q.rd.dt.year.ge(2010)).sum()
                                              / max(int(q.rd.dt.year.ge(2010).sum()), 1)),
        "quarter_late_copy_next_year_share_2005_2009": float(((nxt == q.nd.to_numpy()) & late & early).sum()
                                                             / max(int((late & early).sum()), 1)),
        "annual_after_deadline_2005_2009": float(late_a[a.rd.dt.year.between(2005, 2009)].mean()),
        "annual_after_deadline_2024_2025": float(late_a[a.rd.dt.year.between(2024, 2025)].mean()),
    }
    if revenue is not None:
        r = raw.assign(rev=revenue).dropna(subset=["rev"]).drop_duplicates(["symbol", "rd"])
        r = r[r.rd.dt.month != 12].copy()
        r["y"] = r.rd.dt.year
        piv = r.pivot_table(index=["symbol", r.rd.dt.month], columns="y", values="rev", aggfunc="first")
        s = piv.reindex(columns=[2005, 2006]).dropna()
        out["revenue_identical_2005_2006_share"] = float((s[2005] == s[2006]).mean()) if len(s) else float("nan")
        out["revenue_pairs_2005_2006"] = int(len(s))
    return out


def main() -> None:
    sd = pd.read_csv(ROOT / "research" / "osap" / "SignalDoc.csv")
    pred = sd[sd["Cat.Signal"] == "Predictor"]
    tested = tested_names()
    unt = pred[~pred.Acronym.isin(tested)]
    by_cat = unt.groupby("Cat.Data").size().to_dict()
    acc_unt = set(unt[unt["Cat.Data"] == "Accounting"].Acronym)
    doable, impossible = supplement_tables()
    acc_all = set(pred[pred["Cat.Data"] == "Accounting"].Acronym)
    acc_do = {n for n in doable if n in acc_all}
    acc_imp = {n for n in impossible if n in acc_all}
    assert not (acc_do & acc_imp)
    assert acc_unt == (acc_unt & acc_do) | (acc_unt & acc_imp), sorted(acc_unt - acc_do - acc_imp)
    d40 = sorted(acc_unt & acc_do)
    hand = set(OWN_FACTOR) | set(VARIANT_OF) | set(NEW_DEFINITION)
    assert hand == set(d40), sorted(hand ^ set(d40))
    assert not (set(OWN_FACTOR) & set(VARIANT_OF)) and not (set(OWN_FACTOR) & set(NEW_DEFINITION)) \
        and not (set(VARIANT_OF) & set(NEW_DEFINITION))

    syms, univ, months, pos, mend = load_panel()
    probes = {y: int(np.flatnonzero(months == f"{y}-01")[0]) for y in PROBE_YEARS}
    cache: dict[str, pd.DataFrame] = {}
    raws: dict[str, pd.DataFrame] = {}
    for fn in NOTICE_FILES:
        cols = ["symbol", "report_date", "notice_date"] + sorted({c for f, c, *_ in DEPTH if f == fn})
        raw = pd.read_csv(HERE / "data4" / fn, usecols=cols, low_memory=False)
        raw["symbol"] = raw.symbol.astype(str)
        raw = raw[raw.symbol.isin(pos)]
        raw["rd"] = pd.to_datetime(raw.report_date, errors="coerce")
        raw["nd"] = pd.to_datetime(raw.notice_date, errors="coerce")
        raws[fn] = raw
        # 1900-01-01 is the vendor's "no notice date" placeholder (it is the only notice date before the period
        # end in all three files), so those rows are dropped rather than treated as available from the start
        cache[fn] = raw.dropna(subset=["rd", "nd"])
        cache[fn] = cache[fn][cache[fn].nd.dt.year >= 1990]
    depth_rows = []
    for fn, col, annual, ns, rule in DEPTH:
        d = cache[fn]
        if rule == "notice<=120d":
            bad = (d.nd - d.rd).dt.days > 120
            d = d[~bad] if annual else d[~(bad & (d.rd.dt.month != 12))]
        elif rule == "calendar":
            d = d[d.rd.dt.month == 12].copy()
            d["nd"] = pd.to_datetime((d.rd.dt.year + 1).astype(str) + "-06-15")
        d = d[d.rd.dt.month == 12] if annual else d
        for n, cnt in run_depth(d, col, annual, ns, pos, univ, mend).items():
            depth_rows.append({
                "file": fn, "input": col, "period": "annual" if annual else "quarter", "need": n,
                "notice_rule": rule,
                "first_200": first_month(cnt, months, MIN_POOL),
                "first_1000": first_month(cnt, months, 1000),
                "probes": {f"{y}-01": int(cnt[i]) for y, i in probes.items()},
            })

    dv = pd.read_csv(HERE / "data5" / "em_dividends.csv", low_memory=False)
    dv["symbol"] = dv.symbol.astype(str)
    dv["cash"] = pd.to_numeric(dv.cash_per_10, errors="coerce")
    dv["nd"] = pd.to_datetime(dv.notice_date, errors="coerce")
    dv = dv[dv.symbol.isin(pos) & (dv.cash.fillna(0) > 0)].dropna(subset=["nd"])
    div = event_depth(dv, pos, univ, mend)

    sc = pd.read_csv(HERE / "data4" / "share_capital.csv", low_memory=False)
    sc["symbol"] = sc.symbol.astype(str)
    sc["nd"] = pd.to_datetime(sc.notice_date, errors="coerce")
    sc = sc[sc.symbol.isin(pos) & sc.change_reason.fillna("").str.contains("回购")].dropna(subset=["nd"])
    buy = event_depth(sc, pos, univ, mend)

    es = pd.read_csv(D / "exp18_monthly.csv")
    es = es[(es.signal == "EarningsSurprise") & (es.variant == "all_ew")]

    assert set(SAMPLE_KEY) == set(d40) and set(NEW_NOTE) == set(NEW_DEFINITION)
    depth_idx = {(r["file"], r["input"], r["period"], r["need"], r["notice_rule"]): r for r in depth_rows}
    # RDAbility: the regression for year t runs over the 8 years t-7..t with R&D intensity lagged 1..5 years and
    # needs at least 6 observations per lag. For the lag of 5 years the regressor is R&D of t-12..t-5, so with R&D
    # reported from year R on the six most recent ones (t-10..t-5) exist from t = R + 10 on.
    rd_first_fy = first_fiscal_year(cache["fin_income_ext_q.csv"], "research_expense", pos, univ, mend, MIN_POOL)
    assert rd_first_fy is not None
    rd_ability_fy = rd_first_fy + 10
    rd_ability_month = f"{rd_ability_fy + 1}-06"
    assert rd_ability_month > str(months[-1]), (rd_ability_month, months[-1])
    sample_start = {}
    for n in d40:
        key = SAMPLE_KEY[n]
        if key == "dividend":
            sample_start[n] = {"first_200": first_month(div, months, MIN_POOL), "input": "近 12 个月有现金分红公告"}
        elif key == "buyback":
            sample_start[n] = {"first_200": first_month(buy, months, MIN_POOL), "input": "近 12 个月股本变动原因是回购"}
        elif key == "earnings_surprise":
            sample_start[n] = {"first_200": str(es.month.min()), "input": "EarningsSurprise（exp18）的可评估月份"}
        elif n == "RDAbility":
            sample_start[n] = {"first_200": None,
                               "input": f"研发费用从 FY{rd_first_fy} 起才有 200 只以上披露，定义要求 8 年窗口里每个滞后至少 6 个观测，"
                                        f"FY{rd_ability_fy} 才够（{rd_ability_month} 可用），样本内无法评估"}
        else:
            r = depth_idx[key]
            sample_start[n] = {"first_200": r["first_200"],
                               "input": f"{'年报' if key[2] == 'annual' else '季报'} {key[1]} 连续 {key[3]} 期"}

    ind = pd.read_csv(HERE / "data6" / "industry_sw.csv")
    ind["symbol"] = ind.symbol.astype(str)
    ind = ind[ind.symbol.isin(pos)].sort_values("start_date").groupby("symbol").tail(1)
    sin = ind[ind.l3_name.isin(SIN_L3)].symbol.unique()
    sin_pool = univ[:, [pos[s] for s in sin]].sum(axis=1)
    conv_path = D / "exp29_conv_facts.json"
    conv = json.loads(conv_path.read_text(encoding="utf-8")) if conv_path.exists() else None

    # ---- self check: every published start month recomputed with the slow implementation -------------------
    checks, mismatches = 0, 0
    for r in depth_rows:
        first = usable_periods(cache[r["file"]], r["input"], r["period"] == "annual", r["notice_rule"], mend)
        k = int(np.flatnonzero(months == r["first_200"])[0])
        c0 = count_at(first, k, r["need"], pos, univ)
        c1 = count_at(first, k - 1, r["need"], pos, univ) if k > 0 else 0
        checks += 1
        mismatches += not (c0 >= MIN_POOL and c1 < MIN_POOL)
    for d_ev, lab in ((dv, "dividend_12m"), (sc, "buyback_12m")):
        d_ev = d_ev.assign(j=availability(d_ev.nd, mend))
        d_ev = d_ev[d_ev.j < univ.shape[0]]
        k = int(np.flatnonzero(months == first_month(event_depth(d_ev, pos, univ, mend), months, MIN_POOL))[0])
        c0 = count_events(d_ev, k, pos, syms, univ)
        c1 = count_events(d_ev, k - 1, pos, syms, univ) if k > 0 else 0
        checks += 1
        mismatches += not (c0 >= MIN_POOL and c1 < MIN_POOL)
    assert mismatches == 0, f"{mismatches} of {checks} start months disagree with the slow implementation"

    assert set(APPROX_SOURCE) <= (acc_unt & acc_imp) and conv is not None, "run fetch_conv_bonds.py first"
    ir = depth_idx[("fin_balance_ext_q.csv", "invest_realestate", "annual", 1, "notice")]["probes"]
    approx = dict(APPROX_SOURCE)
    approx["ConvDebt"] = approx["ConvDebt"].format(**conv)
    approx["realestate"] = approx["realestate"].format(p2012=ir["2012-01"], p2024=ir["2024-01"])

    out = {
        "n_pred": int(len(pred)), "n_tested": int(pred.Acronym.isin(tested).sum()),
        "untested_by_cat": {k: int(v) for k, v in by_cat.items()},
        "accounting": {
            "untested": len(acc_unt),
            "doable": d40,
            "own_factor": {n: OWN_FACTOR[n] for n in d40 if n in OWN_FACTOR},
            "variant_of": {n: VARIANT_OF[n] for n in d40 if n in VARIANT_OF},
            "new_definition": [n for n in d40 if n in NEW_DEFINITION],
            "impossible": {n: impossible[n] for n in sorted(acc_unt & acc_imp)},
            "sample_start": sample_start,
            "new_note": NEW_NOTE,
            "rd_first_fy": rd_first_fy, "rd_ability_first_fy": rd_ability_fy, "rd_ability_month": rd_ability_month,
            "approx_source": approx,
            "supplement_doable": len(acc_do), "supplement_impossible": len(acc_imp),
            "doable_tested": sorted(acc_do & tested),
            "impossible_tested_with_proxy": sorted(acc_imp & tested),
        },
        "depth": depth_rows,
        "events": {
            "dividend_rows": int(len(dv)), "dividend_symbols": int(dv.symbol.nunique()),
            "dividend_12m": {"first_200": first_month(div, months, MIN_POOL),
                             "probes": {f"{y}-01": int(div[i]) for y, i in probes.items()}},
            "buyback_rows": int(len(sc)), "buyback_symbols": int(sc.symbol.nunique()),
            "buyback_12m": {"first_200": first_month(buy, months, MIN_POOL),
                            "probes": {f"{y}-01": int(buy[i]) for y, i in probes.items()}},
            "earnings_surprise_first": str(es.month.min()), "earnings_surprise_last": str(es.month.max()),
            "earnings_surprise_months": int(es.month.nunique()),
        },
        "sin_proxy": {"l3_names": SIN_L3, "panel_symbols": int(len(sin)),
                      "pool_min": int(sin_pool.min()), "pool_median": int(np.median(sin_pool)),
                      "pool_max": int(sin_pool.max())},
        "conv_bonds": conv,
        "notice": {fn: notice_facts(raws[fn], raws[fn]["revenue"] if fn == "fin_income_ext_q.csv" else None)
                   for fn in NOTICE_FILES},
        "selfcheck": {"checks": checks, "mismatches": mismatches},
        "pool_months": int(univ.shape[0]), "pool_first": str(months[0]), "pool_last": str(months[-1]),
    }
    assert out["n_pred"] == 212 and out["n_tested"] == 121 and out["accounting"]["untested"] == 55
    assert len(d40) == 40 and len(out["accounting"]["impossible"]) == 15
    (D / "exp29_inventory.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"inventory: {out['n_pred']} predictors, {out['n_tested']} tested, untested {out['untested_by_cat']}")
    print(f"accounting untested {out['accounting']['untested']} = doable {len(d40)} "
          f"(own factor {len(OWN_FACTOR)}, variant {len(VARIANT_OF)}, new {len(NEW_DEFINITION)}) "
          f"+ impossible {len(out['accounting']['impossible'])}")
    for n in d40:
        print(f"  {n:20s} {sample_start[n]['first_200']}  {sample_start[n]['input']}")
    print(f"  RDAbility first fiscal year {rd_ability_fy} (usable {rd_ability_month}); pool ends {months[-1]}")
    print(f"  supplement lists: doable {len(acc_do)} (tested {len(acc_do & tested)}), impossible {len(acc_imp)} "
          f"(tested with proxy {len(acc_imp & tested)})")
    for n, s in approx.items():
        print(f"  approx source {n}: {s}")
    for r in depth_rows:
        print(f"  {r['period']:7s} {r['input']:20s} need {r['need']:<2d} {r['notice_rule']:12s} "
              f"first>=200 {r['first_200']}  first>=1000 {r['first_1000']}  {r['probes']}")
    print("  dividend 12m", out["events"]["dividend_12m"])
    print("  buyback 12m ", out["events"]["buyback_12m"])
    print("  EarningsSurprise", out["events"]["earnings_surprise_first"], "..", out["events"]["earnings_surprise_last"],
          out["events"]["earnings_surprise_months"], "months")
    print("  self check", out["selfcheck"])
    print("  sin proxy", out["sin_proxy"])
    print("  convertible bonds", {k: v for k, v in conv.items() if k != "columns"} if conv else None)
    for fn, nf in out["notice"].items():
        print(f"  {fn}: {nf}")


if __name__ == "__main__":
    main()
