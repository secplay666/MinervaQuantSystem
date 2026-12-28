# 因子体检第九组：OSAP 风险 / 偏度类信号（2026-12-27）

来源：你 12-27 说"好的，继续回测下一批"。前四批（exp14–exp19）测完了 OSAP 价格类第一簇（动量 / 反转 / 行业）、会计类两簇和可选信号；本批（exp20）是价格类第二簇：**风险 / 偏度类 7 个信号**——Beta、Coskewness、CoskewACX、ReturnSkew、ReturnSkew3F、IdioVolAHT、BetaTailRisk。用现有的 `data3/daily_close.npz`（后复权日收盘）、`data2/index_bars.csv`（H00300 全收益日线）、`data/panel.npz` 就能做，不需要新拉数据。

脚本 `research/factor_check/exp20_osap_risk.py`（信号构造 + 回测）、`exp20_diag.py`（IC、换手、相关）、`exp20_incr.py`（秩残差增量检验）、`exp20_bh_combined.py`（累计 BH）；输入 `data/panel.npz`、`data3/daily_close.npz`、`data2/index_bars.csv`。输出在 `data/`：`exp20_signals.npz`、`exp20_monthly.csv`、`exp20_summary.csv`、`exp20_deciles.csv`、`exp20_bh_ls.csv`、`exp20_ic.csv`、`exp20_ic_summary.csv`、`exp20_bh_ic.csv`、`exp20_corr_existing.csv`、`exp20_corr_signals.csv`、`exp20_incr.csv`、`exp20_bh_combined.csv`、`exp20_bh_combined_osap.csv`、`exp20_log.txt`、`exp20_diag_log.txt`、`exp20_incr_log.txt`、`exp20_bh_log.txt`。

## 结论先说

