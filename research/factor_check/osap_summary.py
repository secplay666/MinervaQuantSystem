"""Overall summary of the OSAP (Chen & Zimmermann 2022) factor-library verification, 2026-12-27..30.

Reads the result files of exp14-exp30 (research/factor_check/data/, not in git) and writes
docs/research/osap-summary-2026-12.md. Every number in the tables comes from those files. The hand-written
parts are the batch descriptions, the one-line reasons in the gate table, the readings in sections 5, 6 and 11
and the reasons why the untested signals were not tested; every number they quote is read from the result
files at generation time and the counts they rely on are asserted.

    python osap_summary.py            # write the document
    python osap_summary.py --stdout   # print the document, write nothing
"""
from __future__ import annotations

import glob
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import binomtest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
D = HERE / "data"
OUT = ROOT / "docs" / "research" / "osap-summary-2026-12.md"
SD = ROOT / "research" / "osap" / "SignalDoc.csv"

IS, OOS = "2021-2023", "2024-2026"
SUMMARY_RE = re.compile(r"exp\d+(_processed)?_summary\.csv")
IC_RE = re.compile(r"exp\d+(_processed)?_ic_summary\.csv")


# ----------------------------------------------------------------------------------------------- loaders
def batch_of(fn: str) -> str:
    return "exp" + re.search(r"exp(\d+)_", Path(fn).name).group(1)


def load_family() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """The cumulative BH families of exp30: add / replace, and their OSAP-only variants."""
    add = pd.read_csv(D / "exp30_bh_combined_add.csv")
    rep = pd.read_csv(D / "exp30_bh_combined_replace.csv")
    osap = pd.read_csv(D / "exp30_bh_combined_add_osap.csv")
    osap_rep = pd.read_csv(D / "exp30_bh_combined_replace_osap.csv")
    assert len(add) == 121 and add.signal.is_unique
    assert len(rep) == 118 and len(osap) == 119 and len(osap_rep) == 116
    return add, rep, osap, osap_rep


def load_signaldoc() -> pd.DataFrame:
    sd = pd.read_csv(SD)
    pred = sd[sd["Cat.Signal"] == "Predictor"].copy()
    assert len(pred) == 212 and pred.Acronym.is_unique
    return pred


def load_summaries() -> pd.DataFrame:
    """Every (signal, variant, split, universe, period) row of the OSAP batch summaries, with its batch."""
    # exp*_summary.csv also matches the IC summaries, the ChTax 3-month file and the non-OSAP experiments
    # (exp1, exp5-exp8, exp10, exp12, exp13), none of which has the long-short columns of a signal backtest
    need = {"signal", "variant", "period", "ls_mean", "ls_t"}
    frames = []
    for fn in sorted(glob.glob(str(D / "exp*_summary.csv")), key=batch_of):
        if not SUMMARY_RE.fullmatch(Path(fn).name):
            continue
        d = pd.read_csv(fn)
        if not need <= set(d.columns):
            continue
        d = d.copy()
        d["batch"] = batch_of(fn)
        for col, default in (("universe", "pool"), ("split", "count")):
            if col not in d.columns:
                d[col] = default
        assert d[["variant", "split", "universe", "ls_mean", "ls_t"]].notna().all().all(), fn
        frames.append(d)
    out = pd.concat(frames, ignore_index=True)
    assert out[["signal", "variant", "split", "universe", "period", "batch"]].duplicated().sum() == 0
    assert sorted(out.batch.unique()) == [f"exp{n}" for n in (14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 25, 26, 28, 29, 30)]
    return out


def load_corr(factors: list[str]) -> pd.DataFrame:
    """Mean rank correlation of every signal with the 27 panel factors, as a fraction (not percent).

    Layouts: one row per signal (exp14-exp23, transposed here), one column per signal (the rest) and
    exp17's long form (factor, corr). The files differ in unit (percent or fraction), and the processed
    files carry one extra row / column with the correlation between a signal and its own raw version;
    only the factor rows are kept. exp14 was run before all 27 factors existed, so it has 12 of them.
    """
    cols: dict[str, pd.Series] = {}
    for fn in sorted(glob.glob(str(D / "exp*_corr_existing.csv")), key=batch_of):
        d = pd.read_csv(fn)
        b = batch_of(fn)
        if b == "exp17":
            d = d.set_index("factor")[["corr"]].rename(columns={"corr": "RD_proc"})
        elif "signal" in d.columns:
            d = d.set_index("signal").T
        else:
            d = d.set_index("factor")
        d = d[d.index.isin(factors)]
        assert len(d) in (12, 27), (fn, len(d))
        if d.abs().max().max() > 1.5:
            d = d / 100.0
        assert d.abs().max().max() <= 1.0, fn
        for s in d.columns:
            if s not in cols:
                cols[s] = d[s]      # the first batch that computed a signal's correlations keeps them
    out = pd.DataFrame(cols).T
    out.index.name = "signal"
    assert not out.index.duplicated().any(), out.index[out.index.duplicated()].tolist()
    return out


def load_resid() -> pd.DataFrame:
    """Every row of every residual check: signal, suffix (raw / count / close / all27 / ...), period."""
    frames = []
    for fn in sorted(glob.glob(str(D / "exp*_incr*.csv")), key=batch_of):
        d = pd.read_csv(fn)
        if not {"signal", "spec", "period"} <= set(d.columns):
            continue
        d = d.copy()
        d["suffix"] = d.spec.astype(str).str.split("~").str[-1]
        d["batch"] = batch_of(fn)
        frames.append(d[["batch", "signal", "suffix", "period", "months", "ls_mean", "ls_t", "ic_mean", "ic_t"]])
    out = pd.concat(frames, ignore_index=True)
    assert out.duplicated(["signal", "suffix", "period"]).sum() == 0, out[out.duplicated(["signal", "suffix", "period"])]
    return out


def months_before_2021(sig: str, batch: str) -> tuple[int, int]:
    """(evaluated months, of which before 2021) of a signal in its batch's monthly file (equal weight, pool)."""
    m = pd.read_csv(D / f"{batch}_monthly.csv")
    g = m[(m.signal == sig) & (m.variant == "all_ew")]
    return len(g), int((g.month < "2021-01").sum())


def load_cost() -> pd.DataFrame:
    frames = []
    for fn in sorted(glob.glob(str(D / "exp*_cost.csv")), key=batch_of):
        d = pd.read_csv(fn)
        d = d[d.period == "full"].copy()
        d["batch"] = batch_of(fn)
        frames.append(d)
    out = pd.concat(frames, ignore_index=True)
    assert out.signal.is_unique, out[out.signal.duplicated()]
    return out


def load_ic() -> pd.DataFrame:
    frames = []
    for fn in sorted(glob.glob(str(D / "exp*_ic_summary.csv")), key=batch_of):
        if not IC_RE.fullmatch(Path(fn).name):
            continue
        d = pd.read_csv(fn).copy()
        if "signal" not in d.columns:
            d["signal"] = "RD_proc" if batch_of(fn) == "exp17" else "unknown"
        d["batch"] = batch_of(fn)
        frames.append(d)
    return pd.concat(frames, ignore_index=True)


def load_existing_check() -> dict[str, tuple[int, float, float, float, float]]:
    """turn_20 / turn_vol_20 / amihud_20 on the exp22 pool: (months, LS, t, long-only excess, t)."""
    txt = (D / "exp22_turn20_check.txt").read_text(encoding="utf-8")
    out = {}
    for name in ("turn_20", "turn_vol_20", "amihud_20"):
        m = re.search(name + r" \(n=(\d+) months\)\s*\n\s*full\s+LS ([+-]?\d+\.\d+) \(([+-]?\d+\.\d+)\)"
                      r"\s+long-only excess ([+-]?\d+\.\d+) \(([+-]?\d+\.\d+)\)", txt)
        assert m, name
        out[name] = (int(m.group(1)), float(m.group(2)), float(m.group(3)), float(m.group(4)), float(m.group(5)))
    return out


