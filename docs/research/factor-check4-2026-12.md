# 因子体检第四组：Chen & Zimmermann 开源因子库（OSAP）（2026-12-27）

来源：B 站「峨眉峰还独照」第四组视频 BV1QMSKYvEgX「【量化论文速读】300因子回测报告，帮你少走复现弯路」（见 `docs/research/bilibili-emeifeng-2026-12.md` §3「第四组」）。本组只做调查：找到论文、找到代码、对照方法、真跑一次、分类、列出原出处论文；**还没有对任何 OSAP 因子做 A 股回测**。

| 用户要的四件事 | 结果 |
|---|---|
| 1. 原论文 | Chen & Zimmermann (2022)《Open Source Cross-Sectional Asset Pricing》，Critical Finance Review 11(2): 207–264（SSRN 3604626；工作论文 FEDS 2021-037） |
| 2. 开源源码 + 对照 + 真跑一次 | 仓库 `OpenSourceAP/CrossSection`；方法对照见 §3；原样跑不了（要 WRDS 和 R），我把组合构建函数逐行移植成 Python 并在我们 27 因子面板上跑了一遍（§4） |
| 3. 因子分类 | 按数据来源 8 类、按经济主题 37 类、按原文可预测性 5 类；哪些我们能做见 §5 |
| 4. 原出处论文 | SignalDoc 每一行都带原论文（作者、年份、期刊、关键表、原文 t 值）；共 160 篇，见 §6 |

脚本在 `research/osap/`：`osap_port.py`（组合构建移植）、`run_osap_on_ashare.py`（在 A 股面板上跑）、`classify_signals.py`（分类和论文清单）。输入 `research/osap/SignalDoc.csv`（2026.10 数据发布版）。输出在 `research/osap/data/`（不入 git）。原论文 PDF、仓库压缩包、下载的数据在 `scratch/osap/`（不入 git）。

## 结论先说

1. **论文找到了**：Chen & Zimmermann (2022)，美联储的 Chen 和科隆大学的 Zimmermann。论文版是 319 个特征、153 篇原论文：161 个 clear predictor、44 个 likely predictor、14 个 not-predictor、100 个 indirect signal。最新数据（2026.10 版 SignalDoc）已经长到 331 行：212 个 Predictor（165 clear + 47 likely）+ 114 个 Placebo（100 indirect + 14 not）+ 5 个 Drop，涉及 160 篇原论文（作者+年份）。视频里念的 319 / 161 / 44 / 153 都是 2021 年论文版的数字。
2. **代码是公开的、数据也是公开的**：`github.com/OpenSourceAP/CrossSection`，Python 造信号 + R 建组合；数据在 Hugging Face（`OpenSourceAP/CrossSection`，2026.10 版），不需要 WRDS 也能下载别人算好的信号和组合收益。**原样跑仓库不行**：下载数据要 WRDS（CRSP、Compustat、IBES、OptionMetrics、13F），组合那一步是 R，本机也没有 R。
3. **他们的方法比我们“粗”**：按每篇原论文的设定各做各的（十分位或五分位、等权或市值加权、月/季/年调仓、按原文的股价/交易所过滤），信号不标准化、不中性化，t 值是普通 t（mean/sd×√n），用原论文的样本期；我们的方法是一套统一流程（1,800 只流动性池、去极值、行业+市值中性化、五分位、开盘到开盘、Newey-West t、样本外闸门）。两者唯一的“组合构建”几乎一样：都是按信号排序取最高组减低组。
4. **真跑了一次**：把 `01_PortfolioFunction.R` 移植成 Python（`research/osap/osap_port.py`），在我们的 27 因子面板上按他们的做法（十分位、等权、信号滞后 1 个月、LS = 最高十分位 − 最低十分位、普通 t）跑了一遍。结果和我们 exp1 的 `all_ew` 十分位多空**几乎逐位一致**（月均收益差 <0.02 个百分点，除了下面说的 dy_ttm）；t 值的差别只来自 t 的算法（普通 t 对 Newey-West），例如 ivol_60 普通 t 6.04 对 NW 8.84，vol_60 3.79 对 5.60，bp 2.85 对 3.51。**顺带发现我们自己 exp1 的一个小毛病**：`dy_ttm` 在 2006-01..2016-02 共 122 个月里全是 0（没有截面差异），exp1 照样分十组算了；按 OSAP 的代码（断点退化就丢掉这个月）应只算 2016-03 起的 128 个月——那 128 个月是月均 +0.76%、t 3.08，而 exp1 写的 250 个月 +0.31%、t 1.92 是被那 122 个月稀释的。本组按要求没有改第一组的东西，记在这里。
5. **分类**：按数据来源，会计类 196 个（Predictor 99）、价格类 56 个（45）、分析师 21（18）、交易类 20（13）、其他 13（12）、期权 9（9）、13F 8（8）、事件 8（8）。按经济主题，最多的是其他 39、估值 30、盈利 19、投资（含另类）29、流动性 16、外部融资 16、动量 15。**我们能做的只有会计、价格、交易三类**（我们有三张财报、日线、换手、股本、分红、行业）；分析师、期权、13F、事件四类共 46 个（Predictor 44 个）没有数据。我们现有 27 个因子在 OSAP 里几乎都能找到对应，重叠见 §5.4。
6. **原出处论文**：SignalDoc 的 `Authors / Year / Journal` 列就是每个因子的原论文，另外还有 `Key Table in OP`（原文哪张表）、`Test in OP`（原文用的什么检验）、`Return / T-Stat`（原文报告的收益和 t）、`Detailed Definition`（原文定义）。160 篇里发在 JF 的 91 个信号、JFE 73、AR 43、JAE 23、RFS 20、JAR 17、JFQA 12；只有 3 行没有期刊（ChangeRoA、ChangeRoE、DivYieldAnn）。**“找原出处论文”这件事已经不用再找了：表里就有，而且带原文的关键表和 t 值。**

