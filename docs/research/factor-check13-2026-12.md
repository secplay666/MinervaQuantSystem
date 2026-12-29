# 因子体检第十三组：OSAP 分析师类信号（2026-12-28）

来源：你 12-28 说"一下组做分析师类18个"。SignalDoc 2026.10 里 Cat.Data = Analyst 的 18 个 predictor。服务器库里没有分析师数据（`earnings_forecast` 是业绩预告 / 快报，10 万行，是公司自己给的区间），所以本批**新拉了一份数据**：东方财富个股研报列表（`research/factor_check/fetch_em_reports.py` → `data5/em_reports/YYYY-MM.csv`，不入 git）。

脚本（`research/factor_check/`）：`fetch_em_reports.py`（下载）、`exp25_osap_analyst.py`（构造 + 回测）、`exp25_diag.py`（rank IC、与现有因子相关）、`exp25_report.py`（生成本文）。输出在 `data/`：`exp25_*`。

## 结论先说

1. **18 个里 9 个能构造（其中 7 个有可评估的月份）、1 个定义退化、8 个缺数据做不了；0 个进候选名单，也没有任何一个计入 BH 家族**（样本规则：至少 50 个可评估月、其中至少 12 个在 2021 年前）。
2. **做不了的原因是数据，不是定义**：研报列表 2017-01 才开始（往回查到 2005 年都是 0 条），EPS 预测字段 2024-03 才有（"当年"）、2025-03 才有（"次年"）。8 个做不了的分别需要信用评级、卖空数据、5 年增长预测、IBES 实际 EPS，或定义只写"see code"。
3. **评级类信号（唯一有 10 年历史的）不显著。** `ChangeInRecommendation`（评级共识变化）在分位点切分下多空 0.25（t 1.23，39 个非退化月），116 个月的 rank IC 0.65（简单 t 2.31）。评级水平 `MeanRecomm`（对照）多空 0.33（t 1.14，117 个月）。
4. **EPS 类信号只有 28–32 个月（2024-03 起，2021 年前为 0），只能当参考。** 方向与 OSAP 一致的有 `AnalystRevision` 0.36（t 0.63）、`FEPS` 0.60（t 0.75）、`ChForecastAccrual` 0.38（t 1.27）；`ForecastDispersion` −0.53（t −0.83）；`UpRecomm` −0.64（t −2.16）、`DownRecomm` −0.37（t −1.31）方向与 OSAP 相反，按规则不翻符号。
5. **两个构造出来但基本没有样本的**：`ChNAnalyst`（12 个月延续下 93% 的小盘股 3 个月内券商家数不变，非并列的样本中位只有 8 只，没有可评估月）、`REV6`（需要连续 7 个月同一目标年度的修正，只有 8 个可评估月，多空 2.70，不足 12 个月、不出期间汇总）。
6. **一个退化不评估的**：`ConsRecomm`（均值评级 > 3 记 1）——A 股研报评级 99.1% 是买入 / 增持，213,295 个有评级的股票月里只有 90 个均值 > 3。
7. **累计 BH 不变**：本批 0 个计入，累计家族仍是 100 个（"加进去"，含 MomSeason06YrPlus 加工版）/ 97 个（"替换"）。
8. **这批的结论受数据限制，不是"分析师信号在 A 股无效"。** 要正经测这一簇，需要一份有历史的一致预期数据库（朝阳永续、Wind / Choice 之类），是采购决定——你 12-29 定：先不买，记着以后再说。

## 1. 数据

| 项目 | 内容 |
|---|---|
| 来源 | 东方财富研报列表 `reportapi.eastmoney.com/report/list`（qType=0，个股研报） |
| 篇数 | 148,064（其中 148,017 篇在面板 5,901 只股票上） |
| 时间 | 2017-01-02 .. 2026-12-28；2016 及更早查询返回 0 条（qType 0–7 都试过） |
| 覆盖 | 4,862 只股票、121 家券商；每只股票中位 10 篇 |
| 评级 | 91.4% 的研报带评级：买入 101,048、增持 33,155、持有 574、中性 550、卖出 33、减持 2 |
| EPS 预测 | “当年 EPS” 2024 年 85.6%、2025 年 95.4%、2026 年 96.7% 的研报有；2023 年及更早合计 0.1%；“次年 EPS” 2025 年 87.6%、2026 年 96.7% |
| 其它字段 | 目标价（2017 年 36% → 2026 年 7%）、“上年 EPS”（2017 年 87% → 2026 年 8%） |

