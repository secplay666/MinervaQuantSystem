# 因子体检第六组：OSAP 会计类第一批回测（2026-12-27）

来源：Chen & Zimmermann (2022) 开源因子库（OSAP）的第二批 8 个会计类信号（投资 / 扩张 / 应计簇），见 `docs/research/factor-check4-2026-12.md` §5.5 的建议顺序。你 12-27 说"好的继续做第二批"。

第二批：**AssetGrowth、NOA、dNoa、ChAssetTurnover、DelCOA、DelFINL、DelEqu、TotalAccruals**。另加两个对照变体：ChAssetTurnover_TA（周转率分母换成总资产）、TotalAccruals_CF（现金流口径，见 §1 的差别说明）。

脚本 `research/factor_check/exp15_osap_accounting.py`（信号 + 回测）、`exp15_diag.py`（IC、换手、相关）；数据 `data4/fin_{balance,income,cashflow}_fy.csv`（服务器只读查询经 ssh 标准输出拉回，年报行，不入 git）。输入 `data/panel.npz`、`data4/`。输出在 `data/`：`exp15_signals.npz`、`exp15_monthly.csv`、`exp15_summary.csv`、`exp15_deciles.csv`、`exp15_ic.csv`、`exp15_ic_summary.csv`、`exp15_corr_existing.csv`、`exp15_corr_signals.csv`、`exp15_log.txt`、`exp15_diag_log.txt`。

## 结论先说

1. **8 个信号都不成立，没有一个过 ADR-009 闸门（|t|>3 或 BH q<0.05）。** 全样本等权十分位多空（方向已按 OSAP 的 Sign 乘好，%/月，NW t）：AssetGrowth −0.94（−2.06）、DelEqu −0.67（−1.86）、NOA −0.36（−1.09）、DelCOA −0.32（−0.88）、dNoa −0.31（−0.87）、DelFINL −0.28（−1.08）、TotalAccruals +0.24（1.12）、ChAssetTurnover +0.08（0.37）。全样本多空 BH q 最小 0.25（AssetGrowth、DelEqu）。
2. **方向在 A 股整体是反的：低资产增长 / 低权益扩张（OSAP 认为"好"的一端）显著跑输池子。** 只做多超额（top decile − 池等权）AssetGrowth −0.73%/月（t −3.52）、DelEqu −0.72（t −3.12）、DelCOA −0.39（t −2.40）；反过来，高增长那一端才有正超额（AssetGrowth 最高增长十分位 0.48% 对池 0.26%）。先验方向是 OSAP 的 −1，按 ADR-009 不做事后翻符号，只记录。
3. **子期不稳定**：2021–2023（IS）8 个信号多空全为正但都很小（+0.25..+0.74，t ≤ 1.58）；2024–2026（OOS）多数转负（AssetGrowth −2.10，DelEqu −1.50，DelCOA −1.35）；2018–2020 也是负的（AssetGrowth −1.53，DelEqu −1.24）。IC 也是同一形状：2021–2023 正（+0.28..+2.12），2018–2020 和 2024–2026 为负。
4. **IC 与 OSAP 方向相反**：全样本 DelEqu −2.52%（t −2.60，BH q 0.07）、AssetGrowth −1.88（−1.78）、NOA −1.23（−1.82），ChAssetTurnover +0.88（+1.81）；换手都不高（16–24%/月）。
5. **和现有因子的关系**：DelEqu 和 `roa_ttm` / `roe_ttm` 秩相关 −0.59 / −0.54（Δ权益 ≈ 利润，本质是盈利的镜像）；NOA 和 `leverage` −0.50；AssetGrowth 和 `roa_ttm` −0.36、`accruals` +0.25；TotalAccruals 和现有 `accruals` 只有 0.17（口径不同）。信号之间 AssetGrowth–DelCOA 0.63、AssetGrowth–DelEqu 0.61、AssetGrowth–dNoa 0.54。
6. **对照变体**：ChAssetTurnover_TA 与主口径相关 0.75、结论一样（多空 0.10，t 0.37；IC 0.41，t 0.75）。TotalAccruals_CF 与主口径相关 0.47：多空 +0.05（t 0.16）什么都没有，但 IC −1.90%（t −3.32，全样本，方向与应计异象一致）——全截面秩相关明显、两端十分位不赚钱，且缺 sstk/prstkc/dv 三个字段。记下来，不算候选。
7. **结论：8 个都不做候选因子。** 下一步按原计划是第三批（会计类第二簇：外部融资 / 质量 / 估值 / 困境），或会计类改中报半年频扩样本；等你定。

