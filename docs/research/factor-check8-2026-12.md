# 因子体检第八组：RD 加工版 + OSAP 可选信号（2026-12-27）

来源：你 12-27 说"先把 RD 做我们的加工版，然后再测一次。然后在测原清单剩下的可选信号。"本组两件事：

1. **RD 加工版（exp17）**：第三批唯一过 ADR-009 闸门的 RD（研发费用 / 总市值），按生产口径（去极值 → 申万一级行业 + ln 流通市值中性化 → z 分数 → 方向）重做，再用同一口径回测。
2. **原清单剩下的 6 个可选信号（exp18）**：EarningsSurprise、RevenueSurprise、ChTax、CompEquIss、NetEquityFinance、ShareIss5Y。见 `docs/research/factor-check7-2026-12.md` §9 的待办。

脚本 `research/factor_check/exp17_rd_processed.py`（RD 加工版）、`exp18_osap_optional.py`（6 个信号 + 回测）、`exp18_diag.py`（IC、换手、相关）、`exp18_incr.py`（秩残差增量检验）；数据 `data4/` 新增 `fin_income_q.csv`（季度利润表，含一季报 / 中报 / 三季报 / 年报，一般行业 G，221,471 行，服务器只读查询经 ssh 标准输出拉回，不入 git）。输入 `data/panel.npz`、`data3/daily_close.npz`、`data/exp16_raw.npz`、`data4/`。输出在 `data/`：`exp17_rd_processed.npz`、`exp17_monthly.csv`、`exp17_summary.csv`、`exp17_deciles.csv`、`exp17_ic.csv`、`exp17_ic_summary.csv`、`exp17_corr_existing.csv`、`exp17_log.txt`；`exp18_signals.npz`、`exp18_monthly.csv`、`exp18_summary.csv`、`exp18_deciles.csv`、`exp18_bh_ls.csv`、`exp18_ic.csv`、`exp18_ic_summary.csv`、`exp18_bh_ic.csv`、`exp18_corr_existing.csv`、`exp18_corr_signals.csv`、`exp18_incr.csv`、`exp18_bh_combined.csv`、`exp18_bh_combined_osap.csv`、`exp18_log.txt`、`exp18_diag_log.txt`、`exp18_incr_log.txt`。

## 结论先说

1. **RD 加工版仍干净地过 ADR-009 闸门，继续记候选因子。** 全样本等权十分位多空 +0.96%/月（t 3.40，胜率 67.3%），只做多超额 +0.58（t 2.94），IC 3.87%（t 5.53，胜率 67.3%），换手 20.2%。比原始版略弱（原始 +1.26，t 3.67；IC 4.07，t 4.56）但结论不变；三个子期多空 0.77（2.18）/ 1.48（2.79）/ 0.61（1.03），IC 2.45（2.54）/ 5.17（3.54）/ 3.91（3.36）。短板没变：`all_vw` 0.31（0.67）、`large_ew` 0.45（1.14）；中性化后和价值的重叠反而更高（`sp_ttm` 51.5，原始 41；`bp` 40.9，原始 32；和 `RD_raw` 76.5）。
2. **六个可选信号按 ADR-009 字面只有 RevenueSurprise 过线（|t|>3：多空 +1.18，t 3.38；批内 BH q 0.004，累计 36 个 q 0.013）；ChTax 靠 BH q 过线（批内 0.013、累计 0.038，t 2.86）；EarningsSurprise 没过（t 2.04，批内 q 0.082，累计 0.185）；CompEquIss、NetEquityFinance（代理版）、ShareIss5Y 都没过。** 全样本等权多空（方向已按 OSAP Sign 乘好，%/月，NW t）：RevenueSurprise +1.18（3.38）、ChTax +1.06（2.86）、EarningsSurprise +0.77（2.04）、ShareIss5Y +0.33（1.33）、CompEquIss −0.06（−0.12）、NetEquityFinance −0.06（−0.17）。
3. **RevenueSurprise（单季营收同比的"意外"部分 / 历史波动）：过线，记候选，但带保留。** 只做多超额 +0.59（t 2.54），IC 1.92%（t 3.01），换手 28.5%；2018–2020 +1.00（3.01）、2021–2023（IS）+0.62（0.91）、2024–2026 +1.96（3.10）；IC 2.81 / 0.46 / 2.58；`all_vw` 0.76（1.75）、`ex20_ew` 1.17（2.99）、`large_ew` 0.82（1.82）。**但**和 `rev_yoy` 相关 58.5、`dni_yoy` 31.3、`ni_yoy` 29.9、`mom_12_1` 16.1；对 `rev_yoy`+`ni_yoy`+`dni_yoy` 取秩残差后多空 0.42（t 2.14）、IC 1.27（3.24），对全部 27 个现有因子取残差 0.29（t 1.69）、IC 1.17（3.29）——增量主要在 IC 上，多空被砍掉约三分之二，IS 不显著。大半是业绩增速的另一种写法。
4. **ChTax（单季所得税同比 / 两年前总资产）：靠 BH q 过线，但只记录、不记候选。** 多空 +1.06（t 2.86，胜率 60.2%），只做多超额 0.30（1.05），IC 2.34%（2.72），换手 25.6%；2018–2020 +2.19（3.08）、IS −0.11（−0.20）、OOS +1.21（2.22）；IC 5.40 / −0.22 / 2.08；`all_vw` 1.02（1.97）、`ex20_ew` 0.88（2.17）、`large_ew` 0.89（1.81）。和 `ni_yoy` 47.7、`dni_yoy` 41.8、`rev_yoy` 37.2 相关；残差多空 0.27（1.44）/ 0.35（1.69）、IC 1.01（2.09 / 2.54）。OSAP 原口径是 3 个月持有，我们按月。IS 归零、大半被增长因子解释，和第三批 OScore 的处理一致。
5. **EarningsSurprise 不成立**：多空 +0.77（t 2.04，批内 q 0.082），IC 1.66（2.15）；收益全在 2018–2020（+1.34，t 3.73）和 2024–2026（+1.03，1.50），IS −0.02（−0.02）；和 `ni_yoy` 60.0、`dni_yoy` 50.4、`rev_yoy` 33.0 高度重叠（和 RevenueSurprise 44、ChTax 46）。
6. **CompEquIss（市值增长 − 60 个月买入持有收益）：全样本归零，三期方向翻转。** 多空 −0.06（t −0.12），IC 0.05；2018–2020 +1.99（t 2.70，IC 5.18 / 3.10）、2021–2023 −2.02（t −3.40，IC −3.61 / −2.74）、2024–2026 −0.16（−0.18）。OSAP 方向（增发多为差）只在 IS 那三年成立，不翻符号、不做。和 `bp` −31.4、`ln_float_mcap` −22.5、`sp_ttm` −20.9、`roe_ttm` 27.5、`roa_ttm` 26.4。
7. **NetEquityFinance（净股权融资 / 平均总资产，代理版）不成立，IC 和十分位多空打架。** 多空 −0.06（t −0.17），IC 2.97%（t 4.07，胜率 67.3%）——IC 正而多空为零，因为分布是"两头翘"：D1（信号最小 = 净股权融资最多）77% 是 |比值| > 0.1 的大额事件（增发 / 首发），D3–D4 有 50–70% 是 0（既没增发也没回购分红）；十分位 D1 0.41、D2 0.17、D3 −0.15、D4 −0.27、D5 0.17、D6 0.49、D7 0.43、D8 0.63、D9 0.40、D10 0.34——中间单调、两头翘起。2024–2026 D1（增发多）反而跑赢（1.86% vs D10 0.82%）；对 `dy_ttm`+`roa_ttm`+`leverage` 取残差后多空 −0.19（−0.69）、OOS −1.04（−2.72）。本质是高分红 / 回购 = 现金牛，和 `dy_ttm` 37.7、`roa_ttm` 28.0、`leverage` 22.9。
8. **ShareIss5Y（送转复权后 5 年股本增长）：不成立。** 多空 +0.33（t 1.33），IC 1.01（1.64）；`all_vw` 0.63（1.84）；三期 0.44 / 0.67 / −0.16；和所有现有因子 |相关| ≤ 7——最"新"但没有预测力。和 CompEquIss 33、NetEquityFinance 26。
9. **累计 BH（36 个 = 前 30 + 这 6 个，`data/exp18_bh_combined.csv`）**：多空 q —— RD 0.009、RevenueSurprise 0.013、OScore 0.037、ChTax 0.038、PS 0.103、OPLeverage 0.146、AssetGrowth / EarningsSurprise 0.185、DelEqu / LRreversal / ResidualMomentum_MKT 0.25–0.26、ShareIss5Y 0.470，其余 ≥ 0.50；IC q —— RD 0.000、OScore 0.000、NetEquityFinance 0.001、CBOperProf 0.001、PS 0.004、RevenueSurprise 0.013、EntMult 0.018、ChTax 0.023、EarningsSurprise 0.087、ShareIss5Y 0.204。OSAP 口径 34 个（去掉两个对照）数字几乎一样（RS 0.0125、ChTax 0.0360、ES 0.175）。
10. **结论**：RD 加工版确认（候选）；RevenueSurprise 过闸门、记候选（带保留：IS 弱、和业绩增速因子重叠 58%）；ChTax 只记录；EarningsSurprise、CompEquIss、NetEquityFinance、ShareIss5Y 不做。**12-27 晚追加（见 §11）**：你决定 RD 保持候选、RevenueSurprise 进候选名单、ChTax 试 3 个月持有；加工版重测后 RevenueSurprise 仍过线（t 3.49）但残差归零，ChTax 加工版变弱（t 2.35）、3 个月持有也不显著（t 2.67），仍只记录。