评级映射成 IBES 的 ireccd（1 强买 .. 5 卖出）：买入 1、增持 2、中性 / 持有 3、减持 4、卖出 5；没有评级的研报丢掉。

其它来源也探过：巨潮 `webapi.cninfo.com.cn` 的评级快照接口本机 DNS 解析不了（用公共 DNS 拿到 IP 后请求返回 0 条，akshare 的调用还需要一个加密请求头）；新浪个股评级页只给最近的记录（600519 只有 2026 年）；同花顺 `worth.html` 只有当前快照。**没有找到 2017 年以前的评级历史，也没有找到 2024-03 以前的 EPS 预测。**

### 1.1 18 个信号的可行性

| OSAP 信号 | Sign | 状态 | 说明 |
|---|---|---|---|
| `AnalystRevision` | +1 | 已构造（薄样本） | 一致预期均值 / 上月均值；EPS 预测 2024-03 才有，31 个月 |
| `ChangeInRecommendation` | +1 | 已构造 | 评级共识变化（6 − ireccd 均值的月度差）；2017-03 起，但 87% 的值为 0，分位点切分只有 39 个非退化月 |
| `ChForecastAccrual` | +1 | 已构造（薄样本） | 应计上半区 × 预期均值上升；31 个月；应计用面板 `accruals` 代理 |
| `ChNAnalyst` | −1 | 已构造，无可评估月 | 券商家数 3 个月变化；12 个月延续下 93% 的小盘股 3 个月内家数不变，非并列的样本中位只有 8 只 |
| `CredRatDG` | −1 | 做不了 | 需要信用评级（splticrm），没有数据 |
| `EarningsForecastDisparity` | −1 | 做不了 | 需要 5 年增长预测（fgr5yr）和 fy0a |
| `ExclExp` | −1 | 做不了 | 需要 IBES 未调整实际 EPS（EPSActualUnadj） |
| `FEPS` | +1 | 已构造（薄样本） | 一致预期均值水平；32 个月 |
| `fgr5yrLag` | −1 | 做不了 | 需要 5 年增长预测（fgr5yr） |
| `ForecastDispersion` | −1 | 已构造（薄样本） | 预期标准差 / 预期均值（≥ 2 家券商）；28 个月 |
| `Recomm_ShortInterest` | +1 | 做不了 | 需要卖空数据 |
| `REV6` | +1 | 已构造，8 个可评估月 | 6 个月预期修正 / 上月股价之和；需要连续 7 个月同一目标年度的修正，只有 2024-11..2025-12 的 8 个月池内够 200 只，不足 12 个月、不出期间汇总 |
| `sfe` | +1 | 做不了 | 3 月次年预期 / 12 月股价，12 月财年：只有 2 个观测 |
| `AnalystValue` | +1 | 做不了 | SignalDoc 只写 see code，OSAP 源码下载不到 |
| `AOP` | −1 | 做不了 | 同上 |
| `ConsRecomm` | −1 | 退化，不评估 | 均值 ireccd > 3 记 1、≤ 1.5 记 0：21.3 万个有评级的股票月里只有 90 个 > 3 |
| `DownRecomm` | −1 | 已构造（薄样本） | 预期均值上升记 1；31 个月 |
| `UpRecomm` | +1 | 已构造（薄样本） | 预期均值下降记 1；31 个月 |

## 2. 构造口径

**评级共识**（`ChangeInRecommendation`、`ConsRecomm`、`ChNAnalyst`、`MeanRecomm`）：每家券商对每只股票的最近一次评级向后延续，延续到该券商下一次发研报或满 12 个月（IBES 的惯例），取延续中的券商等权平均。只用发布日在月末当天或之前的研报，t 月末的信号赚 t+1 月的收益，没有偷看。

