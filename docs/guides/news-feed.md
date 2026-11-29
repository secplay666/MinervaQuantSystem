# 消息面使用说明

菜单：**看盘与仓位 → 消息面**（地址 `/news`）。

后台常驻一个采集进程，按各自的间隔轮询国内快讯、官方媒体、上市公司公告、海外央行和海外媒体，存进一个单独的库。页面把所有来源合成一条时间线，可以按来源、语言、关键词筛选。

**这一版只采集和展示。** 多空分类、和指标或标的的关联、多空对比指数是下一步，要先讨论再做（调研见 `docs/research/news-sentiment-2026-11.md`）。

## 1. 来源

配置在 `configs/news/sources.json`，改了以后重启采集进程生效。

| 来源 | 间隔 | 内容 | 方式 |
|---|---|---|---|
| 金十快讯 | 5 分钟 | 全球宏观、商品、外汇，免费全文；VIP、PLUS 快讯只有标题或摘要，标成“付费内容” | 无头浏览器打开 jin10.com 首页读取页面（见第 4 节） |
| 财联社电报 | 3 分钟 | A 股快讯 | AKShare |
| 新浪 7×24 | 3 分钟 | 综合快讯 | AKShare |
| 同花顺快讯 | 5 分钟 | A 股快讯 | AKShare |
| 富途快讯 | 10 分钟 | 港美股为主 | AKShare |
| 东方财富全球资讯 | 30 分钟 | 标题和摘要 | AKShare |
| 新闻联播 | 3 小时 | 当天和前一天的文字稿，时间记为 19:00 | AKShare |
| 上市公司公告 | 2 小时 | 当天和前一天的全部公告标题、类型、代码、链接（不含正文） | AKShare |
| 美联储、欧洲央行、日本央行、英国央行 | 1 小时 | 新闻稿、讲话 | 官方 RSS（英文） |
| 国际清算银行、美国经济分析局 | 2 小时 | 新闻稿、数据发布 | 官方 RSS（英文） |
| 美国能源信息署 | 3 小时 | Today in Energy | 官方 RSS（英文） |
| CNBC、MarketWatch | 30 分钟 | 头条 | RSS（英文） |

停用的（`"enabled": false`）：人民网财经、华尔街日报市场 —— 2026-11-23 检查时最新一条还停在 2025 年。

只读取网站对任何访客公开的内容：不登录、不解密、遇到 403 或限流不绕过。金十的用户协议不允许把它的资讯用于 AI 训练或商业用途，**只供自己看和分析**，不能拿去训练模型。

**加一个来源**：

- RSS：写 `id`、`name`、`kind: "rss"`、`url`、`language`、`interval_minutes`；
- AKShare：写 `function`、`kwargs`，再用 `fields` 把列名对应到 `title`、`content`、`date`、`time`、`url`、`category`、`symbols`；
- 需要按日期取的接口加 `date_param` 和 `dates`（`today`、`yesterday`）。

## 2. 存储

- 库：`data/news/news.sqlite`（SQLite，WAL 模式），和业务库分开，不走数据库迁移。
- 每条记录：来源、来源里的编号、发布时间（北京时间）、采集时间、标题、正文、链接、语言、分类、是否付费内容、相关代码、其他信息（金十的“重要”标记和标签）。
- 同一来源同一编号只存一次。以后再抓到同一条：正文变长（比如快讯补全）就更新，变短或变成付费占位就不动。
- `fetches` 表记每次抓取的耗时、条数、新增、更新和报错，保留 90 天。
- 量级：每天约 3,000 条（快讯约 2,000、公告标题约 1,200，加上官方消息），2 MB 左右，一年 1 GB 以内。
- 每日备份（`scripts/backup_data.sh`）包含 `data/news`；日志 `logs/news/` 一直在写，不备份。

## 3. 采集进程

```bash
scripts/news_collect.sh                    # 常驻，按间隔轮询所有启用的来源；Ctrl+C 停止
.venv/bin/quant-app news fetch cls fed     # 只抓指定来源一次（不写来源就是全部），打印结果
.venv/bin/quant-app news status            # 每个来源的条数、今天的条数、最后一次抓取
tail -f logs/news/collector.log            # 采集日志（每天轮换，保留 30 天）
```

- 一个来源出错只影响它自己：记一条失败，到下一个间隔再试。
- 每次抓取有超时（默认 60 秒，金十、新闻联播、公告 120 秒），卡住的直接放弃，不拖慢其他来源。
- 外部程序不存在（比如金十的浏览器环境没装）时，这个来源一小时后再试，其他照常。
- 进程以低优先级运行（nice 10）。

**生产**用 systemd 用户服务 `quant-news`：

```bash
deploy/install_news_service.sh                       # 安装或更新并重启（只在生产目录运行）
systemctl --user status quant-news.service
systemctl --user disable --now quant-news.service    # 停用
```

**开发环境**不装服务，需要时手动在后台运行（低优先级，和生产服务一样）：

```bash
setsid nohup nice -n 10 scripts/news_collect.sh > /tmp/news_collect_dev.out 2>&1 < /dev/null &
pkill -TERM -f "$PWD/.venv/bin/quant-app --root $PWD news collect"    # 停止
```

生产上线以后开发环境就不要再长时间运行，免得两个目录同时去抓同一批网站。

## 4. 金十快讯的浏览器环境

金十首页的快讯是页面脚本动态加载的，直接请求网页拿不到内容，所以用无头 Chromium 打开页面读取。

- 浏览器装在单独的目录 `~/L1/tools/pwenv`（Playwright），不放进系统的 Python 环境；
- 一次性安装：`deploy/install_news_browser.sh`，只装在用户目录，不改系统，十几秒装完（PyPI 用阿里云镜像，浏览器用 npmmirror）。只装无头版 Chromium（约 270 MB，在 `~/.cache/ms-playwright`）；
- Playwright 固定在 1.62：服务器是 Ubuntu 20.04，1.63 起不再提供这个系统的浏览器，装新版会报“does not support chromium on ubuntu20.04”；
- 读取脚本：`scripts/news_jin10.py`，每次读取页面上当前的全部快讯（几十条，早盘时段约半小时的量，所以 5 分钟抓一次）；
- 广告和“盯盘神器”之类的推广会去掉；VIP、PLUS 快讯标成付费内容，只存能看到的标题或摘要；金十的文章（“市场热点”等栏目）存标题、公开的导语和文章链接，VIP 文章也标成付费内容。

## 5. 页面

- **来源标签**：每个来源今天的条数，最近 24 小时有失败的标红；点一下只看这个来源，再点取消。
- **筛选**：中文或英文、关键词（标题和正文）、只看免费全文、多选来源。
- **采集状态**：可以展开，看每个来源的总条数、今天和 24 小时的条数、最新一条的时间、最后一次抓取和报错。
- **时间线**：时间、来源、“重要”、“付费内容”、分类、标签、相关代码、标题和正文。长正文先折叠，点开看全文；有链接的可以打开原文。
- 每分钟自动把新消息加到最上面；底部“加载更早的”往前翻。

接口：`GET /api/v1/news/items`（参数 `sources`、`q`、`language`、`before`、`limit`、`unlocked_only`）和 `GET /api/v1/news/status`，需要 `market:view` 权限。

## 6. 还没做的

- 多空分类和多空对比：第一版已做，宏观大类为主、不到个股，见 `docs/guides/news-macro.md`。
- 经济日历（数据公布时间、预期值和实际值）：AKShare 的金十宏观数据接口 2025 年秋以后不再更新，百度日历拒绝程序访问。目前只能从金十快讯里看到公布值。
- 英文消息的翻译。