1. **本批 7 个都不进候选名单。** 全样本等权多空（方向已按 OSAP Sign 乘好，%/月，NW t）：IdioVolAHT +0.84（2.08）、ReturnSkew +0.63（3.34）、CoskewACX +0.38（1.28）、Coskewness +0.15（0.52）、ReturnSkew3F +0.08（0.40）、BetaTailRisk +0.08（0.32）、Beta −0.30（−1.10）。
2. **ReturnSkew（过去一个月日收益偏度）字面过 ADR-009 闸门，但只记录、不记候选。** 多空 +0.63（t 3.34，胜率 59.4%），IC 2.80%（t 5.30），批内 BH q 0.006、累计 43 个 q 0.012（IC 累计 q 0.000）。**但**：和 `max_20` 相关 54.2、`rev_1m` 23.9、`amplitude_20` 18.3、`turn_vol_20` 19.7；对 `max_20`+`rev_1m`+`amplitude_20` 取秩残差后多空 −0.01（t −0.07）、IC 0.02（0.05）；收益全在 2006–2020（+0.90，t 4.19），2021–2023（IS）+0.02（0.05）、2024–2026（OOS）−0.15（−0.26）；只做多超额 +0.16（1.35）不显著，换手 90%/月。本质是 20 日最大收益（MAX 效应）+ 短期反转的另一种写法，和第三批 EntMult / OPLeverage 的"换皮"处理一致。
3. **IdioVolAHT（过去一年日收益 CAPM 残差的标准差）多空没过闸门，但 IC 很强——是现有低波动因子的另一种写法。** 多空 +0.84（t 2.08，批内 q 0.132，累计 0.177）；IC 6.49%（t 5.90，三期 5.63 / 9.92 / 7.43，IC 累计 q 0.000）——低特质波动股票跑赢。和 `vol_60` 55.5、`ivol_60` 53.0、`amplitude_20` 46.4、`bp` 39.8、`turn_20` 33.1 重叠；对 `ivol_60`+`vol_60`+`amplitude_20`+`turn_20` 取秩残差后多空 −0.32（t −0.84）、IC 0.40（0.43）——归零。只记录。
4. **ReturnSkew3F（日收益对 FF3 回归残差的偏度）不成立。** 多空 +0.08（0.40）；IC 1.52%（3.19，批内 q 0.003）但样本只有 125 个月（2016-05 起，日频 FF3 代理要原始 BP），且对 `max_20`+`pv_corr_20`+`rev_1m` 的残差是负的（−0.78，t −3.80）。和 ReturnSkew 相关 56.9。
5. **CoskewACX（过去一年日对数收益的协偏度）：不成立。** 多空 +0.38（1.28），IC 1.65%（2.20）；2006–2020 的 IC 2.21（2.56）之后 2021–2023 0.34、2024–2026 0.10；和 `ivol_60` 13.0、`ln_float_mcap` 10.7、`bp` 10.0，残差归零（−0.08，−0.37）。
6. **Coskewness（60 个月月度协偏度）：不成立。** 多空 +0.15（0.52），IC −0.29（−0.41），和所有现有因子 |相关| ≤ 9.8。
7. **Beta（60 个月月度 CAPM beta）：方向与 OSAP 相反。** 多空 −0.30（−1.10），IC −1.57%（−2.22）；只做多超额 −0.37（−2.43），低 beta 组跑输——A 股高 beta 占优（和动量 / 风险偏好有关）。不翻符号、不做。
8. **BetaTailRisk（对 tailEX 的 120 个月滚动 beta）：不成立。** 多空 +0.08（0.32），IC −1.26%（−1.78）；2010-01 起 202 个月；和 Beta 相关 37.6（和 `ln_float_mcap` 15.3）。
9. **累计 BH（43 个 = 前 36 个 + 这 7 个，`data/exp20_bh_combined.csv`）**：多空 q —— RD 0.010、RevenueSurprise_proc 0.010、ReturnSkew 0.012、OScore 0.034、PS 0.123、ChTax_proc 0.134、OPLeverage 0.149、AssetGrowth / EarningsSurprise / IdioVolAHT 0.177、DelEqu 0.248、LRreversal / ResidualMomentum_MKT 0.258，其余 ≥ 0.386。IC q —— RD 0.000、ReturnSkew 0.000、OScore 0.000、IdioVolAHT 0.000、NetEquityFinance 0.000、CBOperProf 0.001、RevenueSurprise_proc 0.004、PS 0.004、TotalAccruals_CF 0.004、ReturnSkew3F 0.006、EntMult 0.016、PriceDelayRsq 0.016、DelEqu 0.031。OSAP 口径 41 个（去掉两个对照）几乎一样。
10. **结论**：本批 0 个候选；ReturnSkew 只记录（和 `max_20` 重叠、2021 年后归零），IdioVolAHT 只记录（低波动的另一种写法）。原清单里还剩不少 clear 信号：会计类第三簇（盈利 / 估值 / 应计 / 投资的变体，多数是现有因子的重排）、交易类（DolVol、ShareVol、VolSD、zerotrade，需要日成交量 / 换手导出）、以及 Heston–Sadka 的 10 个季节性信号。下一批做哪簇，等你定。

## 1. 信号定义与和 OSAP 的差别

| 信号 | 原论文 | OSAP 方向 | 定义（我们的实现） | 窗口 / 最少样本 | 起始月 | 月数 |
|---|---|---:|---|---|---|---:|
| Beta | Fama & MacBeth 1973 | +1 | 月度收益对市场收益（H00300 全收益）的 OLS 斜率 | 60 个月滚动，≥ 20 个月 | 2006-09 | 242 |
| Coskewness | Harvey & Siddique 2000 | −1 | E[(r_i − mean_i)(r_m − mean_m)²] / (SD_i · SD_m²)，月度 | 60 个月滚动，≥ 24 个月 | 2007-01 | 238 |
| CoskewACX | Ang, Chen & Xing 2006 | −1 | 同上，日对数收益 | 过去一年（250 个交易日），≥ 100 天 | 2006-01 | 250 |
| ReturnSkew | Bali, Engle & Murray 2015 | −1 | 过去一个月日收益的偏度（pandas 无偏口径） | 当月日线，≥ 15 天 | 2006-01 | 249 |
| ReturnSkew3F | Bali, Engle & Murray 2015 | −1 | 过去一个月日收益对 FF3 回归残差的偏度 | 当月日线，≥ 15 天；日频 FF3 代理 | 2016-05 | 125 |
| IdioVolAHT | Ali, Hwang & Trombley 2003 | −1 | 过去一年日收益 CAPM 回归残差的标准差 | 250 个交易日，≥ 100 天 | 2006-01 | 250 |
| BetaTailRisk | Kelly & Jiang 2014 | +1 | 月度收益对 tailEX 的 120 个月滚动回归斜率；tailEX = 当月全市场日收益合并后第 5 百分位以下 log(ret / q) 的均值 | 120 个月滚动，≥ 60 个月；股价 ≥ 5 | 2010-01 | 202 |