## 1. RD 加工版（exp17）

**做法**（逐行照搬生产 `src/quant_system/features/processing.py`，和 `build_panel.py` 建 `panel.npz` 的 27 个因子完全一样）：在池内（universe）且原始值有限、ln 流通市值有限的股票里，每月：

1. 去极值：中位数 ± 3 × 1.4826 × MAD（MAD = 0 时退回 1% / 99% 分位截断）；
2. 中性化：对申万一级行业哑变量（`np.unique` 分组，不分单独截距，未分类 −1 自成一组）+ 中心化的 ln 流通市值做 OLS 取残差（|残差| ≤ 1e-10·max|x| 的置 0）；
3. z 分数，乘方向（RD +1）。

行业 = 申万一级（`data3/daily_close.npz` 的 `ind2_names` 前 6 位数字，即申万二级名称里的行业代码）；ln 流通市值 = log(`panel.npz` 的 `float_cap`)；最少 30 只。原始 RD = `research_expense / (uclose_m × total_shares)`（exp16 的 `RD`，缺失删掉，只算披露了研发费用的公司）。

**和生产的两点差别**：① 行业是"申万二级名称前 6 位"近似的申万一级（生产用 `industry_sw.l1_code`）；② RD 不在 `panel.npz` 的 27 个现有因子里，这是它第一次以加工后的形态出现在评估里。评估口径与 exp16 完全相同（池子、`ret_1m_oo`、十分位等权多空、NW t 3 阶、四个变体、四个期间）。

**原始 vs 加工版（全样本，all_ew）**：

| 口径 | 多空 %/月 | t | 胜率% | 多头均值 | 超额 | t | 超额胜率% | IC×100 | IC t | 换手% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| RD 原始（exp16） | 1.26 | 3.67 | 63.5 | 0.92 | 0.60 | 2.37 | 57.7 | 4.07 | 4.56 | 18 |
| RD 加工版（exp17） | 0.96 | 3.40 | 67.3 | 0.90 | 0.58 | 2.94 | 66.3 | 3.87 | 5.53 | 20 |

（加工版 full all_ew 多空 t 3.396 两侧 p = 0.0007，IC t 5.531 两侧 p = 3.2e-08。）

**四个变体（全样本，多空 %/月，括号 NW t）**：

| 口径 | all_ew | all_vw | ex20_ew | large_ew |
|---|---:|---:|---:|---:|
| RD 原始 | 1.26 (3.67) | 0.39 (0.82) | 1.04 (3.11) | 0.81 (2.03) |
| RD 加工版 | 0.96 (3.40) | 0.31 (0.67) | 0.73 (2.26) | 0.45 (1.14) |

只做多超额（all_ew）：原始 +0.60（2.37）→ 加工版 +0.58（2.94）；加工版 all_vw +0.28（1.01）、ex20_ew +0.47（2.27）、large_ew +0.27（1.06）。

**分期间（all_ew，多空 %/月，括号 NW t）**：

| 口径 | 2018–2020 | 2021–2023（IS） | 2024–2026（OOS） |
|---|---:|---:|---:|
| RD 原始 | 0.36 (0.68) | 1.54 (2.91) | 1.87 (2.82) |
| RD 加工版 | 0.77 (2.18) | 1.48 (2.79) | 0.61 (1.03) |

只做多超额（加工版）：2018–2020 +0.32（1.23）、2021–2023 +0.99（3.33）、2024–2026 +0.40（0.93）；all_vw：−0.08（−0.13）/ 1.28（1.41）/ −0.31（−0.37）；large_ew：0.01（0.02）/ 1.26（1.57）/ 0.05（0.06）。

IC（×100，括号 NW t）：原始 1.37（0.88）/ 5.56（3.35）/ 5.18（3.99）；加工版 2.45（2.54）/ 5.17（3.54）/ 3.91（3.36）。

**十分位（加工版，all_ew，全样本，%）**：−0.06 / 0.35 / 0.14 / 0.33 / −0.09 / 0.11 / 0.28 / 0.42 / 0.86 / 0.90（D10−D1 0.96）；原始 −0.34 / −0.10 / −0.01 / 0.29 / 0.28 / 0.33 / 0.51 / 0.45 / 0.91 / 0.92（1.26）。去极值把 D1 从 −0.34 抬到 −0.06，价差主要来自 D9–D10。

**和现有 27 个加工后因子的截面秩相关（%，全样本月均，`data/exp17_corr_existing.csv`）**：