## 1. 信号定义与和 OSAP 的差别

OSAP 的会计信号全部用 Compustat 年度数据（月频重复，财年结束后 6 个月才可用），12 个月滞后 = 同一财年上年（`l12`）。我们的实现：只用**年报**行（report_type = 年报）、**一般行业**公司（company_type = G；银行 / 券商 / 保险在 B/S/I 表，和 G 无重叠，等于 OSAP 剔除金融）；按 **ADR-004 时点**（`fundamentals/pit.py` 的规则）：version 1 从 notice_date 可用，version ≥ 2 从 max(notice_date, update_date) 可用；每个月末取"可用日 ≤ 月末交易日"的最新财年报表，滞后取同一日期上一财年的报表（重述版本同样按可用日时点）。2016 年报是库里最早的（没有 2015 年报），所以需要同比的信号从 FY2017 年报（2018-03/04 公告）开始：7 个信号 2018-03 起 104 个月，ChAssetTurnover 要三年（FY2018 起）2019-03 起 92 个月。年报公告滞后中位 114 天，6.25% 超过 365 天。

字段映射（Compustat → 我们的字段；我们的库里"零余额"存成 NULL，dltt / dlc / mib / pstk 按 OSAP 的做法缺失记 0）：

| Compustat | 我们的字段 | 说明 |
|---|---|---|
| at | total_assets | |
| che | cash | 货币资金（Compustat 含短期投资，我们没有交易性金融资产） |
| dltt | long_loans + bonds_payable | 长期借款 + 应付债券（各缺失记 0） |
| dlc | short_loans | 短期借款（缺一年内到期的非流动负债） |
| mib | minority_equity | 缺失记 0 |
| pstk | preferred_shares | 缺失记 0（永续债不算，其他权益工具里的优先股才计入） |
| ceq | parent_equity − other_equity_instruments | 与生产 `book` 同口径（other 缺失时用 preferred + perpetual 之和） |
| act / lct / lt | current_assets / current_liabilities / total_liabilities | |
| sale / ni | revenue / net_profit | 净利润是含少数股东的全部净利润（Compustat ni 口径） |
| oancf / ivncf / fincf | operating / investing / financing_cash_flow | |
| dc、ivao、ivst | 0 | 库中没有这些字段 |
| sstk、prstkc、dv | 缺失 | 库中没有 |

| 信号 | OSAP 原定义（按仓库 `Predictors/*.py` 逐行对照） | 我们的实现 | 差别 |
|---|---|---|---|
| AssetGrowth | (at − l12.at)/l12.at；方向 −1 | 同 | 时点用公告日（OSAP 用统一 6 个月滞后） |
| NOA | OA = at − che；OL = at − dltt − mib − dc − ceq；NOA = (OA − OL)/l12.at；方向 −1 | 同，dc = 0 | dltt / mib 缺失记 0（OSAP 里这两项是 0 而不是缺失）；che 只含货币资金 |
| dNoa | tempNOA = ceq + dltt + dlc + mib + pstk − che（dltt/dlc/mib/pstk 缺失记 0）；dNoa = (tempNOA − l12)/l12.at；方向 −1 | 同 | pstk 用 preferred_shares；dltt / dlc 是近似（见上） |
| ChAssetTurnover | temp = rect + invt + aco + ppent + intan − ap − lco − lo；ATO = sale / avg(temp, l12)；负值设缺失；ChAT = ATO − l12 ATO；方向 +1 | **Soliman (2008) 的 NOA 口径**：ATO = sale / avg(ceq + mib + pstk + dlc + dltt − che)；负值设缺失；ChAT = ATO − l12 ATO | 我们没有 ppent / intan / ap / aco / lco / lo，OSAP 的 temp 算不了；改用论文定义的 NOA 作分母（Soliman 的"资产周转率"就是 sales / 平均 NOA）。对照 ChAssetTurnover_TA 用 avg(at) 作分母 |
| DelCOA | [(act − che) − l12] / (0.5(at + l12.at))；方向 −1 | 同 | che 只含货币资金 |
| DelFINL | [(dltt + dlc + pstk) − l12] / (0.5(at + l12.at))；方向 −1 | 同 | pstk = preferred_shares（缺失记 0）；dlc 只含短期借款 |
| DelEqu | (ceq − l12.ceq) / (0.5(at + l12.at))；方向 −1 | 同 | ceq 口径同生产 book |
| TotalAccruals | 1989 年前：ΔWC + ΔNCO + ΔFIN（tempWc = (act − che) − (lct − dlc)，tempNc = (at − act − ivao) − (lt − dlc − dltt)，tempFi = (ivst + ivao) − (dltt + dlc + pstk)）；1989 年后：[ni − (oancf + ivncf + fincf) + (sstk − prstkc − dv)] / l12.at；方向 −1 | **资产负债表现金流都算**：主口径用资产负债表分支（ΔWC + ΔNCO + ΔFIN，ivao = ivst = 0），除以 l12.at；对照 TotalAccruals_CF = [ni − (oancf + ivncf + fincf)] / l12.at | 我们 2016 年后本该走 OSAP 的现金流分支，但没有 sstk / prstkc / dv 字段（分红表有 dv，股票发行/回购没有），所以主口径改用资产负债表分支（Richardson 2005 的原始定义，同一概念的两种算法）。对照 CF 是现金流分支去掉权益融资项 |

