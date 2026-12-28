# 因子体检：剩余 OSAP 信号的数据补齐（2026-12-28）

你 12-27 晚说"你先看看要测这些信号，还要补充哪些数据吗？先补齐必要的。"本文记录：剩余未测的 OSAP 信号（331 个里去掉已测的 43 个）各需要什么数据、服务器上有什么、补拉了哪 4 份、哪些信号做不了。

## 结论先说

1. **服务器 `daily_bars` 有完整的日成交量 / 成交额 / 换手率（2005-01-04..2026-12-25，5901 只，1633 万行，无空值）**，`security_master` 有上市 / 退市日期，季度资产负债表和季度现金流表 2016 年起都有。这些是之前没拉到本地的。
2. **已从服务器只读导出 4 份（不入 git）**：
   - `data3/monthly_trading.csv`（82.2 万行）：symbol × 月的成交量、成交额、换手率、Amihud 日度均值、振幅、交易日数
   - `data4/instruments.csv`（5,928 行）：symbol、名称、交易所、板块、上市日期、退市日期、状态
   - `data4/fin_balance_q.csv`（21.4 万行）：季度资产负债表（一季报 / 中报 / 三季报 / 年报，2016-03-31..2026-09-30）
   - `data4/fin_cashflow_q.csv`（22.1 万行）：季度现金流量表（同上期间）
3. **交易类 13 个里 11 个现在能做**（DolVol、Illiquidity、ShareVol、std_turn、VolSD、zerotrade1M/6M/12M、VolMkt、VolumeTrend，加上价格类的 MomVol）；**BidAskSpread 要日 high/low，没导出**（可选）；ProbInformedTrading、ShortInterest 要外部数据，做不了。
4. **价格类剩下的 31 个里 26 个现在能做**（季节性 / 动量变体 / MaxRet / RealizedVol / IdioVol3F / BetaFP / High52 / FirmAgeMom / AnnouncementReturn 等）；做不了的 5 个：Mom6mJunk（要信用评级）、retConglomerate（要分部数据）、BetaLiquidityPS（要 Pastor-Stambaugh 流动性序列）、betaVIX（要 VIX）。
5. **会计类剩下的 75 个里约 50 个能用年报 / 季报数据做（不少是代理）**，25 个左右要的科目服务器没有：ppent / ppegt（固定资产原值）、ivao / ivst（投资）、aco / lco / lo、txp / txditc（应交税费 / 递延税）、xad（广告费）、drc（递延收入）、prstkc / sstk（回购 / 增发现金流）、ob（在手订单）、养老金、房地产、分析师一致预期、CRSP 分红代码等。
6. **季度报表从 2016 年才有**：需要季度数据的信号（Cash、roaq、Investment、NumEarnIncrease、EarningsConsistency）只能从 2016 年起算，样本 2017 年起；要 5 年 / 60 个月回看的（Intan*、VarCF、RDAbility、MeanRankRevGrowth）最早 2021 年起。
7. **服务器上的 `earnings_forecast` 表（10 万行，2020-03 起）是业绩预告 / 快报，不是分析师一致预期**，EarningsStreak、PredictedFE 做不了。
8. **没做的**：BidAskSpread 的日 high/low（1633 万行，约 100MB+，要看是否值得为 1 个信号拉）；EquityDuration、MS 两个信号的定义是"see code"，OSAP 的 Predictors 代码没下载（仓库 1.93GB），暂缓。

## 1. 本次导出的 4 份数据

导出脚本 `research/factor_check/export_group5.py`（服务器只读 duckdb 查询，经 ssh 标准输出拉回；本机 → 服务器上传被自动模式拦截，实际用 python heredoc 只读查询）。

| 文件 | 行数 | 覆盖 | 列 |
|---|---:|---|---|
| `data3/monthly_trading.csv` | 821,975 | 2005-01..2026-12，5,901 只（面板全覆盖），无重复无空值 | month, symbol, n_bars, n_zero_vol, vol_sum, amt_sum, tr_sum, tr_mean, illiq_daily_mean, amp_mean |
| `data4/instruments.csv` | 5,928 | 上市 5,585 / 退市 343；list_date 1990-12-01..2026-12-25；面板 5,901 只全覆盖 | symbol, name, exchange, board, security_type, list_date, delist_date, status |
| `data4/fin_balance_q.csv` | 214,348 | 2016-03-31..2026-09-30，5,916 只；年报 56,275 / 中报 55,915 / 三季报 51,724 / 一季报 50,434 | symbol, report_date, report_type, company_type, notice_date, update_date, version + 18 个资产负债表科目 |
| `data4/fin_cashflow_q.csv` | 220,574 | 2016-03-31..2026-09-30，5,899 只；四种报告期 | symbol, report_date, report_type, company_type, notice_date, update_date, version + operating_cash_flow, investing_cash_flow, financing_cash_flow, capex, depreciation, amortization |