| 因子 | 相关 | 因子 | 相关 | 因子 | 相关 |
|---|---:|---|---:|---|---:|
| RD_raw（原始 RD） | 76.5 | sp_ttm | 51.5 | bp | 40.9 |
| leverage | −24.5 | ivol_60 | 23.8 | amplitude_20 | 23.2 |
| cfp_ttm | 23.0 | vol_60 | 21.9 | mom_12_1 | −21.7 |
| roa_ttm | −18.8 | ep_ttm | 16.5 | dy_ttm | 16.0 |
| max_20 | 14.9 | mom_6_1 | −14.8 | turn_20 | 14.5 |
| rev_yoy | −13.3 | gross_margin_ttm | −12.7 | turn_vol_20 | 11.9 |
| roe_ttm | −11.8 | accruals | 9.6 | ni_yoy | −8.6 |
| dni_yoy | −8.4 | rev_1m | 6.8 | high_52w | −6.7 |
| amihud_20 | 2.5 | pv_corr_20 | −2.2 | ln_float_mcap | 1.0 |
| abn_turn | 0.8 | | | | |

中性化后和价值因子的相关比原始版高（`sp_ttm` 41 → 51.5、`bp` 32 → 40.9、`leverage` −19 → −24.5、`mom_12_1` −18 → −21.7），和 `ln_float_mcap` 从 2 降到 1.0（市值暴露被中性化掉了）。所以加工版"更干净"（市值、行业暴露归零）但更"价值"；t 值多空从 3.67 降到 3.40，IC t 从 4.56 升到 5.53。

## 2. 六个可选信号：定义与和 OSAP 的差别

**数据**：`data4/fin_income_q.csv` 是 `fin_income` 表一般行业（company_type = G）的全部行（一季报 53,400 / 中报 56,738 / 三季报 55,276 / 年报 56,056，共 221,471 行；report_date 2016-03-31..2026-09-30；basic_eps / revenue / income_tax 覆盖率约 98–99%；version 1: 220,596、v2: 872、v3: 2；notice_date 无空值，另有 update_date）。A 股利润表是**年内累计**：一季报 = Q1，中报 = Q1+Q2，三季报 = Q1..Q3，年报 = Q1..Q4；单季 = 本年累计 − 上一期累计（Q1 直接取一季报）。时点按 ADR-004：version 1 从 notice_date，version ≥ 2 从 max(notice_date, update_date)；每个月末取"可用日 ≤ 月末交易日"的最新报告，`qstar` = 最新可用季度。

字段映射（Compustat → 我们的字段）：

| Compustat | 我们的字段 | 说明 |
|---|---|---|
| epspxq | basic_eps（单季） | 累计差得到单季；基本每股收益 |
| revtq | revenue（单季） | 累计差得到单季 |
| txtq | income_tax（单季） | 累计差得到单季；所得税费用 |
| cshprq | share_capital.total_shares（报告期日期当天的股本） | 季末总股本 |
| at | fin_balance_fy.total_assets（年报） | 年度总资产，按年报公告日可用 |
| prc | uclose_m | 月末未复权收盘 |
| ret | `data3/daily_close.npz` 的 close（后复权）月收益 | 60 个月买入持有 |
| mve_c | uclose_m × total_shares | 总市值（含限售） |
| shrout | share_capital.total_shares | 原始总股本 |
| cfacshr | share_capital 纯送转行的 ratio 累乘 | change_reason 全部是"送股上市 / 转增股上市"的行（14,018 行），ratio = total_shares / 上一行 total_shares，> 1 才计 |
| sstk / prstkc / dv | 代理：share_capital 的 Δtotal_shares × 当月月末收盘价；dividends 的 cash_per_10 / 10 × total_shares | 现金流表没有 sstk / prstkc / dv 分项 |

| 信号 | OSAP 原定义（按仓库 `Predictors/*.py` 逐行对照） | 我们的实现 | 差别 |
|---|---|---|---|
| EarningsSurprise | Foster, Olsen & Shevlin (1984)；Sign +1；Filter abs(prc) > 5；LS 0.1、1 个月；1974–1981；Return 2.975（无 t 值）。季度 EPS（epspxq）放到月度网格：GrTemp = eps − eps_lag12（12 个月）；Drift = GrTemp 在 lag 3, 6, …, 24 个月（8 个季度）的均值；ES = GrTemp − Drift；SD = ES 在 lag 3..24 个月的标准差（ddof=1，skipna）；信号 = ES / SD；SD 为 NaN 或 ≤ 1e-10 删掉 | 单季 basic_eps：GrTemp = sq[q] − sq[q−4]；Drift = 前 8 个季度 GrTemp 的均值（skipna）；SD = 前 8 个季度 ES 的标准差（ddof=1，skipna）；ES / SD；uclose_m ≥ 5 过滤；`qstar` 用公告日时点 | OSAP 月度网格统一 3 个月滞后，lag 3, 6, …, 24 个月 ≈ 季度 lag 1..8；我们用公告日时点，季报一公告就能用（更早）；允许部分历史（两边都是 skipna）；eps 用 basic_eps（OSAP 的 epspxq 是基本 EPS 扣非经常性项目，接近） |
| RevenueSurprise | Jegadeesh & Livnat (2006)；Sign +1；价格 ≥ 5；LS 0.2、1 个月；1987–2003；Return 无 t 值。revps = revtq / cshprq（单季营收 / 季度普通股股本）；之后同 EarningsSurprise 的 Drift / SD；SD > 1e-8 | revps(q) = 单季 revenue / 季末 total_shares（报告期日期当天）；之后同 EarningsSurprise；SD > 1e-8；uclose_m ≥ 5 | cshprq 用季末总股本；其余同上 |
| ChTax | Thomas & Zhang (2011)；Sign +1；LS 0.1、3 个月；1977–2006；Return 1.3、t 11.26。(txtq − l12_txtq) / l12_at，at = 年度总资产（m_aCompustat 月度，6 个月滞后）；OSAP 网格里分母 = FY(year(q) − 2) 的年度总资产 | (单季 tax[qstar] − 单季 tax[qstar−4]) / total_assets(FY year(qstar) − 2)；分母报表按年报公告日可用 | 持有期 3 个月 → 我们按月（1 个月持有）；分母 FY(y−2) 相同；时点用公告日 |
| CompEquIss | Daniel & Titman (2006)；Sign −1；Filter abs(prc) > 5；1 个月；1968–2003；t 4.39。tempIdx = cumprod(1 + ret)；tempBH = (Idx_t − Idx_{t−60}) / Idx_{t−60}；CompEquIss = log(mve_c / mve_c_lag60) − tempBH | mve = uclose_m × total_shares；60 个月收益来自后复权月收盘（要求 60 个月全有限）；bh = ∏(1+ret) − 1；log(mve[k] / mve[k−60]) − bh；mve > 0；uclose_m ≥ 5 | mve 用总股本（含限售）；收益用后复权收盘（含分红再投）；没有单独的拆股 / 送转复权问题（后复权已处理） |
| NetEquityFinance | Bradshaw, Richardson & Sloan (2006)；Sign −1；12 个月；1971–2000；Return 0.93、t 3.82。(sstk − prstkc − dv) / (0.5·(at + l12_at))；|比值| > 1 设缺失 | **代理**：发行 = Σ（Δtotal_shares > 0 且 change_reason 含 增发/配股/首发/股权激励/期权行权/自主行权/债转股/可转债/可交换债/限制性股票/战略配售/网下配售/配售/超额配售/权证行权/增资/吸收合并 且不含 回购）× 当月月末 uclose；回购 = Σ（Δtotal_shares < 0 且含 回购）× |Δ| × 价格；分红 = Σ cash_per_10 / 10 × total_shares（ex_date 在 (fy−1)-12-31 .. fy-12-31）；比值 = (发行 − 回购 − 分红) / (0.5·(at_fy + at_{fy−1}))；|比值| > 1 设缺失；年报公告日更新 | 现金流表没有 sstk / prstkc / dv 分项：发行 / 回购按股本变动 × 当月月末价估算（不是实际发行价）；只认含"回购"的减股；分红按除权日在财年内的现金分红；一年更新一次（年报公告日） |
| ShareIss5Y | Daniel & Titman (2006)；Sign −1；12 个月；1968–2003；t 4.39。temp = shrout × cfacshr；(l5_temp − l65_temp) / l65_temp | total_shares(k−5) / [total_shares(k−65) × cfac(k−5) / cfac(k−65)] − 1；cfac 来自 share_capital 纯送转行 | 没有单独拆股事件；change_reason 混合了送转和其他原因的行（56 行）不复权；送转因子用 share_capital 相邻两行股本比（和 dividends 的 bonus/transfer 因子对得上） |