**EPS 共识**（其余 6 个）：把"当年 EPS"记为目标年度 = 发布年、"次年 EPS"记为发布年 + 1；每个（券商 × 股票 × 目标年度）最近一次预测向后延续到该券商下一次预测或满 3 个月。月末的"活跃目标年度" = 当期有预测的券商最多的那个年度（并列取近的）；预期均值、离散度都按这个目标年度算。**修正类信号要求相邻两个月活跃目标年度相同**，否则记缺失。

**切分**：连续信号同时算两种——`count`（按数量等分，和前几批一致）和 `break`（OSAP 的分位点断点：底部 ≤ 10% 分位、顶部 ≥ 90% 分位；两个分位点相同即点质量占 80% 以上的月份不评估，记在 `data/exp25_degenerate.csv`）。**零值占比超过 20% 的信号以 `break` 为主**（`ChangeInRecommendation` 87% 为零、`AnalystRevision` 55%），其余以 `count` 为主。原因是等分法会把零点质量按代码顺序切开（老深圳代码在低组、科创板代码在高组），那不是信号。二值信号两组直接比。

### 2.1 覆盖

| 年 | 月数 | 池中位只数 | 有评级共识 | 占池 % | ≥ 3 家券商 | 有 EPS 预期 |
|---|---|---|---|---|---|---|
| 2017 | 12 | 1800 | 657 | 37 | 201 | 0 |
| 2018 | 12 | 1800 | 1027 | 57 | 493 | 0 |
| 2019 | 12 | 1800 | 1001 | 56 | 543 | 0 |
| 2020 | 12 | 1800 | 1047 | 58 | 565 | 0 |
| 2021 | 12 | 1800 | 1013 | 56 | 540 | 0 |
| 2022 | 12 | 1800 | 1111 | 62 | 615 | 0 |
| 2023 | 12 | 1800 | 1271 | 71 | 803 | 0 |
| 2024 | 12 | 1800 | 1293 | 72 | 833 | 948 |
| 2025 | 12 | 1800 | 1234 | 69 | 764 | 956 |
| 2026 | 11 | 1800 | 1236 | 69 | 678 | 874 |

## 3. 全样本结果（all_ew，主切分）

| 信号 | 类别 | 切分 | 月数 | 起始 | 池中位 | 多头只数 | 空头只数 | 多空 | t | 只做多超额 | t |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `ChangeInRecommendation` | 家族·连续 | break | 39 | 2017-03 | 1005 | 104 | 120 | 0.25 | 1.23 | 0.19 | 1.55 |
| `AnalystRevision` | 家族·连续 | break | 31 | 2024-04 | 807 | 81 | 81 | 0.36 | 0.63 | 0.38 | 1.02 |
| `FEPS` | 家族·连续 | count | 32 | 2024-03 | 902 | 90 | 90 | 0.60 | 0.75 | 0.22 | 0.58 |
| `ForecastDispersion` | 家族·连续 | count | 28 | 2024-04 | 580 | 57 | 58 | −0.53 | −0.83 | −0.18 | −0.53 |
| `DownRecomm` | 家族·二值 | group | 31 | 2024-04 | 808 | 657 | 163 | −0.37 | −1.31 | −0.09 | −1.17 |
| `UpRecomm` | 家族·二值 | group | 31 | 2024-04 | 808 | 217 | 500 | −0.64 | −2.16 | −0.47 | −2.38 |
| `ChForecastAccrual` | 家族·二值 | group | 31 | 2024-04 | 189 | 80 | 105 | 0.38 | 1.27 | 0.19 | 1.07 |
| `ChangeInRecommendation_new` | 对照·连续 | break | 44 | 2018-04 | 322 | 38 | 39 | −0.35 | −1.32 | 0.09 | 0.40 |
| `ChangeInRecommendation_nz` | 对照·连续 | count | 39 | 2018-04 | 272 | 27 | 28 | 0.01 | 0.03 | −0.20 | −0.48 |
| `AnalystRevision_pos` | 对照·连续 | break | 31 | 2024-04 | 776 | 78 | 78 | 0.30 | 0.57 | 0.42 | 1.08 |
| `ForecastDispersion_pos` | 对照·连续 | count | 28 | 2024-04 | 569 | 56 | 57 | −0.37 | −0.52 | −0.05 | −0.12 |
| `MeanRecomm` | 对照·连续 | count | 117 | 2017-02 | 1059 | 105 | 106 | 0.33 | 1.14 | 0.03 | 0.19 |