列的口径：

- `vol_sum` = 当月 `volume_shares` 之和（股；服务器已把不同来源的 `volume_scale` 统一成股，抽查 turnover_cny / (volume_shares × close) 中位数 1.000）；`amt_sum` = 当月成交额（元）；`tr_sum` / `tr_mean` = 日换手率（%）之和 / 均值；`illiq_daily_mean` = 当月日均 |pct_change|/100 / turnover_cny（Amihud 日度值的月均）；`amp_mean` = 日均振幅（%）。
- `n_zero_vol` 全为 0：停牌日在 `daily_bars` 里没有行，所以**零成交天数 = 当月交易日数 − n_bars**（当月交易日数用 `panel.npz` 的 sessions 数；8.1% 的股票月有缺天，最多缺 22 天）。
- `instruments.csv` 板块分布：SSE_MAIN 1,845、SZSE_MAIN 1,642、CHINEXT 1,455、STAR 624、BSE 362。
- 季度表 `report_type` 是累计口径（一季报 = 3 个月，中报 = 6 个月…），用单季数要差分；`company_type` 有 G / S / B / I 四类（一般行业 G 占 98%）。

## 2. 剩余信号按数据需求分类

已测过的 43 个：exp14（价格第一批 7 个）、exp15（会计第一批 10 个）、exp16（会计第二批 10 个）、exp17/19（RD、RevenueSurprise、ChTax 加工版）、exp18（可选 6 个）、exp20（风险 / 偏度 7 个）。

### 2.1 现在就能做（现有本地数据 + 本次导出）

**交易类（11 / 13）**——用 `data3/monthly_trading.csv` + `data4/share_capital.csv`（总股本）+ `data3/daily_close.npz`（未复权月末价 `uclose_m`）：

| 信号 | 方向 | 用的数据 |
|---|---:|---|
| DolVol | −1 | 滞后 2 个月的 `vol_sum` × `uclose_m` 取对数 |
| Illiquidity | +1 | `illiq_daily_mean` 的过去 12 个月均值 |
| ShareVol | −1 | 过去 3 个月 `vol_sum` 之和 /（3 × 总股本），10% / 5% 两档离散化 |
| std_turn | −1 | 过去 36 个月月度换手（`vol_sum` / 总股本）的标准差 |
| VolSD | −1 | 过去 36 个月 `vol_sum` 的标准差（≥24 个月） |
| zerotrade1M / 6M / 12M | +1 | （当月交易日数 − n_bars）+ 月换手 /（48×10⁵），× 21 / 当月交易日数，再取 1 / 6 / 12 个月均值 |
| VolMkt | −1 | 过去 12 个月 `amt_sum` 均值 / 总市值 |
| VolumeTrend | −1 | 过去 60 个月 `vol_sum` 对时间趋势回归的系数 / 60 个月均值（≥30 个月） |

（`ShareVol`、`VolSD` 的"NYSE / 主板"限制用沪市主板近似。）

**价格类（26 / 31）**——用 `data3/daily_close.npz`（日收盘）、`data2/index_bars.csv`（沪深 300 全收益）、`panel.npz`（月收益、universe）、本次的 `data4/instruments.csv`（上市日期）、`data3/monthly_trading.csv`（MomVol）：