**评估口径**（与 exp1/exp6/exp8/exp14/exp15/exp16 相同）：池子 = `panel.npz` 的 universe（1,800 只流动性池）；收益 = `ret_1m_oo`；信号是原始值（没有做去极值 / 行业+市值中性化 / 标准化）；十分位等权多空 = 最高信号十分位 − 最低信号十分位（信号已乘 Sign，D10 = OSAP 认为最好的一端）；只做多超额 = D10 − 池等权；NW t（3 阶 Bartlett）；四个变体：`all_ew`（主）、`all_vw`、`ex20_ew`（剔流通市值最小 20%）、`large_ew`（流通市值前 1/3）；期间：全样本 2018-01..2026-12、2018–2020（前参照）、2021–2023（IS）、2024–2026（OOS）。覆盖：EarningsSurprise / RevenueSurprise / NetEquityFinance 2018-03 起 104 个月，ChTax 2018-04 起 103 个月（要 FY(y−2) 的资产，FY2016 年报起），CompEquIss / ShareIss5Y 2011-06 起 185 个月（评估从 2018-01 起，106 个月）。**说明**：手算核对 600519 时发现 exp18 第一版的 SD 用到的滞后漂移项被截断（只回看了 12 个季度，8 个滞后里只有 7 个能算），已把回看窗口改为 20 个季度重跑；下面是重跑后的数字（600519 2025Q1 的 ES 手算 −0.209 / 程序 −0.2087，2025Q3 −2.827 / −2.827，ChTax 2025Q1 0.00354 / 0.003540，ShareIss5Y 2026-10 0.00487 / 0.004869，CompEquIss 2026-11 原始 −0.1587 乘 −1 后 0.1588 / 0.15877；NetEquityFinance 2025-04 起 0.2407，对应茅台 FY2024 两次分红 68.8bn / 平均总资产 285.8bn = 0.2408）。

## 3. 全样本结果（all_ew，十分位多空与只做多超额，%/月）

| 信号 | 月数 | 多空 | t | 胜率% | 多头均值 | 超额 | t | 超额胜率% | IC×100 | IC t | 换手% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| EarningsSurprise | 104 | 0.77 | 2.04 | 52.9 | 0.77 | 0.51 | 2.07 | 58.7 | 1.66 | 2.15 | 31 |
| RevenueSurprise | 104 | 1.18 | 3.38 | 62.5 | 0.86 | 0.59 | 2.54 | 57.7 | 1.92 | 3.01 | 28 |
| ChTax | 103 | 1.06 | 2.86 | 60.2 | 0.61 | 0.30 | 1.05 | 54.4 | 2.34 | 2.72 | 26 |
| CompEquIss | 106 | −0.06 | −0.12 | 50.9 | 0.31 | −0.05 | −0.12 | 50.0 | 0.05 | 0.05 | 16 |
| NetEquityFinance | 104 | −0.06 | −0.17 | 50.0 | 0.34 | 0.08 | 0.33 | 53.8 | 2.97 | 4.07 | 14 |
| ShareIss5Y | 106 | 0.33 | 1.33 | 59.4 | 0.25 | 0.04 | 0.25 | 52.8 | 1.01 | 1.64 | 14 |

（多头均值 = D10 即 OSAP 方向的"好"端；池等权均值 = 多头均值 − 超额，约 0.26–0.31%/月（CompEquIss / ShareIss5Y 0.36）。换手 = top decile 下月换掉的股票比例。多空 BH q（批内 6 个）：RevenueSurprise 0.004、ChTax 0.013、EarningsSurprise 0.082、ShareIss5Y 0.274、CompEquIss / NetEquityFinance 0.90。IC BH q：NetEquityFinance 0.0003、RevenueSurprise 0.008、ChTax 0.013、EarningsSurprise 0.047、ShareIss5Y 0.12、CompEquIss 0.96。）

累计 BH（第一批 7 + 对照 3、第二批 8 + 对照 2、第三批 10、第四批 6，共 36 个，`data/exp18_bh_combined.csv`）：多空 q —— RD 0.009、RevenueSurprise 0.013、OScore 0.037、ChTax 0.038、PS 0.103、OPLeverage 0.137、EarningsSurprise 0.185、ShareIss5Y 0.470，其余 ≥ 0.63；IC q —— RD 0.000、OScore 0.000、NetEquityFinance 0.001、CBOperProf 0.001、PS 0.004、RevenueSurprise 0.013、EntMult 0.018、ChTax 0.023、EarningsSurprise 0.087、ShareIss5Y 0.204。OSAP 口径 34 个（去掉 TotalAccruals_CF、ChAssetTurnover_TA 两个对照，`data/exp18_bh_combined_osap.csv`）：RevenueSurprise 0.0125、ChTax 0.0360、EarningsSurprise 0.175、ShareIss5Y 0.444、NetEquityFinance / CompEquIss 0.95。

## 4. 四个变体（全样本，多空 %/月，括号为 NW t）

| 信号 | all_ew | all_vw | ex20_ew | large_ew |
|---|---:|---:|---:|---:|
| EarningsSurprise | 0.77 (2.04) | 0.59 (1.16) | 0.80 (2.09) | 0.83 (1.59) |
| RevenueSurprise | 1.18 (3.38) | 0.76 (1.75) | 1.17 (2.99) | 0.82 (1.82) |
| ChTax | 1.06 (2.86) | 1.02 (1.97) | 0.88 (2.17) | 0.89 (1.81) |
| CompEquIss | −0.06 (−0.12) | 0.16 (0.25) | −0.18 (−0.33) | −0.07 (−0.10) |
| NetEquityFinance | −0.06 (−0.17) | 0.03 (0.06) | −0.09 (−0.23) | −0.12 (−0.25) |
| ShareIss5Y | 0.33 (1.33) | 0.63 (1.84) | 0.43 (1.63) | 0.45 (1.51) |

只做多超额（全样本，all_ew）：RevenueSurprise +0.59（2.54）、EarningsSurprise +0.51（2.07）、ChTax +0.30（1.05）、NetEquityFinance +0.08（0.33）、ShareIss5Y +0.04（0.25）、CompEquIss −0.05（−0.12）。all_vw 的只做多超额：ES +0.35（1.09）、RS +0.29（0.98）、ChTax +0.35（0.91）、CompEquIss +0.14（0.30）、NEF +0.17（0.52）、ShareIss5Y +0.13（0.62）；ex20_ew：RS +0.56（2.19）、ES +0.49（1.93）、ChTax +0.25（0.78）；large_ew：ES +0.49（1.47）、RS +0.34（1.02）、ChTax +0.35（0.88）。

