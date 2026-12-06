# 海外市场日线

美股三大指数、黄金、原油和美元指数的日线，作为正式数据每天更新。用途是给宏观多空的美股、黄金、原油、美元几行做回测，以后也可以放到页面上。

## 有哪些

| 代号 | 名称 | 新浪代码 | 历史从 |
|---|---|---|---|
| SPX | 标普500 | .INX | 2004 |
| IXIC | 纳斯达克综合 | .IXIC | 2004 |
| DJI | 道琼斯工业平均 | .DJI | 2004 |
| GOLD | COMEX 黄金（连续合约） | GC | 2016-12 |
| WTI | NYMEX WTI 原油（连续合约） | CL | 1996 |
| BRENT | 布伦特原油（连续合约） | OIL | 2016-12 |
| DXY | 美元指数 | DINIW（新浪外汇日线） | 1985 |

配置在 `configs/macro/global_markets.json`，加减品种改这里。

## 什么时候更新

- 早上补数（`scripts/catchup_update.sh`，周二到周六 09:05 左右）的最后一步运行 `quant-app macro global-markets`，取前一晚收盘的美国交易日，不到一分钟。
- 周一早上不跑补数，所以周五的美股在周六早上取到。
- 手动运行：`.venv/bin/quant-app --root . macro global-markets`。

## 存在哪里

- `data/macro/global_markets/bars.parquet`：列是 series、date、open、high、low、close、volume。期货和美元指数没有成交量，记为空。
- `data/macro/global_markets/status.json`：每个序列的条数、最早和最新日期、最新收盘和涨跌，以及两项检查：
  - `stale`：最新一根比今天早 6 天以上，说明来源出了问题。
  - `jumps`：最近 250 根里单日涨跌超过 12% 的日子，多半是期货换月跳空。
- 程序里读取用 `quant_system.macro.global_markets.load_bars(root, ["SPX", "WTI"])`。

每次都取来源提供的全部历史，再并进已有的数据：同一天以新取到的为准，来源不再返回的旧日子保留，所以历史不会变短。某个序列这次没取到，就沿用上次的数据，并记在 `status.json` 的 `failed` 里。备份包括这个目录（`scripts/backup_data.sh` 的 `data/macro`）。

## 注意

- **日期是美国的交易日**，不是北京时间。拿来对宏观多空的分数时，美国晚上的数据要对美股当天，A 股是下一个交易日。
- **黄金和原油是连续合约**，换月那天会跳空，研究时去掉 `jumps` 里的日子，或者只看不跨换月的区间。
- **WTI 在 2020-04-20 收在 −37.63 美元**，这是真实价格，保留了；算涨跌幅时要单独处理。
- 美元指数用的是新浪外汇日线（DINIW），字段顺序是日期、开、低、高、收，程序会用每根 K 线核对这个顺序，对不上就报错，不会存进错的数据。
- 试过但没用的来源：东方财富（连接被对方断开），Stooq（要求浏览器验证）。
