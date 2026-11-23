"""/news: the 消息面 feed collected by quant-news (app/news.py)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from ..deps import Principal, api_error, require
from ..news import NewsMissing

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
