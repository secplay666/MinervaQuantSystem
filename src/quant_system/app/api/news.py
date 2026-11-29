"""/news: the 消息面 feed collected by quant-news (app/news.py), and its macro analysis (app/news_macro.py)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Query, Request

from ..deps import Principal, api_error, require
from ..news import NewsMissing
from ..news_macro import MacroMissing

router = APIRouter(tags=["消息面"])
view = require("market:view")


@router.get("/news/items")
def items(request: Request, sources: str | None = Query(None, description="comma-separated source ids"),
          q: str | None = Query(None, max_length=50), language: str | None = Query(None, pattern=r"^(zh|en)$"),
          before: str | None = Query(None, max_length=40), limit: int = Query(100, ge=1, le=500),
          unlocked_only: bool = False, _: Principal = Depends(view)) -> dict:
    """Collected news, newest first; page with ``before`` = the previous response's ``next_before``."""
    chosen = [s for s in (sources or "").split(",") if s] or None
    try:
        return request.app.state.news.items(chosen, q, language, before, limit, unlocked_only)
    except NewsMissing as exc:
        raise api_error(404, "no_news_data", str(exc)) from exc


@router.get("/news/status")
def status(request: Request, _: Principal = Depends(view)) -> dict:
    """Every configured source: item counts (today, 24 h, total) and its last fetch."""
    try:
        return request.app.state.news.status()
    except NewsMissing as exc:
        raise api_error(404, "no_news_data", str(exc)) from exc


def _macro(request: Request):  # type: ignore[no-untyped-def]
    return request.app.state.news_macro


@router.get("/news/macro/meta")
def macro_meta(request: Request, _: Principal = Depends(view)) -> dict:
    """Event types, targets, hardness levels and weights of the macro analysis (configs/news/analysis.json)."""
    try:
        return _macro(request).meta()
    except MacroMissing as exc:
        raise api_error(404, "no_macro_data", str(exc)) from exc


@router.get("/news/macro/daily")
def macro_daily(request: Request, days: int = Query(30, ge=1, le=250), _: Principal = Depends(view)) -> dict:
    """Bull/bear scores per A-share session and target."""
    try:
        return _macro(request).daily(days)
    except MacroMissing as exc:
        raise api_error(404, "no_macro_data", str(exc)) from exc


@router.get("/news/macro/events")
def macro_events(request: Request, session: str | None = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
                 target: str | None = Query(None, max_length=30), event_type: str | None = Query(None, max_length=30),
                 hardness: str | None = Query(None, pattern=r"^[A-F]{1,6}$"),
                 min_strength: int | None = Query(None, ge=1, le=3), q: str | None = Query(None, max_length=50),
                 include_irrelevant: bool = False, limit: int = Query(100, ge=1, le=300),
                 before: str | None = Query(None, max_length=40), _: Principal = Depends(view)) -> dict:
    """Analysed events, newest first; page with ``before`` = the previous response's ``next_before``."""
    try:
        return _macro(request).events(session, target, event_type, hardness, min_strength, q, include_irrelevant,
                                      limit, before)
    except MacroMissing as exc:
        raise api_error(404, "no_macro_data", str(exc)) from exc


@router.get("/news/macro/events/{event_id}")
def macro_event(request: Request, event_id: int, _: Principal = Depends(view)) -> dict:
    """One event: its flashes from every source and its judgments."""
    try:
        return _macro(request).event(event_id)
    except MacroMissing as exc:
        raise api_error(404, "no_macro_event", str(exc)) from exc


@router.get("/news/macro/quiz")
def macro_quiz(request: Request, name: str = Query("q1", pattern=r"^[A-Za-z0-9_-]{1,20}$"),
               principal: Principal = Depends(view)) -> dict:
    """A quiz: events with the model's judgment, a second judgment, and the caller's own review."""
    try:
        return _macro(request).quiz(name, principal.actor)
    except MacroMissing as exc:
        raise api_error(404, "no_macro_data", str(exc)) from exc


@router.put("/news/macro/quiz/{event_id}")
def macro_review(request: Request, event_id: int, payload: dict[str, Any] = Body(...),
                 principal: Principal = Depends(view)) -> dict:
    """Save the caller's review of an event: verdict (agree, partly, disagree, skip), corrected answer, comment."""
    try:
        return _macro(request).save_review(event_id, principal.actor, str(payload.get("verdict", "")),
                                           payload.get("answer"), payload.get("comment"))
    except ValueError as exc:
        raise api_error(422, "bad_review", str(exc)) from exc
    except MacroMissing as exc:
        raise api_error(404, "no_macro_event", str(exc)) from exc
