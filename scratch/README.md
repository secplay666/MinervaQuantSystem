# scratch — 一次性调查脚本

这里放的是 2026-12 做的一系列专题调查用过的脚本，**不属于项目代码，也不在每日更新里运行**。
结论和结果表都写在 `docs/research/` 里，这里只留脚本本身，方便以后复查或重跑。

脚本里的路径写的是服务器上的研究目录（`~/L1/research/...`）或本机的 `data/market.duckdb`；
样本均为沪深 A 股（不含北交所）、2016 年起、剔 ST，超额相对全市场等权。

| 目录 | 内容 | 对应结论 |
| --- | --- | --- |
| `anan_tests/` | 阿楠（抖音，经 B 站"陈小群o"转发）视频信号的顺序回测：`a_dip.py` 涨停后回调再买 14 种；`b_top.py`、`b_top2.py` 见顶离场 11+ 个信号（B 组）；`c_board.py` 打板过滤、缩量首板、超跌首板、一进二、情绪五指标；`d_misc.py` 换手率/量比分档、隔夜持股法、最笨的交易模式、低位爆量；`e_auction.py` 首板 × 集合竞价（开盘价） | `docs/research/bilibili-chenxiaoqun-2026-12.md`、`docs/research/bilibili-yuzi-chenxiaoqun-2026-12.md`；有效的 B 组信号已做成仓位管家的"见顶风险提醒" |
| `zhuang/` | 庄股拉升前特征（`build_panel.py`、`analyze.py`、`examples.py`、`concentration.py`、`coef.csv`、`model_top50_20261218.csv`、`recent_events_2025_2026.csv`）；大宗交易（`fetch_blocktrade.py`、`analyze_block.py`、`probe_block.py`）；砸盘与游资接力（`dump_relay.py`）；洗盘跟庄术（`xipan_backtest.py`）；找例子（`find_examples*.py`、`export.py`） | 开发台账 12-19 调查（庄股、大宗交易、砸盘与接力、洗盘跟庄术） |
| `holders_rt/` | 股东户数实时化：`freq.py` 披露密度、`fresh.py` 更"新鲜"的 90 天户数变化、`nowcast.py` 用价量现算户数变化 | 开发台账 12-19 调查（股东户数） |
| `fc13f/` | 13F 组数据源探测：`probe_sources.py`（有哪些机构持股表）、`probe_orghold.py`、`probe2.py`、`probe3.py`（分类型表和融券表的字段、行数、历史深度）；`paper/` 是下载的两篇原文（Nagel 2005、Chen–Hong–Stein 2002），第三方资料，不入 git | `docs/research/factor-check16-2026-12.md` |
| `kronos_scripts/` | `html2txt.py`：把 arXiv 论文 HTML 转成纯文本 | 开发台账 12-18 Kronos 调查 |

没有提交的东西：

- `deploy_toprisk/`、`deploy_firstboard/`：两次生产部署用的临时包（git bundle、前端 dist 压缩包、部署脚本），内容已经从提交里来，随时可以重新打。
- `kronos_dl/`：下载的 Kronos 论文（PDF/HTML）和仓库文件，第三方资料，体积大。
- `fc13f/paper/`：13F 组用的两篇原文（PDF 和转出的纯文本），第三方资料。

这两类都已在 `.gitignore` 里忽略，只留在本机。