多空 = 顶部 − 底部（%/月），二值信号是两组之差；t 为 Newey-West（3 阶）。"起始"是第一个可评估月。

## 4. 另一种切分（对照）

| 信号 | 另一种切分 | 月数 | 多头只数 | 空头只数 | 多空 | t | 只做多超额 | t |
|---|---|---|---|---|---|---|---|---|
| `ChangeInRecommendation` | count | 116 | 103 | 104 | 0.20 | 0.84 | 0.23 | 1.38 |
| `AnalystRevision` | count | 31 | 80 | 81 | 0.35 | 0.61 | 0.38 | 0.96 |
| `FEPS` | break | 32 | 90 | 91 | 0.57 | 0.71 | 0.21 | 0.55 |
| `ForecastDispersion` | break | 28 | 58 | 58 | −0.53 | −0.80 | −0.20 | −0.65 |
| `ChangeInRecommendation_new` | count | 44 | 32 | 32 | −0.46 | −1.42 | 0.14 | 0.58 |
| `ChangeInRecommendation_nz` | break | 39 | 31 | 32 | −0.08 | −0.23 | −0.27 | −0.88 |
| `AnalystRevision_pos` | count | 31 | 77 | 78 | 0.28 | 0.53 | 0.40 | 0.98 |
| `ForecastDispersion_pos` | break | 28 | 57 | 57 | −0.32 | −0.45 | −0.03 | −0.09 |
| `MeanRecomm` | break | 117 | 421 | 143 | 0.25 | 1.51 | 0.01 | 0.14 |

`ChangeInRecommendation` 的 `count` 行有 116 个月，但其中 77 个月零点质量被按代码顺序切开，这个数字不能当信号读。

## 5. 分期间（all_ew，主切分）

| 信号 | 期间 | 月数 | 多空 | t | 只做多超额 | t |
|---|---|---|---|---|---|---|
| `ChangeInRecommendation` | 2013-2020 | 17 | −0.02 | −0.10 | 0.32 | 1.67 |
| `ChangeInRecommendation` | 2024-2026 | 13 | 0.58 | 1.39 | 0.17 | 0.92 |
| `AnalystRevision` | 2024-2026 | 31 | 0.36 | 0.63 | 0.38 | 1.02 |
| `FEPS` | 2024-2026 | 32 | 0.60 | 0.75 | 0.22 | 0.58 |
| `ForecastDispersion` | 2024-2026 | 28 | −0.53 | −0.83 | −0.18 | −0.53 |
| `DownRecomm` | 2024-2026 | 31 | −0.37 | −1.31 | −0.09 | −1.17 |
| `UpRecomm` | 2024-2026 | 31 | −0.64 | −2.16 | −0.47 | −2.38 |
| `ChForecastAccrual` | 2024-2026 | 31 | 0.38 | 1.27 | 0.19 | 1.07 |
| `ChangeInRecommendation_new` | 2013-2020 | 14 | 0.33 | 0.76 | 0.72 | 2.72 |
| `ChangeInRecommendation_new` | 2021-2023 | 15 | −0.53 | −1.41 | 0.06 | 0.22 |
| `ChangeInRecommendation_new` | 2024-2026 | 15 | −0.82 | −2.45 | −0.48 | −1.86 |
| `ChangeInRecommendation_nz` | 2021-2023 | 12 | 0.19 | 0.22 | 0.62 | 0.74 |
| `ChangeInRecommendation_nz` | 2024-2026 | 16 | 0.37 | 0.70 | −0.04 | −0.09 |
| `AnalystRevision_pos` | 2024-2026 | 31 | 0.30 | 0.57 | 0.42 | 1.08 |
| `ForecastDispersion_pos` | 2024-2026 | 28 | −0.37 | −0.52 | −0.05 | −0.12 |
| `MeanRecomm` | 2013-2020 | 47 | 0.73 | 2.44 | −0.05 | −0.24 |
| `MeanRecomm` | 2021-2023 | 36 | −0.64 | −1.40 | −0.05 | −0.16 |
| `MeanRecomm` | 2024-2026 | 34 | 0.82 | 1.17 | 0.24 | 0.55 |