## 5. 分期间（all_ew，多空 %/月，括号 NW t）

| 信号 | 2018–2020 | 2021–2023（IS） | 2024–2026（OOS） |
|---|---:|---:|---:|
| EarningsSurprise | 1.34 (3.73) | −0.02 (−0.02) | 1.03 (1.50) |
| RevenueSurprise | 1.00 (3.01) | 0.62 (0.91) | 1.96 (3.10) |
| ChTax | 2.19 (3.08) | −0.11 (−0.20) | 1.21 (2.22) |
| CompEquIss | 1.99 (2.70) | −2.02 (−3.40) | −0.16 (−0.18) |
| NetEquityFinance | 0.84 (2.55) | 0.00 (0.00) | −1.04 (−1.54) |
| ShareIss5Y | 0.44 (1.37) | 0.67 (1.81) | −0.16 (−0.30) |

IC（×100，括号 NW t）：

| 信号 | 2018–2020 | 2021–2023 | 2024–2026 |
|---|---:|---:|---:|
| EarningsSurprise | 3.32 (4.24) | −0.03 (−0.02) | 1.80 (1.32) |
| RevenueSurprise | 2.81 (3.65) | 0.46 (0.37) | 2.58 (2.43) |
| ChTax | 5.40 (3.64) | −0.22 (−0.16) | 2.08 (1.65) |
| CompEquIss | 5.18 (3.10) | −3.61 (−2.74) | −1.49 (−0.94) |
| NetEquityFinance | 5.00 (6.23) | 2.53 (1.99) | 1.42 (1.05) |
| ShareIss5Y | 2.16 (2.52) | 1.70 (1.69) | −0.94 (−0.86) |

只做多超额（all_ew）：2018–2020 CompEquIss +1.78（2.78）、ChTax +1.28（2.24）、ES +1.10（3.73）、NEF +0.98（3.18）、RS +0.63（2.48）、ShareIss5Y +0.04（0.15）；2021–2023 ShareIss5Y +0.25（0.99）、RS +0.06（0.16）、ES −0.23（−0.55）、NEF −0.29（−0.66）、ChTax −0.79（−2.25）、CompEquIss −1.65（−4.01）；2024–2026 RS +1.11（2.44）、ES +0.70（1.55）、ChTax +0.50（1.22）、ShareIss5Y −0.18（−0.59）、CompEquIss −0.29（−0.34）、NEF −0.42（−1.07）。三个子期里多空都为正的只有 RevenueSurprise（1.00 / 0.62 / 1.96，IS 不显著）和 ShareIss5Y（0.44 / 0.67 / −0.16，都不显著）。

## 6. 十分位平均下月收益（all_ew，全样本，%）

D1 = 信号最小（OSAP 认为最差），D10 = 信号最大（OSAP 认为最好，已乘 Sign）。

| 信号 | D1 | D2 | D3 | D4 | D5 | D6 | D7 | D8 | D9 | D10 | D10−D1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| EarningsSurprise | −0.00 | −0.07 | −0.10 | 0.14 | 0.22 | 0.07 | 0.28 | 0.51 | 0.80 | 0.77 | 0.77 |
| RevenueSurprise | −0.33 | 0.01 | −0.08 | 0.13 | 0.25 | 0.27 | 0.38 | 0.50 | 0.66 | 0.86 | 1.18 |
| ChTax | −0.45 | 0.11 | 0.22 | 0.17 | 0.19 | 0.50 | 0.43 | 0.56 | 0.76 | 0.61 | 1.06 |
| CompEquIss | 0.74 | 0.66 | 0.76 | 0.63 | 0.70 | 0.63 | 0.80 | 0.46 | 0.34 | 0.04 | −0.71 |
| NetEquityFinance | 0.41 | 0.17 | −0.15 | −0.27 | 0.17 | 0.49 | 0.43 | 0.63 | 0.40 | 0.34 | −0.06 |
| ShareIss5Y | 0.16 | 0.38 | 0.45 | 0.59 | 0.44 | 0.75 | 0.54 | 0.54 | 0.44 | 0.56 | 0.40 |

RevenueSurprise 和 EarningsSurprise 大体单调（低端 D1 为负，D8–D10 最高）；ChTax 是 D1 一枝独低（−0.45）、D5 起 0.43–0.76；CompEquIss 是 D1–D7 都在 0.6–0.8、D8–D10 递减（0.46 / 0.34 / 0.04）——全样本负价差主要来自 D10（高市值增长 / 高增发）跑输；NetEquityFinance 中间单调、两头翘（D1 0.41、D10 0.34）；ShareIss5Y 基本平的。

## 7. 和现有 27 个因子的截面秩相关（%，全样本月均）

| 信号 | bp | sp_ttm | dy_ttm | ep_ttm | roa_ttm | roe_ttm | leverage | gross_margin_ttm | accruals | rev_yoy | ni_yoy | dni_yoy | mom_12_1 | ivol_60 | ln_float_mcap |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| EarningsSurprise | −7 | −5 | −11 | −9 | −2 | −2 | 0 | −1 | 5 | 33 | 60 | 50 | 21 | −8 | 0 |
| RevenueSurprise | −7 | −7 | −9 | −7 | 0 | −2 | 0 | 1 | −1 | 59 | 30 | 31 | 16 | −6 | 0 |
| ChTax | −13 | −6 | −6 | 4 | 16 | 18 | 2 | 7 | −1 | 37 | 48 | 42 | 22 | −7 | −7 |
| CompEquIss | −31 | −21 | 7 | 0 | 26 | 28 | 11 | 19 | −2 | 6 | 3 | 3 | 17 | −16 | −23 |
| NetEquityFinance | −1 | −6 | 38 | 20 | 28 | 21 | 23 | 17 | −4 | −3 | −4 | −4 | 1 | 7 | −13 |
| ShareIss5Y | −4 | 0 | 5 | 1 | 0 | −1 | 5 | 4 | 5 | −7 | 0 | 0 | 6 | 2 | 4 |

（完整 27 列在 `data/exp18_corr_existing.csv`。每个信号最大 |相关|：EarningsSurprise `ni_yoy` 60、RevenueSurprise `rev_yoy` 59、ChTax `ni_yoy` 48、CompEquIss `bp` −31、NetEquityFinance `dy_ttm` 38、ShareIss5Y `rev_yoy` −7。）

信号之间（%，全样本月均，`data/exp18_corr_signals.csv`）：

| | EarningsSurprise | RevenueSurprise | ChTax | CompEquIss | NetEquityFinance | ShareIss5Y |
|---|---:|---:|---:|---:|---:|---:|
| EarningsSurprise | — | 44 | 46 | 2 | 1 | 0 |
| RevenueSurprise | 44 | — | 31 | 2 | 1 | −2 |
| ChTax | 46 | 31 | — | 10 | 0 | 1 |
| CompEquIss | 2 | 2 | 10 | — | 27 | 33 |
| NetEquityFinance | 1 | 1 | 0 | 27 | — | 26 |
| ShareIss5Y | 0 | −2 | 1 | 33 | 26 | — |