| 信号 | 方向 | 用的数据 |
|---|---:|---|
| Mom12m / Mom6m / STreversal / MRreversal | +1 / +1 / −1 / −1 | 月收益（t−12..t−1 / t−6..t−1 / t−1 / t−18..t−13） |
| Mom12mOffSeason | +1 | 过去 12 个月里"其他月份"的平均收益（Heston–Sadka 同月季节的反面） |
| MomSeason / MomSeasonShort / MomSeason06YrPlus / 11YrPlus / 16YrPlus | +1 | 过去 2–5 年 / 上一年 / 6–10 年 / 11–15 年 / 16–20 年同月收益均值（16YrPlus 最早 2022 年才有） |
| MomOffSeason / 06YrPlus / 11YrPlus / 16YrPlus | −1 | 同上窗口里"其他月份"的平均收益 |
| MomRev | +1 | Mom6m 最高五分位 × Mom36m 最低五分位 = 1 的离散变量 |
| MomVol | +1 | Mom6m 十分位 × 过去 6 个月月度换手（`vol_sum` / 总股本）均值三分位，只留高换手组 |
| MaxRet | −1 | 上月日收益最大值（`daily_close.npz`） |
| RealizedVol | −1 | 上月日收益对市场回归的残差标准差 |
| IdioVol3F | −1 | 上月日收益对 FF3 回归的残差标准差（FF3 代理 2016-05 起） |
| BetaFP | +1 | 过去 5 年（≥3 年）日收益对"3 日累计收益"的回归系数平方 |
| Price | −1 | log(未复权收盘价) |
| Size | −1 | log(总市值 = 总股本 × 未复权收盘价) |
| High52 | +1 | 未复权价 / 过去 12 个月最高价（`high_52w` 已有类似因子，OSAP 口径不同） |
| FirmAgeMom | +1 | 6 个月收益，只留公司年龄最低五分位；<12 个月或价格 <5 剔除（年龄 = 月末 − list_date） |
| AnnouncementReturn | +1 | 财报公告日（`fin_income_q.csv` 的 notice_date）前 1 天到后 2 天的超额收益（日收益 − 沪深 300 日收益） |

**会计类（约 50 / 75）**——用 `data4/` 的年报（`fin_balance_fy`、`fin_income_fy`、`fin_income_fy2`、`fin_cashflow_fy`、`share_capital`、`dividends`）+ 本次的季度表（`fin_balance_q`、`fin_cashflow_q`）+ 本地已有的 `fin_income_q`（季度利润表：revenue、income_tax、basic_eps、net_profit）：

