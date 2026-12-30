"""JSON API blueprint for Schwerpunkt v2."""

from __future__ import annotations

import math
from typing import Any

from flask import Blueprint, jsonify, request

from services.command_parser import parse_and_execute
from services.financials import compute_dcf, get_chart_data, get_compare_data, get_ticker_dossier
from services.market_data import get_index_constituents, get_market_overview
from services.screener import autocomplete, run_screener

api_bp = Blueprint("api", __name__, url_prefix="/api")


def _sanitize(obj: Any) -> Any:
    """Recursively replace NaN/Inf floats with None so Flask emits valid JSON."""
    if isinstance(obj, float):
        return None if (math.isnan(obj) or math.isinf(obj)) else obj
    if isinstance(obj, dict):
        return {k: _sanitize(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize(v) for v in obj]
    return obj


def _json_ok(payload: Any, status: int = 200):
    return jsonify(_sanitize(payload)), status


def _json_err(message: str, status: int = 400):
    return jsonify({"ok": False, "error": message}), status


@api_bp.post("/command")
def api_command():
    body = request.get_json(silent=True) or {}
    cmd = body.get("command", "")
    ctx = body.get("context") if isinstance(body.get("context"), dict) else {}
    return _json_ok(parse_and_execute(str(cmd), ctx))


@api_bp.get("/autocomplete")
def api_autocomplete():
    q = request.args.get("q", "")
    limit = request.args.get("limit", default=10, type=int)
    items = autocomplete(q, limit=limit)
    return _json_ok({"query": q, "results": items, "suggestions": items})


@api_bp.get("/market")
def api_market():
    try:
        return _json_ok(get_market_overview())
    except Exception as exc:
        return _json_err(f"Failed to load market overview: {exc}", 500)


@api_bp.get("/ticker/<symbol>")
def api_ticker(symbol: str):
    period = request.args.get("period", "1y")
    try:
        data = get_ticker_dossier(symbol.upper(), period=period)
        if not data or data.get("error"):
            return _json_err((data or {}).get("error") or f"Ticker '{symbol}' not found.", 404)
        return _json_ok(data)
    except ValueError as exc:
        return _json_err(str(exc), 404)
    except Exception as exc:
        return _json_err(f"Failed to load ticker '{symbol}': {exc}", 500)


@api_bp.get("/ticker/<symbol>/chart")
def api_ticker_chart(symbol: str):
    period = request.args.get("period", "1y")
    try:
        bars = get_chart_data(symbol.upper(), period=period)
        return _json_ok({"symbol": symbol.upper(), "period": period, "chart_data": bars})
    except Exception as exc:
        return _json_err(f"Failed to load chart for '{symbol}': {exc}", 500)


@api_bp.post("/ticker/<symbol>/dcf")
def api_ticker_dcf(symbol: str):
    body = request.get_json(silent=True) or {}
    try:
        res = compute_dcf(
            symbol.upper(),
            fcf_base=body.get("fcf_base"),
            growth_rate=body.get("growth_rate"),
            discount_rate=body.get("discount_rate"),
            terminal_growth_rate=body.get("terminal_growth_rate"),
        )
        return _json_ok(res)
    except ValueError as exc:
        return _json_err(str(exc), 400)
    except Exception as exc:
        return _json_err(f"DCF calculation failed for '{symbol}': {exc}", 500)


@api_bp.get("/indices/<index_id>")
def api_indices(index_id: str):
    try:
        data = get_index_constituents(index_id.lower())
        if not data or data.get("error"):
            return _json_err(data.get("error", f"Unknown index '{index_id}'."), 404)
        return _json_ok(data)
    except KeyError:
        return _json_err(f"Unknown index '{index_id}'.", 404)
    except Exception as exc:
        return _json_err(f"Failed to load index '{index_id}': {exc}", 500)


@api_bp.post("/screener")
def api_screener():
    body = request.get_json(silent=True) or {}
    filters = body.get("filters") if isinstance(body.get("filters"), dict) else body
    try:
        return _json_ok(run_screener(filters))
    except Exception as exc:
        return _json_err(f"Screener failed: {exc}", 500)


@api_bp.post("/compare")
def api_compare():
    body = request.get_json(silent=True) or {}
    tickers = body.get("tickers") or []
    if not isinstance(tickers, list) or not tickers:
        return _json_err("Provide a non-empty 'tickers' list.", 400)
    cleaned = [str(t).strip().upper() for t in tickers if str(t).strip()]
    if not cleaned:
        return _json_err("Provide at least one valid ticker.", 400)
    try:
        return _json_ok(get_compare_data(cleaned))
    except Exception as exc:
        return _json_err(f"Compare failed: {exc}", 500)