"月数" = 池内（universe）有值且下月收益有限的股票数 ≥ 200 的月份数（共 251 个面板月，2006-01..2026-11）。

**和 OSAP 的差别**（数据限制，和前几批同一类）：

- **月度收益**：后复权收盘价月末对月末（停牌前向填充），和 exp14 一样；OSAP 用 CRSP 月度收益。
- **日收益**：后复权收盘价 / 前一交易日收盘价 − 1；停牌后首个交易日为缺失（没有跨停牌的价格跳变）。OSAP 用 CRSP 日收益。
- **市场**：沪深 300 全收益指数（H00300）；**rf = 0**（数据库没有无风险利率序列），所以"超额收益"就是收益本身。
- **日频 FF3 代理**：SMB / HML 用上月月末的流通市值和原始 BP 做 2×3 分组，组内等权日收益，持有当月——和 exp14 的月度 FF3 代理同一个做法，只是日频。原始 BP 从 2016-04 才有，所以 **ReturnSkew3F 从 2016-05 开始（125 个月）**。
- **BetaTailRisk**：tailEX 是当月全部股票全部日收益合并后的第 5 百分位（负值），对低于分位数的观测取 log(ret / q) 的均值（全样本 263 个月均值 0.2856）。回归最少 60 个月是我们的选择（SignalDoc 只写"120 个月滚动回归"）。
- **Coskewness 最少 24 个月、CoskewACX 最少 100 天**是我们的选择（SignalDoc 只写"60 个月" / "过去一年"；IdioVolAHT 的 ≥ 100 天是原文要求）。
- **偏度口径**：pandas 的无偏偏度（n / ((n−1)(n−2)) · Σ((x − mean)/s)³，s 为 ddof=1 标准差）；ReturnSkew3F 对回归残差用同一公式。
- **股价 ≥ 5**：BetaTailRisk 用月末未复权收盘价 `uclose_m`；其余信号没有价格过滤（和 OSAP 一样）。
- **方向**：按 SignalDoc Sign 乘好（Beta +1、Coskewness −1、CoskewACX −1、ReturnSkew −1、ReturnSkew3F −1、IdioVolAHT −1、BetaTailRisk +1），和 OSAP 方向一致，没有事后翻符号。

**手工校验**：用 600519（2020-06、2024-03）、000001（2010-12）、300750（2024-06）四个样本月独立复算，7 个信号都和存储值一致（例如 600519 2024-06：Beta 1.2432、Coskewness raw 0.1517、ReturnSkew raw 1.7697、IdioVolAHT raw 0.009944、CoskewACX raw 0.1518、ReturnSkew3F raw −0.6923、BetaTailRisk 0.1923）。tailEX 2024-06 = 0.2544。

## 2. 全样本结果（all_ew，2006-01..2026-12；短历史信号见月数）

| 信号 | 月数 | 多空 %/月 | t | 胜率% | 多头均值 | 股票池均值 | 超额 | t | 超额胜率% | IC×100 | IC t | 换手% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| IdioVolAHT | 250 | 0.84 | 2.08 | 56.0 | 1.47 | 1.35 | 0.13 | 0.54 | 50.8 | 6.49 | 5.90 | 14 |
| ReturnSkew | 249 | 0.63 | 3.34 | 59.4 | 1.55 | 1.39 | 0.16 | 1.35 | 51.0 | 2.80 | 5.30 | 90 |
| CoskewACX | 250 | 0.38 | 1.28 | 54.0 | 1.44 | 1.35 | 0.09 | 0.61 | 53.2 | 1.65 | 2.20 | 33 |
| Coskewness | 238 | 0.15 | 0.52 | 49.2 | 1.12 | 1.08 | 0.04 | 0.33 | 45.8 | −0.29 | −0.41 | 18 |
| ReturnSkew3F | 125 | 0.08 | 0.40 | 53.6 | 0.21 | 0.24 | −0.03 | −0.22 | 51.2 | 1.52 | 3.19 | 90 |
| BetaTailRisk | 202 | 0.08 | 0.32 | 48.5 | 0.51 | 0.51 | −0.00 | −0.02 | 45.0 | −1.26 | −1.78 | 16 |
| Beta | 242 | −0.30 | −1.10 | 45.9 | 0.83 | 1.20 | −0.37 | −2.43 | 37.2 | −1.57 | −2.22 | 14 |