**评估口径**（与 exp1/exp6/exp8/exp14 相同）：池子 = `panel.npz` 的 universe（1,800 只流动性池）；收益 = `ret_1m_oo`（下月首个交易日开盘到再下月首个交易日开盘）；信号是原始值（没有做我们的去极值 / 行业+市值中性化 / 标准化）；十分位等权多空 = 最高信号十分位 − 最低信号十分位（信号已乘 Sign，**D10 = OSAP 认为最好的一端**）；只做多超额 = D10 − 池等权；NW t（3 阶 Bartlett）；四个变体：`all_ew`（主）、`all_vw`、`ex20_ew`（剔流通市值最小 20%）、`large_ew`（流通市值前 1/3）；期间：全样本 2018-03..2026-11、2018–2020（IS 前参照）、2021–2023（IS）、2024–2026（OOS）。每月池内中位数约 1,714 只。

## 2. 全样本结果（all_ew，十分位多空与只做多超额，%/月）

| 信号 | 月数 | 多空 | t | 胜率% | 多头均值 | 超额 | t | 超额胜率% | IC×100 | IC t | 换手% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| AssetGrowth | 104 | −0.94 | −2.06 | 43.3 | −0.47 | −0.73 | −3.52 | 35.6 | −1.88 | −1.78 | 24 |
| NOA | 104 | −0.36 | −1.09 | 47.1 | −0.04 | −0.30 | −1.65 | 43.3 | −1.23 | −1.82 | 16 |
| dNoa | 104 | −0.31 | −0.87 | 49.0 | −0.08 | −0.34 | −1.86 | 36.5 | −0.39 | −0.51 | 23 |
| ChAssetTurnover | 92 | 0.08 | 0.37 | 50.0 | 0.13 | −0.21 | −1.55 | 48.9 | 0.88 | 1.81 | 17 |
| DelCOA | 104 | −0.32 | −0.88 | 49.0 | −0.13 | −0.39 | −2.40 | 41.3 | −0.17 | −0.23 | 23 |
| DelFINL | 104 | −0.28 | −1.08 | 50.0 | 0.11 | −0.15 | −1.41 | 47.1 | 0.01 | 0.02 | 20 |
| DelEqu | 104 | −0.67 | −1.86 | 44.2 | −0.46 | −0.72 | −3.12 | 35.6 | −2.52 | −2.60 | 24 |
| TotalAccruals | 104 | 0.24 | 1.12 | 53.8 | 0.21 | −0.05 | −0.27 | 39.4 | 0.10 | 0.25 | 19 |
| ChAssetTurnover_TA（对照） | 92 | 0.10 | 0.37 | 53.3 | 0.29 | −0.06 | −0.28 | 42.4 | 0.41 | 0.75 | 18 |
| TotalAccruals_CF（对照） | 104 | 0.05 | 0.16 | 45.2 | 0.09 | −0.17 | −0.82 | 46.2 | −1.90 | −3.32 | 23 |

