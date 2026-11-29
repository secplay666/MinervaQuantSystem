"""/macro: macro data panels (macro/us_liquidity.py: the US dollar-liquidity panel)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from ...macro.us_liquidity import panel
from ..deps import Principal, api_error, require

router = APIRouter(tags=["宏观"])
view = require("market:view")


@router.get("/macro/us-liquidity")
def us_liquidity(request: Request, years: int = Query(3, ge=1, le=12), _: Principal = Depends(view)) -> dict:
    """Headline tiles with status and the series for the charts over the last ``years`` years."""
    try:
        return panel(request.app.state.settings.root, years)
    except FileNotFoundError as exc:
        raise api_error(404, "no_liquidity_data", str(exc)) from exc