---

## 1. 原论文

- **标题**：Open Source Cross-Sectional Asset Pricing
- **作者**：Andrew Y. Chen（Federal Reserve Board，美联储理事会）、Tom Zimmermann（University of Cologne）
- **发表**：Critical Finance Review, 2022, 11(2): 207–264；SSRN abstract_id=3604626（2020-05-18 首次上传）
- **工作论文版**：Finance and Economics Discussion Series 2021-037，2021 年 3 月（PDF：`scratch/osap/2021-037pap.pdf`，`paper.txt` 是它的文字版）
- **数据网站**：openassetpricing.com（SignalDoc 浏览器、FAQ、历年数据发布说明）；数据在 Hugging Face `OpenSourceAP/CrossSection`，最新分支 `Data-Release-2026.10`

论文的核心（视频讲的就是这些）：

- 319 个特征来自三篇 meta 研究：Hou, Xue, Zhang (2020) 的 240 个 + McLean & Pontiff (2016) 和 Green, Hand, Zhang (2017) 补的 49 个 + Harvey, Liu, Zhu (2016) 的 30 个，共 153 篇原论文。
- 每个特征都按原文做法造信号和组合（“attempted reproduction”），然后拿复现的 t 值和原文报告的 t 值对比。
- 161 个 clear predictor 里 98% 的复现 t > 1.96；44 个 likely predictor 的复现 t 平均约 2；复现 t 对原文 t 的回归斜率 0.90、R² 83%；清晰预测因子按数据来源分：会计类 73/74 成功、价格类 40/41、其余 43/44。
- 其余 114 个（14 个 not-predictor + 100 个 indirect signal）大多是 HXZ 的变体或“原文只给了间接证据”的信号。
- 流动性调整（第 5.2 节）：月均收益从约 60 bp 降到约 40 bp（约 1/3），股价 >$5 的过滤最轻，NYSE、市值过滤、市值加权效果相近；调仓频率从月降到年，收益递减（第 5.3 节）。
- 论文版的局限（视频也提到）：只做 long-short，t 值用原始收益，没有扣显式手续费；成本分析用的是过滤和市值加权，不是费用扣减。

> 视频里“2008 年之后的论文更可信、顶级期刊更可信、原文收益越高的因子发表后衰减越大”这些说法来自这篇论文后面的部分；视频的数字多为约数，以上面论文的原文为准。

## 2. 开源仓库与数据

### 2.1 仓库 `github.com/OpenSourceAP/CrossSection`