- 业绩意外簇：ES–ChTax 0.46、ES–RS 0.44、RS–ChTax 0.31——三个都是"季度业绩同比的意外 / 波动"，和 `ni_yoy` / `dni_yoy` / `rev_yoy` 0.30–0.60 重叠。
- 股本簇：CompEquIss–ShareIss5Y 0.33、CompEquIss–NetEquityFinance 0.27、NetEquityFinance–ShareIss5Y 0.26——都和股本变动有关，但各自的预测力不同。
- ShareIss5Y 和现有因子 |相关| ≤ 7，是这 6 个里最"新"的。

### 7b. 去掉现有因子后的残差（`exp18_incr.py`，`data/exp18_incr.csv`）

每个月在池内把信号和现有因子都转成秩，做 OLS 取残差，再按残差十分位等权多空、算 IC（NW t）。`~close` = 只对最相关的 2–3 个现有因子取残差（RevenueSurprise：`rev_yoy`+`ni_yoy`+`dni_yoy`；ChTax：`ni_yoy`+`dni_yoy`+`rev_yoy`；EarningsSurprise：`ni_yoy`+`dni_yoy`；NetEquityFinance：`dy_ttm`+`roa_ttm`+`leverage`；CompEquIss：`bp`+`ln_float_mcap`+`sp_ttm`；ShareIss5Y：`cfp_ttm`+`accruals`+`leverage`），`~all27` = 对全部 27 个现有因子同时取残差。

| 信号 | 口径 | 全样本多空 (t) | 全样本 IC (t) | 2021–2023 多空 (t) | 2024–2026 多空 (t) |
|---|---|---:|---:|---:|---:|
| RevenueSurprise | ~close | 0.42 (2.14) | 1.27 (3.24) | 0.65 (1.98) | 0.55 (1.75) |
| RevenueSurprise | ~all27 | 0.29 (1.69) | 1.17 (3.29) | 0.33 (1.11) | 0.57 (2.09) |
| ChTax | ~close | 0.27 (1.44) | 1.01 (2.09) | 0.19 (0.63) | 0.27 (1.15) |
| ChTax | ~all27 | 0.35 (1.69) | 1.01 (2.54) | 0.84 (2.36) | 0.29 (0.89) |
| EarningsSurprise | ~close | 0.38 (1.36) | 0.93 (1.77) | 0.44 (0.90) | 0.56 (0.98) |
| EarningsSurprise | ~all27 | 0.56 (2.39) | 1.19 (2.48) | 0.72 (1.83) | 0.50 (0.95) |
| NetEquityFinance | ~close | −0.19 (−0.69) | 0.73 (1.31) | −0.19 (−0.40) | −1.04 (−2.72) |
| NetEquityFinance | ~all27 | −0.30 (−1.10) | 0.47 (0.97) | 0.06 (0.15) | −1.32 (−2.84) |
| CompEquIss | ~close | −0.02 (−0.08) | 0.34 (0.49) | −0.39 (−0.78) | 0.27 (0.54) |
| CompEquIss | ~all27 | 0.02 (0.06) | 0.05 (0.09) | −0.47 (−0.73) | 0.67 (1.43) |
| ShareIss5Y | ~close | 0.07 (0.30) | 0.48 (0.86) | 0.36 (1.18) | −0.32 (−0.56) |
| ShareIss5Y | ~all27 | 0.23 (1.12) | 0.42 (0.83) | 0.44 (1.55) | 0.07 (0.16) |

残差多空是探索性检验，不在 ADR-009 闸门里。读法：RevenueSurprise 去掉三个增长因子后多空只剩 0.42（2.14）、IC 1.27（3.24），去掉全部 27 个后 0.29（1.69）、IC 1.17（3.29）——增量在 IC 上还在（t > 3），多空不够；ChTax 残差多空 0.27–0.35（t < 1.7）、IC 1.01（2.1–2.5）；EarningsSurprise 对 27 个取残差后 0.56（2.39）但 IS 0.72（1.83）、OOS 0.50（0.95）；NetEquityFinance 残差为负（OOS −1.04，t −2.72）；CompEquIss、ShareIss5Y 残差归零。

## 8. 每个信号一句话

- **EarningsSurprise**（单季 EPS 的意外 / 历史波动）：多空 +0.77%（t 2.04），IC 1.66%（t 2.15），只做多超额 +0.51（2.07）；2018–2020 +1.34（3.73）→ IS −0.02（−0.02）→ 2024–2026 +1.03（1.50）；和 `ni_yoy` 60、`dni_yoy` 50、`rev_yoy` 33，和 RevenueSurprise 44、ChTax 46；批内 BH q 0.082、累计 0.185。不成立。
- **RevenueSurprise**（单季营收的意外 / 历史波动）：多空 +1.18%（t 3.38），IC 1.92%（t 3.01，胜率 64.4%），只做多超额 +0.59（t 2.54），换手 28%；三期 1.00（3.01）/ 0.62（0.91）/ 1.96（3.10），IC 2.81 / 0.46 / 2.58；`all_vw` 0.76（1.75）、`large_ew` 0.82（1.82）；批内 BH q 0.004、累计 0.013；和 `rev_yoy` 59；对三个增长因子残差 0.42（2.14）、IC 1.27（3.24），对 27 个残差 0.29（1.69）、IC 1.17（3.29）。**过闸门，记候选，带保留：IS 弱、和业绩增速因子重叠近六成。**
- **ChTax**（单季所得税同比 / FY(y−2) 总资产）：多空 +1.06%（t 2.86），IC 2.34%（t 2.72），只做多超额 +0.30（1.05）；2018–2020 +2.19（3.08）→ IS −0.11（−0.20）→ 2024–2026 +1.21（2.22）；`all_vw` 1.02（1.97）；批内 BH q 0.013、累计 0.038（t 2.86 < 3，靠 q 过线）；和 `ni_yoy` 48、`dni_yoy` 42、`rev_yoy` 37，残差多空 0.27–0.35、IC 1.01；OSAP 是 3 个月持有。只记录，不记候选。
- **CompEquIss**（市值增长 − 60 个月买入持有收益）：多空 −0.06%（t −0.12），IC 0.05；2018–2020 +1.99（2.70，IC 5.18）→ IS −2.02（−3.40，IC −3.61）→ 2024–2026 −0.16（−0.18）；和 `bp` −31、`ln_float_mcap` −23、`sp_ttm` −21、`roe_ttm` 28。方向不稳，不做。
- **NetEquityFinance**（净股权融资 / 平均总资产，代理版）：多空 −0.06%（t −0.17），IC 2.97%（t 4.07）——D1 77% 是大额增发、D3–D4 50–70% 是 0，中间单调两头翘；2024–2026 D1 反而跑赢（1.86% vs 0.82%）；和 `dy_ttm` 38、`roa_ttm` 28、`leverage` 23。不成立。
- **ShareIss5Y**（送转复权后 5 年股本增长）：多空 +0.33%（t 1.33），IC 1.01（1.64），`all_vw` 0.63（1.84）；三期 0.44 / 0.67 / −0.16；和所有现有因子 |相关| ≤ 7；和 CompEquIss 33、NetEquityFinance 26。不成立。

## 9. 局限