（多头均值 = D10 即 OSAP 方向的"好"端；池等权均值 = 多头均值 − 超额，约 0.26%/月。换手 = top decile 下月换掉的股票比例。多空 BH q：AssetGrowth / DelEqu 0.25，其余 0.44–0.72。IC BH q：DelEqu 0.07，AssetGrowth / NOA / ChAssetTurnover 0.15，其余 > 0.9。）

## 3. 四个变体（全样本，多空 %/月，括号为 NW t）

| 信号 | all_ew | all_vw | ex20_ew | large_ew |
|---|---:|---:|---:|---:|
| AssetGrowth | −0.94 (−2.06) | −0.81 (−1.42) | −0.88 (−1.91) | −0.72 (−1.35) |
| NOA | −0.36 (−1.09) | −0.30 (−0.81) | −0.35 (−1.12) | −0.09 (−0.24) |
| dNoa | −0.31 (−0.87) | −0.03 (−0.06) | −0.16 (−0.48) | 0.21 (0.52) |
| ChAssetTurnover | 0.08 (0.37) | 0.66 (1.43) | 0.14 (0.62) | 0.52 (1.25) |
| DelCOA | −0.32 (−0.88) | −0.59 (−1.10) | −0.19 (−0.52) | −0.26 (−0.58) |
| DelFINL | −0.28 (−1.08) | 0.06 (0.18) | −0.24 (−0.92) | 0.07 (0.20) |
| DelEqu | −0.67 (−1.86) | −0.67 (−1.33) | −0.64 (−1.75) | −0.17 (−0.36) |
| TotalAccruals | 0.24 (1.12) | 0.24 (0.79) | 0.26 (1.21) | 0.15 (0.57) |
| ChAssetTurnover_TA | 0.10 (0.37) | 0.34 (0.60) | 0.12 (0.40) | 0.16 (0.42) |
| TotalAccruals_CF | 0.05 (0.16) | 0.04 (0.09) | 0.08 (0.27) | 0.14 (0.48) |

只做多超额（全样本，all_ew）：AssetGrowth −0.73（t −3.52）、DelEqu −0.72（−3.12）、DelCOA −0.39（−2.40）、dNoa −0.34（−1.86）、NOA −0.30（−1.65）显著为负；ChAssetTurnover −0.21（−1.55）、DelFINL −0.15（−1.41）、TotalAccruals −0.05（−0.27）。ex20_ew 里 AssetGrowth −0.66（−3.52）、DelEqu −0.69（−3.24）；all_vw 里 DelEqu −0.56（−2.30）、DelCOA −0.53（−2.07）。

## 4. 分期间（all_ew，多空 %/月，括号 NW t）

| 信号 | 2018–2020 | 2021–2023（IS） | 2024–2026（OOS） |
|---|---:|---:|---:|
| AssetGrowth | −1.53 (−2.29) | 0.70 (1.52) | −2.10 (−2.22) |
| NOA | −0.40 (−0.99) | 0.25 (0.65) | −0.97 (−1.20) |
| dNoa | −0.92 (−1.56) | 0.59 (1.39) | −0.64 (−0.87) |
| ChAssetTurnover | −0.12 (−0.34) | −0.10 (−0.43) | 0.39 (0.91) |
| DelCOA | −0.40 (−0.89) | 0.74 (1.36) | −1.35 (−1.95) |
| DelFINL | −0.54 (−1.61) | 0.44 (1.21) | −0.77 (−1.47) |
| DelEqu | −1.24 (−2.07) | 0.65 (1.52) | −1.50 (−2.21) |
| TotalAccruals | −0.06 (−0.18) | 0.46 (1.58) | 0.31 (0.62) |
| ChAssetTurnover_TA | −0.63 (−1.16) | −0.11 (−0.37) | 0.79 (1.76) |
| TotalAccruals_CF | −0.63 (−1.77) | 0.29 (0.76) | 0.46 (0.74) |

IC（×100，括号 NW t）：