```
Signals/pyCode/         # Python：下载数据、造信号
  01_DownloadData.py    #   从 WRDS 下载 CRSP / Compustat / IBES / OptionMetrics / 13F 等
  02_CreatePredictors.py
  03_CreatePlacebos.py
  SignalMasterTable.py  #   所有信号共用的大表
  Predictors/           #   193 个 .py，每个信号一个（如 Accruals.py、Mom12m.py）
  Placebos/             #   not-predictor / indirect 信号
  DataDownloads/        #   各数据源的下载脚本
  utils/                #   save_standardized、winsor2、stata_replication、pipeline_checks 等
Portfolios/Code/        # R：从信号建组合
  master.R
  01_PortfolioFunction.R  #  核心：signalname_to_ports（排序、断点、滞后、加权、多空）
  20_PredictorPorts.R     #  按 SignalDoc 跑 212 个 Predictor
  30_PredictorAltPorts.R  #  另类设定：十分位/五分位、等权/市值加权、持有期、流动性过滤
  21_PredictorExhibits.R  #  论文图表
Shipping/Code/          # 打包对外发布的数据
SignalDoc.csv           # 331 行 × 29 列：每个信号的定义、原文、分类、原文 t 值、组合设定
```

- **怎么跑**：`Signals/pyCode/master.py`（Python，先下载再建信号）→ `Portfolios/Code/master.R`（R，建组合）。需要 `pip install -r requirements.txt`、R 包 `googledrive`、`.env` 里的 WRDS 和 FRED 账号；7 个 OptionMetrics 隐含波动率信号要从作者的 Google Drive 登录下载（`gdrive_login.R`）。
- **运行规模**：`master.py` 里的每个下载脚本超时 60 分钟；`01_DownloadData.py` 是单线程按顺序跑几十个脚本（我们没跑，只看了代码）。
- **信号构造的写法**（看 `Predictors/Accruals.py` 和 `utils/`）：每个信号一个独立脚本，读 `../pyData/Intermediate/` 里的中间表（如 `m_aCompustat.parquet`，月度 Compustat，带 `time_avail_m` 可用月），算完用 `save_predictor` 存 `permno, yyyymm, 信号值`。会计数据的滞后在下载步骤就做掉了（年报 6 个月、季报 1 个季度），少数用 RDQ 公告日。**信号本身不做去极值、不中性化**（193 个 Predictor 里只有 6 个用到 `winsor2`），过滤（股价 >$5、交易所等）不在信号里做，留到组合那一步按 `SignalDoc.csv` 的 `Filter` 列做。

### 2.2 数据（Hugging Face，2026.10 版）

本机直连 huggingface.co 不通，走镜像 `hf-mirror.com` 下载。目录：

| 文件 | 内容 | 大小 |
|---|---|---:|
| `SignalDoc.csv` | 331 个信号的说明和手收集的原文统计 | 183 KB |
| `Firm Level Characteristics/Predictors.parquet` | 212 个 Predictor 的月度信号值（permno × yyyymm × 212 列，554 万行） | 1.93 GB |
| `Firm Level Characteristics/signed_predictors_dl_wide.parquet` | 同上，按原文方向乘了符号 | 1.93 GB |
| `Firm Level Characteristics/Placebos.parquet` | 114 个 Placebo 信号 | 1.01 GB |
| `Portfolios/Full Sets OP/PredictorPortsFull.parquet` | 每个信号 01–10 十分位组合和 LS 的月度收益（124 万行） | 18.7 MB |
| `Portfolios/Full Sets OP/PredictorLSretWide.parquet` | 212 个信号的 LS 月度收益宽表（1,200 个月 × 213 列，1926-01 至 2025-12） | 1.4 MB |
| `Portfolios/Full Sets OP/PredictorSummary.xlsx` | 每个信号每个组合的 t、均值、波动、样本数（样本内/之间/发表后） | 1.1 MB |
| `Portfolios/Full Sets Alt/*.parquet` | 另类设定：十分位/五分位、EW/VW、持有 1/3/6/12 月、流动性过滤（价格>$5、NYSE、市值>NYSE20%） | 各 12–26 MB |
| `Portfolios/DailyPortfolios/` | 日度组合（未下载） | — |

下载到 `scratch/osap/data/` 的是 `PredictorPortsFull.parquet`、`PredictorLSretWide.parquet`、`PredictorSummary.xlsx`、`Release Notes 2026.10.md`。1.93 GB 的 `Predictors.parquet` 没有整份下载，只通过 HTTP Range 读了 schema（56 个 row group、212 列信号 + permno + yyyymm）。

**2026.10 版的发布说明里值得注意的**：数据到 2025-12；7 个 OptionMetrics 信号还停在 2022-12（OptionMetrics 2024 年改了口径）；治理指数类到 2007；CRSP 换成了 CRSP v2（CIZ），和旧版比 75% 的预测因子 LS 回归 R² > 98%；26 个信号这一版有非平凡修订。

### 2.3 我们核对过的他们公开数据（确认我们的理解没错）