# ---------------------------------------------------------------------------------------------- accessors
class Store:
    def __init__(self) -> None:
        self.fam, self.rep, self.osap, self.osap_rep = load_family()
        self.pred = load_signaldoc()
        self.meta = self.pred.set_index("Acronym")
        self.S = load_summaries()
        self.factors = list(pd.read_csv(D / "exp30_corr_existing.csv")["factor"])
        assert len(self.factors) == 27 and len(set(self.factors)) == 27
        self.corr = load_corr(self.factors)
        self.resid = load_resid()
        self.cost = load_cost()
        self.icdf = load_ic()
        self.cont = pd.read_csv(D / "exp28_cont.csv")
        self.existing = load_existing_check()
        self._split: dict[str, str] = {}

    # ---- family / SignalDoc
    def fam_row(self, sig: str) -> pd.Series:
        r = self.fam[self.fam.signal == sig]
        assert len(r) == 1, sig
        return r.iloc[0]

    def tested_names(self) -> set[str]:
        """Names that appear in any batch result file (the inventory definition of exp29 / exp30)."""
        out: set[str] = set()
        for fn in glob.glob(str(D / "exp*_summary.csv")):
            d = pd.read_csv(fn)
            if "signal" in d.columns:
                out |= set(d.signal.astype(str))
        return out

    def direction_stats(self) -> dict[str, int]:
        p = self.fam[self.fam.signal.map(lambda s: s in self.meta.index and not pd.isna(self.meta.loc[s, "Sign"]))]
        sig = p[p.ls_t.abs() > 1.96]
        return {"n": len(p), "pos": int((p.ls > 0).sum()), "neg": int((p.ls < 0).sum()),
                "n_sig": len(sig), "pos_sig": int((sig.ls > 0).sum()), "neg_sig": int((sig.ls < 0).sum())}

    # ---- batch summaries
    def split(self, sig: str) -> str:
        """The split of the full-sample all_ew row that reproduces the family row."""
        if sig not in self._split:
            fr = self.fam_row(sig)
            c = self.S[(self.S.signal == sig) & (self.S.variant == "all_ew") & (self.S.period == "full")
                       & (self.S.universe == "pool")]
            diff = (c.ls_mean - fr.ls).abs()
            assert diff.min() < 5e-4, (sig, float(diff.min()))
            # two splits can agree to the fourth decimal (e.g. OrgCap: break −0.0233, count −0.0229), so take the closest
            self._split[sig] = str(c.loc[diff.idxmin(), "split"])
        return self._split[sig]

    def ls(self, sig: str, period: str = "full") -> tuple[float, float, int]:
        """(LS mean, NW t, months) of the signal with its primary split, equal weight, pool."""
        c = self.S[(self.S.signal == sig) & (self.S.variant == "all_ew") & (self.S.period == period)
                   & (self.S.universe == "pool") & (self.S.split == self.split(sig))]
        assert len(c) == 1, (sig, period, len(c))
        r = c.iloc[0]
        return float(r.ls_mean), float(r.ls_t), int(r.months)

    def ls_split(self, sig: str, split: str) -> tuple[float, float, int]:
        c = self.S[(self.S.signal == sig) & (self.S.variant == "all_ew") & (self.S.period == "full")
                   & (self.S.universe == "pool") & (self.S.split == split)]
        assert len(c) == 1, (sig, split, len(c))
        r = c.iloc[0]
        return float(r.ls_mean), float(r.ls_t), int(r.months)

    def ic(self, sig: str, batch: str) -> pd.Series:
        r = self.icdf[(self.icdf.signal == sig) & (self.icdf.batch == batch) & (self.icdf.period == "full")]
        assert len(r) == 1, (sig, batch, len(r))
        return r.iloc[0]

    # ---- residual / cost / turnover
    def res(self, sig: str, suffix: str, period: str = "full") -> tuple[float, float, int, float, float] | None:
        """(LS, t, months, IC, IC t) of the residual row of one period, or None when it was not run."""
        r = self.resid[(self.resid.signal == sig) & (self.resid.suffix == suffix) & (self.resid.period == period)]
        if len(r) == 0:
            return None
        assert len(r) == 1, (sig, suffix, len(r))
        x = r.iloc[0]
        return float(x.ls_mean), float(x.ls_t), int(x.months), float(x.ic_mean), float(x.ic_t)

    def cont_row(self, spec: str) -> tuple[float, float, int]:
        """Continuous-RIO rows of exp28 (the five-valued residual of RIO_MB is a mechanical artefact)."""
        r = self.cont[(self.cont.spec == spec) & (self.cont.period == "full")]
        assert len(r) == 1, (spec, len(r))
        x = r.iloc[0]
        return float(x.ls_mean), float(x.ls_t), int(x.months)

    def res27(self, sig: str) -> tuple[float, float, int]:
        if sig == "RIO_MB":
            return self.cont_row("res_all27")
        r = self.res(sig, "all27")
        assert r is not None, sig
        return r[0], r[1], r[2]

    def ex(self, sig: str, period: str = "full") -> tuple[float, float, int]:
        """(long-only excess over the pool, NW t, months) of the signal with its primary split."""
        c = self.S[(self.S.signal == sig) & (self.S.variant == "all_ew") & (self.S.period == period)
                   & (self.S.universe == "pool") & (self.S.split == self.split(sig))]
        assert len(c) == 1, (sig, period, len(c))
        r = c.iloc[0]
        return float(r.ex_mean), float(r.ex_t), int(r.months)

    def same_sample(self, sig: str) -> tuple[float, float, int] | None:
        """The signal itself on the sample of its ~all27 residual; None when no such row was run."""
        if sig == "RIO_MB":
            return self.cont_row("cont5")
        a27 = self.res(sig, "all27")
        if a27 is None:
            return None
        m = a27[2]
        for suffix in ("proc27", "raw27", "proc", "raw", "count"):
            r = self.res(sig, suffix)
            if r is not None and r[2] == m:
                return r[0], r[1], r[2]
        main = self.ls(sig)
        return main if main[2] == m else None

    def net(self, sig: str) -> dict[str, float] | None:
        r = self.cost[self.cost.signal == sig]
        if len(r) == 0:
            return None
        x = r.iloc[0]
        return {k: float(x[k]) for k in ("net_ls", "net_ls_t", "net_ex", "net_ex_t", "turn_long", "turn_short")}

    def turnover(self, sig: str) -> float | None:
        """Monthly turnover (%) of the long leg: from the cost file when there is one, else the IC summary."""
        n = self.net(sig)
        if n is not None:
            return n["turn_long"]
        r = self.icdf[(self.icdf.signal == sig) & (self.icdf.period == "full")]
        if "turnover" not in r.columns or r.empty or pd.isna(r.iloc[0]["turnover"]):
            return None
        return float(r.iloc[0]["turnover"])

    def top_corr(self, sig: str) -> tuple[str, float] | None:
        if sig not in self.corr.index:
            return None
        r = self.corr.loc[sig].dropna()
        if r.empty:
            return None
        k = r.abs().idxmax()
        return str(k), float(r[k])


# --------------------------------------------------------------------------------------------- the tables
def mn(text: str) -> str:
    """Typographic minus, as in the batch reports."""
    return text.replace("-", "−")


def qfmt(x: float) -> str:
    return "<0.0001" if x < 1e-4 else mn(f"{x:.4f}")


def sg(x: float, nd: int = 2) -> str:
    return mn(f"{x:+.{nd}f}")


def tn(t: float) -> str:
    return mn(f"{t:.2f}")


def vt(ls: float, t: float) -> str:
    return f"{sg(ls)}（t {tn(t)}）"