## 6. 三个其他加权方式（全样本，主切分）

| 信号 | 变体 | 月数 | 多空 | t | 只做多超额 | t |
|---|---|---|---|---|---|---|
| `ChangeInRecommendation` | all_vw | 39 | 0.25 | 0.75 | −0.13 | −0.57 |
| `ChangeInRecommendation` | ex20_ew | 49 | 0.03 | 0.16 | 0.04 | 0.32 |
| `ChangeInRecommendation` | large_ew | 79 | 0.39 | 1.64 | 0.20 | 1.37 |
| `AnalystRevision` | all_vw | 31 | 1.37 | 1.42 | 1.01 | 1.13 |
| `AnalystRevision` | ex20_ew | 31 | 0.47 | 0.87 | 0.57 | 1.51 |
| `AnalystRevision` | large_ew | 26 | 2.00 | 1.75 | 0.95 | 1.13 |
| `FEPS` | all_vw | 32 | 0.98 | 1.20 | 0.14 | 0.38 |
| `FEPS` | ex20_ew | 32 | 0.33 | 0.44 | 0.16 | 0.33 |
| `FEPS` | large_ew | 30 | 1.20 | 0.94 | 0.21 | 0.27 |
| `ForecastDispersion` | all_vw | 28 | −1.20 | −0.74 | −0.21 | −0.27 |
| `ForecastDispersion` | ex20_ew | 28 | −0.53 | −0.58 | −0.08 | −0.24 |
| `ForecastDispersion` | large_ew | 21 | −0.16 | −0.11 | −0.70 | −1.13 |
| `DownRecomm` | all_vw | 31 | −0.89 | −1.21 | −0.33 | −1.36 |
| `DownRecomm` | ex20_ew | 31 | −0.52 | −1.52 | −0.13 | −1.38 |
| `DownRecomm` | large_ew | 31 | −0.93 | −1.46 | −0.31 | −1.54 |
| `UpRecomm` | all_vw | 31 | −1.19 | −3.37 | −0.77 | −3.48 |
| `UpRecomm` | ex20_ew | 31 | −0.61 | −1.98 | −0.44 | −2.22 |
| `UpRecomm` | large_ew | 31 | −1.05 | −2.63 | −0.70 | −2.70 |
| `ChForecastAccrual` | all_vw | 31 | 1.04 | 1.66 | 0.51 | 1.49 |
| `ChForecastAccrual` | ex20_ew | 31 | 0.49 | 1.54 | 0.22 | 1.24 |
| `ChForecastAccrual` | large_ew | 26 | 1.21 | 1.82 | 0.69 | 1.66 |
| `ChangeInRecommendation_new` | all_vw | 44 | 1.09 | 1.95 | 0.37 | 1.62 |
| `ChangeInRecommendation_new` | ex20_ew | 44 | −0.05 | −0.13 | 0.15 | 0.62 |
| `ChangeInRecommendation_nz` | all_vw | 39 | 0.00 | 0.00 | −0.15 | −0.21 |
| `ChangeInRecommendation_nz` | ex20_ew | 39 | −0.46 | −1.57 | −0.53 | −1.53 |
| `AnalystRevision_pos` | all_vw | 31 | 1.35 | 1.35 | 1.11 | 1.22 |
| `AnalystRevision_pos` | ex20_ew | 31 | 0.52 | 0.90 | 0.67 | 1.59 |
| `AnalystRevision_pos` | large_ew | 26 | 2.06 | 1.71 | 1.17 | 1.31 |
| `ForecastDispersion_pos` | all_vw | 28 | −0.90 | −0.54 | 0.05 | 0.06 |
| `ForecastDispersion_pos` | ex20_ew | 28 | −0.46 | −0.47 | 0.08 | 0.18 |
| `ForecastDispersion_pos` | large_ew | 20 | 0.22 | 0.12 | −0.26 | −0.27 |
| `MeanRecomm` | all_vw | 117 | 0.40 | 0.94 | 0.20 | 0.70 |
| `MeanRecomm` | ex20_ew | 117 | 0.19 | 0.70 | −0.03 | −0.20 |
| `MeanRecomm` | large_ew | 115 | 0.18 | 0.64 | 0.08 | 0.51 |