- `PredictorPortsFull` 里每个信号的 `LS` 收益 = 最高组收益 − 最低组收益（AM、Accruals、Mom12m、STreversal 逐月最大差 0.0000）。
- 用 `PredictorSummary` 里的 `SampleStartYear..SampleEndYear` 截出样本内，按 `t = mean/sd*sqrt(n)` 从 `PredictorPortsFull` 重算 212 个 Predictor 的 t，和 `PredictorSummary` 的 `tstat` 全部对得上（中位绝对差 0.00，全部 ≤0.01，只是四舍五入到两位小数）。
- 所以：**他们的 LS 就是“最高组 − 最低组”，t 就是普通 t，样本内就是原文的 SampleStartYear..SampleEndYear**。

## 3. 他们的复现方法 vs 我们的方法

| 项目 | OSAP（Chen & Zimmermann） | 我们（ADR-009 / factor_check） |
|---|---|---|
| 市场、数据 | 美股：CRSP v2、Compustat、IBES、OptionMetrics、13F、TAQ 等（WRDS） | A 股：日线、三张财报（带公告日）、股本、分红、行业 |
| 样本期 | 每个因子用原论文的样本期（SignalDoc `SampleStartYear..SampleEndYear`）做样本内 | 固定 2021-01..2023-12 样本内、2024-01..2026-09 样本外（只跑一次）；factor_check 另用 2005/2006 起全历史 |
| 频率 | 全部月频；低频变量取最近可得值；年报滞后 6 个月、季报滞后 1 个季度（少数用 RDQ） | 月末因子值；财报按公告日可得 |
| 信号处理 | 按原文原样，**不标准化、不中性化**；少数原文的过滤在信号里置缺失 | MAD 去极值（k=3）→ 对申万一级行业哑变量和对数流通市值回归取残差 → 标准化 |
| 方向 | 按原文手收集的 `Sign` 给 LS 乘符号 | 事前假设方向（`features/registry.py`） |
| 股票池、过滤 | 按原文：股价 >$5、NYSE、市值过滤等（SignalDoc `Filter` 列）；默认全部 CRSP 股票 | 固定 1,800 只流动性池（20 日成交额 + 流通市值各半排名），价格 ≥2 元，非风险警示，上市满 250 日，覆盖率 ≥80% |
| 组合 | 按原文的 `LS Quantile`（十分位或五分位）、`Stock Weight`（等权默认，部分市值加权）、`Portfolio Period`（月/季/年调仓） | 五分位；等权 / 流通市值加权；月度调仓 |
| 收益口径 | CRSP 月收益，信号月末滞后 1 个月（yyyymm+1） | 信号次日开盘买入，下次调仓后首个开盘卖出（`ret_1m_oo`），剔除次日停牌/涨停 |
| 多空定义 | 最高组 − 最低组（`LS = retL + retS`） | 顶分位 − 底分位；主指标是顶分位 − 股票池等权（纯多头） |
| t 值 | 普通 t：`mean/sd*sqrt(n)`；LS 要求 min(Nlong, Nshort) ≥ 20；样本内 | Newey-West（3 阶） |
| 显著性、分类 | 对照原文 t：clear / likely / not / indirect；成功 = 复现 t > 1.96 | \|t\| > 3 或 BH 校正 q < 0.05；样本外闸门；每次试验登记 |
| 成功标准 | 复现 t 和原文 t 的回归（斜率 0.90、R² 83%） | 内部一致性 + 样本外一次 |

**相同的地方**：都是月度调仓、按信号排序分组、多空 = 最高组 − 最低组、信号滞后 1 个月；都是“先算信号、再按规则分组、最后看 LS 的均值和 t”。所以他们在 `01_PortfolioFunction.R` 里的排序逻辑可以直接用在我们的面板上（§4）。

**不一样的地方，按对结果影响的大小**：

1. **有没有中性化**：他们不中性化，信号直接排；我们中性化后再排。对价值、规模、行业相关的因子影响最大。
2. **t 的算法**：普通 t 对 Newey-West。因子月度多空收益有负自相关时 NW t 更高（例如 bp 2.85→3.51、ivol_60 6.04→8.84、vol_60 3.79→5.60），正自相关时更低。**同一套数据换个 t 公式，显著个数就不同**（全样本：OSAP 普通 t 19 个 >1.96，我们 NW t 20 个 >2）。
3. **样本期**：他们用原文的样本期（多数在 1960–2000 年代），我们用 2006 起、2021–2023 样本内。
4. **股票池**：他们全部 CRSP 股票（含微盘），按原文偶尔过滤；我们固定 1,800 只。
5. **收益口径**：他们收盘到收盘；我们开盘到开盘、剔除涨停和停牌。
6. **组合设定**：他们跟着原文走（十分位/五分位、EW/VW、季/年调仓）；我们统一五分位、月度、EW/VW 两种。
7. **方向**：他们按原文结果的符号；我们事前定方向。