（ReturnSkew3F 的"全样本"是 2016-05..2026-11，BetaTailRisk 是 2010-01..2026-11。）

## 3. 四个变体（全样本，多空 %/月，括号 NW t）

| 信号 | all_ew | all_vw | ex20_ew | large_ew |
|---|---:|---:|---:|---:|
| Beta | −0.30 (−1.10) | −0.55 (−1.24) | −0.34 (−1.06) | −0.44 (−1.01) |
| Coskewness | 0.15 (0.52) | 0.11 (0.28) | 0.10 (0.37) | 0.22 (0.71) |
| CoskewACX | 0.38 (1.28) | 0.09 (0.23) | 0.33 (1.03) | −0.02 (−0.04) |
| ReturnSkew | 0.63 (3.34) | 0.28 (0.87) | 0.48 (2.58) | 0.13 (0.56) |
| ReturnSkew3F | 0.08 (0.40) | 0.12 (0.38) | 0.15 (0.78) | 0.06 (0.29) |
| IdioVolAHT | 0.84 (2.08) | 0.58 (1.05) | 0.79 (1.90) | 0.70 (1.40) |
| BetaTailRisk | 0.08 (0.32) | −0.17 (−0.42) | 0.01 (0.04) | −0.11 (−0.28) |

只做多超额（全样本，%/月，括号 t）：ReturnSkew 0.16（1.35）、IdioVolAHT 0.13（0.54）、CoskewACX 0.09（0.61）、Coskewness 0.04（0.33）、BetaTailRisk −0.00（−0.02）、ReturnSkew3F −0.03（−0.22）、Beta −0.37（−2.43）。没有一个信号的只做多超额显著。

## 4. 分期间（all_ew，多空 %/月，括号 NW t）

| 信号 | 2006–2020 | 2021–2023（IS） | 2024–2026（OOS） |
|---|---:|---:|---:|
| Beta | −0.62 (−1.94) | 0.47 (1.22) | 0.48 (0.51) |
| Coskewness | 0.24 (0.70) | −0.25 (−0.48) | 0.10 (0.12) |
| CoskewACX | 0.45 (1.37) | −0.02 (−0.03) | 0.45 (0.45) |
| ReturnSkew | 0.90 (4.19) | 0.02 (0.05) | −0.15 (−0.26) |
| ReturnSkew3F | 0.37 (1.34) | −0.05 (−0.16) | −0.26 (−0.53) |
| IdioVolAHT | 0.75 (1.72) | 2.05 (1.76) | 0.05 (0.04) |
| BetaTailRisk | 0.11 (0.35) | −0.05 (−0.08) | 0.14 (0.17) |

（ReturnSkew3F 在 2006–2020 只有 56 个月，BetaTailRisk 在 2006–2020 只有 132 个月。）

IC（×100，括号 NW t）：

| 信号 | 2006–2020 | 2021–2023（IS） | 2024–2026（OOS） |
|---|---:|---:|---:|
| Beta | −2.14 (−2.52) | 0.21 (0.15) | −0.56 (−0.28) |
| Coskewness | 0.06 (0.06) | −1.17 (−0.98) | −1.08 (−0.60) |
| CoskewACX | 2.21 (2.56) | 0.34 (0.16) | 0.10 (0.05) |
| ReturnSkew | 3.66 (5.83) | 1.52 (1.80) | −0.46 (−0.40) |
| ReturnSkew3F | 2.06 (2.51) | 0.76 (1.23) | 1.43 (1.64) |
| IdioVolAHT | 5.63 (4.44) | 9.92 (3.30) | 7.43 (2.31) |
| BetaTailRisk | −0.97 (−1.08) | −1.66 (−1.16) | −1.94 (−1.03) |