## 7. rank IC 和与现有因子的相关（`exp25_diag.py`）

| 信号 | 期间 | 月数 | IC×100 | t（简单） | IC > 0 % |
|---|---|---|---|---|---|
| `ChangeInRecommendation` | full | 116 | 0.65 | 2.31 | 60 |
| `ChangeInRecommendation` | 2013-2020 | 46 | 0.29 | 0.60 | 59 |
| `ChangeInRecommendation` | 2021-2023 | 36 | 0.98 | 2.07 | 64 |
| `ChangeInRecommendation` | 2024-2026 | 34 | 0.80 | 1.60 | 59 |
| `AnalystRevision` | full | 31 | 1.53 | 1.57 | 74 |
| `AnalystRevision` | 2024-2026 | 31 | 1.53 | 1.57 | 74 |
| `FEPS` | full | 32 | 1.87 | 0.93 | 56 |
| `FEPS` | 2024-2026 | 32 | 1.87 | 0.93 | 56 |
| `ForecastDispersion` | full | 28 | 0.83 | 0.37 | 50 |
| `ForecastDispersion` | 2024-2026 | 28 | 0.83 | 0.37 | 50 |
| `DownRecomm` | full | 31 | −0.85 | −0.99 | 45 |
| `DownRecomm` | 2024-2026 | 31 | −0.85 | −0.99 | 45 |
| `UpRecomm` | full | 31 | −1.46 | −1.54 | 32 |
| `UpRecomm` | 2024-2026 | 31 | −1.46 | −1.54 | 32 |
| `ChForecastAccrual` | full | 31 | 0.44 | 0.34 | 45 |
| `ChForecastAccrual` | 2024-2026 | 31 | 0.44 | 0.34 | 45 |
| `ChangeInRecommendation_new` | full | 44 | −1.33 | −1.73 | 36 |
| `ChangeInRecommendation_new` | 2013-2020 | 14 | −0.55 | −0.38 | 36 |
| `ChangeInRecommendation_new` | 2021-2023 | 15 | −0.95 | −1.00 | 40 |
| `ChangeInRecommendation_new` | 2024-2026 | 15 | −2.43 | −1.55 | 33 |
| `ChangeInRecommendation_nz` | full | 39 | 1.13 | 0.93 | 56 |
| `ChangeInRecommendation_nz` | 2021-2023 | 12 | 0.90 | 0.48 | 58 |
| `ChangeInRecommendation_nz` | 2024-2026 | 16 | 3.12 | 1.51 | 69 |
| `AnalystRevision_pos` | full | 31 | 1.46 | 1.49 | 68 |
| `AnalystRevision_pos` | 2024-2026 | 31 | 1.46 | 1.49 | 68 |
| `ForecastDispersion_pos` | full | 28 | 0.95 | 0.41 | 54 |
| `ForecastDispersion_pos` | 2024-2026 | 28 | 0.95 | 0.41 | 54 |
| `MeanRecomm` | full | 117 | 0.48 | 0.87 | 57 |
| `MeanRecomm` | 2013-2020 | 47 | 1.26 | 1.63 | 60 |
| `MeanRecomm` | 2021-2023 | 36 | −0.35 | −0.29 | 53 |
| `MeanRecomm` | 2024-2026 | 34 | 0.29 | 0.31 | 59 |