## 4. 真实跑了一次

**为什么不能原样跑**：仓库的 `master.py` 要 WRDS 账号和几十 GB 的 CRSP/Compustat 数据，`master.R` 要 R 和 CRSP 收益；本机没有 R，也没有 WRDS。**能做的是把组合构建函数移植到 Python，用我们自己的面板跑。**

**怎么跑的**（`research/osap/osap_port.py`、`run_osap_on_ashare.py`）：

- 逐行对照 `01_PortfolioFunction.R`：按信号在当月横截面的分位点（`quantile`，R 默认 type 7 = numpy 默认 linear）定 9 个断点分 10 组；最低组 `signal <= b1`，中间组 `b_{i-1} < signal < b_i`，最高组 `signal >= b9`（极值组“从宽”）；信号为 t 月的，对 t+1 月收益（我们的 `ret_1m_oo[k]` 就是“t 月末选股、持有到下一月末”的收益，和 R 里 `yyyymm + 1` 一致）；等权平均；LS = 最高组 − 最低组；t = mean/sd×√n（`sumportmonth` 的写法）；`min(Nlong, Nshort) >= 20` 才计入 LS；断点退化（最高断点 == 最低断点）的月份丢掉（R 的 `idgood`）。
- 输入：`research/factor_check/data/panel.npz`，27 个已经处理过的因子（方向已统一为“越大越好”）、1,800 只股票池、2006-01 至 2026-11 共 251 个月末。**注意**：我们的因子值是去极值、中性化、标准化之后的，不是 OSAP 那种原始信号；这次跑验证的是“排序 → 分组 → LS → t”这套机器，不是信号构造。
- 输出：`research/osap/data/osap_method_ashare_monthly.csv`（月 × 因子：LS、最高组、最低组、两组只数）、`osap_method_ashare_summary.csv`（全样本 / 2021–2023 / 2024–2026）。

**结果 1：和我们自己的 exp1 对得上。** 同一个月同一因子，移植版的 LS 月均和 exp1 的 `all_ew`（十分位多空）几乎一样（27 个因子里 26 个差 <0.02 个百分点；唯一例外 dy_ttm，见下）。把 exp1 的月度 LS 用普通 t 重算，也和移植版的 t 一致（bp 2.84 vs 2.85、rev_1m 6.18 vs 6.20、turn_vol_20 10.53 vs 10.46）。这说明他们的排序逻辑和我们的十分位多空是同一件事。

**结果 2：t 值差异只来自公式。** 全样本（2006-01 起，财报因子 2016/2017 起）：

| 因子 | 月数 | LS 月均 % | OSAP 普通 t | 我们 exp1 的 NW t |
|---|---:|---:|---:|---:|
| turn_vol_20 | 250 | 2.72 | 10.46 | 11.91 |
| turn_20 | 250 | 2.27 | 7.26 | 9.28 |
| pv_corr_20 | 250 | 1.54 | 8.79 | 8.72 |
| abn_turn | 250 | 1.68 | 6.94 | 7.37 |
| amihud_20 | 250 | 1.43 | 6.46 | 6.83 |
| rev_1m | 250 | 2.01 | 6.20 | 6.43 |
| ivol_60 | 250 | 1.97 | 6.04 | 8.84 |
| max_20 | 250 | 1.30 | 4.84 | 5.99 |
| amplitude_20 | 250 | 1.53 | 4.07 | 5.83 |
| vol_60 | 250 | 1.41 | 3.79 | 5.60 |
| ln_float_mcap | 250 | 0.51 | 1.19 | 1.20 |
| high_52w | 250 | −0.65 | −1.88 | −1.93 |
| mom_6_1 | 250 | −0.14 | −0.44 | −0.56 |
| mom_12_1 | 250 | 0.04 | 0.13 | 0.13 |
| bp | 127 | 1.18 | 2.85 | 3.51 |
| leverage | 127 | 0.15 | 0.76 | 0.95 |
| cfp_ttm | 116 | 0.76 | 2.81 | 3.49 |
| ep_ttm | 116 | 1.01 | 2.43 | 2.98 |
| sp_ttm | 116 | 0.78 | 2.36 | 2.86 |
| accruals | 116 | 0.22 | 1.13 | 1.05 |
| gross_margin_ttm | 116 | 0.44 | 1.74 | 2.30 |
| roa_ttm | 116 | 0.72 | 2.00 | 2.07 |
| roe_ttm | 116 | 0.66 | 1.86 | 2.02 |
| dni_yoy | 115 | 1.10 | 3.47 | 3.38 |
| ni_yoy | 115 | 0.97 | 3.02 | 2.93 |
| rev_yoy | 115 | 0.98 | 2.98 | 2.66 |
| dy_ttm（OSAP 法） | 128 | 0.76 | 3.08 | —（exp1 的 250 个月见下） |