- **季度数据短**：`fin_income` 最早 2016-03-31（2016 一季报），EarningsSurprise / RevenueSurprise 需要 2 年前的单季（GrTemp 要 q−4，Drift 要 8 个季度、SD 要再往前 8 个季度 → 最远要 qstar−20 个季度，即 5 年），所以 2018-03 起才有 ≥ 200 只；ChTax 要 FY(y−2) 的总资产（FY2016 年报起），2018-04 起 103 个月。IS 只有 36 个月，OOS 34 个月。
- **时点**：用公告日（ADR-004）而不是 OSAP 的统一 3 个月滞后；季报一公告就能用，比 OSAP 早 1–2 个月。version ≥ 2 的重述按 max(notice, update) 可用。我们没有把"公告日当天收盘"和"次日"区分开（月末交易日的月末信号在收盘后才有，评估是下月收益，影响很小）。
- **累计 → 单季的近似**：单季 = 本期累计 − 上期累计（同一年内）；一季报直接取。基本 EPS 是累计值四舍五入到分，单季相减会有 ±0.01 的舍入误差，对 SD 分母有轻微影响（600519 手算和程序差 0.001–0.01 量级）。没有用扣非净利润（库里没有），EPS / 营收 / 所得税都是报表原值。
- **字段缺失导致的近似**（见 §2 表）：NetEquityFinance 没有 sstk / prstkc / dv，代理用"股本变动 × 当月月末收盘价"（不是发行价 / 回购均价），只认含"回购"的减股，分红用 ex_date 在财年内的现金分红；一年才更新一次（年报公告日），所以月间不变化。CompEquIss 的 mve 用总股本（含限售）；后复权收益含分红再投。ShareIss5Y 的送转复权只认 share_capital 里纯"送股上市 / 转增股上市"的行（14,018 行），混合原因的行（56 行）不复权，没有单独拆股事件。
- **ChTax 持有期**：OSAP 原口径 3 个月，我们按月（1 个月持有）评估；这是口径差别，可能低估它的 3 个月效应，但和别的信号可比。
- **信号是原始值**：没有做去极值 / 行业+市值中性化 / 标准化（和 exp14/exp15/exp16 相同）；RevenueSurprise / ChTax 的加工版（像 RD 那样）还没做。
- **残差检验（§7b）是探索性的**，不在 ADR-009 闸门里；OLS 用秩做，结果对权重不敏感但对选哪些因子敏感。
- **多重检验**：36 个信号的累计 BH q 已经算了；批内 6 个的 BH q 只在本批内比较。

## 10. 文件与下一步

- `research/factor_check/exp17_rd_processed.py`：RD 加工版（生产口径的 winsorize / neutralize / zscore）+ 回测 + 相关
- `research/factor_check/exp18_osap_optional.py`：6 个信号构造 + 回测 + BH
- `research/factor_check/exp18_diag.py`：rank IC、换手、和现有因子及信号之间的秩相关
- `research/factor_check/exp18_incr.py`：对最相关的现有因子 / 全部 27 个因子取秩残差后再测
- 数据（不入 git）：`data4/fin_income_q.csv`（服务器只读查询经 ssh 标准输出拉回；`data4/fin_balance_fy.csv`、`share_capital.csv`、`dividends.csv` 沿用 exp16）；`data3/daily_close.npz`（exp14 导出）
- 输出（不入 git）：`data/exp17_rd_processed.npz`、`exp17_monthly.csv`、`exp17_summary.csv`、`exp17_deciles.csv`、`exp17_ic.csv`、`exp17_ic_summary.csv`、`exp17_corr_existing.csv`、`exp17_log.txt`；`data/exp18_signals.npz`、`exp18_monthly.csv`、`exp18_summary.csv`、`exp18_deciles.csv`、`exp18_bh_ls.csv`、`exp18_ic.csv`、`exp18_ic_summary.csv`、`exp18_bh_ic.csv`、`exp18_corr_existing.csv`、`exp18_corr_signals.csv`、`exp18_incr.csv`、`exp18_bh_combined.csv`、`exp18_bh_combined_osap.csv`、`exp18_log.txt`、`exp18_diag_log.txt`、`exp18_incr_log.txt`

**没做的 / 下一步**：
- RevenueSurprise（和 ChTax）的加工版（去极值 → 行业+市值中性化 → z 分数）重测，像 RD 那样；加工后和 `rev_yoy` 的重叠会不会降、IS 会不会变好。
- RD 加工版 vs 原始版的增量检验（对现有 27 个因子取秩残差）：exp16 的残差检验是原始 RD，加工版没做。
- 要不要把 RevenueSurprise 进候选名单（和 RD 一样不进 `"factors":"all"`）、ChTax 要不要再给一次机会（比如 3 个月持有），等你定。
- 原清单（OSAP 331 个）里我们列过的信号到这里全部测完；要不要继续从 331 个里挑下一批，等你定。

## 11. 追加（12-27 晚）：RevenueSurprise / ChTax 加工版与 ChTax 3 个月持有（exp19）

你 12-27 晚说："1. RevenueSurprise 和 ChTax 的加工版再测一次。2. RD 先这样记候选。3. RevenueSurprise 进候选名单，ChTax 试 3 个月持有。"脚本 `research/factor_check/exp19_processed.py`（加工版 + ChTax 3 个月持有）、`exp19_incr.py`（加工版的秩残差）；输出 `data/exp19_processed.npz`、`exp19_monthly.csv`、`exp19_summary.csv`、`exp19_deciles.csv`、`exp19_ic.csv`、`exp19_ic_summary.csv`、`exp19_corr_existing.csv`、`exp19_incr.csv`、`exp19_bh_combined_proc.csv`、`exp19_chtax_3m_monthly.csv`、`exp19_chtax_3m_deciles.csv`、`exp19_chtax_3m_summary.csv`、`exp19_chtax_3m_nonoverlap.csv`、`exp19_log.txt`、`exp19_incr_log.txt`。

**做法**：加工口径与 exp17 完全相同（MAD 3 倍去极值 → 申万一级行业 + ln 流通市值 OLS 中性化 → z 分数；两个信号的方向都是 +1，已乘好）；原始信号来自 `data/exp18_signals.npz`。评估口径与 exp17/exp18 相同。

### 11.1 加工版 vs 原始版（全样本，all_ew）

| 信号 | 口径 | 多空 %/月 | t | 胜率% | 只做多超额 | t | IC×100 | IC t | 换手% | all_vw | ex20_ew | large_ew |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| RevenueSurprise | 原始（exp18） | 1.18 | 3.38 | 62.5 | 0.59 | 2.54 | 1.92 | 3.01 | 28 | 0.76 (1.75) | 1.17 (2.99) | 0.82 (1.82) |
| RevenueSurprise | 加工版（exp19） | 0.96 | 3.49 | 61.5 | 0.55 | 2.56 | 1.55 | 3.35 | 31 | 0.49 (1.20) | 0.93 (2.88) | 0.60 (1.59) |
| ChTax | 原始（exp18） | 1.06 | 2.86 | 60.2 | 0.30 | 1.05 | 2.34 | 2.72 | 26 | 1.02 (1.97) | 0.88 (2.17) | 0.89 (1.81) |
| ChTax | 加工版（exp19） | 0.79 | 2.35 | 59.2 | 0.27 | 0.97 | 1.49 | 2.23 | 28 | 0.63 (1.33) | 0.65 (1.85) | 0.59 (1.25) |

