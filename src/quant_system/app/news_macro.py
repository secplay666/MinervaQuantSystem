"""Read side of 消息面宏观多空 for the API (data/news/analysis.sqlite written by the analyzer; reviews written here).

The current analyzer is the one configs/news/analysis.json names (model@prompt_version).  The quiz shows the
current model's judgment, and a second judgment (``second_analyzer``) where one exists, for the reviewer to check.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from ..news.analysis import (CONFIG, Taxonomy, closed_day_scores, daily_scores, is_session, open_dates,
                             previous_session, session_of, session_parts)
from ..news.events import TIME_FORMAT, AnalysisStore
from ..news.model import BEIJING, now_text

SECOND_ANALYZER = "claude-opus-5.5@quiz-v1"
VERDICTS = ("agree", "partly", "disagree", "skip")
ANSWER_FIELDS = ("event_type", "relevant", "hardness", "scheduled", "surprise", "impacts", "horizon", "confidence")


class MacroMissing(LookupError):
    pass


def beijing_now() -> datetime:
    """Now in Beijing, naive (tests replace it)."""
    return datetime.now(BEIJING).replace(tzinfo=None)


class MacroQueries:
    def __init__(self, root: Path):
        self.root = Path(root)
        self._taxonomy: tuple[float, Taxonomy] | None = None
        self._sessions: tuple[float, set[date] | None] | None = None

    # -- helpers ------------------------------------------------------------------------------------------------

    def taxonomy(self) -> Taxonomy:
        path = self.root / CONFIG
        if not path.is_file():
            raise MacroMissing("没有宏观多空的配置（configs/news/analysis.json）")
        mtime = path.stat().st_mtime
        if self._taxonomy is None or self._taxonomy[0] != mtime:
            self._taxonomy = (mtime, Taxonomy.load(path))
        return self._taxonomy[1]

    @property
    def db_path(self) -> Path:
        return self.root / self.taxonomy().config.get("database", "data/news/analysis.sqlite")

    def _connect(self) -> sqlite3.Connection:
        if not self.db_path.is_file():
            raise MacroMissing("还没有宏观多空的分析结果（分析服务 quant-news-analyze 未运行过）")
        con = sqlite3.connect(f"file:{self.db_path.as_posix()}?mode=ro", uri=True, timeout=10)
        con.row_factory = sqlite3.Row
        return con

    def sessions(self) -> set[date] | None:
        now = datetime.now().timestamp()
        if self._sessions is None or now - self._sessions[0] > 3600:
            try:
                self._sessions = (now, open_dates(self.root))
            except Exception:  # noqa: BLE001 - weekdays then
                self._sessions = (now, None)
        return self._sessions[1]

    def meta(self) -> dict[str, Any]:
        t = self.taxonomy()
        return {"analyzer": t.analyzer, "event_types": t.event_types, "targets": t.targets,
                "hardness": t.config["hardness"], "speaker_roles": t.config["speaker_roles"],
                "weights": t.config["weights"], "session_cutoff": t.config.get("session_cutoff", "15:00:00")}

    @staticmethod
    def _analysis(row: sqlite3.Row | dict[str, Any] | None, prefix: str = "") -> dict[str, Any] | None:
        if row is None:
            return None
        r = dict(row)
        if r.get(prefix + "ok") in (None, 0):
            return None if r.get(prefix + "ok") is None else {"ok": False, "error": r.get(prefix + "error")}
        impacts = r.get(prefix + "impacts")
        return {"ok": True, "relevant": bool(r.get(prefix + "relevant")), "event_type": r.get(prefix + "event_type"),
                "hardness": r.get(prefix + "hardness"), "scheduled": bool(r.get(prefix + "scheduled")),
                "surprise": r.get(prefix + "surprise"), "speaker": r.get(prefix + "speaker"),
                "speaker_role": r.get(prefix + "speaker_role"), "topic": r.get(prefix + "topic"),
                "horizon": r.get(prefix + "horizon"), "confidence": r.get(prefix + "confidence"),
                "reason": r.get(prefix + "reason"), "impacts": json.loads(impacts) if impacts else []}

    @staticmethod
    def _event(r: dict[str, Any]) -> dict[str, Any]:
        return {"id": r["id"], "first_at": r["first_at"], "last_at": r["last_at"], "title": r["title"],
                "text": r["text"], "language": r["language"], "sources": (r["sources"] or "").split(","),
                "n_items": r["n_items"], "locked": bool(r["locked"])}

    # -- queries ------------------------------------------------------------------------------------------------

    def daily(self, days: int = 30) -> dict[str, Any]:
        """Scores per A-share session and target for the last ``days`` sessions (plus the session in progress).

        ``columns`` runs over the calendar: the sessions, and between them the days without one (weekends, holidays)
        with the scores of their whole calendar day; the next session (``counts_for``) counts those events too.
        ``parts`` splits each session into the parts of its window (after the previous close, closed days, the day
        itself).  ``shades`` are the fixed |score| bounds of the heatmap shades (config ``heatmap``)."""
        t = self.taxonomy()
        heat = t.config.get("heatmap", {})
        cutoff = t.config.get("session_cutoff", "15:00:00")
        start = (beijing_now() - timedelta(days=int(days * 1.6) + 7)).strftime(TIME_FORMAT)
        start = max(start, heat.get("from") or "")       # before collection started there are only stray old items
        with closing(self._connect()) as con:
            rows = [dict(r) for r in con.execute(
                "SELECT e.id, e.first_at, a.topic, a.relevant, a.event_type, a.hardness, a.confidence, a.impacts FROM events e "
                "JOIN analyses a ON a.event_id = e.id AND a.analyzer = ? AND a.ok = 1 WHERE e.first_at >= ?",
                (t.analyzer, start))]
            counts = con.execute(
                "SELECT count(*), sum(a.ok), sum(CASE WHEN a.ok = 1 AND a.relevant = 1 AND a.event_type <> 'price_report' "
                "THEN 1 ELSE 0 END) FROM events e LEFT JOIN analyses a ON a.event_id = e.id AND a.analyzer = ? "
                "WHERE e.first_at >= ?", (t.analyzer, start)).fetchone()
            latest = con.execute("SELECT max(created_at) FROM analyses WHERE analyzer = ?", (t.analyzer,)).fetchone()[0]
        calendar = self.sessions()
        scores = daily_scores(rows, t, calendar)
        closed = closed_day_scores(rows, t, calendar)
        parts = session_parts(rows, t, calendar)
        shown = sorted(scores)[-days:]
        columns: list[dict[str, Any]] = []
        if shown:
            day, last = date.fromisoformat(shown[0]), date.fromisoformat(shown[-1])
            while day <= last:
                if is_session(day, calendar):
                    columns.append({"day": day.isoformat(), "session": True})
                else:
                    columns.append({"day": day.isoformat(), "session": False, "counts_for": session_of(
                        datetime.combine(day, datetime.min.time()), calendar, cutoff).isoformat()})
                day += timedelta(days=1)
        sessions = [c["day"] for c in columns if c["session"]]
        return {"analyzer": t.analyzer, "targets": t.targets, "sessions": sessions, "columns": columns,
                "scores": {c["day"]: (scores if c["session"] else closed).get(c["day"], {}) for c in columns},
                "parts": {s: parts.get(s, {}) for s in sessions},
                "shades": heat.get("shades", [15, 45]), "since": heat.get("from"),
                "events": counts[0] or 0, "analysed": counts[1] or 0, "counted": counts[2] or 0,
                "latest_analysis": latest}

    def events(self, session: str | None = None, target: str | None = None, event_type: str | None = None,
               hardness: str | None = None, min_strength: int | None = None, q: str | None = None,
               include_irrelevant: bool = False, limit: int = 100, before: str | None = None) -> dict[str, Any]:
        """Analysed events, newest first (``before`` = "first_at|id" cursor).  ``session``: a session's window, or a
        day without a session (weekend, holiday): its whole calendar day."""
        t = self.taxonomy()
        where, params = ["a.analyzer = ?", "a.ok = 1"], [t.analyzer]
        if not include_irrelevant:
            where.append("a.relevant = 1 AND a.event_type <> 'price_report'")
        if session:
            day = date.fromisoformat(session)
            calendar = self.sessions()
            if is_session(day, calendar):
                prev = previous_session(day, calendar)   # the window: after its cutoff up to this session's
                cutoff = t.config.get("session_cutoff", "15:00:00")
                where.append("e.first_at > ? AND e.first_at <= ?")
                params += [f"{prev.isoformat()} {cutoff}", f"{day.isoformat()} {cutoff}"]
            else:
                where.append("e.first_at >= ? AND e.first_at < ?")
                params += [day.isoformat(), (day + timedelta(days=1)).isoformat()]
        if event_type:
            where.append("a.event_type = ?")
            params.append(event_type)
        if hardness:
            where.append(f"a.hardness IN ({','.join('?' * len(hardness))})")
            params += list(hardness)
        if q:
            where.append("(e.title LIKE ? OR e.text LIKE ? OR a.topic LIKE ?)")
            params += [f"%{q}%"] * 3
        if target:
            where.append("a.impacts LIKE ?")
            params.append(f'%"target": "{target}"%')
        if before:
            at, _, ident = before.partition("|")
            where.append("(e.first_at < ? OR (e.first_at = ? AND e.id < ?))")
            params += [at, at, int(ident or 0)]
        limit = max(1, min(int(limit), 300))
        with closing(self._connect()) as con:
            rows = con.execute(
                f"SELECT e.*, a.ok, a.relevant, a.event_type, a.hardness, a.scheduled, a.surprise, a.speaker, "
                f"a.speaker_role, a.topic, a.horizon, a.confidence, a.reason, a.impacts, a.error FROM events e "
                f"JOIN analyses a ON a.event_id = e.id WHERE {' AND '.join(where)} "
                f"ORDER BY e.first_at DESC, e.id DESC LIMIT ?", params + [limit * 3 if min_strength else limit + 1]
            ).fetchall()
        out = []
        for r in rows:
            item = {**self._event(dict(r)), "analysis": self._analysis(r)}
            impacts = item["analysis"]["impacts"] if item["analysis"] else []
            if target:
                impacts = [i for i in impacts if i["target"] == target]
                if not impacts:
                    continue
            if min_strength and not any(i["strength"] >= min_strength for i in impacts):
                continue
            out.append(item)
        more = len(out) > limit
        out = out[:limit]
        last = out[-1] if more and out else None
        return {"items": out, "next_before": f"{last['first_at']}|{last['id']}" if last else None}

    def event(self, event_id: int) -> dict[str, Any]:
        t = self.taxonomy()
        with closing(self._connect()) as con:
            row = con.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
            if row is None:
                raise MacroMissing(f"没有这件事：{event_id}")
            analyses = {r["analyzer"]: self._analysis(r) for r in con.execute(
                "SELECT * FROM analyses WHERE event_id = ?", (event_id,))}
            item_ids = [r[0] for r in con.execute("SELECT item_id FROM event_items WHERE event_id = ? ORDER BY published_at",
                                                  (event_id,))]
        return {**self._event(dict(row)), "analysis": analyses.get(t.analyzer),
                "second": analyses.get(SECOND_ANALYZER), "items": self._items(item_ids)}

    def _items(self, ids: list[int]) -> list[dict[str, Any]]:
        news_db = self.root / "data" / "news" / "news.sqlite"
        if not ids or not news_db.is_file():
            return []
        with closing(sqlite3.connect(f"file:{news_db.as_posix()}?mode=ro", uri=True, timeout=10)) as con:
            con.row_factory = sqlite3.Row
            rows = con.execute(f"SELECT id, source, published_at, title, content, url, locked FROM items "
                               f"WHERE id IN ({','.join('?' * len(ids))}) ORDER BY published_at", ids).fetchall()
        return [dict(r) | {"locked": bool(r["locked"])} for r in rows]

    # -- quiz ---------------------------------------------------------------------------------------------------

    def quiz(self, name: str, reviewer: str) -> dict[str, Any]:
        t = self.taxonomy()
        with closing(self._connect()) as con:
            rows = con.execute(
                "SELECT q.position, e.*, a.ok, a.relevant, a.event_type, a.hardness, a.scheduled, a.surprise, a.speaker, "
                "a.speaker_role, a.topic, a.horizon, a.confidence, a.reason, a.impacts, a.error, "
                "b.ok AS b_ok, b.relevant AS b_relevant, b.event_type AS b_event_type, b.hardness AS b_hardness, "
                "b.scheduled AS b_scheduled, b.surprise AS b_surprise, b.speaker AS b_speaker, "
                "b.speaker_role AS b_speaker_role, b.topic AS b_topic, b.horizon AS b_horizon, "
                "b.confidence AS b_confidence, b.reason AS b_reason, b.impacts AS b_impacts, b.error AS b_error, "
                "r.verdict, r.answer, r.comment, r.updated_at AS reviewed_at "
                "FROM quiz q JOIN events e ON e.id = q.event_id "
                "LEFT JOIN analyses a ON a.event_id = e.id AND a.analyzer = ? "
                "LEFT JOIN analyses b ON b.event_id = e.id AND b.analyzer = ? "
                "LEFT JOIN reviews r ON r.event_id = e.id AND r.reviewer = ? "
                "WHERE q.quiz = ? ORDER BY q.position", (t.analyzer, SECOND_ANALYZER, reviewer, name)).fetchall()
        questions = []
        for r in rows:
            d = dict(r)
            questions.append({
                "position": d["position"], "event": self._event(d), "analysis": self._analysis(d),
                "second": self._analysis(d, "b_"),
                "review": None if d["verdict"] is None else {
                    "verdict": d["verdict"], "answer": json.loads(d["answer"]) if d["answer"] else None,
                    "comment": d["comment"], "at": d["reviewed_at"]},
            })
        done = sum(1 for q in questions if q["review"])
        return {"name": name, "analyzer": t.analyzer, "second_analyzer": SECOND_ANALYZER, "questions": questions,
                "done": done, "total": len(questions)}

    def quizzes(self) -> list[dict[str, Any]]:
        with closing(self._connect()) as con:
            return [dict(r) for r in con.execute("SELECT quiz AS name, count(*) AS total FROM quiz GROUP BY quiz ORDER BY quiz")]

    def save_review(self, event_id: int, reviewer: str, verdict: str, answer: dict[str, Any] | None,
                    comment: str | None) -> dict[str, Any]:
        if verdict not in VERDICTS:
            raise ValueError(f"verdict must be one of {VERDICTS}")
        clean = None
        if answer:
            t = self.taxonomy()
            known = {x["id"] for x in t.targets}
            clean = {k: answer[k] for k in ANSWER_FIELDS if k in answer}
            if "impacts" in clean:
                clean["impacts"] = [{"target": i["target"], "direction": int(i["direction"]),
                                     "strength": int(i.get("strength", 1))}
                                    for i in clean["impacts"] or [] if i.get("target") in known]
        store = AnalysisStore(self.db_path)
        now = now_text()
        with closing(store.connect()) as con, con:
            if con.execute("SELECT 1 FROM events WHERE id = ?", (event_id,)).fetchone() is None:
                raise MacroMissing(f"没有这件事：{event_id}")
            con.execute(
                "INSERT INTO reviews (event_id, reviewer, created_at, updated_at, verdict, answer, comment) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (event_id, reviewer) DO UPDATE SET "
                "updated_at = excluded.updated_at, verdict = excluded.verdict, answer = excluded.answer, "
                "comment = excluded.comment",
                (event_id, reviewer, now, now, verdict, json.dumps(clean, ensure_ascii=False) if clean else None,
                 (comment or "").strip()[:1000] or None))
        return {"event_id": event_id, "verdict": verdict, "answer": clean, "comment": comment, "at": now}
