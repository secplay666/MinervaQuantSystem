# news_macro：宏观大事件对中美指数的影响（2026-11-29）

给消息面 v1 的分类体系找历史依据：哪类宏观事件会动哪些市场和板块、方向如何、幅度多大、持续多久。只看指数，不看个股。报告：`docs/research/macro-events-backtest-2026-11.md`。

| 脚本 | 做什么 |
|---|---|
| `probe_macro.py` | 探测 AKShare（金十来源）各宏观发布表还能不能取、历史到哪天 |
| `fetch_data.py` | 取数：宏观发布表（今值、预测值、前值）、美股指数、COMEX 黄金和铜、NYMEX 原油（新浪），以及生产库里的 A 股指数和申万一级指数（只读打开） |
| `event_study.py` | 事件研究：超预期方向对当天、之后 5 天和 20 天涨跌的影响；事件日波动是同星期几平时的几倍；议息；GPR、EPU 高点；2015 年以来最大的涨跌日 |

在服务器上运行（数据在 `~/L1/research/news_macro/data`，美债、中债收益率和人民币中间价沿用 `~/L1/research/macro/data`）：

```bash
cd ~/L1/research/news_macro
mkdir -p data/downloads && cd data/downloads      # 外部下载放在单独的目录里
curl -A Mozilla/5.0 -O https://www.matteoiacoviello.com/gpr_files/data_gpr_daily_recent.xls   # GPR 日度（慢，约 3 分钟）
curl -A Mozilla/5.0 -O https://www.policyuncertainty.com/media/All_Daily_Policy_Data.csv      # 美国 EPU 日度
cd ../..
TQDM_DISABLE=1 nice -n 10 ~/L1/minerva-dev/.venv/bin/python -I fetch_data.py ~/L1/MinervaQuantSystem/data/market.duckdb data
nice -n 10 ~/L1/minerva-dev/.venv/bin/python -I -W ignore event_study.py data ../macro/data > data/results.txt
```

注意：
- AKShare 的金十宏观表在 2025 年 8–9 月之后不再更新，事件研究只覆盖 2008（中国约 2011）到 2025-08。
- 新浪的美元指数（DINIW）取不到，用人民币中间价和美债收益率代替。
- 期货连续合约有换月跳空：单日涨跌超过 20% 的去掉。