2021–2023 样本内，OSAP 普通 t > 1.96 的有 9 个（bp、dy_ttm、ivol_60、max_20、vol_60、turn_20、amplitude_20、sp_ttm、turn_vol_20），和我们 exp1 的 NW t > 2 的 9 个基本重合；2024–2026 普通 t > 1.96 的 4 个、NW t > 2 的 7 个。

**结果 3（顺带发现的我们自己的小毛病）：dy_ttm 的 122 个退化月。** 面板里 `dy_ttm` 在 2006-01 至 2016-02 的 122 个月里全部是 0（没有截面差异，应该是那段没有分红数据），exp1 的 `all_ew` 照样排序分十组算了进去，得到 250 个月、月均 0.31%、t 1.92。按 OSAP 的代码（断点退化就丢掉这个月），只算 2016-03 起的 128 个月：月均 0.76%、t 3.08，是显著的。exp1 里其他 26 个因子没有这种月份。第一组按要求先不动，这个数字以这里为准。

## 5. 因子分类

数据：`research/osap/SignalDoc.csv`（2026.10 版，331 行）。脚本 `classify_signals.py` 产出 `research/osap/data/by_data.csv`、`by_economic.csv`、`by_journal.csv`、`signals.csv`、`papers.csv`。

### 5.1 按数据来源（Cat.Data）和原文可预测性（Predictability in OP）

| 数据来源 | clear | likely | indirect | not | drop | 合计 | 其中 Predictor | 我们能做吗 |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Accounting 会计 | 82 | 17 | 87 | 9 | 1 | 196 | 99 | **能**（三张财报 + 公告日；缺研发明细、广告费、养老金、分部等） |
| Price 价格 | 37 | 8 | 6 | 2 | 3 | 56 | 45 | **能**（日线） |
| Analyst 分析师 | 13 | 5 | 2 | 1 | 0 | 21 | 18 | 不能（没有分析师预期历史） |
| Trading 交易 | 8 | 5 | 5 | 2 | 0 | 20 | 13 | **部分能**（成交额、换手、成交量有；买卖价差没有） |
| Other 其他 | 7 | 5 | 0 | 0 | 1 | 13 | 12 | 大多不能（客户动量、专利、医保等） |
| Options 期权 | 6 | 3 | 0 | 0 | 0 | 9 | 9 | 不能（没有美股期权隐含波动率） |
| 13F 机构持仓 | 6 | 2 | 0 | 0 | 0 | 8 | 8 | 不能（没有 13F） |
| Event 事件 | 6 | 2 | 0 | 0 | 0 | 8 | 8 | 不能（分拆、并购等事件） |
| **合计** | **165** | **47** | **100** | **14** | **5** | **331** | **212** | |

（Predictor = clear + likely = 212；Placebo = indirect + not = 114；Drop = 5。）

### 5.2 按经济主题（Cat.Economic，前 15）

| 主题 | 个数 | clear | likely | 主题 | 个数 | clear | likely |
|---|---:|---:|---:|---|---:|---:|---:|
| other 其他 | 39 | 20 | 7 | profitability 盈利 | 19 | 5 | 3 |
| valuation 估值 | 30 | 15 | 2 | investment alt 投资（另类） | 17 | 8 | 2 |
| liquidity 流动性 | 16 | 7 | 2 | external financing 外部融资 | 16 | 11 | 1 |
| composite accounting 综合会计 | 15 | 4 | 1 | momentum 动量 | 15 | 10 | 1 |
| asset composition 资产构成 | 12 | 4 | 1 | investment 投资 | 12 | 7 | 1 |
| profitability alt 盈利（另类） | 11 | 3 | 0 | lead lag 领先滞后 | 11 | 5 | 4 |
| volatility 波动 | 9 | 6 | 0 | earnings forecast 盈利预测 | 9 | 5 | 3 |
| risk 风险 | 9 | 4 | 2 | sales growth 销售增长 | 9 | 4 | 2 |
| R&D 研发 | 8 | 4 | 1 | accruals 应计 | 8 | 5 | 0 |
| leverage 杠杆 | 7 | 4 | 0 | | | | |