## 5. 十分位平均下月收益（all_ew，全样本，%）

| 信号 | D1 | D2 | D3 | D4 | D5 | D6 | D7 | D8 | D9 | D10 | D10−D1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Beta | 1.14 | 1.27 | 1.37 | 1.17 | 1.32 | 1.29 | 1.24 | 1.22 | 1.12 | 0.83 | −0.30 |
| Coskewness | 0.97 | 1.00 | 1.06 | 1.01 | 1.14 | 1.01 | 1.21 | 1.08 | 1.18 | 1.12 | 0.15 |
| CoskewACX | 1.06 | 1.22 | 1.26 | 1.27 | 1.43 | 1.32 | 1.56 | 1.51 | 1.39 | 1.44 | 0.38 |
| ReturnSkew | 0.92 | 1.23 | 1.35 | 1.44 | 1.45 | 1.41 | 1.41 | 1.60 | 1.50 | 1.55 | 0.63 |
| ReturnSkew3F | 0.13 | 0.05 | 0.36 | 0.26 | 0.35 | 0.25 | 0.20 | 0.27 | 0.33 | 0.21 | 0.08 |
| IdioVolAHT | 0.63 | 1.15 | 1.22 | 1.44 | 1.36 | 1.56 | 1.52 | 1.58 | 1.52 | 1.47 | 0.84 |
| BetaTailRisk | 0.42 | 0.45 | 0.56 | 0.39 | 0.46 | 0.64 | 0.58 | 0.59 | 0.52 | 0.51 | 0.08 |

（D1 = 信号最低，D10 = 信号最高；方向已乘好，所以 D10 是"按 OSAP 看多"的那一档。ReturnSkew / ReturnSkew3F / IdioVolAHT / Beta / CoskewACX / Coskewness 的方向是 −1，即 D10 = 偏度最低 / 特质波动最低 / beta 最低。）

- IdioVolAHT：D1（高特质波动）0.63，D2 就跳到 1.15，D2–D10 在 1.15–1.58 之间——低波动溢价集中在"最高波动的一档跑输"，不是单调的。
- ReturnSkew：D1（最正偏）0.92，D2 起 1.23–1.60，D8 最高 1.60——也是"最正偏的一档跑输"，D2–D10 基本平。
- ReturnSkew3F：十分位都在 0.05–0.36（2016-05 之后全样本收益低），没有形状。

## 6. 和现有 27 个因子的截面秩相关（%，全样本月均；只列 |相关| 最大的几个）

| 信号 | 最相关的现有因子 |
|---|---|
| Beta | high_52w −13.5、vol_60 −9.3、roa_ttm −8.5、ep_ttm −8.1、roe_ttm −8.1、dy_ttm −7.8 |
| Coskewness | bp −9.8、sp_ttm −6.2、leverage 5.2、roa_ttm 4.6 |
| CoskewACX | ivol_60 13.0、ln_float_mcap 10.7、bp 10.0、mom_12_1 −8.0、vol_60 7.6 |
| ReturnSkew | max_20 54.2、rev_1m 23.9、turn_vol_20 19.7、amplitude_20 18.3、pv_corr_20 16.5、abn_turn 15.5、ivol_60 14.7 |
| ReturnSkew3F | max_20 33.6、pv_corr_20 22.2、rev_1m 20.0、turn_vol_20 11.2 |
| IdioVolAHT | vol_60 55.5、ivol_60 53.0、amplitude_20 46.4、bp 39.8、turn_20 33.1、mom_12_1 −32.0、ln_float_mcap −29.4、max_20 27.9 |
| BetaTailRisk | ln_float_mcap 15.3、vol_60 −8.6、amplitude_20 −7.3、dy_ttm −6.4 |

信号之间（%，全样本月均）：ReturnSkew–ReturnSkew3F 56.9；Beta–BetaTailRisk 37.6；Beta–Coskewness −22.1；IdioVolAHT–BetaTailRisk −19.6；CoskewACX–IdioVolAHT 13.4；其余 |相关| ≤ 10。