def table(header: list[str], rows: list[list[str]]) -> list[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    for r in rows:
        assert len(r) == len(header), (len(r), len(header), r[:2])
        for c in r:
            assert "|" not in c and "\n" not in c, c
        out.append("| " + " | ".join(r) + " |")
    return out


CATS = ["Accounting", "Price", "Analyst", "Trading", "Other", "Options", "13F", "Event"]
NON_PRED = "（加工版 / 变体 / 对照）"
# signals with few distinct values: inside one value the rank residual is the mirror image of the fitted
# values (Spearman -1.0000 in every group-month), so the rank-residual test measures the factors, not the signal
FEW_VALUED = {"OScore": 2, "ShareVol": 2, "ShareRepurchase": 2, "RIO_MB": 5, "RIO_Turnover": 5,
              "RIO_Volatility": 5, "PS": 10, "MomVol": 10}
RESID_NOTE = {"RIO_MB": "（连续口径）", "ShareRepurchase": "（扣因子收益口径）", "OScore": "（两值，机械 artefact）"}
FEW_NOTE = "（取值少，机械 artefact）"
BATCH_LABEL = {"exp21_proc": "exp21 加工", "exp23_proc": "exp23 加工"}
BATCH_INFO = {
    14: ("第五组", "12-27", "价格类第一批 7 个（动量 / 反转 / 行业）", "factor-check5"),
    15: ("第六组", "12-27", "会计类第一批 8 个（投资 / 扩张 / 应计）", "factor-check6"),
    16: ("第七组", "12-27", "会计类第二批 10 个（外部融资 / 质量 / 估值 / 困境）", "factor-check7"),
    17: ("第八组", "12-27", "RD 加工版重测", "factor-check8"),
    18: ("第八组", "12-27", "可选 6 个（EarningsSurprise、RevenueSurprise、ChTax 等）", "factor-check8"),
    19: ("第八组", "12-27 晚", "RevenueSurprise / ChTax 加工版重测、ChTax 3 个月持有", "factor-check8"),
    20: ("第九组", "12-27", "风险 / 偏度 7 个", "factor-check9"),
    21: ("第十组", "12-28", "会计类第三簇 20 个（应计 / 投资 / 盈利 / 企业价值）", "factor-check10"),
    22: ("第十一组", "12-28", "交易类 10 个", "factor-check11"),
    23: ("第十二组", "12-28", "价格类 27 个（季节性 10 + 动量与简单价格 17）", "factor-check12"),
    24: ("第十二组补充", "12-28", "高换手硬排除测试（不是因子，不进家族）", "factor-check11 §10"),
    25: ("第十三组", "12-28", "分析师类 18 个", "factor-check13"),
    26: ("第十四组", "12-29", "事件类 8 个", "factor-check14"),
    27: ("第十五组", "12-29", "期权类 9 个（只核对，没有回测）", "factor-check15"),
    28: ("第十六组", "12-29", "13F 类 8 个", "factor-check16"),
    29: ("第十七组", "12-29", "零散类别 6 个", "factor-check17"),
    30: ("第十八组", "12-30", "收尾批 5 个", "factor-check18"),
}


def gate_table(st: Store) -> pd.DataFrame:
    """Family rows that clear the numeric threshold: |t| > 3 or cumulative BH q < 0.05."""
    f = st.fam.copy()
    f["category"] = f.signal.map(lambda s: st.meta.loc[s, "Cat.Data"] if s in st.meta.index else NON_PRED)
    f["by_t"] = f.ls_t.abs() > 3
    g = f[(f.ls_t.abs() > 3) | (f.bh_q_ls < 0.05)].copy()
    g["same_dir"] = g.ls > 0          # the family LS already has the SignalDoc sign applied
    return g.sort_values("bh_q_ls").reset_index(drop=True)


def opposite_table(st: Store) -> pd.DataFrame:
    """Family rows whose sign-applied long-short (or IC) is significantly negative: opposite to the paper."""
    f = st.fam.copy()
    f["category"] = f.signal.map(lambda s: st.meta.loc[s, "Cat.Data"] if s in st.meta.index else NON_PRED)
    ls_sig = (f.ls < 0) & (f.ls_t.abs() > 1.96)
    ic_sig = (f.ic < 0) & (f.ic_t.abs() > 1.96)
    g = f[ls_sig | ic_sig].copy()
    g["which"] = np.where(ls_sig[g.index], "多空", "只有 IC")
    return g.sort_values("ls_t").reset_index(drop=True)


def reason(sig: str, st: Store) -> tuple[str, str]:
    """(结论, 原因) of a gate row; the numbers come from the result files."""
    tc = st.top_corr(sig)
    c = f"`{tc[0]}`（{sg(tc[1] * 100, 1)}）" if tc else "—"
    r = st.res27(sig)
    r27 = vt(r[0], r[1])
    is_, oos = vt(*st.ls(sig, IS)[:2]), vt(*st.ls(sig, OOS)[:2])
    net = st.net(sig)
    net_s = vt(net["net_ls"], net["net_ls_t"]) if net else "—"
    turn = st.turnover(sig)
    turn_s = f"月换手 {turn:.0f}%，" if turn is not None else ""
    if sig == "zerotrade1M":
        return "只记录", f"方向与 OSAP 相反（不翻符号）。{c}的镜像，残差后多空 {r27}。服务器数据里零成交日恒为 0，字面定义退化成日均换手。"
    if sig == "RIO_MB":
        return ("只记录（你 12-29 定）",
                f"约 64% 被现有因子解释（五值信号的秩残差是机械 artefact，这里用连续口径：对 27 个因子取残差后多空 {r27}）；2021 年后弱（IS {is_}）；"
                "没有大市值变体；换成机构汇总口径归零。")
    if sig == "RealizedVol":
        return "只记录", f"`ivol_60` / `amplitude_20` 的换皮（{c}），残差后多空 {r27}。"
    if sig == "STreversal":
        return "只记录", f"`rev_1m` 的换皮（{c}），残差后多空 {r27}。"
    if sig == "DelDRC_proc":
        return ("只记录（你 12-28 定）",
                f"剔除陈旧期后只做多不显著；IS / OOS 多空 {is_} / {oos}；对增长因子、对 27 个因子取残差后多空都归零"
                f"（{vt(*st.res(sig, 'close')[:2])} / {r27}）。")
    if sig == "IdioVol3F":
        return "只记录", f"`ivol_60` / `amplitude_20` 的换皮（{c}），残差后多空 {r27}。"
    if sig == "DelDRC":
        return "只记录（你 12-28 定）", f"只做多超额不显著；对增长因子残差归零（{r27}）。"
    if sig == "NumEarnIncrease":
        return ("只记录（按先例，最终由你定）",
                f"和 {c}高度相关；对 27 个因子取残差后多空 {r27}；IS 为负（{is_}）；"
                f"扣成本后只做多超额 {vt(net['net_ex'], net['net_ex_t'])}。")
    if sig == "MomSeason06YrPlus":
        return ("只记录（你 12-29 定）",
                f"和 27 个因子的秩相关都在 ±3% 内（该批报告称它是唯一真正新的信号），但{turn_s}扣成本后净多空 {net_s}、"
                f"净只做多超额 {vt(net['net_ex'], net['net_ex_t'])}。")
    if sig == "RD":
        return "候选 #3（你 12-27 定）", f"加工版重测仍过线；对 27 个因子取残差后多空 {r27}。"
    if sig == "BidAskSpread":
        return ("只记录",
                f"方向与 OSAP 相反（不翻符号）。{c}的换皮，残差后符号翻正、幅度归零（{r27}）；{turn_s}扣成本后净多空 {net_s}。")
    if sig == "RevenueSurprise_proc":
        cl = st.res(sig, "close")
        return ("候选 #4（你 12-27 定，带保留）",
                f"IS 弱（{is_}）；对增长因子、对 27 个因子取残差后多空都归零（{vt(cl[0], cl[1])} / {r27}），"
                f"IC 还剩一点（{vt(cl[3], cl[4])}）。")
    if sig == "MaxRet":
        return "只记录", f"`max_20` 的换皮（{c}），残差后多空 {r27}。"
    if sig == "ReturnSkew":
        return "只记录", f"`max_20` / `rev_1m` 的换皮（{c}），残差后多空 {r27}；收益全在 2006–2020（IS {is_}、OOS {oos}）。"
    if sig == "MomSeason06YrPlus_proc":
        return "只记录（你 12-29 定）", f"扣成本后净多空 {net_s}。"
    if sig == "OScore":
        return "只记录", f"靠累计 q 过线。IS 弱（{is_}）；和 {c}重叠，残差后多空 {r27}（两值信号，秩残差是机械 artefact，不能当增量读）。"
    if sig == "OperProf":
        return ("只记录",
                f"靠累计 q 过线。和 {c}高度相关；对 27 个因子取残差后多空 {r27}仍显著，但原始多空 t 只有 {tn(st.ls(sig)[1])}、"
                f"IS 为负（{is_}）。")
    if sig == "VolumeTrend":
        return "只记录", f"靠累计 q 过线。残差后多空 {r27}。"
    if sig == "EBM":
        return "只记录", f"靠累计 q 过线。`bp` 的换皮（{c}），残差后多空 {r27}；IS {is_}、OOS {oos}。"
    if sig == "VolSD":
        return "只记录", f"靠累计 q 过线。残差后多空 {r27}；IS 为负（{is_}）。"
    if sig == "ShareRepurchase":
        plan, treas = st.ls_split("ShareRepurchase_plan", "group"), st.ls_split("ShareRepurchase_treasury", "group")
        return ("只记录（按先例，最终由你定）",
                f"靠累计 q 过线。三个代理口径不一致（回购计划 {vt(plan[0], plan[1])}、库存股 {vt(treas[0], treas[1])}）；"
                f"2021 年后归零（IS {is_}、OOS {oos}）；把因子效应从收益里扣掉后多空 {r27}。")
    if sig == "MomOffSeason":
        return "只记录", f"靠累计 q 过线。扣成本后净多空 {net_s}；OOS 为负（{oos}）。"
    if sig == "DolVol":
        return ("只记录",
                f"靠累计 q 过线。2017-04 起的同样本多空已经是负的（{vt(*st.same_sample(sig)[:2])}），残差后 {r27}；OOS 为负（{oos}）。")
    if sig == "MomSeason11YrPlus":
        return "只记录", f"靠累计 q 过线。扣成本后净多空 {net_s}。"
    if sig == "zerotrade6M":
        return "只记录", f"方向与 OSAP 相反。{c}的镜像，残差后多空 {r27}。"
    raise KeyError(sig)


NOT_IN_FAMILY = {
    "AnalystRevision": "样本不够（EPS 预测 2024-03 起，2021 年前为 0）",
    "ChangeInRecommendation": "样本不够（研报列表 2017-01 起；87% 是 0，分位点切分后只剩 39 个非退化月）",
    "ChForecastAccrual": "样本不够（2024-03 起）",
    "FEPS": "样本不够（2024-03 起）",
    "ForecastDispersion": "样本不够（2024-03 起）",
    "UpRecomm": "样本不够（2024-03 起）",
    "DownRecomm": "样本不够（2024-03 起）",
    "ExchSwitch": "没有可评估月（生产池里恒为 0）",
    "RDIPO": "没有可评估月（研发费用 FY2017 起才有，事件股每月最多 3 只）",
    "RIO_Disp": "没有可评估月（EPS 预测 2024-01 起，高分歧组里 RIO 最低档中位 3 只）",
    "MomRev": "两值信号，多头腿中位 24 只",
    "MomSeason16YrPlus": "要 16–20 年前的同月收益，只有 46 个月",
    "MomOffSeason16YrPlus": "要 16–20 年前的同月收益，只有 52 个月",
    "ChTax": "家族里放的是加工版 ChTax_proc",
    "RevenueSurprise": "家族里放的是加工版 RevenueSurprise_proc",
}
# exp29_inventory.json was written before the OSAP source was downloaded (batch 18); "see code" is no
# longer the reason for these, so the text is taken from the source files instead
SOURCE_REASON = {
    "EquityDuration": "定义是\"see code\"（库存阶段源码没下载）。第十八组拿到源码后已可读：Dechow–Sloan–Soliman (2004) 的权益久期，"
                      "用年报的权益、净利润、营收、年末价和股数做 10 年现金流预测，参数是原文固定的美国数值"
                      "（ROE 自相关 0.57、权益成本 12%、长期增长 6%）。按你 12-30 的决定没有再测。",
    "MS": "定义是\"see code\"。源码是 Mohanram (2005) 的 G-score：最低 BM 五分位内 8 个指标和行业中位数比较，"
          "源码里缺失的广告费、研发费用按 0 处理。按你 12-30 的决定没有再测。",
    "PredictedFE": "Frankel–Lee (1998) 的预测误差，要 IBES 的 1 年、2 年 EPS 预测和长期增长率（源码已可读，数据仍然没有）",
}
UNTESTED_ANALYST = {
    "ChNAnalyst": "要 IBES 的分析师覆盖数（我们只有 2017-01 起的研报列表，评级 99.1% 是买入 / 增持）",
    "CredRatDG": "要信用评级",
    "EarningsForecastDisparity": "要 5 年增长预测和 IBES 实际 EPS",
    "ExclExp": "要 IBES 未调整的实际 EPS",
    "fgr5yrLag": "要 5 年长期增长预测",
    "Recomm_ShortInterest": "要卖空数据和评级共识",
    "REV6": "要下一季 EPS 一致预期（2024-03 起才有，只有 8 个可评估月）",
    "sfe": "要次年 EPS 一致预期（2025-03 起才有）",
    "AnalystValue": "Frankel–Lee (1998) 的三阶段估值，要 IBES 的 1 年、2 年 EPS 预测和长期增长率（源码已可读）",
    "AOP": "AnalystValue 减去 IntrinsicValue（用历史 ROE 算的 placebo），两者都要 IBES 预测",
    "ConsRecomm": "定义退化（评级几乎全是买入 / 增持，均值不会大于 3）",
}
UNTESTED_SMALL = {
    "CitationsRD": "要专利引用数",
    "PatentsRD": "要专利数",
    "CustomerMomentum": "要分部数据里的主要客户",
    "iomom_cust": "要 BEA 投入产出表",
    "iomom_supp": "要 BEA 投入产出表",
    "retConglomerate": "要分部数据（多元化公司）",
    "sinAlgo": "要分部数据里的烟酒博彩行业",
    "Governance": "要 Metrick 的治理指数",
    "hire": "要员工人数（服务器没有这个字段）",
    "BetaLiquidityPS": "要 Pastor 的流动性创新序列",
    "Mom6mJunk": "要信用评级（BBB 及以下）",
    "Activism1": "要 IRRC 治理指数和双重股权标记",
    "Activism2": "要 IRRC 治理指数和双重股权标记",
    "ProbInformedTrading": "要从已存档的网站下载参数估计",
    "Spinoff": "要分拆上市事件清单",
}


def render(st: Store) -> str:
    L: list[str] = []
    add = L.append
    fam = st.fam
    pred = st.pred
    gate = gate_table(st)
    opp = opposite_table(st)
    n_by_t = int(gate.by_t.sum())
    n_opp_gate = int((~gate.same_dir).sum())
    sig27 = [s for s in gate.signal if abs(st.res27(s)[1]) > 1.96]
    ds = st.direction_stats()
    neg_sig = [f"{r.signal}（t {tn(r.ls_t)}）" for _, r in
               fam[fam.ls_t.abs() > 1.96].sort_values("ls_t").iterrows() if r.ls < 0]
    assert len(neg_sig) == ds["neg_sig"] == 6
    assert fam.loc[fam.ls_t.abs().idxmax(), "signal"] == "zerotrade1M"
    tested = st.tested_names()
    tp = pred[pred.Acronym.isin(tested)]
    unt = pred[~pred.Acronym.isin(tested)]
    fam_pred = set(fam.signal) & set(pred.Acronym)
    not_fam = sorted(tp[~tp.Acronym.isin(fam.signal)].Acronym)
    assert len(tp) == 126 and len(unt) == 86 and len(fam_pred) == 111 and len(not_fam) == 15
    assert set(not_fam) == set(NOT_IN_FAMILY), set(not_fam) ^ set(NOT_IN_FAMILY)
    assert len(gate) == 25 and n_by_t == 15 and n_opp_gate == 3
    inv = json.loads((D / "exp29_inventory.json").read_text(encoding="utf-8"))
    acc = inv["accounting"]
    own = {k: v for k, v in acc["own_factor"].items() if k in set(unt.Acronym)}
    var = {k: v for k, v in acc["variant_of"].items() if k in set(unt.Acronym)}
    imp = {k: v for k, v in acc["impossible"].items() if k in set(unt.Acronym)}
    assert set(SOURCE_REASON) <= set(imp)
    for k, v in SOURCE_REASON.items():
        imp[k] = v
    new = [k for k in acc["new_definition"] if k in set(unt.Acronym)]
    assert len(own) == 11 and len(var) == 24 and len(imp) == 15 and new == ["RDAbility"]
    u_an = sorted(unt[unt["Cat.Data"] == "Analyst"].Acronym)
    u_sm = sorted(unt[~unt["Cat.Data"].isin(["Accounting", "Analyst", "Options"])].Acronym)
    u_op = sorted(unt[unt["Cat.Data"] == "Options"].Acronym)
    assert set(u_an) == set(UNTESTED_ANALYST) and set(u_sm) == set(UNTESTED_SMALL) and len(u_op) == 9
    f26 = json.loads((D / "exp26_facts.json").read_text(encoding="utf-8"))
    inc = inv["notice"]["fin_income_ext_q.csv"]
    xrd = f26["xrd_disclosed_share_pool"]
    ex = st.existing
    trading = fam[fam.signal.map(lambda s: st.meta.loc[s, "Cat.Data"] if s in st.meta.index else "") == "Trading"]
    best_tr = trading.loc[trading.ls.idxmax()]
    f = fam.copy()
    f["category"] = f.signal.map(lambda s: st.meta.loc[s, "Cat.Data"] if s in st.meta.index else NON_PRED)
    ic_only = f[(f.bh_q_ic < 0.05) & (f.ls_t.abs() <= 3) & (f.bh_q_ls >= 0.05)]
    none = f[(f.ls_t.abs() < 1.96) & (f.ic_t.abs() < 1.96)]
    assert len(ic_only) == 27 and len(none) == 60

    add("# OSAP 开源因子库验证总结（2026-12-27 至 12-30）")
    add("")
    add("来源：你 12-30 说\"帮我把OSAP开源因子库的验证，做个整体总结，然后一起commit 然后推送。\"。这份文档把第五组到第十八组（exp14–exp30）的 OSAP 回测"
        "（`docs/research/factor-check5-2026-12.md` 至 `factor-check18-2026-12.md`）合成一张总表：测了哪些、哪些过了闸门、"
        "为什么大部分只记录、还剩什么没测。")
    add("")
    add("生成方式：`research/factor_check/osap_summary.py` 从各批结果文件（`research/factor_check/data/`，不入 git）读出表格里的数字；"
        "批次说明、每个信号的\"为什么\"、§5 / §6 / §11 的读法和\"没测的原因\"是手写的，里面引用的数字在生成时逐个对过结果文件。")
    add("")
    add("## 结论先说")
    add("")
    add(f"1. **测了 126 个 predictor，进了累计 BH 家族 121 行（111 个 predictor）。** SignalDoc 2026.10 一共 212 个 predictor；"
        f"按你的决定（12-30：只验证数据能拿到、又不是已测信号变体的），剩下 {len(unt)} 个不再验证，OSAP 这条线到此收尾。")
    add(f"2. **只有 2 个进候选名单：RD（#3）和 RevenueSurprise（#4）**，都是 12-27 定的；候选因子不进 `\"factors\": \"all\"`，"
        "也还没有实现成 `FactorSpec`。")
    add(f"3. **字面过闸门的（多空 t 绝对值 > 3 或累计 BH q < 0.05）一共 {len(gate)} 行**：t 过 3 的 {n_by_t} 行、只靠 q 的 {len(gate) - n_by_t} 行。"
        f"其中 {n_opp_gate} 行方向和 OSAP 相反（不翻符号，不算过）。除两个候选外，{len(gate) - 2} 行全部\"只记录\"。")
    gc = gate.signal.map(lambda s: float(st.corr.loc[s].dropna().abs().max()))
    hi = gate.signal[gc >= 0.40]; lo = gate.signal[gc < 0.40]
    hi_ns = [s for s in hi if abs(st.res27(s)[1]) <= 1.96]; lo_ns = [s for s in lo if abs(st.res27(s)[1]) <= 1.96]
    assert len(hi) == 15 and len(lo) == 10 and len(hi_ns) == 13 and len(lo_ns) == 8
    assert [s for s in lo if abs(st.res27(s)[1]) > 1.96] == ["RIO_MB", "MomSeason06YrPlus"]
    assert [s for s in hi if abs(st.res27(s)[1]) > 1.96] == ["RD", "OperProf"]
    top4 = sorted(hi, key=lambda s: -float(st.corr.loc[s].dropna().abs().max()))[:4]
    assert top4 == ["MaxRet", "STreversal", "EBM", "RealizedVol"]
    add(f"4. **过线的原因大多是换皮。** {len(gate)} 行里 {len(hi)} 行和某个现有因子的秩相关不低于 40%（"
        + "、".join(f"{s}–`{st.top_corr(s)[0]}` {abs(st.top_corr(s)[1]) * 100:.1f}" for s in top4)
        + f"），这 {len(hi)} 行里 {len(hi_ns)} 行"
        f"对 27 个因子取秩残差后多空不再显著（剩 {'、'.join(f'{s} {vt(*st.res27(s)[:2])}' for s in hi if abs(st.res27(s)[1]) > 1.96)}）；"
        f"相关低于 40% 的 {len(lo)} 行里，残差仍显著的只有 {'、'.join(f'{s} {vt(*st.res27(s)[:2])}' for s in lo if abs(st.res27(s)[1]) > 1.96)}"
        f"（RIO_MB 是连续口径），其余 {len(lo_ns)} 行残差不显著。OScore 是两值信号，它的残差是机械 artefact（§11）。")
    add(f"5. **方向大体和 OSAP 一致，但最显著的那一个是反的。** 家族里有事前方向的 {ds['n']} 行中，多空为正 {ds['pos']}、为负 {ds['neg']}"
        f"（符号检验 p = {binomtest(ds['pos'], ds['n']).pvalue:.3f}）；多空显著的 {ds['n_sig']} 行里 {ds['pos_sig']} 行同向、{ds['neg_sig']} 行反向"
        f"（p = {binomtest(ds['pos_sig'], ds['n_sig']).pvalue:.4f}）：{'、'.join(neg_sig)}。"
        "家族里多空 t 绝对值最大的那一行（zerotrade1M）恰好是反向的。")
    add(f"6. **我们现有的换手类因子比 OSAP 的交易类信号强得多。** 同一个池子里 `turn_20` 多空 {vt(ex['turn_20'][1], ex['turn_20'][2])}、"
        f"`turn_vol_20` {vt(ex['turn_vol_20'][1], ex['turn_vol_20'][2])}、`amihud_20` {vt(ex['amihud_20'][1], ex['amihud_20'][2])}；"
        f"测过的 {len(trading)} 个交易类信号里正向最大的是 {best_tr.signal} {vt(best_tr.ls, best_tr.ls_t)}。")
    add("7. **分析师类和期权类没有结论，原因是数据不是定义。** 研报列表 2017-01 起、EPS 预测 2024-03 起；A 股场内没有个股期权。"
        "会计类信号受两处数据限制：FY2005–FY2009 的公告日普遍晚于法定截止日，研发费用从 FY2017 起才普遍披露。")
    add("")

    add("## 1. 口径和方法")
    add("")
    add("- **库**：Chen & Zimmermann (2022) \"Open Source Cross-Sectional Asset Pricing\"；SignalDoc 2026.10 的 212 个 predictor"
        "（不含 placebo）。方法移植和核对见 `docs/research/factor-check4-2026-12.md`。")
    add("- **股票池**：生产流动性池（`data/panel.npz`，251 个月 2006-01..2026-11；面板 5,901 只股票，池内每月最多 1,800 只，"
        "2006–2015 年不足 1,800、最少 722 只，先后进过池的 4,586 只；入池条件见 ADR-009 第 3 节）；"
        "收益是 `ret_1m_oo`（次月开盘到开盘）；无风险利率按 0。")
    add("- **信号**：原始值，不去极值、不中性化（加工版单独重测）；方向按 SignalDoc 的 `Sign` 事前乘好，不按结果翻符号。")
    add("- **组合**：主口径等权；变体 `all_vw` / `ex20_ew` / `large_ew`。分位：第五至十四组（exp14–exp26）一律十分位"
        "（AgeIPO 按 SignalDoc 用五分位）；第十六组起按 SignalDoc 的 `LS Quantile`（0.2 五分位、BidAskSpread 1/7 七分位、"
        "IO_ShortInterest 1/3 三分位，二值信号两组；FirmAge 没写，按十分位）。切分：等量（`count`）和 OSAP 断点（`break`）"
        "两种都算，主口径是二值信号用两组、RIO 五档用档位、ShortInterest / Herf / NumEarnIncrease 用断点、其余等量。"
        "RD 的 SignalDoc `LS Quantile` 是 0.2，我们用的是十分位。")
    add("- **统计**：多空 = 顶档 − 底档（已乘 `Sign`），Newey–West t（滞后 3）；rank IC。IC 的 t 各批不一致：exp14–exp23（含加工版重测）"
        "用 Newey–West（滞后 3），exp25 起用简单 t（均值 ÷ 标准误）。分期间：exp14 / exp20 是 2006-2020、2021-2023（IS）、"
        "2024-2026（OOS）；exp15–exp19 是 2018-2020、2021-2023、2024-2026；exp21 起是 2006-2012、2013-2020、2021-2023、"
        "2024-2026。exp15–exp19 的\"全样本\"固定从 2018-01 起，所以 EntMult / OPLeverage / ShareIss1Y / XFIN 有 115 个月的数据"
        "只用了 106 个月，CompEquIss / ShareIss5Y 有 185 个月只用了 106 个月。")
    add("- **闸门**（ADR-009）：多空 t 绝对值 > 3，或累计 BH q < 0.05，且方向与事前假设一致。本总结的\"过闸门\"只看多空，"
        "只看 IC 的另列（§6）。累计 BH 的样本规则（至少 50 个可评估月、其中至少 12 个在 2021 年前）是第十二组（exp23）"
        "才写进脚本的，第十一组及之前没有这条规则。")
    add("- **残差检验**（探索性，不在闸门里）：每月在池内把信号和现有因子都转成秩，OLS 取残差后再按等量分位做多空；"
        "`~close` = 只对最相关的 2–5 个因子取残差（各批不一样：exp16 / exp18 / exp19 是 2–3 个，exp20–exp23 是 3–4 个，"
        "exp28 是 4–5 个，exp29 / exp30 是 5 个），`~all27` = 对全部 27 个取残差。`~all27` 只能在 27 个因子都齐全的 2017-04 起做"
        "（多数 114–115 个月）；`~close` 在 exp20 / exp22 / exp23 用的是全样本，所以两列的样本常常不同。"
        "取值很少的信号（两值、五值、十值）这个检验是机械 artefact，见 §11。")
    add("- **成本**：项目费率（佣金万 2.5、滑点 5bp、印花税卖出方、过户费双向），往返 0.202%–0.255%。")
    add("")

    add("## 2. 覆盖情况")
    add("")
    add("\"测过\" = 名字出现在任一批的结果文件里（含构造了但没有可评估月的）；\"进家族\" = 在累计 BH 的 121 行里。")
    add("")
    rows = []
    for cat in CATS:
        p = pred[pred["Cat.Data"] == cat]
        rows.append([cat, str(len(p)), str(int(p.Acronym.isin(tested).sum())), str(int(p.Acronym.isin(fam_pred).sum())),
                     str(int((~p.Acronym.isin(tested)).sum()))])
    rows.append(["合计", str(len(pred)), str(len(tp)), str(len(fam_pred)), str(len(unt))])
    L.extend(table(["类别", "SignalDoc 里的 predictor", "测过", "进家族", "没测"], rows))
    add("")
    add(f"家族 121 行 = {len(fam_pred)} 个 predictor + 5 个加工版（RevenueSurprise_proc、ChTax_proc、OperProfRD_proc、DelDRC_proc、"
        "MomSeason06YrPlus_proc）+ 3 个变体（IndMom_L2、IndRetBig_L2、ResidualMomentum_MKT）+ 2 个对照"
        "（TotalAccruals_CF、ChAssetTurnover_TA）。累计口径有两套，结论一样："
        f"\"加进去\" 121 行（原始版和加工版都算）、\"替换\" {len(st.rep)} 行（DelDRC、MomSeason06YrPlus、OperProfRD 只留加工版）、"
        f"\"OSAP-only\" {len(st.osap)} / {len(st.osap_rep)} 行（去掉 2 个对照）。")
    add("")
    add(f"测过但没进家族的 {len(not_fam)} 个：")
    add("")
    L.extend(table(["信号", "类别", "原因"],
                   [[s, st.meta.loc[s, "Cat.Data"], NOT_IN_FAMILY[s]] for s in not_fam]))
    add("")

    add("## 3. 累计 BH 家族的整体形状")
    add("")
    rows = []
    for cat in CATS + [NON_PRED]:
        g = f[f.category == cat]
        if g.empty:
            continue
        rows.append([cat, str(len(g)), str(int((g.ls > 0).sum())), str(int((g.ls < 0).sum())),
                     str(int((g.ls_t.abs() > 1.96).sum())), str(int(((g.ls_t.abs() > 1.96) & (g.ls < 0)).sum())),
                     str(int((g.bh_q_ls < 0.05).sum())), str(int((g.bh_q_ic < 0.05).sum()))])
    rows.append(["合计", str(len(f)), str(int((f.ls > 0).sum())), str(int((f.ls < 0).sum())),
                 str(int((f.ls_t.abs() > 1.96).sum())), str(int(((f.ls_t.abs() > 1.96) & (f.ls < 0)).sum())),
                 str(int((f.bh_q_ls < 0.05).sum())), str(int((f.bh_q_ic < 0.05).sum()))])
    L.extend(table(["类别", "家族行数", "多空为正", "多空为负", "多空 t 绝对值 > 1.96", "其中为负（反向）",
                    "累计 q < 0.05（多空）", "累计 q < 0.05（IC）"], rows))
    add("")
    add(f"多空和 IC 都不显著的 {len(none)} 行；IC 过了 q < 0.05 但多空没过闸门的 {len(ic_only)} 行（下面 §6）；"
        f"累计 q < 0.05（IC）的 {int((f.bh_q_ic < 0.05).sum())} 行里 {int(gate.bh_q_ic.lt(0.05).sum())} 行多空也过了闸门。"
        "多空为正 / 为负是乘过 `Sign` 之后的，所以\"为负\"就是和原文方向相反。")
    add("")

    add("## 4. 字面过闸门的 25 行")
    add("")
    add("### 4.1 显著性（累计 121 行里的 q）")
    add("")
    rows = []
    for _, r in gate.iterrows():
        how = "t 绝对值 > 3" if r.by_t else "累计 q < 0.05"
        if not r.same_dir:
            how += "，但方向相反"
        rows.append([r.signal, BATCH_LABEL.get(r.batch, r.batch), r.category, sg(r.ls), sg(r.ls_t), sg(r.ic), sg(r.ic_t),
                     qfmt(r.bh_q_ls), qfmt(r.bh_q_ic), how])
    L.extend(table(["信号", "批次", "类别", "多空 %/月", "t", "IC×100", "t", "累计 q（多空）", "累计 q（IC）", "过线方式"], rows))
    add("")
    add("### 4.2 稳健性（残差、分期、成本）")
    add("")
    rows = []
    for _, r in gate.iterrows():
        sig = r.signal
        raw = st.same_sample(sig)
        raw_s = vt(raw[0], raw[1]) if raw else "—"
        if sig == "RIO_MB":
            cl, a27 = st.cont_row("res_close5"), st.cont_row("res_all27")
        else:
            cl, a27 = st.res(sig, "close"), st.res(sig, "all27")
        note = RESID_NOTE.get(sig, "")
        cl_s, a27_s = vt(cl[0], cl[1]) + note, vt(a27[0], a27[1]) + note
        tc = st.top_corr(sig)
        net = st.net(sig)
        turn = st.turnover(sig)
        rows.append([sig, raw_s, cl_s, a27_s, str(a27[2]),
                     f"`{tc[0]}` {tc[1] * 100:+.1f}" if tc else "—",
                     vt(*st.ls(sig, IS)[:2]), vt(*st.ls(sig, OOS)[:2]),
                     vt(net["net_ls"], net["net_ls_t"]) if net else "—",
                     f"{turn:.0f}%" if turn is not None else "—"])
    L.extend(table(["信号", "同样本信号值", "残差 ~close", "残差 ~all27", "~all27 月数", "最相关的现有因子（秩相关）",
                    "IS 2021-2023", "OOS 2024-2026", "扣成本净多空", "月换手"], rows))
    add("")
    add("读法：")
    add("")
    add("- **同样本信号值**：信号本身在 `~all27` 那份样本上的多空（`~raw27` / `~proc27` / `~raw` / `~proc` / `~count` 里月数相同的"
        "那一行；RD、RevenueSurprise_proc、OScore 的残差样本就是主结果样本，取 §4.1 的数）。ReturnSkew 没做同样本原始值，所以是\"—\"。"
        f"它和 §4.1 的全样本多空常常不一样：比如 DolVol 全样本 {vt(*st.ls('DolVol')[:2])}，2017-04 起是 {vt(*st.same_sample('DolVol')[:2])}。")
    add("- **残差样本**：exp16 / exp18 / exp19 的 `~close` 和 `~all27` 都和主结果同样本（102–106 个月）；exp20 的 `~close` 用全样本、"
        "`~all27` 用 2017-04 起（114–115 个月）；exp21 的三个口径都是 2017-04 起（114–115 个月）；exp22 / exp23 的 `~close` 用全样本"
        "（VolSD 的 `~close` 用了 `roa_ttm` / `roe_ttm`，只有 116 个月），`~all27` 和 `~raw27` 用 2017-04 起（MomSeason11YrPlus 从 2018-01 起，"
        "106 个月）；exp28–exp30 三个口径都是 2017-04 起（52–115 个月）。")
    add("- **取值很少的信号**（OScore 两值、RIO_MB 五值、ShareRepurchase 两值）：秩残差是机械 artefact。RIO_MB 这里用连续口径"
        "（`data/exp28_cont.csv`），ShareRepurchase 用\"把因子效应从收益里扣掉\"的口径（第十八组报告 §9），OScore 没有另做，见 §11。")
    add("- **月换手**：有成本文件的批次（exp23、exp28、exp29、exp30）是多头腿的月换手；其余取 IC 汇总里的换手。")
    add("- **扣成本**：只有 exp23、exp28、exp29、exp30 做了。")
    add("")
    add("### 4.3 结论和原因")
    add("")
    rows = []
    for _, r in gate.iterrows():
        verdict, why = reason(r.signal, st)
        rows.append([r.signal, verdict, why])
    L.extend(table(["信号", "结论", "原因"], rows))
    add("")

    add("## 5. 方向与 OSAP 相反的")
    add("")
    add(f"家族里多空或 IC 显著为负（乘过 `Sign` 之后）的 {len(opp)} 行。ADR-009 不允许按结果翻符号，所以这些都不算过闸门。")
    add("")
    rows = []
    for _, r in opp.iterrows():
        rows.append([r.signal, r.category, r.which, sg(r.ls), sg(r.ls_t), sg(r.ic), sg(r.ic_t), qfmt(r.bh_q_ls), qfmt(r.bh_q_ic)])
    L.extend(table(["信号", "类别", "哪一项显著", "多空 %/月", "t", "IC×100", "t", "累计 q（多空）", "累计 q（IC）"], rows))
    add("")
    add("分五类：")
    add("")
    tr4 = ("zerotrade1M", "zerotrade6M", "zerotrade12M", "BidAskSpread")
    ac5 = ("AssetGrowth", "DelEqu", "grcapx", "Tax", "DelLTI")
    ac3 = ("grcapx", "Tax", "DelLTI")
    assert all(st.same_sample(s) is not None for s in tr4 + ac3)
    assert st.same_sample("AssetGrowth") is None and st.same_sample("DelEqu") is None
    add("- **交易类的零成交和价差**（zerotrade1M / 6M / 12M、BidAskSpread）：A 股的零成交日、买卖价差和美股不是一回事，"
        "这几个信号在 A 股就是换手率和振幅的镜像。2017-04 起的同样本多空仍然是负的（"
        + "、".join(f"{s} {vt(*st.same_sample(s)[:2])}" for s in tr4)
        + "），对 27 个因子取残差后归零（"
        + "、".join(f"{s} {vt(*st.res27(s)[:2])}" for s in tr4)
        + "）。")
    add("- **会计类的投资 / 扩张 / 税负**（AssetGrowth、DelEqu、grcapx、Tax、DelLTI）：OSAP 认为\"好\"的一端（低增长、低扩张、高税负）"
        "在 A 股跑输，只做多超额都是负的（"
        + "、".join(f"{s} {vt(*st.ex(s)[:2])}" for s in ac5)
        + "），前四个显著。grcapx / Tax / DelLTI 对 27 个因子取残差后多空仍是负的（"
        + "、".join(f"{s} {vt(*st.res27(s)[:2])}" for s in ac3)
        + "）；AssetGrowth、DelEqu 没有做残差检验。")
    add("- **价格类的延迟和动量**（PriceDelayRsq / Slope / Tstat、Mom12mOffSeason、MomVol、Beta）：多空不显著，只有 IC 反向。")
    add(f"- **事件类的首次分红**（DivInit）：多空 {vt(*st.ls('DivInit')[:2])}不显著，只有 IC 反向"
        f"（{vt(*st.fam_row('DivInit')[['ic', 'ic_t']])}）；没有做残差检验。")
    add("- **TotalAccruals_CF**（应计的现金流口径，对照）：多空为零，只有 IC 反向。")
    add("")

    add("## 6. 只有 IC 过线、多空没过闸门的 27 行")
    add("")
    rows = []
    for _, r in ic_only.sort_values("ic_t", key=lambda s: s.abs(), ascending=False).iterrows():
        a27 = st.res(r.signal, "all27")
        rows.append([r.signal, r.category, sg(r.ls), sg(r.ls_t), sg(r.ic), sg(r.ic_t), qfmt(r.bh_q_ic),
                     (vt(a27[0], a27[1]) + FEW_NOTE if r.signal in FEW_VALUED else vt(a27[0], a27[1])) if a27 else "—"])
    L.extend(table(["信号", "类别", "多空 %/月", "t", "IC×100", "t", "累计 q（IC）", "残差 ~all27 多空"], rows))
    add("")
    have = [s for s in ic_only.signal if st.res(s, "all27")]
    pos = [s for s in have if st.res27(s)[1] > 1.96]
    neg = [s for s in have if st.res27(s)[1] < -1.96]
    assert (len(have), len(pos), len(neg)) == (22, 4, 2) and pos == ["CBOperProf", "PS", "OperProfRD", "OperProfRD_proc"]
    add("IC 是全截面的秩相关，多空只看两端分位，两者可以不一致（分布两头翘、或中间档拖累）。这 27 行没有一个进候选。逐行的读法：")
    add("")
    add(f"- **没做残差检验的 {len(ic_only) - len(have)} 行**：{'、'.join(sorted(set(ic_only.signal) - set(have)))}。")
    add(f"- **残差后多空仍显著为正的 {len(pos)} 行**：{'、'.join(f'{s} {vt(*st.res27(s)[:2])}' for s in pos)}。"
        f"CBOperProf 原始多空的收益全在 2018–2020（{vt(*st.ls('CBOperProf', '2018-2020')[:2])}；IS {vt(*st.ls('CBOperProf', IS)[:2])}、"
        f"OOS {vt(*st.ls('CBOperProf', OOS)[:2])}），残差在 IS 和 OOS 都是正的但不显著（"
        f"{vt(*st.res('CBOperProf', 'all27', IS)[:2])}、{vt(*st.res('CBOperProf', 'all27', OOS)[:2])}）；"
        f"OperProfRD 原始多空 t 只有 {tn(st.ls('OperProfRD')[1])}、"
        f"加工版 {tn(st.ls('OperProfRD_proc')[1])}，第十组报告的读法是\"原始值残差里那部分主要是行业 / 市值暴露\"；"
        "PS 只有 10 个取值，残差是机械 artefact（§11）。")
    add(f"- **残差后显著为负的 {len(neg)} 行**：{'、'.join(f'{s} {vt(*st.res27(s)[:2])}' for s in neg)}，方向和事前假设相反。")
    rest = [s for s in have if s not in pos and s not in neg]
    few_rest = [s for s in rest if s in FEW_VALUED]
    assert len(rest) == 16 and few_rest == ["MomVol", "RIO_Volatility"]
    add(f"- **其余 {len(rest)} 行**残差后多空不显著；其中 "
        + "、".join(f"{s}（{FEW_VALUED[s]} 个取值）" for s in few_rest)
        + "的秩残差是机械 artefact，\"归零\"不能当结论读。")
    add("")

    add("## 7. 两个候选因子")
    add("")
    rows = []
    for label, batch, sig in (("RD 原始", "exp16", "RD"), ("RD 加工版", "exp17", "RD_proc"),
                              ("RevenueSurprise 原始", "exp18", "RevenueSurprise"),
                              ("RevenueSurprise 加工版", "exp19", "RevenueSurprise_proc")):
        c = st.S[(st.S.batch == batch) & (st.S.signal == sig) & (st.S.universe == "pool")]
        full = c[(c.period == "full") & (c.variant == "all_ew")].iloc[0]
        ic = st.ic(sig, batch)
        per = {p: c[(c.period == p) & (c.variant == "all_ew")].iloc[0] for p in ("2018-2020", IS, OOS)}
        vrows = {v: c[(c.period == "full") & (c.variant == v)].iloc[0] for v in ("all_vw", "ex20_ew", "large_ew")}
        fr = st.fam_row(sig) if sig in set(fam.signal) else None
        rows.append([label, str(int(full.months)), vt(full.ls_mean, full.ls_t), vt(ic.ic_mean, ic.ic_t),
                     vt(full.ex_mean, full.ex_t),
                     vt(per["2018-2020"].ls_mean, per["2018-2020"].ls_t), vt(per[IS].ls_mean, per[IS].ls_t),
                     vt(per[OOS].ls_mean, per[OOS].ls_t),
                     vt(vrows["all_vw"].ls_mean, vrows["all_vw"].ls_t), vt(vrows["ex20_ew"].ls_mean, vrows["ex20_ew"].ls_t),
                     vt(vrows["large_ew"].ls_mean, vrows["large_ew"].ls_t),
                     f"{qfmt(fr.bh_q_ls)} / {qfmt(fr.bh_q_ic)}" if fr is not None else "—"])
    L.extend(table(["口径", "月数", "多空 %/月", "IC×100", "只做多超额", "2018-2020", "IS 2021-2023", "OOS 2024-2026",
                    "all_vw", "ex20_ew", "large_ew", "累计 q（多空 / IC）"], rows))
    add("")
    add("残差（RD 原始版和 RevenueSurprise 原始版、加工版都做了）：")
    add("")
    rows = []
    for label, sig in (("RD 原始", "RD"), ("RevenueSurprise 原始", "RevenueSurprise"), ("RevenueSurprise 加工版", "RevenueSurprise_proc")):
        cl, a27 = st.res(sig, "close"), st.res(sig, "all27")
        rows.append([label, vt(cl[0], cl[1]), vt(a27[0], a27[1]), vt(cl[3], cl[4]), vt(a27[3], a27[4])])
    L.extend(table(["口径", "~close 多空", "~all27 多空", "~close IC×100", "~all27 IC×100"], rows))
    add("")
    add("- **RD**（研发费用 / 总市值，方向 +1）：唯一各项都像样的信号。加工版（生产口径：MAD 去极值 → 申万一级行业 + ln 流通市值中性化 → z 分数）"
        f"仍过线。样本只有 {int(st.ls('RD')[2])} 个月（2018-03..2026-10；研发费用从 FY2017 年报起才普遍披露，"
        f"池内披露率 2017 年 {xrd['2017'] * 100:.1f}% → 2018 年 {xrd['2018'] * 100:.1f}%）。"
        "弱处：市值加权（`all_vw`）和大市值组不显著；SignalDoc 的 `LS Quantile` 是 0.2（五分位），我们用的是十分位。")
    add("- **RevenueSurprise**（单季营收同比的\"意外\"部分 / 过去 8 个季度的波动，方向 +1）：带保留进候选——IS 弱，"
        "和 `rev_yoy` 的秩相关高，去掉增长因子后多空归零、IC 还剩一点。")
    add("- 两个都只是研究候选：没有 `FactorSpec`、没有评估配置、不进 `\"factors\": \"all\"`；要转正需要你同意。"
        "ADR-009 把\"顶部分位 − 股票池等权收益\"列为纯多头的主指标，两个候选在它上面都没到 |t| > 3（见上表\"只做多超额\"列）——"
        "它们过线靠的是多空。")
    add("")

    add("## 8. 和现有因子比")
    add("")
    add("第十一组在同一池子里跑了现有的换手类因子（`data/exp22_turn20_check.txt`）：")
    add("")
    rows = []
    for name, zh in (("turn_20", "换手率"), ("turn_vol_20", "换手波动"), ("amihud_20", "Amihud 非流动性")):
        n, ls, t, exm, ext = ex[name]
        rows.append([f"`{name}`", zh, str(n), vt(ls, t), vt(exm, ext)])
    L.extend(table(["因子", "含义", "月数", "多空 %/月", "只做多超额"], rows))
    add("")
    tr_res = [(s, st.res27(s)) for s in trading.signal if st.res(s, "all27")]
    tr_best = max(tr_res, key=lambda x: x[1][1])
    assert len(tr_res) == 11 and abs(tr_best[1][1]) < 1.96
    add(f"测过的 {len(trading)} 个 OSAP 交易类信号（第十一组 10 个 + BidAskSpread + ShortInterest）没有一个接近它们："
        f"正向最大的是 {best_tr.signal} {vt(best_tr.ls, best_tr.ls_t)}。{len(tr_res)} 个做了残差检验（ShareVol 没做），"
        f"对 27 个因子取残差后多空 t 最大的是 {tr_best[0]} {vt(tr_best[1][0], tr_best[1][1])}，没有一个过 1.96。"
        "这是\"换皮\"之外的另一层结论——OSAP 交易类信号对我们现有换手 / 波动因子的增量是零。")
    add("")

    add("## 9. 数据和口径上的坑")
    add("")
    add(f"- **扩展报表的公告日偏晚**：利润表 FY2005–FY2009 的年报有 {inc['annual_after_deadline_2005_2009'] * 100:.1f}% 公告日晚于"
        f"次年 4 月 30 日，FY2024–FY2025 只有 {inc['annual_after_deadline_2024_2025'] * 100:.1f}%。按公告日定可用性时，"
        "2008-03..2011-02 用的其实是上一财年的报表（陈旧，不是前视）；第十组剔除这段后结论不变。"
        "第十七、十八组改用日历规则（财年 y 从 y+1 年 6 月末起可用），不再依赖这些公告日。")
    rdonly = pd.read_csv(D / "exp21_processed_summary.csv")
    rdonly = rdonly[(rdonly.signal == "OperProfRD_proc_rdonly") & (rdonly.variant == "all_ew") & (rdonly.period == "full")]
    assert len(rdonly) == 1 and int(rdonly.iloc[0].months) == 104
    add(f"- **研发费用披露晚**：池内股票月里能查到研发费用的比例 2017 年 {xrd['2017'] * 100:.1f}%、2018 年 {xrd['2018'] * 100:.1f}%、"
        f"2025 年 {xrd['2025'] * 100:.1f}%（按公告日取最新年报）。RD（只算披露了研发费用的公司）和 RDIPO 从 2018 年前后才有样本；"
        "OperProfRD 的定义是缺失记 0，所以 2018-03 之前对绝大多数公司等于\"经营利润 / 总资产\"，第十组另做了只保留已披露公司的对照"
        f"（{int(rdonly.iloc[0].months)} 个月，多空 {vt(float(rdonly.iloc[0].ls_mean), float(rdonly.iloc[0].ls_t))}），结论不变。")
    add(f"- **生产池里没有上市不满 12 个月的股票**（占比 {f26['pool_share_first_12m'] * 100:.1f}%）：IndIPO（上市 6–36 个月）在池里只剩"
        "\"12–36 个月\"那一半，ExchSwitch 在池内恒为 0，RDIPO 凑不够事件组；第十四组另建了\"全部上市 A 股\"口径，结论见该组报告。")
    add("- **融券数据 2013-01 起，且 2023-10 后监管连续收紧**（保证金比例 50%→80%→100%、2024-01 暂停限售股出借、2024-07 暂停转融券），"
        "2024 年后的样本含义不同。")
    add("- **申万三级行业名的时点覆盖不足**：按月末当时有效的分类查，2006–2020 只有 30–47% 的池内股票有三级名，2022 年起才接近 100%；"
        "第十七组的 Herf 系列主口径是拿最新三级名回推，只能当参考。")
    add("- **美股口径在 A 股退化**：zerotrade 的零成交日恒为 0；ShareVol 的阈值（3 个月换手 > 10% / < 5%）让 88–99% 的股票落进同一档；"
        "DivOmit 的\"漏付\"多半是已公告未除权。")
    add("- **OSAP 源码到第十八组才拿到**（GitHub API 的 tarball，commit `9f05339`）；前十七组的定义来自 SignalDoc 的文字描述，"
        "第十八组据此纠正了三处假设。")
    add("")

    add("## 10. 没测的 86 个和原因")
    add("")
    rows = []
    for cat in CATS:
        rows.append([cat, str(int((unt["Cat.Data"] == cat).sum()))])
    L.extend(table(["类别", "没测"], rows))
    add("")
    add("### 10.1 会计类 51 个")
    add("")
    add(f"- **{len(own)} 个是我们现有 27 因子的 OSAP 原版**："
        + "、".join(f"{k}（`{v}`）" for k, v in sorted(own.items())) + "。")
    add(f"- **{len(var)} 个是已测信号或现有因子的变体**：")
    for k, v in sorted(var.items()):
        add(f"  - `{k}`：{v}")
    add(f"- **{len(imp)} 个当时记为缺字段或\"定义见源码\"**：")
    for k, v in sorted(imp.items()):
        add(f"  - `{k}`：{v}")
    add("")
    add("  其中 `EquityDuration`、`MS`、`AnalystValue` / `AOP` / `PredictedFE` 的\"see code\"在 12-30 拿到源码后已经不成立："
        "前两个的输入字段我们年报里就有（源码里缺失的广告费、研发费用按 0 处理），后三个要 IBES 预测。"
        "按你 12-30 的决定，这几个都没有再验证。第十七组报告里\"会计类我们数据能做的约 30 个\"是第十三组的估计，"
        "12-30 的逐个核对（`exp29_inventory.py`）才是这里的口径。")
    add(f"- **1 个样本内做不了**：`RDAbility`——{acc['new_note']['RDAbility']}；要研发费用 8 年窗口，"
        f"FY{acc['rd_ability_first_fy']} 才够、{acc['rd_ability_month']} 才可用。")
    add("")
    add("### 10.2 分析师类 11 个")
    add("")
    L.extend(table(["信号", "缺什么"], [[s, UNTESTED_ANALYST[s]] for s in u_an]))
    add("")
    add("要正经测这一类需要一致预期历史（朝阳永续 / Wind / Choice）；你 12-29 定：先不买。")
    add("")
    add("### 10.3 期权类 9 个")
    add("")
    add("、".join(f"`{s}`" for s in u_op) + "：全部是个股期权信号（个股认购 / 认沽隐含波动率、个股期权成交量 ÷ 股票成交量），"
        "A 股场内没有个股期权（上交所 5 只 ETF、深交所 4 只 ETF、中金所 3 个股指产品），ETF 期权不能替代。")
    add("")
    add("### 10.4 小类别 15 个")
    add("")
    L.extend(table(["信号", "类别", "缺什么"], [[s, st.meta.loc[s, "Cat.Data"], UNTESTED_SMALL[s]] for s in u_sm]))
    add("")

    add("## 11. 局限和没做的")
    add("")
    add("- 全部是生产池等权多空的**原始信号**；加工版（生产口径）只对 RD、RevenueSurprise、ChTax、DelDRC、OperProfRD、"
        "MomSeason06YrPlus 六个做过。")
    add("- 残差检验是探索性的，不在 ADR-009 闸门里；OLS 用秩做，结果对选哪些因子敏感。取值很少的信号不能用它：组内的残差排序"
        "正好是拟合值排序的镜像（这次复核时逐月逐组算过，不在生成脚本里：OScore、ShareVol、RIO_MB、RIO_Turnover、RIO_Volatility、PS、"
        "MomVol 的组内秩相关全部是 −1.0000；ShareRepurchase 是第十八组报告里算的，也是 −1.0000），量的其实是因子。"
        "ShareRepurchase 改用\"把因子效应从收益里扣掉\"的口径，RIO_MB 改用连续口径；OScore、ShareVol、PS、MomVol、RIO_Turnover、"
        "RIO_Volatility 没有另做，所以这几行的\"残差\"一栏不能当增量读。")
    acc_f = f[f.category == "Accounting"].copy()
    acc_f["months"] = [st.ls(s)[2] for s in acc_f.signal]
    short = acc_f[acc_f.months <= 115]; long_ = acc_f[acc_f.months > 115]
    assert len(acc_f) == 46 and len(short) == 22 and len(long_) == 24
    very_short = short[short.months < 104].sort_values("months")
    m106 = sorted(short[short.months == 106].signal)
    add(f"- 会计类 {len(acc_f)} 行里 {len(short)} 行只有 {int(short.months.min())}–{int(short.months.max())} 个月"
        f"（{int((short.months == 104).sum())} 行是 104 个月，从 2018-03 起；"
        + "、".join(f"{r.signal} {int(r.months)}" for _, r in very_short.iterrows())
        + f"；{' / '.join(m106)} 是 106），另外 {len(long_)} 行有 {int(long_.months.min())}–{int(long_.months.max())} 个月"
        "（第十、十八组用扩展报表）。和美国原文的 30–50 年样本不能比。")
    add("- 收益口径是开盘到开盘（`ret_1m_oo`），OSAP 原文是收盘到收盘。")
    exs = sorted(((s, st.ex(s)) for s in fam.signal if abs(st.ex(s)[1]) > 3), key=lambda x: -x[1][1])
    ex_pos = [(s, e) for s, e in exs if e[0] > 0]; ex_neg = [(s, e) for s, e in exs if e[0] < 0]
    assert len(exs) == 9 and len(ex_pos) == 2 and len(ex_neg) == 7
    add(f"- 闸门用在多空 t 上。ADR-009 把\"顶部分位 − 股票池等权收益\"列为纯多头的主指标；按它算，家族 {len(fam)} 行里 |t| > 3 的只有 "
        f"{len(exs)} 行：正向 {len(ex_pos)} 行（{'、'.join(f'{s} {vt(e[0], e[1])}' for s, e in ex_pos)}），"
        f"反向 {len(ex_neg)} 行（{'、'.join(f'{s} {vt(e[0], e[1])}' for s, e in ex_neg)}）；两个候选也都没到 3（见 §7 的表）。")
    add("- 这些回测没有登记到 ADR-009 的实验登记（`artifacts/registry.sqlite` 里是 9 月和 12-26 的因子评估）；"
        "IS / OOS 的划分是各批自己定的 2021-2023 / 2024-2026，不是登记的样本内 / 样本外区间。")
    rm, cd = months_before_2021("ResidualMomentum", "exp14"), months_before_2021("CompositeDebtIssuance", "exp16")
    assert rm == (80, 10) and cd == (56, 0)
    add(f"- 家族里有两行不满足第十二组起才写进脚本的样本规则：ResidualMomentum（{rm[0]} 个月，2021 年前 {rm[1]} 个月）和 "
        f"CompositeDebtIssuance（{cd[0]} 个月，2021 年前 {cd[1]} 个月）。两行都不显著"
        f"（{vt(*st.ls('ResidualMomentum')[:2])}、{vt(*st.ls('CompositeDebtIssuance')[:2])}），不影响结论。")
    add("- 没有测的 86 个按 12-30 的决定不再验证；分析师类要买数据才能测。")
    add("- 候选因子 RD、RevenueSurprise 没有实现成 `FactorSpec`，没有评估配置。")
    add("")

    add("## 12. 文件索引")
    add("")
    rows = []
    for n in range(14, 31):
        grp, date, what, doc = BATCH_INFO[n]
        scripts = sorted(Path(p).name for p in glob.glob(str(HERE / f"exp{n}_*.py")))
        file, _, section = doc.partition(" §")
        rows.append([grp, date, what, f"`docs/research/{file}-2026-12.md`" + (f" {section}" if section else ""),
                     "、".join(f"`{s}`" for s in scripts) or "—"])
    L.extend(table(["组", "日期", "内容", "报告", "脚本（`research/factor_check/`）"], rows))
    add("")
    add("其他：`docs/research/factor-check4-2026-12.md`（方法移植）、`factor-check-data-supplement-2026-12.md`（12-28 数据补齐）、"
        "`research/osap/SignalDoc.csv`；服务器只读导出脚本 `export_group3.py`–`export_group9.py`，"
        "外部数据抓取 / 转换脚本 `fetch_*.py`、`convert_*.py`。结果文件都在 `research/factor_check/data/`（不入 git）。")
    add("")
    add("入库：第四组及之前 `468beb3`，第五至十三组 `dcdd5d6`，第十四至十六组 `56055d4`；第十七、十八组和本总结随 12-30 的提交入库。")
    return "\n".join(L) + "\n"


def main() -> None:
    st = Store()
    text = render(st)
    if "--stdout" in sys.argv:
        sys.stdout.write(text)
        return
    OUT.write_text(text, encoding="utf-8", newline="")
    n_lines = text.count("\n")
    n_tables = sum(1 for l in text.split("\n") if l.startswith("| "))
    print(f"wrote {OUT} ({n_lines} lines, {n_tables} table lines, {len(text.encode('utf-8')) / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