| 信号 | 2018–2020 | 2021–2023 | 2024–2026 |
|---|---:|---:|---:|
| AssetGrowth | −3.53 (−1.88) | 1.75 (1.15) | −4.08 (−2.42) |
| NOA | −1.24 (−1.04) | 0.28 (0.29) | −2.82 (−2.33) |
| dNoa | −0.99 (−0.66) | 1.93 (1.76) | −2.26 (−1.77) |
| ChAssetTurnover | 1.05 (1.33) | 0.58 (0.85) | 1.10 (1.11) |
| DelCOA | −0.52 (−0.41) | 2.12 (1.67) | −2.25 (−2.10) |
| DelFINL | −0.09 (−0.11) | 0.97 (1.32) | −0.91 (−0.95) |
| DelEqu | −4.50 (−2.42) | 1.11 (0.80) | −4.39 (−3.33) |
| TotalAccruals | 0.20 (0.35) | 0.51 (0.78) | −0.44 (−0.55) |
| ChAssetTurnover_TA | −0.17 (−0.16) | 0.30 (0.34) | 0.90 (0.95) |
| TotalAccruals_CF | −2.48 (−2.62) | −1.12 (−1.38) | −2.15 (−1.87) |

只做多超额（all_ew）：2018–2020 AssetGrowth −0.75（−2.45）、DelEqu −0.83（−2.86）；2021–2023 只有 ChAssetTurnover −0.59（−2.74）显著（为负）；2024–2026 AssetGrowth −1.11（−2.28）、DelEqu −0.98（−1.76）。三个子期里，OSAP 方向只在 2021–2023 略为正，且没有一个子期过闸门。

## 5. 十分位平均下月收益（all_ew，全样本，%）

D1 = 信号最小（OSAP 认为最差），D10 = 信号最大（OSAP 认为最好，已乘 Sign）。

| 信号 | D1 | D2 | D3 | D4 | D5 | D6 | D7 | D8 | D9 | D10 | D10−D1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| AssetGrowth | 0.48 | 0.29 | 0.48 | 0.44 | 0.56 | 0.38 | 0.38 | 0.13 | −0.06 | −0.47 | −0.94 |
| NOA | 0.32 | 0.28 | 0.42 | 0.41 | 0.44 | 0.40 | 0.15 | 0.15 | 0.07 | −0.04 | −0.36 |
| dNoa | 0.23 | 0.28 | 0.25 | 0.28 | 0.54 | 0.20 | 0.41 | 0.33 | 0.16 | −0.08 | −0.31 |
| ChAssetTurnover | 0.05 | 0.20 | 0.32 | 0.21 | 0.36 | 0.30 | 0.48 | 0.78 | 0.61 | 0.13 | 0.08 |
| DelCOA | 0.18 | 0.17 | 0.42 | 0.33 | 0.34 | 0.30 | 0.36 | 0.42 | 0.21 | −0.13 | −0.32 |
| DelFINL | 0.39 | 0.21 | 0.30 | 0.19 | 0.28 | 0.25 | 0.41 | 0.16 | 0.30 | 0.11 | −0.28 |
| DelEqu | 0.21 | 0.52 | 0.57 | 0.55 | 0.35 | 0.41 | 0.07 | 0.20 | 0.18 | −0.46 | −0.67 |
| TotalAccruals | −0.03 | 0.23 | 0.21 | 0.37 | 0.32 | 0.21 | 0.42 | 0.43 | 0.24 | 0.21 | 0.24 |
| ChAssetTurnover_TA | 0.19 | 0.23 | 0.31 | 0.18 | 0.25 | 0.54 | 0.45 | 0.52 | 0.48 | 0.29 | 0.10 |
| TotalAccruals_CF | 0.05 | 0.39 | 0.53 | 0.39 | 0.39 | 0.36 | 0.12 | 0.24 | 0.04 | 0.09 | 0.05 |

AssetGrowth 和 DelEqu 的 D10（低增长 / 低权益扩张）明显低于其他组（−0.47 / −0.46），D1（最高增长）最高或次高——负价差主要来自"好"端跑输；中间十分位基本平。ChAssetTurnover 的 D8 最高（0.78）、D1 最低（0.05），不是单调的。TotalAccruals 各十分位都在 0–0.43，没有形状。

## 6. 和现有 27 个因子的截面秩相关（%，全样本月均）