### 6b. 去掉现有因子后的残差（`exp20_incr.py`，`data/exp20_incr.csv`）

做法同 exp16/exp18：每月在池内对信号和现有因子取秩，OLS 回归取残差，再按同一口径做十分位多空和 IC。"~close" 用上表最相关的 3–4 个现有因子（都是 2006 年就有的价量因子，不用从 2016 年才有的基本面因子，避免样本被截断）；"~all27" 对全部 27 个现有因子取残差（基本面因子 2016-04 / 2017-03 才开始，所以只有 114–115 个月）。

| 信号 | 规格 | 月数 | 多空 %/月 | t | IC×100 | IC t | IS 多空 | OOS 多空 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| ReturnSkew | ~close（max_20, rev_1m, amplitude_20） | 249 | −0.01 | −0.07 | 0.02 | 0.05 | 0.09 | −1.29 (−1.87) |
| ReturnSkew | ~all27 | 114 | −0.37 | −1.35 | −1.09 | −1.97 | 0.16 | −1.34 (−2.40) |
| IdioVolAHT | ~close（ivol_60, vol_60, amplitude_20, turn_20） | 250 | −0.32 | −0.84 | 0.40 | 0.43 | 0.06 | −0.42 (−0.35) |
| IdioVolAHT | ~all27 | 115 | 0.05 | 0.09 | 1.28 | 1.19 | 0.34 | −0.95 (−0.82) |
| ReturnSkew3F | ~close（max_20, pv_corr_20, rev_1m） | 125 | −0.78 | −3.80 | −1.19 | −2.86 | −0.67 | −1.21 (−2.72) |
| ReturnSkew3F | ~all27 | 114 | −0.48 | −2.35 | −0.92 | −2.41 | 0.01 | −1.12 (−3.68) |
| CoskewACX | ~close（ivol_60, ln_float_mcap, mom_12_1） | 250 | −0.08 | −0.37 | 0.34 | 0.62 | −0.17 | 0.28 (0.41) |
| CoskewACX | ~all27 | 115 | −0.02 | −0.05 | 0.27 | 0.36 | −0.11 | −0.09 (−0.20) |
| Coskewness | ~close（high_52w, vol_60, amplitude_20） | 238 | 0.13 | 0.49 | 0.03 | 0.05 | −0.05 | 0.61 (1.17) |
| Coskewness | ~all27 | 115 | 0.22 | 0.97 | 0.41 | 0.92 | 0.02 | 0.87 (1.94) |
| Beta | ~close（high_52w, vol_60, amplitude_20） | 242 | −0.35 | −1.38 | −1.21 | −2.05 | 0.05 | 0.57 (1.00) |
| Beta | ~all27 | 115 | 0.07 | 0.39 | −0.28 | −0.62 | 0.00 | 0.04 (0.10) |
| BetaTailRisk | ~close（ln_float_mcap, vol_60, amplitude_20） | 202 | 0.19 | 0.87 | 0.05 | 0.09 | 0.17 | 0.44 (0.70) |
| BetaTailRisk | ~all27 | 115 | 0.45 | 1.95 | 0.14 | 0.27 | 0.30 | 0.50 (0.95) |

（IS = 2021–2023，OOS = 2024–2026，括号里是 OOS 的 t；ReturnSkew3F 的 "close" 因子都是长历史价量因子，没有截断。）

## 7. 每个信号一句话

- **Beta**：方向与 OSAP 相反（低 beta 跑输），全样本多空 −0.30（−1.10），只做多超额 −0.37（−2.43）。不做，不翻符号。
- **Coskewness（月度）**：没有信号（0.15，0.52；IC −0.29），和现有因子几乎不相关。
- **CoskewACX（日度）**：2006–2020 有一点 IC（2.21，2.56），之后归零；多空 0.38（1.28）；残差归零。
- **ReturnSkew**：字面过闸门（多空 t 3.34、IC t 5.30），但收益全在 2006–2020，和 `max_20` 相关 54%，残差 −0.01（−0.07），换手 90%/月——MAX 效应的另一种写法，只记录。
- **ReturnSkew3F**：多空 0.08（0.40），IC 1.52（3.19）但残差为负、只有 125 个月——不成立。
- **IdioVolAHT**：IC 很强（6.49，5.90）但多空只有 0.84（2.08），和 `vol_60` / `ivol_60` 相关 53–56，残差 −0.32（−0.84）、IC 0.40（0.43）——低波动因子的另一种写法，只记录。
- **BetaTailRisk**：没有信号（0.08，0.32；IC −1.26）。