### 5.3 按期刊（原出处论文的期刊，按信号数）

JF 91（clear 52）、JFE 73（36）、AR 43（14）、JAE 23（14）、RFS 20（11）、JAR 17（5）、JFQA 12（4）、RAS 6（6）、JPE 4、Book 4、MS 4、FAJ 3、CAR 3、ROF 3、WP 3；其余 14 种期刊各 1–3 个。3 行没有期刊：ChangeRoA、ChangeRoE（Balakrishnan, Bartov and Faurel 2010，JAE）、DivYieldAnn（Naranjo, Nimalendran, Ryngaert 1998，JF；期刊名按论文参考文献补）。

### 5.4 我们现有 27 个因子在 OSAP 里的对应（避免重复研究）

| 我们的因子 | OSAP 对应（Acronym） | 原出处 | OSAP 分类 |
|---|---|---|---|
| bp | BM / BMdec | Stattman 1980 / Fama & French 1992 | clear |
| cfp_ttm | cfp / CF | Desai, Rajgopal, Venkatachalam 2004 / LSV 1994 | clear |
| dy_ttm | DivYieldST / DivYieldAnn | Litzenberger & Ramaswamy 1979 / Naranjo et al. 1998 | clear / indirect |
| ep_ttm | EP | Basu 1977 | clear |
| sp_ttm | SP | Barbee, Mukherji & Raines 1996 | likely |
| accruals | Accruals | Sloan 1996 | clear |
| gross_margin_ttm | GP | Novy-Marx 2013 | clear |
| leverage | Leverage | Bhandari 1988 | clear |
| roa_ttm | roaq | Balakrishnan, Bartov & Faurel 2010 | clear |
| roe_ttm | RoE | Haugen & Baker 1996 | likely |
| dni_yoy | 无直接对应 | — | — |
| ni_yoy | 无直接对应（有 EarningsSurprise、EarningsStreak） | — | — |
| rev_yoy | sgr / sgr_q | Lakonishok, Shleifer & Vishny 1994 | indirect |
| high_52w | High52 | George & Hwang 2004 | likely |
| mom_12_1 | Mom12m | Jegadeesh & Titman 1993 | clear |
| mom_6_1 | Mom6m | Jegadeesh & Titman 1993 | clear |
| rev_1m | STreversal | Jegadeesh 1990 | clear |
| ivol_60 | IdioVol3F / IdioVolAHT | Ang et al. 2006 / Ali, Hwang & Trombley 2003 | clear |
| max_20 | MaxRet | Bali, Cakici & Whitelaw 2011 | clear |
| vol_60 | RealizedVol | Ang et al. 2006 | clear |
| abn_turn | 无直接对应（有 VolumeTrend、std_turn） | — | — |
| amihud_20 | Illiquidity | Amihud 2002 | clear |
| turn_20 | 无直接对应（DolVol 是成交额） | — | — |
| ln_float_mcap | Size | Banz 1981 | clear |
| amplitude_20 | 无直接对应 | — | — |
| pv_corr_20 | 无直接对应 | — | — |
| turn_vol_20 | std_turn | Chordia, Subra, Anshuman 2001 | clear |

### 5.5 后面逐个研究的建议顺序（只是建议，没开始）

1. **会计类、clear、我们数据能做的**：估值（BM、EP、SP、CF、股息）、盈利（GP、ROA、ROE、毛利率）、投资、外部融资、应计、杠杆、成长。先挑我们还没有对应、原文 clear 的（例如 TotalAccruals、PctAcc、ChAssetTurnover、AssetGrowth、Investment、GrAdExp、GrLTNOA、NOA、NetDebtFinance、ShareIss1Y、OrderBacklog 等）。
2. **价格类、clear**：动量（12-1、6-1）、反转、波动、偏度、52 周高、最大收益、价格延迟、季节性（Heston & Sadka 的 10 个“同月季节”因子）等。
3. **交易类**：Amihud、换手波动、成交量趋势、DolVol 等。
4. **不做**：分析师、期权、13F、事件、其他（共 46 个 Predictor），没有数据。

## 6. 原出处论文

**结论：原出处论文已经全在 SignalDoc 里，不用再逐篇找。** 每个信号一行，带：