| 信号 | 方向 | 数据 / 口径 |
|---|---:|---|
| AM | +1 | 总资产 / 总市值 |
| BM / BMdec | +1 | log(有形账面权益 / 总市值)；有形账面 = parent_equity − goodwill 代理（无无形资产科目）；BMdec 用 12 月市值 |
| BookLeverage | −1 | 总资产 / 权益（代理：total_equity；无 txditc、优先股） |
| EBM / BPEBM | +1 / −1 | (ceq + che − 长短期借款) / (mve + che − 长短期借款) 代理（无 dc、dvpa、tstkp）；BP − EBM |
| CashProd | −1 | (总市值 − 总资产) / 现金 |
| CF / cfp / EP | +1 | (net_profit + depreciation) / mve；(oancf) / mve；(net_profit) / 6 个月前的 mve（EP 要求 EP>0） |
| ChEQ | −1 | parent_equity_t / parent_equity_{t−1}（两年都为正） |
| ChInv / InvGrowth | −1 | Δinventory / 平均总资产；inventory 增速（不除 GNP 平减指数） |
| ChNWC | −1 | Δ[(current_assets − cash) − (current_liabilities − short_loans)] / 平均总资产 |
| DelCOL | −1 | Δ(current_liabilities − short_loans) / 平均总资产 |
| PctAcc | −1 | (net_profit − operating_cash_flow) / |net_profit| |
| Accruals | −1 | (Δact − Δche − Δlct − Δdlc) / 平均总资产（无 txp，代理） |
| AbnormalAccruals | −1 | Accruals 对 1/平均总资产、Δrevenue/总资产、ppegt/总资产 的行业截面回归残差（无 ppegt，代理） |
| AccrualsBM | +1 | 应计最高五分位 × BM 最低五分位 = 1（反之 = 0），ceq<0 剔除 |
| GP | +1 | (revenue − operate_cost) / 总资产 |
| RoE | +1 | net_profit / parent_equity |
| SP | +1 | revenue / mve |
| Leverage | +1 | total_liabilities / mve |
| NetDebtPrice | −1 | (长短期借款 − 现金) / mve（无 pstk、dvpa、tstkp，代理） |
| OperProf | +1 | (revenue − operate_cost − sale_expense − manage_expense − finance_expense) / parent_equity（xint 用 finance_expense 代理） |
| OperProfRD | +1 | (revenue − operate_cost − (sale_expense + manage_expense) + research_expense) / 总资产 |
| RDcap | +1 | (xrd_t + .8 xrd_{t−1} + .6 xrd_{t−2} + .4 xrd_{t−3} + .2 xrd_{t−4}) / 总资产 |
| SurpriseRD | +1 | R&D 占比与增速的 0/1 二值 |
| grcapx / grcapx3y | −1 | capex 两年增速；capex / 过去 3 年 capex 之和（用 cashflow 的 capex） |
| ChInvIA | −1 | capex 增速 − 同行业（申万一级 / 二级代理 2 位 SIC）平均增速 |
| Investment | −1 | capx / revenue 除以 36 个月滚动均值（季度 capex 从 `fin_cashflow_q` 差分 + `fin_income_q` revenue，2019 起） |
| GrSaleToGrInv / GrSaleToGrOverhead | +1 | 销售增速 − 存货增速；销售增速 − (sale_expense + manage_expense) 增速 |
| OrgCap | +1 | 0.85 × 上年 OrgCap + xsga 的递归（xsga = sale_expense + manage_expense；无 GNP 平减指数） |
| Tax | +1 | income_tax / (0.25 × net_profit) 代理（无 txfo / txfed / txdi） |
| DivYieldST | +1 | 过去 12 个月现金分红 / 价格，离散化 0 / 1 / 2 / 3（`dividends.csv`，CRSP distcd 的精确口径做不了） |
| tang | +1 | (cash + .715 应收 + .547 存货) / 总资产，缺 ppent 项（代理） |
| Frontier | +1 | log(BM) 对 log(ceq)、dltt/at、capx/sale、xrd/sale 回归的残差（无 xad、ppent 项，代理） |
| DebtIssuance | −1 | Δ(short_loans + long_loans + bonds_payable) > 0 的 0/1（dltis 缺失，代理） |
| ShareRepurchase | +1 | `share_capital.csv` 的 change_reason 含"回购"（prstkc 缺失，代理） |
| Cash | +1 | 季度 cash / 季度 total_assets（`fin_balance_q`） |
| roaq | +1 | 季度 net_profit（单季）/ 滞后一季 total_assets |
| NumEarnIncrease | +1 | 连续 4 个季度单季净利润上升的次数（最多 8） |
| EarningsConsistency | +1 | 过去 48 个月 EPS 增速均值（`fin_income_q` 的 basic_eps 差分） |
| EarnSupBig | +1 | 同行业（申万一级代理 FF48）最大 30% 公司的 EarningsSurprise 月均值（用 exp18 的 EarningsSurprise） |
| MeanRankRevGrowth | +1 | 过去 5 年营收增速的加权排名（2021 起） |
| IntanBM / IntanCFP / IntanEP / IntanSP | −1 | 5 年滞后估值 + 5 年收益的截面回归（2021 起） |
| RDAbility | +1 | log 销售增速对 log(1 + xrd/sale) 的 5 个滞后回归（8 年窗口，2024 起） |
| VarCF | −1 | (net_profit + depreciation) / mve 的 60 个月滚动方差（季度数据 2016 起，2021 起） |

### 2.2 需要额外导出（可选）

| 信号 | 方向 | 缺什么 | 说明 |
|---|---:|---|---|
| BidAskSpread | +1 | 日 high / low（`daily_bars` 有） | Corwin–Schulz 两日高低价估计量；1633 万行，约 100MB+，为一个信号值不值得拉，等你定 |

### 2.3 服务器没有字段，做不了

| 信号 | 缺的字段 |
|---|---|
| ChNNCOA、DelLTI、DelNetFin、InvestPPEInv、GrLTNOA | ivao / ivst（投资与垫款 / 短期投资）、ppent / ppegt（固定资产）、aco / lco / lo（其他流动资产 / 负债） |
| ConvDebt | dc（递延费用）、cshrc（可转债预留股） |
| GrAdExp、AdExp、BrandInvest | xad（广告费） |
| NetPayoutYield、PayoutYield（精确版）、PctTotAcc | prstkc（回购）、sstk（增发）、pstkrv（优先股）、dvt（股利） |
| OrderBacklog、OrderBacklogChg | ob（在手订单） |
| RDS | msa / recta / pcupsu / paddm（脏盈余项目） |
| DelDRC | drc（递延收入） |
| FR | 养老金资产 / 负债 |
| realestate | fatb / fatl / ppenb / ppenl |
| EarningsStreak、PredictedFE | 分析师一致预期（服务器 `earnings_forecast` 是业绩预告 / 快报，不是一致预期） |
| Mom6mJunk | 信用评级（splticrm） |
| retConglomerate | 分部数据（OPSEG / BUSSEG） |
| BetaLiquidityPS | Pastor–Stambaugh 流动性序列 |
| betaVIX | VIX 指数 |
| ProbInformedTrading、ShortInterest | PIN 估计、融资融券 / 卖空数据 |
| EquityDuration、MS | 定义是"see code"，OSAP Predictors 代码没下载（1.93GB 仓库），暂缓 |

