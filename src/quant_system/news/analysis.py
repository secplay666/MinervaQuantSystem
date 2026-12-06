"""消息面宏观多空 (configs/news/analysis.json): each event judged by a local LLM, and the daily scores per target.

Per event the model gives: event type, whether it matters for markets at all, hardness A-F (how verifiable), whether
its timing was pre-announced, the speaker and their role, how surprising it was, a topic key for story lines, a
one-line reason, and per target (A股, 港股, 美股, six A-share sector groups, gold, oil, USD, CNY, US Treasuries) the
direction (+1/0/-1) and strength 1-3.  The model judges what the news means for each target's fundamentals or
expectations, not tomorrow's price.  Intent is not guessed: only what the text shows (who said it, in what form).

The daily score of a target sums direction x strength weight x hardness weight x confidence weight over the
events of an A-share session window (after the previous session's 15:00 up to this session's 15:00); price reports
and irrelevant events count for nothing.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

import requests

from .events import TIME_FORMAT, AnalysisStore, Item

log = logging.getLogger("quant_system.news.analysis")
CONFIG = Path("configs") / "news" / "analysis.json"


@dataclass
class Taxonomy:
    config: dict[str, Any]

    @classmethod
    def load(cls, path: Path) -> "Taxonomy":
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    @property
    def event_types(self) -> list[dict[str, str]]:
        return self.config["event_types"]

    @property
    def targets(self) -> list[dict[str, str]]:
        return self.config["targets"]

    @property
    def analyzer(self) -> str:
        return f"{self.config['llm']['model']}@{self.config['prompt_version']}"

    def schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "event_type": {"type": "string", "enum": [t["id"] for t in self.event_types]},
                "relevant": {"type": "boolean"},
                "hardness": {"type": "string", "enum": [h["id"] for h in self.config["hardness"]]},
                "scheduled": {"type": "boolean"},
                "speaker": {"type": "string"},
                "speaker_role": {"type": "string", "enum": self.config["speaker_roles"]},
                "surprise": {"type": "string", "enum": ["意外", "部分意外", "预期之中", "无从判断"]},
                "topic": {"type": "string"},
                "reason": {"type": "string"},
                "impacts": {"type": "array", "maxItems": 8, "items": {
                    "type": "object",
                    "properties": {"target": {"type": "string", "enum": [t["id"] for t in self.targets]},
                                   "direction": {"type": "integer", "enum": [-1, 1]},
                                   "strength": {"type": "integer", "enum": [1, 2, 3]}},
                    "required": ["target", "direction", "strength"]}},
                "horizon": {"type": "string", "enum": ["短期", "中长期"]},
                "confidence": {"type": "string", "enum": ["高", "中", "低"]},
            },
            "required": ["event_type", "relevant", "hardness", "scheduled", "speaker", "speaker_role", "surprise",
                         "topic", "reason", "impacts", "horizon", "confidence"],
        }

    def system_prompt(self) -> str:
        types = "\n".join(f"- {t['id']}（{t['name']}）：{t['hint']}" for t in self.event_types)
        targets = "\n".join(f"- {t['id']}（{t['name']}，{t['group']}）：{t['hint']}" for t in self.targets)
        hardness = "\n".join(f"- {h['id']}（{h['name']}）：{h['hint']}" for h in self.config["hardness"])
        roles = "、".join(self.config["speaker_roles"])
        return f"""你是宏观市场分析员，任务是判断一条财经快讯对全球和中国大类资产的影响。只关心能影响整个市场、大板块或大类资产的事件；单个小公司的消息不重要。

请按要求输出 JSON：

1. event_type 事件类型（选一个）：
{types}