## 8. 局限

- **rf = 0**：Beta、Coskewness、CoskewACX、IdioVolAHT、ReturnSkew3F 的"超额收益"都直接用收益，没有减无风险利率（数据库没有这条序列）。对横截面排序影响很小（同一个月所有股票减同一个数）。
- **日频 FF3 代理**：SMB / HML 是自建的（2×3 分组，等权），不是官方因子；HML 要原始 BP，所以 ReturnSkew3F 只有 2016-05 之后。
- **停牌**：日收益在停牌日为缺失，停牌后首个交易日也是缺失（不跨停牌计算收益）；停牌多的股票有效天数少，会被最少样本数门槛筛掉一部分。
- **BetaTailRisk 的 tailEX** 读法（当月全市场合并取第 5 百分位）、最少 60 个月、Coskewness 最少 24 个月、CoskewACX 最少 100 天是我们的选择，SignalDoc 没有写细。
- **信号是原始值**：没有做去极值 / 行业+市值中性化 / 标准化（和 exp14/exp15/exp16/exp18 相同）。本批没有一个信号进候选，所以没有做加工版重测。
- **残差检验（§6b）是探索性的**，不在 ADR-009 闸门里；"~close" 选哪几个因子对结果有影响。
- **多重检验**：43 个信号的累计 BH q 已算（`data/exp20_bh_combined.csv`）；批内 7 个的 BH q 只在本批内比较。

## 9. 文件与下一步

- `research/factor_check/exp20_osap_risk.py`：7 个信号的构造（含日频 FF3 代理、tailEX）+ 回测 + 批内 BH
- `research/factor_check/exp20_diag.py`：rank IC、换手、和现有 27 个因子及信号之间的秩相关
- `research/factor_check/exp20_incr.py`：对最相关的现有因子 / 全部 27 个因子取秩残差后再测
- `research/factor_check/exp20_bh_combined.py`：把本批 7 个加进 36 个累计清单，重算 BH q
- 数据（不入 git）：`data3/daily_close.npz`、`data2/index_bars.csv`、`data/panel.npz`（沿用，没有新拉数据）
- 输出（不入 git）：`data/exp20_signals.npz`、`exp20_monthly.csv`、`exp20_summary.csv`、`exp20_deciles.csv`、`exp20_bh_ls.csv`、`exp20_ic.csv`、`exp20_ic_summary.csv`、`exp20_bh_ic.csv`、`exp20_corr_existing.csv`、`exp20_corr_signals.csv`、`exp20_incr.csv`、`exp20_bh_combined.csv`、`exp20_bh_combined_osap.csv`、`exp20_log.txt`、`exp20_diag_log.txt`、`exp20_incr_log.txt`、`exp20_bh_log.txt`

**没做的 / 下一步**：

- 本批没有一个进候选；ReturnSkew 和 IdioVolAHT 只记录。
- 原清单（OSAP 331 个）里 clear / likely 且我们数据能做的还剩不少：会计类第三簇（盈利 / 估值 / 应计 / 投资的变体：OperProf、OperProfRD、CashProd、Tax、PctAcc、PctTotAcc、ChInv、grcapx、ChNWC、Investment、GrLTNOA、AM、CF、BMdec、BookLeverage、NetDebtPrice、EBM、BPEBM 等，多数要资产负债表里我们还没有的科目，能做的要先筛）；交易类（DolVol、ShareVol、VolSD、zerotrade1M/6M/12M，要日成交量 / 换手导出）；价格类的季节性（Heston–Sadka 的 10 个同月季节信号）和动量变体（MomVol、MomRev、Mom12mOffSeason 等）。
- 下一批做哪一簇、要不要先做数据导出，等你定。