（加工版 full all_ew 多空两侧 p：RevenueSurprise 0.00049，ChTax 0.0187；IC p：0.00082 / 0.026。批内 2 个的 BH q 多空：0.001 / 0.019；IC：0.0016 / 0.026。把累计 36 个里原始 RS / ChTax 两行换成加工版（`data/exp19_bh_combined_proc.csv`）：多空 q —— RD 0.0086、RevenueSurprise_proc 0.0088、OScore 0.037、PS 0.129、ChTax_proc 0.135、OPLeverage 0.146、EarningsSurprise 0.185；IC q —— RevenueSurprise_proc 0.0046、ChTax_proc 0.078。）

**分期间（加工版，all_ew，多空 %/月，括号 NW t）**：

| 信号 | 2018–2020 | 2021–2023（IS） | 2024–2026（OOS） |
|---|---:|---:|---:|
| RevenueSurprise_proc | 0.98 (2.90) | 0.51 (1.10) | 1.41 (2.62) |
| ChTax_proc | 1.69 (2.84) | −0.27 (−0.61) | 1.03 (1.82) |

IC（×100，括号 NW t）：RevenueSurprise_proc 2.50（3.75）/ 0.57（0.70）/ 1.64（2.14）；ChTax_proc 3.88（3.45）/ −0.43（−0.41）/ 1.19（1.30）。只做多超额（all_ew）：RS_proc 0.69（2.38）/ 0.04（0.14）/ 0.95（2.17）；ChTax_proc 1.03（2.04）/ −0.78（−2.86）/ 0.64（1.31）。

**十分位（加工版，all_ew，全样本，%）**：RevenueSurprise_proc −0.14 / 0.10 / −0.03 / 0.24 / 0.11 / 0.30 / 0.35 / 0.46 / 0.44 / 0.82（D10−D1 0.96）；ChTax_proc −0.21 / 0.15 / 0.31 / 0.27 / 0.17 / 0.43 / 0.48 / 0.29 / 0.63 / 0.58（0.79）。

**和现有 27 个加工后因子的相关（%，全样本月均）**：RevenueSurprise_proc —— 和原始 RevenueSurprise 94.1、`rev_yoy` 61.1、`dni_yoy` 33.1、`ni_yoy` 31.7、`mom_12_1` 17.0、`mom_6_1` 14.3、`high_52w` 13.7、`dy_ttm` −9.2、`bp` −7.7、`sp_ttm` −7.7、`ln_float_mcap` 0.2；ChTax_proc —— 和原始 ChTax 94.4、`ni_yoy` 49.7、`dni_yoy` 43.6、`rev_yoy` 38.7、`mom_12_1` 23.2、`roe_ttm` 18.8、`roa_ttm` 17.6、`high_52w` 16.2、`bp` −13.5。

**加工版的秩残差（`exp19_incr.py`，`data/exp19_incr.csv`；口径同 §7b）**：

| 信号 | 口径 | 全样本多空 (t) | 全样本 IC (t) | 2021–2023 多空 (t) | 2024–2026 多空 (t) |
|---|---|---:|---:|---:|---:|
| RevenueSurprise_proc | ~close（rev_yoy+ni_yoy+dni_yoy） | 0.01 (0.05) | 0.66 (2.28) | 0.52 (1.71) | −0.09 (−0.33) |
| RevenueSurprise_proc | ~all27 | −0.08 (−0.51) | 0.47 (2.06) | 0.06 (0.25) | 0.07 (0.28) |
| ChTax_proc | ~close | −0.14 (−0.86) | 0.22 (0.70) | −0.08 (−0.25) | −0.34 (−1.51) |
| ChTax_proc | ~all27 | 0.01 (0.07) | 0.39 (1.56) | 0.44 (2.02) | −0.16 (−0.51) |

### 11.2 ChTax 3 个月持有（OSAP 的 Period = 3m）

信号在 t 月，持有 t+1..t+3 三个月（三个月 `ret_1m_oo` 复利，三个月都要有值），每月按信号重新分十分位（重叠的 3 个月窗口，NW t 用 6 阶）；另做一个不重叠的版本（只在 3/6/9/12 月末取信号，持有下 3 个月，33 期，简单 t）。

| 信号 | 期间 | 月数 | 多空 %/3月 | t（NW 6） | t（NW 3） | 胜率% | 只做多超额 %/3月 | t |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| ChTax 原始 | 全样本 | 101 | 2.51 | 2.67 | 2.73 | 64.4 | 0.62 | 0.79 |
| ChTax 原始 | 2018–2020 | 33 | 4.80 | 3.58 | 3.43 | 78.8 | 2.78 | 2.17 |
| ChTax 原始 | 2021–2023（IS） | 36 | −0.01 | 0.00 | 0.00 | 41.7 | −1.77 | −1.94 |
| ChTax 原始 | 2024–2026（OOS） | 32 | 2.98 | 2.36 | 2.18 | 75.0 | 1.10 | 1.10 |
| ChTax 加工版 | 全样本 | 101 | 1.78 | 2.24 | 2.32 | 62.4 | 0.41 | 0.60 |
| ChTax 加工版 | 2018–2020 | 33 | 3.86 | 3.38 | 3.24 | 78.8 | 2.32 | 2.03 |
| ChTax 加工版 | 2021–2023（IS） | 36 | −0.33 | −0.29 | −0.28 | 38.9 | −1.65 | −2.14 |
| ChTax 加工版 | 2024–2026（OOS） | 32 | 2.00 | 2.01 | 1.73 | 71.9 | 0.77 | 0.94 |

不重叠（季末信号，33 期）：ChTax 原始 1.67%/3月（t 1.72，胜率 66.7%，超额 0.34）；加工版 0.95%/3月（t 1.22，超额 −0.01）。

### 11.3 小结

- **RevenueSurprise 加工版仍过闸门**：全样本多空 +0.96（t 3.49），IC 1.55（t 3.35），只做多超额 +0.55（2.56），累计 36 个 BH q 0.0088（IC 0.0046）；但 `all_vw` 0.49（1.20）、`large_ew` 0.60（1.59）更弱，IS 0.51（1.10），和 `rev_yoy` 的相关从 58.5 升到 61.1——中性化没有降重叠。**加工版对三个增长因子取残差后多空 0.01（t 0.05）、IC 0.66（2.28），对 27 个残差 −0.08（−0.51）、IC 0.47（2.06）**——比原始版的残差（0.42 / 2.14，IC 1.27 / 3.24）还弱，说明加工版的收益几乎全是 `rev_yoy` + `ni_yoy` + `dni_yoy` 里已经有的东西。按你的决定进候选名单（`docs/adr/ADR-009-factor-research-protocol.md` 候选因子第四条），不进 `"factors":"all"`，带保留。
- **ChTax 加工版变弱**：多空 +0.79（t 2.35），IC 1.49（2.23），累计 36 个 BH q 0.135（IC 0.078）——原始版靠 BH q 0.038 过线，加工版连 q 都过不了；IS −0.27（−0.61），残差归零。
- **ChTax 3 个月持有没救回来**：原始版全样本 2.51%/3月（t 2.67，NW 6 阶），折合每月约 0.84（1 个月持有是 1.06），t 比 1 个月（2.86）还低；IS 仍是 0（−0.01，t 0.00），只有 2018–2020 和 2024–2026 为正；不重叠版本 1.67%/3月（t 1.72）。加工版 3 个月 1.78（t 2.24）。**ChTax 仍只记录，不做。**