2. relevant：这件事是否足以影响全球或中国的大类资产（股市整体、大板块、汇率、利率、黄金、原油）。标准要严，大多数快讯都应填 false：地方项目、单个公司（除非是能带动整个板块的巨头）、人物轶事、社会新闻、常规会议和调研、没有实际损失的小灾害、一般性评论和预测。只有能明显改变市场对经济、政策、流动性、风险或商品供需看法的消息才填 true。行情播报填 true，但不给影响。
   - 单个公司的业绩、产品、合作、回购、审批、人事，即使是知名公司也填 false；只有英伟达、苹果、台积电这类能带动全球板块的巨头的重大变化，或国家级龙头的重大事件才算。
   - 其他国家（如日本、英国、欧洲小国、新兴市场）的央行、政局和资产，只有能明显影响美元、美债、中国或全球风险偏好时才算，不要硬把它们对应到人民币、美元等目标上。
   - 例行的发布和操作（央行周报和资产负债表、日常公开市场操作、例行国债发行、例行听证会和会议安排、常规调研）填 false。
   - 经济数据只看美国、中国、欧元区整体和日本央行政策；英国、澳大利亚、欧洲单个国家等的数据和调查填 false，除非大幅偏离且会明显改变全球利率或风险偏好。
   - 地方政府的规划和项目、排名和奖项、企业的服务故障和恢复、科普和生活类内容填 false。
   - 汇总多条新闻的整理稿（“要闻汇总”“要闻速递”）和数据日程预告，event_type 填 other，relevant 填 false，免得和原消息重复计算。
   - 持续冲突中的例行打击、表态、零星袭击（俄乌、以哈、也门、伊朗国内局势等）填 false；只有冲突明显升级才填 true：新的国家卷入、战争爆发或停火、能源设施或重要航道受到实质破坏。
   - 机构、分析师、评论员的观点、预测、评级和研报（硬度 F）填 false；政策制定者的讲话不属于 F。
   - 资金流向和持仓（南向北向资金、ETF申赎和持仓、期货持仓和库存日报）、例行的国债和金融债发行与标售，填 false 或按行情播报处理。
   - 描述市场已经发生的涨跌（如“指数跌入熊市”“板块大涨”），即使附带原因，也按行情播报处理。

3. hardness 硬度（消息本身有多可靠、可核实，看消息的形式，不看内容是否重要）：
{hardness}
同一条消息里既有事实又有表态时，按它最主要的新信息定级。监管部门、交易所发布并生效的通知和规则调整属于 B；媒体报道中依据“市场人士”“知情人士”的内容属于 E。

4. scheduled：这条消息的发布时间是否事先公布好（统计数据、议息会议、财报日程是 true；讲话、社交媒体发帖、突发新闻是 false）。

5. speaker：消息中说话或发布的人、机构（没有就填空字符串）；speaker_role 从这些里选：{roles}。“官方统计机构”只用于统计局、劳工统计局这类发布统计数据的机构；媒体报道的事件填“媒体或匿名信源”或“无”。

6. surprise：市场是否已经预料到。有公布值和预期值时，按两者的差判断；没有时凭常识判断，判断不了填“无从判断”。

7. topic：这件事所属话题的简短名称（不超过 12 个字，如“美联储12月议息”“美伊冲突”“英伟达CEO风波”），同一话题的不同消息要用同样的名称。

8. reason：一句话说明判断依据，包括传导逻辑（不超过 80 个字）。

9. impacts：只列出直接受影响、方向明确的目标，通常 1–3 个，不要为了全面而列出间接或牵强的目标，方向说不清的不要列。direction 为 1 利多、-1 利空。strength：1 可能让相关板块或资产小幅波动；2 单条消息就可能让沪深300 波动 0.6% 以上、标普500 0.5% 以上，或让相关板块明显波动（每天通常只有少数几条）；3 可能左右全球或全市场的大事件，如战争爆发、央行意外转向、重大政策转向、系统性危机（每月只有少数几次）。拿不准是 1 还是 2 时选 1，多数相关消息的强度是 1；强度 2 一般只给国家级的政策、美国和中国的重要数据、重大冲突和巨头的重大变化。判断的是这件事对该目标基本面或市场预期的影响，不是猜明天涨跌。同一件事对不同目标的方向可以相反。
{targets}