- `Authors`、`Year`、`Journal`：原论文（作者、年份、期刊）；
- `LongDescription`、`Detailed Definition`：原文的定义（英文一句话 + 公式/字段级说明）；
- `Key Table in OP`、`Test in OP`、`Evidence Summary`、`Return`、`T-Stat`：原文的哪张表、什么检验、原文报告的月均收益和 t 值；
- `Sign`、`LS Quantile`、`Stock Weight`、`Portfolio Period`、`Filter`：原文的组合设定；
- `SampleStartYear`、`SampleEndYear`：原文的样本期；
- `GScholarCites202509`：谷歌学术被引数（2025-09），可用来排优先级；
- `Acronym2`：原文里的记号。

**规模**：331 个信号来自 160 篇（作者 + 年份去重；其中 86 篇只贡献 1 个信号，116 篇至少有 1 个 clear predictor）。论文正文说 153 篇（2021 年版的 319 个信号）；之后数据发布陆续加了一些。完整的 160 篇清单在 `research/osap/data/papers.csv`（期刊、信号数、clear/likely 数、被引数、示例信号），331 个信号的完整对照在 `research/osap/data/signals.csv`。

**信号最多的原论文（前 12）**：

| 原论文 | 年份 | 期刊 | 信号数 | clear | likely | 例 |
|---|---|---:|---:|---:|---:|---|
| Soliman | 2008 | AR | 12 | 3 | 0 | AssetTurnover、ChAssetTurnover、ChNCOA |
| Heston and Sadka | 2008 | JFE | 10 | 9 | 1 | Mom12mOffSeason、MomSeason |
| Ou and Penman | 1989 | JAR | 9 | 0 | 0 | cashdebt、currat |
| Abarbanell and Bushee | 1998 | AR | 8 | 1 | 2 | ChInvIA、ETR |
| Richardson et al. | 2005 | JAE | 8 | 7 | 0 | DelCOA、DelEqu、DelFINL |
| Francis, LaFond, Olsson, Schipper | 2004 | AR | 7 | 0 | 0 | EarningsPersistence、AccrualQuality |
| Ball et al. | 2016 | JFE | 6 | 1 | 1 | CBOperProf、OperProfRD |
| Daniel and Titman | 2006 | JF | 6 | 6 | 0 | IntanBM、IntanEP、CompEquIss |
| Haugen and Baker | 1996 | JFE | 6 | 0 | 4 | RoE、CapTurnover |
| Acharya and Pedersen | 2005 | JFE | 5 | 0 | 0 | betaCC、betaCR |
| Ang et al. | 2006 | JF | 5 | 3 | 0 | IdioVol3F、RealizedVol |
| Fama and French | 1992 | JF | 5 | 3 | 0 | AM、BMdec、BookLeverage |

**注意**：SignalDoc 的 `Authors / Year` 是作者手收集的“原文出处”，有几处是同一篇论文的多个变体（例如 HXZ 2020 的变体归在各自的原文作者名下，`Predictability in OP` 标为 indirect）；也有 3 行没有期刊。要用的时候以 `Detailed Definition` 和 `Key Table in OP` 去对原文。

## 7. 文件与下一步

- `research/osap/SignalDoc.csv`：331 个信号的说明表（2026.10 版）
- `research/osap/osap_port.py`：`01_PortfolioFunction.R` 的 Python 移植（`assign_ports`、`month_ports`、`ls_series`、`tstat`）
- `research/osap/run_osap_on_ashare.py`：在 `research/factor_check/data/panel.npz` 上跑 OSAP 方法
- `research/osap/classify_signals.py`：分类和论文清单
- 输出（不入 git）：`research/osap/data/` 下的 `osap_method_ashare_*.csv`、`signals.csv`、`papers.csv`、`by_data.csv`、`by_economic.csv`、`by_journal.csv`
- `scratch/osap/`：论文 PDF、`paper.txt`、仓库 `repo/CrossSection-master/`、下载的 `PredictorPortsFull.parquet` 等

**没做的**：
- 没有把 1.93 GB 的 `Predictors.parquet` 整份下载，也没有在美股数据上跑他们的组合代码（没有 CRSP 收益，只有他们算好的组合收益）。
- 没有用原始（未中性化）的 A 股信号跑 OSAP 方法——这次用的是我们处理后的因子值，验证的是排序/t 机器。
- 没有对任何 OSAP 因子做 A 股回测（按你说的“先找到，先不急每个回测，先验证方法”）。
- 没有改第一组的 exp1（dy_ttm 的 122 个退化月，见 §4 结果 3）。