| 信号 | 和现有 27 个因子的截面秩相关 ×100（前 5） |
|---|---|
| `ChangeInRecommendation` | high_52w 2.6 / mom_12_1 2.2 / amplitude_20 -2.2 / mom_6_1 1.9 / ivol_60 -1.9 |
| `AnalystRevision` | ni_yoy 12.5 / dni_yoy 12.2 / mom_12_1 11.2 / mom_6_1 10.4 / high_52w 10.2 |
| `FEPS` | roe_ttm 45.8 / roa_ttm 43.3 / ln_float_mcap -26.3 / ep_ttm 23.2 / gross_margin_ttm 19.3 |
| `ForecastDispersion` | ep_ttm 18.9 / roa_ttm 16.9 / dy_ttm 16.3 / roe_ttm 16.0 / vol_60 15.8 |
| `REV6` | mom_12_1 40.9 / ni_yoy 37.1 / dni_yoy 36.5 / rev_yoy 23.9 / dy_ttm -20.5 |
| `ChangeInRecommendation_new` | mom_12_1 2.1 / ivol_60 -1.9 / ni_yoy 1.8 / mom_6_1 1.6 / vol_60 -1.5 |
| `ChangeInRecommendation_nz` | high_52w 4.2 / rev_yoy 4.2 / ni_yoy 3.9 / rev_1m -3.1 / dni_yoy 3.1 |
| `AnalystRevision_pos` | ni_yoy 12.9 / dni_yoy 12.6 / mom_12_1 11.4 / mom_6_1 10.7 / high_52w 10.5 |
| `ForecastDispersion_pos` | ep_ttm 22.5 / roa_ttm 20.4 / roe_ttm 19.4 / dy_ttm 19.2 / vol_60 16.9 |
| `MeanRecomm` | roe_ttm 9.8 / ep_ttm 8.0 / roa_ttm 6.9 / high_52w 4.6 / mom_12_1 4.5 |

`FEPS`（预期 EPS 的水平）和 `roe_ttm` / `roa_ttm` 秩相关 45.8 / 43.3、和 `ln_float_mcap` −26.3——它基本是盈利能力和规模的代理。

## 8. 十分位平均下月收益（all_ew，全样本，%）

| 信号 | D1 | D2 | D3 | D4 | D5 | D6 | D7 | D8 | D9 | D10 | D10−D1 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `ChangeInRecommendation` | 0.53 | 0.35 | 0.43 | 0.28 | 0.39 | 0.43 | 0.50 | 0.50 | 0.91 | 0.73 | 0.20 |
| `AnalystRevision` | 1.36 | 0.72 | 0.94 | 0.93 | 0.81 | 1.72 | 1.85 | 1.48 | 1.79 | 1.71 | 0.35 |
| `FEPS` | 0.92 | 1.05 | 0.50 | 1.76 | 1.21 | 1.53 | 0.97 | 2.18 | 1.38 | 1.52 | 0.60 |
| `ForecastDispersion` | 1.68 | 1.05 | 1.69 | 1.43 | 1.45 | 1.45 | 1.32 | 0.89 | 1.11 | 1.15 | −0.53 |
| `REV6` | 0.91 | 1.20 | 1.81 | 0.85 | 1.33 | 1.95 | 3.19 | 2.74 | 2.86 | 3.60 | 2.70 |
| `ChangeInRecommendation_new` | 1.57 | 0.72 | 1.33 | 0.08 | 1.14 | 0.79 | 1.41 | 1.04 | 0.47 | 1.11 | −0.46 |
| `ChangeInRecommendation_nz` | 0.47 | 0.76 | 0.02 | 0.79 | 1.38 | 0.63 | 0.28 | 0.81 | 1.25 | 0.48 | 0.01 |
| `AnalystRevision_pos` | 1.46 | 0.64 | 0.98 | 0.92 | 0.78 | 1.75 | 2.06 | 1.35 | 1.78 | 1.75 | 0.28 |
| `ForecastDispersion_pos` | 1.65 | 1.08 | 1.73 | 1.39 | 1.49 | 1.41 | 1.25 | 0.82 | 1.14 | 1.28 | −0.37 |
| `MeanRecomm` | 0.21 | 0.16 | 0.41 | 0.79 | 0.56 | 0.66 | 0.67 | 0.47 | 0.61 | 0.54 | 0.33 |

## 9. 累计 BH

本批 0 个信号满足样本规则（`data/exp25_bh_ls.csv` 为空），累计家族不变：加进去 100 个（`data/exp23_bh_processed_add.csv`）、替换 97 个（`data/exp23_bh_processed_replace.csv`）。即使把 `ChangeInRecommendation` 硬算进去，多空 t 1.23、IC 简单 t 2.31，也过不了闸门。

## 10. 每个信号一句话