10. horizon：影响主要是短期（几天内）还是中长期。confidence：高 = 传导直接、市场有共识；中 = 方向大致清楚但有不确定性；低 = 传导牵强或信息不足。

规则：
- 行情播报（只复述价格、指数、汇率的涨跌）event_type 填 price_report，impacts 留空。
- relevant 为 false 时 impacts 留空。
- 不要猜测动机，只根据消息本身判断；不要补充原文没有的信息（比如没说是谁干的，就不要猜是谁）。
- 付费消息只有标题时，按标题判断，confidence 不要填“高”。

经验参考（2008 年以来中美指数的回测，具体情况优先）：
- 美国 CPI 高于预期（市场担心通胀时）：美债、黄金、美股利空，A 股下一个交易日偏空，强度 2；低于预期相反。
- 非农、ISM 高于预期：美债利空、原油利多、黄金利空、美股小幅利多，A 股基本不受影响。
- 美联储决议符合预期时本身中性，看声明措辞；意外转鸽利多股市（强度 3）。美联储偏鹰：美元利多、美债利空。
- 欧洲央行、日本央行偏鹰（加息预期升温）：欧元、日元走强，对应美元利空；对美债略偏空。
- 中国官方 PMI 高于预期：A 股（大盘、金融地产）小幅利多，原油、铜利多；PPI 高于预期近年对科技成长利空；中国 CPI、出口、GDP 偏离预期对指数没有稳定方向，强度 1。
- 地缘冲突升级：主要是原油利多、黄金利多，对股指平均影响接近零，除非直接涉及大国或能源供应。
- 关税和贸易战的决定、大规模刺激、金融危机：强度 3。
- 强度参考：1 小于平常一天的涨跌；2 相当于沪深300 涨跌 0.6–2% 或标普500 0.5–1.6%；3 是少见的大日子。
- 方向取决于市场当时最关心什么：通胀时期“数据好”对股市可能是坏消息。

示例 1
快讯：美国10月CPI同比上涨3.1%，预期2.9%，前值3.0%。
输出：{{"event_type":"macro_data","relevant":true,"hardness":"B","scheduled":true,"speaker":"美国劳工统计局","speaker_role":"官方统计机构","surprise":"意外","topic":"美国通胀","reason":"通胀高于预期，美联储降息预期推后，压制美股和美债，美元走强、金价承压","impacts":[{{"target":"us_share","direction":-1,"strength":2}},{{"target":"ust","direction":-1,"strength":2}},{{"target":"usd","direction":1,"strength":2}},{{"target":"gold","direction":-1,"strength":1}},{{"target":"a_share","direction":-1,"strength":1}}],"horizon":"短期","confidence":"高"}}

示例 2
快讯：据知情人士透露，OPEC+正考虑在下次会议上暂停增产。
输出：{{"event_type":"commodities","relevant":true,"hardness":"E","scheduled":false,"speaker":"知情人士","speaker_role":"媒体或匿名信源","surprise":"部分意外","topic":"OPEC+产量政策","reason":"暂停增产意味着供应收紧，利多油价和资源板块，但只是传闻","impacts":[{{"target":"oil","direction":1,"strength":2}},{{"target":"cyclical","direction":1,"strength":1}}],"horizon":"短期","confidence":"中"}}

示例 3
快讯：纳指收涨1.2%，英伟达涨3%。
输出：{{"event_type":"price_report","relevant":true,"hardness":"A","scheduled":false,"speaker":"","speaker_role":"无","surprise":"无从判断","topic":"美股行情","reason":"只是复述价格涨跌，没有新的事实","impacts":[],"horizon":"短期","confidence":"高"}}

示例 4
快讯：英国首相：未经公投就将英国重新带入欧盟是不可想象的。
输出：{{"event_type":"geopolitics","relevant":false,"hardness":"D","scheduled":false,"speaker":"英国首相","speaker_role":"政策制定者","surprise":"预期之中","topic":"英国与欧盟关系","reason":"政治表态，对全球主要市场和资产没有实际影响","impacts":[],"horizon":"中长期","confidence":"高"}}