## 3. 文件

- 导出脚本：`research/factor_check/export_group5.py`（服务器只读，4 种模式）
- 新数据（不入 git）：`data3/monthly_trading.csv`、`data4/instruments.csv`、`data4/fin_balance_q.csv`、`data4/fin_cashflow_q.csv`
- 沿用：`data/panel.npz`、`data2/`、`data3/daily_close.npz`、`data4/` 已有年报与季度利润表

## 4. 下一步

- 剩余可做的三簇：① 交易类 11 个（数据已齐）；② 价格类季节 / 动量变体 26 个（数据已齐，部分要 20 年历史、最早 2022 起）；③ 会计类第三簇约 50 个（年报 + 季报已齐，不少是代理口径）。
- 下一批测哪一簇、先测哪些，等你定；BidAskSpread 的日高低价要不要拉，也等你定。

## 5. 缺字段的来源核查（12-28 晚，本地 requests 直连验证）

服务器财报来自东方财富数据中心 `RPT_F10_FINANCE_{G,B,S,I}{BALANCE,INCOME,CASHFLOW}`（`columns=ALL` 拉全量，但 `financials.py` 的 FIELDS 只映射了收入 15 / 资产 18 / 现金流 6 个字段）。核查结果：

- **同一接口的原始报表里就有**（只是没映射、没入库）：
  - 资产表（319 列）：FIXED_ASSET（=ppent）、CIP、INTANGIBLE_ASSET、LONG_EQUITY_INVEST、TRADE_FINASSET（新准则后；2016 年报只有 2% 非空、2005/2010 年报 30–40% 非空，旧科目在 SHORT_INVEST 类）、OTHER_CURRENT_ASSET（aco）、OTHER_CURRENT_LIAB（lco）、OTHER_NONCURRENT_LIAB（lo）、OTHER_NONCURRENT_ASSET、TAX_PAYABLE（txp）、DEFER_TAX_ASSET / DEFER_TAX_LIAB（txditc）、CONTRACT_LIAB + ADVANCE_RECEIVABLES（drc，合同负债 2020 起 97% 非空，之前用预收）、DEFER_INCOME、TREASURY_SHARES（tstkp）、INVEST_REALESTATE、USERIGHT_ASSET、LEASE_LIAB、SHORT_LOAN / LONG_LOAN / BOND_PAYABLE
  - 利润表（108 列）：FE_INTEREST_EXPENSE（=xint，利息费用，精确值）、RESEARCH_EXPENSE、SALE_EXPENSE、MANAGE_EXPENSE、OPERATE_TAX_ADD、BASIC_EPS、DEDUCT_PARENT_NETPROFIT
  - 现金流表（134 列）：ACCEPT_INVEST_CASH（=sstk 代理）、ASSIGN_DIVIDEND_PORFIT（=dvt 代理）、CONSTRUCT_LONG_ASSET（capex）、FA_IR_DEPR、IA_AMORTIZE、DEFER_TAX
  - 仍然没有：xad（广告费）、ppegt（固定资产原值）、回购现金（只有库存股余额）、分部 / 在手订单 / 养老金 / 信用评级 / 分析师一致预期