- **`ChangeInRecommendation`**：评级上调 − 下调 0.25（t 1.23），116 个月 IC 0.65（2.31）；只在共识真的变了的股票上（`ChangeInRecommendation_nz`）是 0.01（t 0.03）。不显著。
- **`AnalystRevision`**：预期上调的多空 0.36（t 0.63），31 个月，IC 1.53（1.57）；和 `ni_yoy` / `dni_yoy` / `mom_12_1` 相关 10–13。方向对，样本太薄。
- **`FEPS`**：0.60（t 0.75），盈利 / 规模代理。
- **`ForecastDispersion`**：−0.53（t −0.83），28 个月。
- **`DownRecomm` / `UpRecomm`**：−0.37（t −1.31）/ −0.64（t −2.16），方向与 OSAP 相反。
- **`ChForecastAccrual`**：0.38（t 1.27），31 个月；应计分组用面板 `accruals` 代理，它和 exp21 按 OSAP 定义算的 Accruals 秩相关只有 0.11。
- **`ChNAnalyst`**：构造出来但没有可评估月（非并列样本中位 8 只）。
- **`REV6`**：8 个可评估月（2024-11..2026-10），多空 2.70（t 1.39，简单 t），不出期间汇总。
- **`ConsRecomm`**：退化，不评估。
- **对照**：`MeanRecomm` 0.33（t 1.14）；`ChangeInRecommendation_new`（不延续、只用当月发研报的券商）−0.35（t −1.32）；`ChNAnalyst_an` / `ChNAnalyst_c3` 同样没有可评估月；`AnalystRevision_pos` / `ForecastDispersion_pos`（要求均值为正）和主规格几乎一样。

## 11. 局限

- **样本**：评级 2017-01 起、EPS 2024-03 起；EPS 类信号 28–32 个月、2021 年前 0 个月，按规则不计入 BH，结论只能当方向参考。
- **评级分布**：99.1% 是买入 / 增持，0.83% 是中性 / 持有，卖出 / 减持 0.03%——A 股卖方评级几乎没有区分度，这是 `ConsRecomm` 退化、`ChangeInRecommendation` 87% 为零的原因。
- **口径差别**：OSAP 用 IBES（`meanest` 取 fpi = 1，即下一个财年；分析师人数 `numest`）；我们用"当期有预测的券商最多的目标年度"和"券商家数"。延续期（评级 12 个月、EPS 3 个月）是按 IBES 惯例定的，不是 SignalDoc 写的。
- **`ChForecastAccrual` 的应计分组**是代理口径（面板 `accruals`）。
- **分位点切分丢弃退化月**（`ChangeInRecommendation` 77 个月）是我们的处理；OSAP 的 R 函数对全等信号也会跳过，但源码下载不到，无法核对具体条件。
- **没有做加工版**：本批 0 个候选，按前几批的惯例不做。
- **信号是原始值**，没有去极值 / 中性化 / 标准化。

## 12. 文件与下一步

- `research/factor_check/fetch_em_reports.py`：下载研报列表（按月、可断点续跑）
- `research/factor_check/exp25_osap_analyst.py`、`exp25_diag.py`、`exp25_report.py`
- 数据（不入 git）：`data5/em_reports/*.csv`（研报列表）、`data/panel.npz`、`data3/daily_close.npz`（沿用）
- 输出（不入 git）：`data/exp25_*`、`exp25_log.txt`、`exp25_diag_log.txt`、`data5_fetch.log`

**没做的 / 下一步**：

- 本批 0 个候选，全部只记录。
- **要不要买一份有历史的一致预期数据**（朝阳永续 / Wind / Choice），把分析师这一簇正经测一遍——你 12-29 定：先不买，先记着，以后再说。
- OSAP 331 个里还没测的：会计类约 30 个、Event 8 个（12-29 已测，见 `factor-check14-2026-12.md`：0 个候选，累计家族 105 / 102）、Options 9 个（12-29 已核对：全是 A 股不存在的个股期权信号，见 `factor-check15-2026-12.md`）、13F 8 个（12-29 已测，见 `factor-check16-2026-12.md`：2 个做不了、5 个计入 BH，累计家族 110 / 107）、Other 12 个、交易类 3 个。下一批做哪簇，等你定。