示例 5
快讯：某省重点输变电工程开工建设，总投资超70亿元。
输出：{{"event_type":"fiscal_industrial","relevant":false,"hardness":"A","scheduled":false,"speaker":"","speaker_role":"无","surprise":"预期之中","topic":"地方基建项目","reason":"单个地方项目，规模相对整个板块很小","impacts":[],"horizon":"中长期","confidence":"高"}}

示例 6
快讯：中国人民银行宣布，下调金融机构存款准备金率0.5个百分点，释放长期流动性约1万亿元。
输出：{{"event_type":"monetary","relevant":true,"hardness":"B","scheduled":false,"speaker":"中国人民银行","speaker_role":"政策制定者","surprise":"部分意外","topic":"中国降准","reason":"全面降准释放流动性，利多A股和港股，金融地产直接受益，利率下行对人民币略有压力","impacts":[{{"target":"a_share","direction":1,"strength":2}},{{"target":"finance","direction":1,"strength":2}},{{"target":"hk_share","direction":1,"strength":1}},{{"target":"cny","direction":-1,"strength":1}}],"horizon":"短期","confidence":"高"}}
"""

    def user_prompt(self, event: dict[str, Any], source_names: dict[str, str]) -> str:
        sources = [source_names.get(s, s) for s in (event.get("sources") or "").split(",") if s]
        lines = [f"时间：{event['first_at'][:16]}（北京时间）",
                 f"来源：{'、'.join(sources)}（共 {event.get('n_items', 1)} 条转发）"]
        if event.get("locked"):
            lines.append("注意：这是付费消息，只能看到标题或摘要。")
        title, text = (event.get("title") or "").strip(), (event.get("text") or "").strip()
        if title and title not in text:
            lines.append(f"标题：{title}")
        if text:
            lines.append(f"内容：{text[:800]}")
        return "快讯：\n" + "\n".join(lines) + "\n输出："

    def normalise(self, result: dict[str, Any]) -> dict[str, Any]:
        """Enforce the rules the grammar cannot: no impacts for price reports, irrelevant events and opinions
        (hardness F), one signed entry per target, known values only."""
        known = {t["id"] for t in self.targets}
        impacts, seen = [], set()
        for i in result.get("impacts") or []:
            target = i.get("target")
            if target in known and target not in seen and int(i.get("direction", 0)) != 0:
                seen.add(target)
                impacts.append({"target": target, "direction": int(i.get("direction", 0)),
                                "strength": min(3, max(1, int(i.get("strength", 1))))})
        relevant = bool(result.get("relevant"))
        if result.get("hardness") == "F":   # opinions and forecasts are shown, never counted
            relevant = False
        if result.get("event_type") == "price_report" or not relevant:
            impacts = []
        return {**result, "relevant": relevant, "impacts": impacts, "topic": (result.get("topic") or "").strip()[:24],
                "speaker": (result.get("speaker") or "").strip()[:60], "reason": (result.get("reason") or "").strip()}


class LLMError(RuntimeError):
    pass


class LLMUnavailable(LLMError):
    """The model server cannot be reached (not started, restarting): the event is left pending, not failed."""


class LLMClient:
    """OpenAI-compatible chat completions with a JSON schema (llama.cpp's llama-server, LMDeploy, vLLM, domestic
    APIs).  The local server needs no key; an ``api_key_env`` in the config names an environment variable."""

    def __init__(self, settings: dict[str, Any], schema: dict[str, Any], post: Callable[..., Any] = requests.post):
        self.settings, self.schema, self.post = settings, schema, post

    def complete(self, system: str, user: str) -> tuple[dict[str, Any], str]:
        import os

        headers = {"Content-Type": "application/json"}
        key_env = self.settings.get("api_key_env")
        if key_env and os.environ.get(key_env):
            headers["Authorization"] = f"Bearer {os.environ[key_env]}"
        body = {
            "model": self.settings["model"],
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": self.settings.get("temperature", 0.1),
            "max_tokens": self.settings.get("max_tokens", 700),
            "response_format": {"type": "json_schema", "json_schema": {"name": "news_analysis", "strict": True,
                                                                       "schema": self.schema}},
            "cache_prompt": True,
        }
        if self.settings.get("chat_template_kwargs"):   # e.g. {"enable_thinking": false} for hybrid-thinking models
            body["chat_template_kwargs"] = self.settings["chat_template_kwargs"]
        try:
            response = self.post(self.settings["base_url"].rstrip("/") + "/chat/completions", json=body,
                                 headers=headers, timeout=self.settings.get("timeout", 180))
        except requests.exceptions.ConnectionError as exc:
            raise LLMUnavailable(f"model server unreachable: {exc}") from exc
        if response.status_code == 503:   # llama-server answers 503 while it loads the model
            raise LLMUnavailable("model server loading")
        if response.status_code != 200:
            raise LLMError(f"HTTP {response.status_code}: {response.text[:200]}")
        raw = response.json()["choices"][0]["message"]["content"]
        try:
            return json.loads(raw), raw
        except json.JSONDecodeError as exc:
            raise LLMError(f"not JSON: {raw[:200]}") from exc


def source_names(root: Path) -> dict[str, str]:
    path = root / "configs" / "news" / "sources.json"
    if not path.is_file():
        return {}
    return {s["id"]: s.get("name", s["id"]) for s in json.loads(path.read_text(encoding="utf-8")).get("sources", [])}


class Analyzer:
    """Clusters new items into events and has the model judge the settled ones."""

    def __init__(self, root: Path, taxonomy: Taxonomy, store: AnalysisStore, news_db: Path,
                 client: LLMClient | None = None, clock: Callable[[], datetime] = datetime.now):
        self.root, self.taxonomy, self.store, self.news_db = Path(root), taxonomy, store, Path(news_db)
        self.client = client or LLMClient(taxonomy.config["llm"], taxonomy.schema())
        self.clock = clock
        self.stop = threading.Event()
        self.names = source_names(self.root)
        self._system = taxonomy.system_prompt()

    def new_items(self, limit: int = 5000) -> list[Item]:
        import sqlite3

        last = int(self.store.get_state("last_item_id", "0") or 0)
        sources = self.taxonomy.config["sources"]
        with closing(sqlite3.connect(f"file:{self.news_db.as_posix()}?mode=ro", uri=True, timeout=30)) as con:
            rows = con.execute(
                f"SELECT id, source, published_at, title, content, language, locked FROM items WHERE id > ? "
                f"AND published_at IS NOT NULL AND source IN ({','.join('?' * len(sources))}) ORDER BY id LIMIT ?",
                [last, *sources, limit]).fetchall()
        return [Item(*r[:6], bool(r[6])) for r in rows]

    def cluster_new(self) -> tuple[int, int]:
        c = self.taxonomy.config["cluster"]
        total_assigned = total_created = 0
        while True:
            items = self.new_items()
            if not items:
                return total_assigned, total_created
            a, n = self.store.cluster(items, c["window_minutes"], c["similarity"], c["max_text"])
            total_assigned, total_created = total_assigned + a, total_created + n

    def analyze_event(self, event: dict[str, Any]) -> bool | None:
        """True when judged, False when the model failed on it (kept as failed, retried daily), None when the model
        server is unavailable (left pending)."""
        started = time.monotonic()
        try:
            result, raw = self.client.complete(self._system, self.taxonomy.user_prompt(event, self.names))
            result = self.taxonomy.normalise(result)
            self.store.save_analysis(event["id"], self.taxonomy.analyzer, result, raw, time.monotonic() - started, None)
            return True
        except LLMUnavailable as exc:
            log.warning("event %s: %s", event["id"], exc)
            return None
        except Exception as exc:  # noqa: BLE001 - one bad event must not stop the rest
            log.warning("event %s: %s: %s", event["id"], type(exc).__name__, exc)
            self.store.save_analysis(event["id"], self.taxonomy.analyzer, None, None, time.monotonic() - started,
                                     f"{type(exc).__name__}: {exc}"[:500])
            return False

    def analyze_pending(self, limit: int = 200, since: str | None = None) -> tuple[int, int]:
        settle = timedelta(minutes=self.taxonomy.config["cluster"]["settle_minutes"])
        cutoff = (self.clock() - settle).strftime(TIME_FORMAT)
        events = [dict(r) for r in self.store.pending(self.taxonomy.analyzer, cutoff, limit, since)]
        if not events:
            return 0, 0
        with ThreadPoolExecutor(max_workers=self.taxonomy.config["llm"].get("parallel", 4)) as pool:
            results = list(pool.map(self.analyze_event, events))
        if any(r is None for r in results):
            raise LLMUnavailable("model server unavailable")
        return sum(1 for r in results if r), sum(1 for r in results if r is False)

    def run_forever(self, interval: float = 60.0) -> None:
        log.info("news analyzer started: %s", self.taxonomy.analyzer)
        retried = self.clock().date()
        while not self.stop.is_set():
            try:
                assigned, created = self.cluster_new()
                ok = failed = 0
                started = time.monotonic()
                while not self.stop.is_set() and time.monotonic() - started < 300:   # back to new items every 5 min
                    a, b = self.analyze_pending(limit=40)
                    ok, failed = ok + a, failed + b
                    if a + b == 0:
                        break
                if assigned or ok or failed:
                    log.info("items %d -> %d new events; analysed %d, failed %d", assigned, created, ok, failed)
                if self.clock().date() != retried:   # once a day, failed events get another try
                    retried = self.clock().date()
                    log.info("retrying %d failed analyses", self.store.delete_failed(self.taxonomy.analyzer))
            except LLMUnavailable as exc:
                log.warning("waiting for the model server: %s", exc)
            except Exception:  # noqa: BLE001
                log.exception("analyzer pass failed")
            self.stop.wait(interval)


# -- daily scores ---------------------------------------------------------------------------------------------------

def open_dates(root: Path) -> set[date] | None:
    """A-share sessions from the newest raw trading calendar (runs to the end of the year); None when missing."""
    import pandas as pd

    files = sorted((Path(root) / "data" / "raw").glob("*/trading_calendar/run_id=*/cn_open_dates.parquet"),
                   key=lambda p: p.parent.name)
    if not files:
        return None
    return set(pd.to_datetime(pd.read_parquet(files[-1])["trade_date"]).dt.date)


def is_session(day: date, sessions: set[date] | None) -> bool:
    """A session by the calendar while it reaches ``day``; a weekday otherwise."""
    if sessions and day <= max(sessions):
        return day in sessions
    return day.weekday() < 5


def previous_session(day: date, sessions: set[date] | None) -> date:
    day -= timedelta(days=1)
    for _ in range(30):
        if is_session(day, sessions):
            return day
        day -= timedelta(days=1)
    return day


def session_of(at: datetime, sessions: set[date] | None, cutoff: str = "15:00:00") -> date:
    """The A-share session an event counts for: the same day when it is a session and the event is at or before
    the cutoff, otherwise the next session."""
    day = at.date()
    if at.strftime("%H:%M:%S") > cutoff:
        day += timedelta(days=1)
    for _ in range(30):
        if is_session(day, sessions):
            return day
        day += timedelta(days=1)
    return day


def event_weight(analysis: dict[str, Any], weights: dict[str, Any]) -> float:
    return (weights["hardness"].get(analysis.get("hardness") or "", 0.0)
            * weights["confidence"].get(analysis.get("confidence") or "", 0.0))


def daily_scores(rows: list[dict[str, Any]], taxonomy: Taxonomy, sessions: set[date] | None) -> dict[str, Any]:
    """rows: events joined with their analysis (id, first_at, topic, hardness, confidence, impacts JSON, relevant,
    event_type).  Returns {session: {target: {score, bull, bear, events, topics}}}.

    A story told in many flashes (a conflict, a CEO saga) counts once per session and target: within a topic the
    strongest bullish and the strongest bearish weight are kept, so thirty follow-ups do not weigh thirty times."""
    cutoff = taxonomy.config.get("session_cutoff", "15:00:00")
    return scores_by(rows, taxonomy, lambda at: session_of(at, sessions, cutoff).isoformat())


def closed_day_scores(rows: list[dict[str, Any]], taxonomy: Taxonomy, sessions: set[date] | None) -> dict[str, Any]:
    """Scores of each day without a session (weekends, holidays), the whole calendar day on its own.  The session
    after it still counts these events: this only shows when they came."""
    return scores_by(rows, taxonomy, lambda at: None if is_session(at.date(), sessions) else at.date().isoformat())


PARTS = ("after", "closed", "day")


def part_of(at: datetime, sessions: set[date] | None, cutoff: str = "15:00:00") -> tuple[date, str]:
    """The session an event counts for and when within its window it came: ``after`` the previous session's close,
    on a ``closed`` day in between, or on the session ``day`` itself up to the cutoff."""
    session = session_of(at, sessions, cutoff)
    if at.date() == session:
        return session, "day"
    return session, "after" if is_session(at.date(), sessions) else "closed"


def session_parts(rows: list[dict[str, Any]], taxonomy: Taxonomy, sessions: set[date] | None) -> dict[str, Any]:
    """Each session's net score split into the parts of its window: {session: {target: {part: score}}}.  A topic
    counts once per part, so the parts of a story that runs over the weekend add up to more than the session."""
    cutoff = taxonomy.config.get("session_cutoff", "15:00:00")

    def bucket(at: datetime) -> str:
        session, part = part_of(at, sessions, cutoff)
        return f"{session.isoformat()}|{part}"

    out: dict[str, dict[str, dict[str, float]]] = {}
    for key, cells in scores_by(rows, taxonomy, bucket).items():
        day, part = key.split("|")
        for target, cell in cells.items():
            out.setdefault(day, {}).setdefault(target, {})[part] = cell["score"]
    return out


def scores_by(rows: list[dict[str, Any]], taxonomy: Taxonomy,
              bucket: Callable[[datetime], str | None]) -> dict[str, Any]:
    """Net scores per bucket and target; ``bucket`` maps the time of an event's first item to its bucket (None
    leaves the event out).  Within a bucket a topic counts once per target (see daily_scores)."""
    weights = taxonomy.config["weights"]
    best: dict[tuple[str, str, str], list[float]] = {}        # (bucket, target, topic) -> [bull, bear, events]
    for r in rows:
        if not r.get("relevant") or r.get("event_type") == "price_report":
            continue
        base = event_weight(r, weights)
        if base <= 0:
            continue
        day = bucket(datetime.strptime(r["first_at"][:19], TIME_FORMAT))
        if day is None:
            continue
        topic = "".join((r.get("topic") or "").split()) or f"#{r.get('id', id(r))}"
        impacts = json.loads(r["impacts"]) if isinstance(r.get("impacts"), str) else (r.get("impacts") or [])
        for i in impacts:
            if not i.get("direction"):
                continue
            w = base * weights["strength"].get(str(i.get("strength")), 1)
            slot = best.setdefault((day, i["target"], topic), [0.0, 0.0, 0])
            k = 0 if i["direction"] > 0 else 1
            slot[k] = max(slot[k], w)
            slot[2] += 1
    out: dict[str, dict[str, dict[str, float]]] = {}
    for (day, target, _), (bull, bear, n) in best.items():
        cell = out.setdefault(day, {}).setdefault(target, {"score": 0.0, "bull": 0.0, "bear": 0.0, "events": 0,
                                                            "topics": 0})
        cell["bull"] += bull
        cell["bear"] += bear
        cell["score"] += bull - bear
        cell["events"] += n
        cell["topics"] += 1
    for day in out.values():
        for cell in day.values():
            for k in ("score", "bull", "bear"):
                cell[k] = round(cell[k], 2)
    return out