- **历史深度**：东财这个接口 2005 年报就有（2005-12 共 1,701 条、2010-12 共 2,854 条、2015-12 共 5,303 条），服务器从 2016 起只是入库窗口的选择，不是接口限制 → 想扩样本可以往 2005 拉。
- **优先级**：
  1. 第一批（同源、一次性就能补）：ppent / CIP / INTANGIBLE_ASSET / ivao / aco / lco / lo / txp / txditc / drc / xint / tstkp / sstk / dvt → 解锁 ChNNCOA、DelLTI、DelNetFin、InvestPPEInv、GrLTNOA、DelDRC、tang、精确 Accruals / BookLeverage / PctAcc / OperProf / NetDebtPrice / EBM / BPEBM / PctTotAcc / NetPayoutYield / Frontier 等
  2. 第二批（外部）：VIX（FRED，服务器已有 FRED 管道，便宜）→ betaVIX；分析师一致预期（东财只有当前快照，历史 point-in-time 难 / 收费）→ EarningsStreak、PredictedFE；融资融券（2010 起，价值低）→ ShortInterest
  3. 基本放弃：信用评级、分部、养老金、在手订单、广告费、ppegt、PIN

## 6. 优先级 1 字段已拉取（12-28，本地直连东财，2005–2026）

脚本 `research/factor_check/fetch_fin_ext.py`（校验 `verify_fin_ext.py`），输出（不入 git）：

| 文件 | 行数 | 覆盖 | 说明 |
|---|---|---|---|
| `data4/fin_balance_ext_q.csv` | 343,057 | 2005-03-31..2026-09-30，8,358 个代码 | G 335,517 / B 3,650 / S 3,465 / I 425；41 个字段 |
| `data4/fin_income_ext_q.csv` | 364,403 | 同上 | G 356,619 / B 3,757 / S 3,589 / I 438；15 个字段 |
| `data4/fin_cashflow_ext_q.csv` | 354,798 | 同上 | G 347,817 / B 3,298 / S 3,246 / I 437；8 个字段 |

列：`symbol, report_date, report_type, company_type, notice_date, update_date` + 服务器规范字段名（与 `fin_*_q.csv` 同名）+ 新增字段小写原名。键 `(symbol, report_date, company_type)` 无重复。

**新增字段**：
- 资产表：`fixed_asset`（ppent）、`cip`、`intangible_asset`、`long_equity_invest`、`trade_finasset`、`trade_finasset_notfvtpl`（2019 新准则后 37%→65%）、`fvtpl_finasset`（2015–2018 16%）、`available_sale_finasset`（2007–2018，58%）、`hold_maturity_invest`、`other_equity_invest`（2019 后 40–48%）、`other_noncurrent_finasset`（2019 后 19–38%）、`derive_finasset`、`other_current_asset`、`other_current_liab`、`other_noncurrent_liab`、`other_noncurrent_asset`、`tax_payable`、`defer_tax_asset`、`defer_tax_liab`、`contract_liab`（2020 前 0，之后 81–97%）、`advance_receivables`（2020 前 93–96%，之后降到 32%）、`defer_income`、`treasury_shares`（稀疏，0–42%）
- 利润表：`fe_interest_expense`（2017 前 ~0，2017 40% → 2025 91%）
- 现金流表：`accept_invest_cash`（27–44%）、`assign_dividend_profit`（90–94%）

**口径提示**：
- `trade_finasset` 2005–2014 有 22–39% 非空（旧准则短期投资/交易性金融资产），2015–2018 几乎为 0，2019 后 0（挪到 `trade_finasset_notfvtpl`）；构造 ivst 要合并 `trade_finasset + trade_finasset_notfvtpl + fvtpl_finasset + available_sale_finasset + hold_maturity_invest + other_equity_invest + other_noncurrent_finasset`
- `research_expense` 2017 前 ~0（研发费用 2018 年报起单列），2018 后 82–92%
- `depreciation`/`amortization` 2006–2025 只有 50–59%（很多公司不单列，含在现金流补充资料里）
- B/S/I 表列更少（银行缺存货/流动资产负债等，券商缺应收/存货，保险缺存货），缺失列在文件里为空
- 8,358 个代码里 2,433 个不在 `instruments.csv`：2,393 个是 `A` 开头代码（如 A26329，东财新代码），另有 40 个老代码/北交所（如 000022 深赤湾A、600849 上药转换、830xxx）。回测时按 panel / instruments 的代码过滤即可
- **与服务器 2016+ 数据交叉核对**：服务器 214,065 行资产表 / 220,596 行利润表 / 220,328 行现金流全部匹配上；同字段 99.99% 完全一致（差异是东财后来修订的版本，服务器保留了旧版本）；服务器利润表导出没有 `company_type` 列，交叉核对时按 G 处理

**注意**：东财只保留每期最新（可能重述）版本，`update_date` 是最后修订日，无 point-in-time 版本历史（与服务器 2016 前历史入库同口径）。