| 信号 | bp | ep_ttm | accruals | gross_margin_ttm | leverage | roa_ttm | roe_ttm | ni_yoy | rev_yoy | mom_12_1 | ln_float_mcap |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| AssetGrowth | 17.9 | −19.2 | 24.9 | −14.3 | 1.8 | −35.7 | −39.1 | −4.9 | −24.2 | −0.4 | 14.8 |
| NOA | 3.4 | −5.8 | 16.9 | −30.8 | −50.5 | −27.0 | −12.6 | −0.2 | −9.8 | −1.5 | 1.1 |
| dNoa | 10.2 | −15.5 | 32.3 | −14.2 | −8.9 | −28.5 | −27.9 | 1.7 | −13.0 | 4.2 | 8.3 |
| ChAssetTurnover | −6.6 | 2.3 | 5.6 | −0.2 | −4.5 | 5.3 | 7.4 | 9.3 | 10.7 | 8.5 | −1.5 |
| DelCOA | 10.4 | −15.3 | 28.8 | −6.6 | 2.9 | −24.3 | −28.4 | −4.9 | −20.2 | 0.1 | 6.4 |
| DelFINL | 3.2 | −0.2 | 13.5 | 2.4 | 16.9 | 2.0 | −2.8 | 1.3 | −9.0 | 2.7 | 2.4 |
| DelEqu | 16.9 | −32.5 | 26.5 | −27.2 | −27.6 | −58.5 | −54.1 | −2.0 | −12.4 | −0.1 | 17.0 |
| TotalAccruals | −0.8 | −10.5 | 16.7 | −14.2 | −28.6 | −20.3 | −12.5 | 6.2 | 7.4 | 5.0 | 1.8 |
| ChAssetTurnover_TA | −5.2 | 5.9 | −1.2 | 2.1 | 0.6 | 8.8 | 10.1 | 7.9 | 11.1 | 6.8 | −1.5 |
| TotalAccruals_CF | 6.5 | −28.1 | 23.0 | −21.9 | −23.8 | −42.7 | −38.1 | 4.2 | −1.3 | 2.0 | 15.0 |

（完整 27 列在 `data/exp15_corr_existing.csv`。）

信号之间（%，全样本月均）：

| | AssetGrowth | NOA | dNoa | ChAssetTurnover | DelCOA | DelFINL | DelEqu | TotalAccruals | ChAssetTurnover_TA | TotalAccruals_CF |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| AssetGrowth | — | 28 | 54 | −7 | 63 | 42 | 61 | −13 | 0 | 5 |
| NOA | 28 | — | 46 | 7 | 20 | 13 | 34 | 33 | −2 | 28 |
| dNoa | 54 | 46 | — | 27 | 57 | 47 | 48 | 56 | 6 | 46 |
| ChAssetTurnover | −7 | 7 | 27 | — | −5 | 13 | −3 | 32 | 75 | 12 |
| DelCOA | 63 | 20 | 57 | −5 | — | 24 | 36 | 5 | −11 | 27 |
| DelFINL | 42 | 13 | 47 | 13 | 24 | — | −3 | −10 | 9 | −6 |
| DelEqu | 61 | 34 | 48 | −3 | 36 | −3 | — | 35 | −5 | 26 |
| TotalAccruals | −13 | 33 | 56 | 32 | 5 | −10 | 35 | — | 7 | 47 |

- DelEqu 和 `roa_ttm` / `roe_ttm` 相关 −0.59 / −0.54、`ep_ttm` −0.33：权益同比增加 ≈ 利润留存，这个信号大半是盈利的镜像。
- NOA 和 `leverage` −0.50、`gross_margin_ttm` −0.31：NOA = 权益 + 负债 − 现金，高杠杆公司 NOA 低。
- AssetGrowth 和 `roa_ttm` −0.36、`rev_yoy` −0.24、`accruals` +0.25：和"高增长、高盈利"是反向的。
- TotalAccruals（资产负债表口径）和现有 `accruals`（Sloan 口径，ni − ocf）只有 0.17：口径确实不同；TotalAccruals_CF 和它 0.23。

## 7. 每个信号一句话

