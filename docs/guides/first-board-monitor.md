# 集合竞价快照与实时首板提示

- 日期：2026-12-20
- 页面：看盘与仓位 → 实时首板（`/first-board`）
- 代码：`src/quant_system/monitor/quotes.py`（腾讯全市场报价）、`auction.py`（09:25 竞价快照）、`first_board.py`（首板监测）；`app/monitor.py` 的 `FirstBoardQueries`；`app/api/monitor.py` 的 `/api/v1/monitor/first-board`
- 定时器：`quant-auction.timer`（交易日 09:25）、`quant-firstboard.timer`（交易日 09:24 启动，收盘后退出）
- 依据：`docs/research/bilibili-chenxiaoqun-2026-12.md` 第 5 节 C 组与“竞价”一节（2016–2026 回测）

## 1. 09:25 全市场集合竞价快照

- 每个交易日 09:25:00 之后、09:30:00 连续竞价之前，腾讯批量报价里的价格 = 开盘价 = 集合竞价成交价，成交量/额 = 竞价成交量/额。
- `quant-app monitor auction` 等到报价时间戳是当天且 ≥09:25、至少 50 只有成交量后，写一次并退出；09:27 仍拿不到就放弃；09:30 以后启动不写（那已不是竞价量）。
- 数据：`data/monitor/auction/<日期>/snapshot.parquet`，字段 `day, symbol, name, auction_price, prev_close, gap, volume_shares, amount, limit_up, limit_down, open_at_limit, fetched_at`；`status.json` 记抓取时间、行数、竞价涨停数。范围是沪深 A 股（不含北交所），约 5,200 只。
- 用途：竞价量、竞价额、竞价涨幅、竞价涨停以前没有保存过（日线只有开盘价）。回测（2026-12-20）：只有竞价涨幅时，竞价高开就能把当日首板概率从约 1% 提到 6%–26%（竞价涨停 61%），对首板次日二板率从 3% 到 72%。竞价量、9:15–9:25 的挂撤单、封单是视频里另一部分说法，要攒几个月快照后才检验得了。

## 2. 实时首板提示

- 交易时段每 30 秒拉一次全市场腾讯报价（200 只一批，约 3–4 秒），筛出**首板**：现价在涨停价，且该股上一个交易日没有涨停。
- 标记（实时更新）：
  - **超跌首板**：现价距前 250 个交易日最高价回撤 ≥50%（回撤 ≥60% 另标）；回测之后 20 天超额 +1.2%（≥60% 为 +2.0%，普通首板 −1.1%）。
  - **缩量首板**：当日量 ≤ 0.8 倍前 20 日均量。盘中用 ETF 1 分钟线算出的日内成交量分布把当前量折算成全天量（显示“预计”，`est_ratio`）；15:00 后按实际量（`shrink`）。回测：次日连板 27.9%（基准 15.2%）、5 天超额 +3.2%，但其中约 27.6% 是竞价涨停的一字板，买不到。
  - 竞价涨停（开盘就在涨停价）、已开板、开板次数。
- 范围按回测的 U 池：沪深 A 股、当日非 ST、近 3 年至少 120 根日线、前 20 日平均成交额 ≥3000 万元。
- 输出去 `data/monitor/first_board/<日期>/state.json`（当前列表与计数）和 `snapshots.parquet`（每轮每只的明细）。每只新首板写一条通知中心事件 `firstboard-<日期>-<代码>`（级别 info、类别 market），标题带标记，例如“实时首板：XX 600000（超跌首板、缩量首板）”；外部推送只随每晚的日报一起发。
- 页面每 30 秒刷新；可切换日期回看历史。
- 只是筛选和提示，不是买卖指令。

## 3. 定时器

```
bash deploy/install_first_board_timers.sh     # 安装 quant-auction、quant-firstboard 两个用户定时器
systemctl --user list-timers quant-auction.timer quant-firstboard.timer
journalctl --user -u quant-auction -n 20       # 日志在 logs/monitor/<日期>.log
```

非交易日两个命令立即退出（退出码 0）。