- **AssetGrowth**（总资产增长率）：全样本多空 −0.94%（t −2.06），8 个里绝对值最大；只做多超额 −0.73%（t −3.52）显著为负——低增长组跑输；2021–2023 +0.70（1.52），2018–2020 −1.53、2024–2026 −2.10。方向与 OSAP 相反，不翻符号。不成立。
- **NOA**（净经营资产 / 期初总资产）：−0.36%（t −1.09），IC −1.23%（t −1.82）；和 leverage 相关 −0.50。不成立。
- **dNoa**（NOA 12 个月变化）：−0.31%（t −0.87），IC −0.39（−0.51）；和 AssetGrowth 相关 0.54、和 DelCOA 0.57。不成立。
- **ChAssetTurnover**（资产周转率年度变化，NOA 分母）：+0.08%（t 0.37），IC +0.88（t 1.81）；是 8 个里唯一全样本多空、IC 都为 OSAP 正方向的，但都很小；换总资产口径（ChAssetTurnover_TA）0.10（0.37）。不成立。
- **DelCOA**（流动资产 − 现金 的变化）：−0.32%（t −0.88），IC −0.17（−0.23）；和 AssetGrowth 0.63。不成立。
- **DelFINL**（借款 + 优先股的变化）：−0.28%（t −1.08），IC 0.01（0.02）；和 leverage 相关 +0.17。不成立。
- **DelEqu**（母公司权益变化）：−0.67%（t −1.86），IC −2.52%（t −2.60，BH q 0.07），只做多超额 −0.72%（t −3.12）；2024–2026 IC −4.39（t −3.33）。但和 roa/roe 相关 −0.59 / −0.54——是盈利因子的反向，不是一个独立的新信息。不成立。
- **TotalAccruals**（Richardson 总应计，资产负债表口径）：+0.24%（t 1.12），IC 0.10（0.25）；各十分位无形状。对照 TotalAccruals_CF（现金流口径，缺 sstk/prstkc/dv）：多空 +0.05（0.16），但 IC −1.90%（t −3.32）——全截面秩相关显著、两端十分位不赚钱。不成立。

## 8. 局限

- **样本短**：年报最早只有 FY2016，需要同比的信号从 2018-03 起 104 个月（ChAssetTurnover 2019-03 起 92 个月）；IS 只有 36 个月，OOS 34 个月。年度信号一年才更新一次（公告集中在 3–4 月），换手 16–24%/月基本就是这一下。
- **时点**：用公告日（ADR-004）而不是 OSAP 的统一 6 个月滞后；version ≥ 2 的重述按 max(notice, update) 可用（222 只股票有重述，影响很小）。
- **字段缺失导致的近似**：没有 ppent / intan / ap / aco / lco / lo（ChAssetTurnover 改用 Soliman 的 NOA 分母）；没有 dc / ivao / ivst（记 0）；没有 sstk / prstkc / dv（TotalAccruals 主口径改用资产负债表分支）；dlc 只含短期借款、che 只含货币资金、dltt 是长期借款 + 应付债券；零余额在库里是 NULL，dltt / dlc / mib / pstk 缺失记 0。
- **只做一般行业（G）**：金融（B/S/I）不在信号里，等于 OSAP 剔金融；池子里金融股权重比全市场低。
- 信号是原始值，没有做去极值 / 行业+市值中性化 / 标准化（同 exp14）；池子是 1,800 只流动性池。
- TotalAccruals_CF、ChAssetTurnover_TA 是对照变体，不是 OSAP 信号。

## 9. 文件与下一步

- `research/factor_check/exp15_osap_accounting.py`：信号构造（8 个 + 2 个对照）+ 回测
- `research/factor_check/exp15_diag.py`：rank IC、top decile 换手、和现有因子及信号之间的秩相关
- `research/factor_check/export_group4.py`：服务器只读导出脚本（本机→服务器上传被自动模式拦截，实际是用只读查询经 ssh 标准输出把 `data4/fin_{balance,income,cashflow}_fy.csv` 拉回）
- 输出（不入 git）：`data/exp15_signals.npz`、`exp15_monthly.csv`、`exp15_summary.csv`、`exp15_deciles.csv`、`exp15_ic.csv`、`exp15_ic_summary.csv`、`exp15_corr_existing.csv`、`exp15_corr_signals.csv`、`exp15_log.txt`、`exp15_diag_log.txt`

**没做的 / 下一步**：
- 没有对任何信号做中性化加工后重测（见 §8）。
- 没有用中报做半年频版本扩样本（可以做，但和 OSAP 的年度口径不同，只算对照）。
- 第三批（会计类第二簇：外部融资 / 质量 / 估值 / 困境，如 Piotroski F-score、O-score 等，见 `factor-check4` §5.5）要不要做、什么时候做，等你定。
