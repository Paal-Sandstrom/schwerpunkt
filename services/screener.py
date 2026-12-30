"""Hybrid stock screener (live Yahoo Finance EquityQuery + local index fallback) and autocomplete."""

from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any

import yfinance as yf

INDEX_DATA_PATH = Path(__file__).resolve().parent.parent / "static" / "index_data.json"

COUNTRY_TO_REGION: dict[str, str] = {
    "us": "us", "usa": "us", "united states": "us", "america": "us",
    "jp": "jp", "japan": "jp",
    "se": "se", "sweden": "se",
    "gb": "gb", "uk": "gb", "united kingdom": "gb", "britain": "gb",
    "de": "de", "germany": "de",
    "fr": "fr", "france": "fr",
    "ca": "ca", "canada": "ca",
    "cn": "cn", "china": "cn",
    "hk": "hk", "hong kong": "hk",
    "kr": "kr", "korea": "kr", "south korea": "kr",
    "tw": "tw", "taiwan": "tw",
    "in": "in", "india": "in",
    "au": "au", "australia": "au",
    "ch": "ch", "switzerland": "ch",
    "nl": "nl", "netherlands": "nl",
    "fi": "fi", "finland": "fi",
    "no": "no", "norway": "no",
    "dk": "dk", "denmark": "dk",
    "es": "es", "spain": "es",
    "it": "it", "italy": "it",
    "ie": "ie", "ireland": "ie",
    "sg": "sg", "singapore": "sg",
    "br": "br", "brazil": "br",
    "mx": "mx", "mexico": "mx",
    "be": "be", "belgium": "be",
    "at": "at", "austria": "at",
    "il": "il", "israel": "il",
    "pl": "pl", "poland": "pl",
}

REGION_TO_COUNTRY: dict[str, str] = {
    "us": "United States", "jp": "Japan", "se": "Sweden", "gb": "United Kingdom",
    "de": "Germany", "fr": "France", "ca": "Canada", "cn": "China",
    "hk": "Hong Kong", "kr": "South Korea", "tw": "Taiwan", "in": "India",
    "au": "Australia", "ch": "Switzerland", "nl": "Netherlands", "fi": "Finland",
    "no": "Norway", "dk": "Denmark", "es": "Spain", "it": "Italy",
    "ie": "Ireland", "sg": "Singapore", "br": "Brazil", "mx": "Mexico",
    "be": "Belgium", "at": "Austria", "il": "Israel", "pl": "Poland",
}

SECTOR_ALIASES: dict[str, str] = {
    "tech": "Technology", "technology": "Technology", "it": "Technology",
    "health": "Healthcare", "healthcare": "Healthcare", "pharma": "Healthcare", "biotech": "Healthcare",
    "finance": "Financial Services", "financial": "Financial Services", "financials": "Financial Services",
    "financial services": "Financial Services", "financialservices": "Financial Services", "banks": "Financial Services", "bank": "Financial Services",
    "cyclical": "Consumer Cyclical", "consumer cyclical": "Consumer Cyclical", "consumercyclical": "Consumer Cyclical",
    "discretionary": "Consumer Cyclical", "retail": "Consumer Cyclical",
    "defensive": "Consumer Defensive", "consumer defensive": "Consumer Defensive", "consumerdefensive": "Consumer Defensive",
    "staples": "Consumer Defensive", "consumer staples": "Consumer Defensive",
    "industrial": "Industrials", "industrials": "Industrials",
    "energy": "Energy", "oil": "Energy",
    "materials": "Basic Materials", "basic materials": "Basic Materials", "basicmaterials": "Basic Materials",
    "comms": "Communication Services", "communication": "Communication Services",
    "communication services": "Communication Services", "communicationservices": "Communication Services", "telecom": "Communication Services", "media": "Communication Services",
    "utilities": "Utilities", "utility": "Utilities",
    "realestate": "Real Estate", "real estate": "Real Estate", "reit": "Real Estate",
}

VALID_YF_SECTORS: set[str] = set(SECTOR_ALIASES.values())

CAP_TIERS: dict[str, dict[str, float]] = {
    "mega": {"min": 200e9},
    "large": {"min": 10e9},
    "mid": {"min": 2e9, "max": 10e9},
    "small": {"min": 300e6, "max": 2e9},
    "micro": {"max": 300e6},
}

# Canonical metric -> (local_json_key, result_key, yf_equity_query_field_or_None, local_is_decimal_pct)
NUMERIC_METRICS: dict[str, tuple[str, str, str | None, bool]] = {
    "marketCap": ("market_cap", "market_cap", "intradaymarketcap", False),
    "trailingPE": ("pe_ratio", "pe", "peratio.lasttwelvemonths", False),
    "forwardPE": ("forwardPE", "forward_pe", None, False),
    "priceToBook": ("priceToBook", "pb", "pricebookratio.quarterly", False),
    "priceToSalesTrailing12Months": ("priceToSalesTrailing12Months", "ps", "lastclosemarketcaptotalrevenue.lasttwelvemonths", False),
    "enterpriseToEbitda": ("enterpriseToEbitda", "ev_ebitda", "lastclosetevebitda.lasttwelvemonths", False),
    "profitMargins": ("profitMargins", "profit_margin", "netincomemargin.lasttwelvemonths", True),
    "operatingMargins": ("operatingMargins", "operating_margin", None, True),
    "returnOnEquity": ("returnOnEquity", "roe", "returnonequity.lasttwelvemonths", True),
    "returnOnAssets": ("returnOnAssets", "roa", "returnonassets.lasttwelvemonths", True),
    "debtToEquity": ("debtToEquity", "debt_to_equity", "totaldebtequity.lasttwelvemonths", False),
    "currentRatio": ("currentRatio", "current_ratio", "currentratio.lasttwelvemonths", False),
    "revenueGrowth": ("revenueGrowth", "revenue_growth", "totalrevenues1yrgrowth.lasttwelvemonths", True),
    "earningsGrowth": ("earningsGrowth", "earnings_growth", "netincome1yrgrowth.lasttwelvemonths", True),
    "dividendYield": ("dividendYield", "dividend_yield", "forward_dividend_yield", False),
    "dividendRate": ("dividendRate", "dividend_rate", "forward_dividend_per_share", False),
    "payoutRatio": ("payoutRatio", "payout_ratio", None, True),
}

METRIC_ALIASES: dict[str, str] = {
    "marketcap": "marketCap", "market_cap": "marketCap", "mcap": "marketCap", "cap": "marketCap",
    "pe": "trailingPE", "trailingpe": "trailingPE", "pe_ratio": "trailingPE", "p/e": "trailingPE",
    "fpe": "forwardPE", "forwardpe": "forwardPE", "forward_pe": "forwardPE", "fwdpe": "forwardPE",
    "pb": "priceToBook", "p/b": "priceToBook", "pricetobook": "priceToBook",
    "ps": "priceToSalesTrailing12Months", "p/s": "priceToSalesTrailing12Months", "pricetosales": "priceToSalesTrailing12Months",
    "pricetosalestrailing12months": "priceToSalesTrailing12Months",
    "ev_ebitda": "enterpriseToEbitda", "evebitda": "enterpriseToEbitda", "enterprisetoebitda": "enterpriseToEbitda",
    "margin": "profitMargins", "profitmargin": "profitMargins", "profit_margin": "profitMargins", "profitmargins": "profitMargins", "netmargin": "profitMargins",
    "opmargin": "operatingMargins", "operatingmargin": "operatingMargins", "operating_margin": "operatingMargins", "operatingmargins": "operatingMargins",
    "roe": "returnOnEquity", "returnonequity": "returnOnEquity",
    "roa": "returnOnAssets", "returnonassets": "returnOnAssets",
    "dte": "debtToEquity", "debt": "debtToEquity", "debt_to_equity": "debtToEquity", "debttoequity": "debtToEquity", "de": "debtToEquity",
    "cr": "currentRatio", "currentratio": "currentRatio", "current_ratio": "currentRatio",
    "revgrowth": "revenueGrowth", "revenuegrowth": "revenueGrowth", "revenue_growth": "revenueGrowth", "growth": "revenueGrowth",
    "epsgrowth": "earningsGrowth", "earningsgrowth": "earningsGrowth", "earnings_growth": "earningsGrowth",
    "yield": "dividendYield", "div": "dividendYield", "divyield": "dividendYield", "dividendyield": "dividendYield", "dividend_yield": "dividendYield",
    "divrate": "dividendRate", "dividendrate": "dividendRate", "dividend_rate": "dividendRate",
    "payout": "payoutRatio", "payoutratio": "payoutRatio", "payout_ratio": "payoutRatio",
}

COMMANDS_CATALOG: list[dict[str, str]] = [
    {"type": "command", "cmd": "market", "label": "Market Overview", "subtitle": "Indices, movers & macro calendar"},
    {"type": "command", "cmd": "screen", "label": "Stock Screener", "subtitle": "Wizard or one-liner (screen japan pe<15)"},
    {"type": "command", "cmd": "compare", "label": "Compare Tickers", "subtitle": "Side-by-side metrics matrix"},
    {"type": "index", "cmd": "sp500", "label": "S&P 500", "subtitle": "US large-cap constituents & weights"},
    {"type": "index", "cmd": "nasdaq", "label": "Nasdaq 100", "subtitle": "Tech-weighted US constituents"},
    {"type": "index", "cmd": "dow", "label": "Dow Jones 30", "subtitle": "Blue-chip industrial constituents"},
    {"type": "index", "cmd": "nikkei", "label": "Nikkei 225", "subtitle": "Japanese benchmark constituents"},
    {"type": "index", "cmd": "omx", "label": "OMX Stockholm 30", "subtitle": "Nordic benchmark constituents"},
    {"type": "index", "cmd": "indices", "label": "Global Indices", "subtitle": "Browse index constituents"},
    {"type": "command", "cmd": "overview", "label": "Ticker Overview", "subtitle": "Price chart & valuation ratios"},
    {"type": "command", "cmd": "financials", "label": "Financial Statements", "subtitle": "Income, balance sheet & cash flow"},
    {"type": "command", "cmd": "income", "label": "Income Statement", "subtitle": "3Y annual USD income statement"},
    {"type": "command", "cmd": "balance", "label": "Balance Sheet", "subtitle": "3Y annual USD balance sheet"},
    {"type": "command", "cmd": "cashflow", "label": "Cash Flow", "subtitle": "3Y annual USD cash flow statement"},
    {"type": "command", "cmd": "metrics", "label": "Historical Metrics", "subtitle": "Quarterly revenue, earnings & FCF charts"},
    {"type": "command", "cmd": "ratios", "label": "Valuation Ratios", "subtitle": "P/E, P/B, margins & ROE"},
    {"type": "command", "cmd": "dcf", "label": "DCF Valuation", "subtitle": "5-year discounted cash flow model"},
    {"type": "command", "cmd": "dcf edit", "label": "DCF Wizard", "subtitle": "Interactive DCF assumptions editor"},
    {"type": "command", "cmd": "price ", "label": "Quick Price", "subtitle": "price <ticker> live quote in terminal"},
    {"type": "command", "cmd": "pe ", "label": "Quick P/E", "subtitle": "pe <ticker> valuation in terminal"},
    {"type": "command", "cmd": "chart ", "label": "Price Chart", "subtitle": "chart <ticker> 5y (1mo..max)"},
    {"type": "command", "cmd": "export", "label": "Export CSV", "subtitle": "Download active table as CSV"},
    {"type": "command", "cmd": "theme dark", "label": "Obsidian Dark", "subtitle": "Switch to dark terminal theme"},
    {"type": "command", "cmd": "theme light", "label": "Editorial Paper", "subtitle": "Switch to light terminal theme"},
    {"type": "command", "cmd": "help", "label": "Command Guide", "subtitle": "All commands & keyboard shortcuts"},
    {"type": "command", "cmd": "clear", "label": "Clear Log", "subtitle": "Clear terminal log history"},
]


def _clean_num(val: Any, decimals: int = 2) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, decimals) if decimals is not None else f


def _norm_sector(sector: str | None) -> str | None:
    if not sector:
        return None
    s = str(sector).strip().lower()
    return SECTOR_ALIASES.get(s, sector.strip())


def _norm_region(country: str | None) -> str | None:
    if not country:
        return None
    return COUNTRY_TO_REGION.get(str(country).strip().lower())


@lru_cache(maxsize=1)
def load_index_data() -> dict[str, Any]:
    if not INDEX_DATA_PATH.exists():
        return {}
    with INDEX_DATA_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


@lru_cache(maxsize=1)
def _stock_catalog() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    data = load_index_data()
    by_symbol: dict[str, dict[str, Any]] = {}
    for idx_data in data.values():
        for row in idx_data.get("constituents", []):
            sym = str(row.get("symbol", "")).upper().strip()
            if not sym:
                continue
            existing = by_symbol.get(sym)
            # Keep whichever entry has more populated metrics
            if existing is None or sum(v is not None for v in row.values()) > sum(v is not None for v in existing.values()):
                by_symbol[sym] = row
    stocks = sorted(by_symbol.values(), key=lambda s: float(s.get("market_cap") or 0), reverse=True)
    return stocks, by_symbol


def resolve_symbol(query: str) -> str | None:
    """Resolve a ticker or company name to an uppercase ticker symbol via index_data.json."""
    q = query.strip()
    if not q:
        return None
    q_up = q.upper()
    q_lo = q.lower()
    stocks, by_symbol = _stock_catalog()
    if q_up in by_symbol:
        return q_up

    # Exact or prefix match on company name (strip common suffixes like Inc., Corp., Common Stock)
    prefix_hit = None
    substr_hit = None
    for s in stocks:
        name_lo = str(s.get("name", "")).lower()
        if not name_lo:
            continue
        if name_lo == q_lo or name_lo.startswith(q_lo + " ") or name_lo.startswith(q_lo + ",") or name_lo.startswith(q_lo + "."):
            return str(s["symbol"]).upper()
        if prefix_hit is None and name_lo.startswith(q_lo):
            prefix_hit = str(s["symbol"]).upper()
        elif substr_hit is None and len(q_lo) >= 3 and q_lo in name_lo:
            substr_hit = str(s["symbol"]).upper()
    return prefix_hit or substr_hit


def autocomplete(query: str, limit: int = 10) -> list[dict[str, str]]:
    """Return ranked command, index, and ticker suggestions for the bottom dock popover."""
    limit = max(1, min(int(limit or 10), 25))
    q = (query or "").strip()
    q_lo = q.lower()
    stocks, _ = _stock_catalog()

    if not q_lo:
        starters = COMMANDS_CATALOG[:7]
        top_tickers = [
            {
                "type": "ticker",
                "cmd": s["symbol"],
                "label": s.get("name", s["symbol"]),
                "subtitle": " · ".join(p for p in (s.get("sector"), s.get("country")) if p),
            }
            for s in stocks[: max(0, limit - len(starters))]
        ]
        return (starters + top_tickers)[:limit]

    scored: list[tuple[int, float, dict[str, str]]] = []
    seen: set[str] = set()

    for item in COMMANDS_CATALOG:
        cmd_lo = item["cmd"].strip().lower()
        sub_lo = item["subtitle"].lower()
        if cmd_lo == q_lo:
            rank = 0
        elif cmd_lo.startswith(q_lo):
            rank = 1
        elif q_lo in cmd_lo or q_lo in sub_lo:
            rank = 4
        else:
            continue
        key = item["cmd"]
        if key not in seen:
            seen.add(key)
            scored.append((rank, 0.0, item))

    for s in stocks:
        sym = str(s.get("symbol", "")).upper()
        sym_lo = sym.lower()
        name = str(s.get("name", ""))
        name_lo = name.lower()
        mcap = float(s.get("market_cap") or 0)
        if sym_lo == q_lo:
            rank, score = 2, -(mcap * 20.0 + 1.0)
        elif sym_lo.startswith(q_lo):
            rank, score = 2, -mcap
        elif name_lo.startswith(q_lo) or f" {q_lo}" in name_lo:
            rank, score = 3, -mcap
        elif len(q_lo) >= 2 and (q_lo in sym_lo or q_lo in name_lo):
            rank, score = 5, -mcap
        else:
            continue
        if sym in seen:
            continue
        seen.add(sym)
        parts = [p for p in (s.get("sector"), s.get("country")) if p]
        scored.append((rank, score, {"type": "ticker", "cmd": sym, "label": name or sym, "subtitle": " · ".join(parts)}))

    scored.sort(key=lambda x: (x[0], x[1]))
    return [entry for _, _, entry in scored[:limit]]


def _parse_bound(raw: Any) -> dict[str, float]:
    """Normalize a numeric filter spec into {'min'?, 'max'?, 'gt'?, 'lt'?, 'gte'?, 'lte'?}."""
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return {"gte": float(raw)}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, float] = {}
    if "op" in raw and "value" in raw:
        op_map = {"<": "lt", "<=": "lte", ">": "gt", ">=": "gte", "=": "eq"}
        op = op_map.get(str(raw["op"]).strip())
        val = _clean_num(raw["value"], decimals=None)
        if op and val is not None:
            out[op] = val
        return out
    for k, target in (("min", "gte"), ("max", "lte"), ("gt", "gt"), ("lt", "lt"), ("gte", "gte"), ("lte", "lte")):
        if raw.get(k) is not None:
            val = _clean_num(raw[k], decimals=None)
            if val is not None:
                out[target] = val
    return out


def _normalize_filters(raw_filters: dict[str, Any] | None) -> dict[str, Any]:
    """Canonicalize arbitrary user/UI screener filter dicts into a clean internal structure."""
    if not raw_filters or not isinstance(raw_filters, dict):
        return {}
    norm: dict[str, Any] = {}
    numeric: dict[str, dict[str, float]] = {}

    for raw_k, raw_v in raw_filters.items():
        if raw_v is None or raw_v == "":
            continue
        k_str = str(raw_k).strip()
        k_lo = k_str.lower()

        if k_lo in ("country", "region"):
            norm["country"] = str(raw_v).strip()
        elif k_lo == "sector":
            norm["sector"] = _norm_sector(str(raw_v))
        elif k_lo == "industry":
            norm["industry"] = str(raw_v).strip()
        elif k_lo == "exchange":
            norm["exchange"] = str(raw_v).strip().upper()
        elif k_lo == "limit":
            norm["limit"] = max(1, min(int(raw_v), 250))
        elif k_lo == "sort":
            norm["sort"] = str(raw_v).strip()
        elif k_lo == "sort_asc":
            norm["sort_asc"] = bool(raw_v)
        elif k_lo == "cap" and isinstance(raw_v, str) and raw_v.strip().lower() in CAP_TIERS:
            tier = raw_v.strip().lower()
            norm["cap"] = tier
            numeric.setdefault("marketCap", {}).update(_parse_bound(CAP_TIERS[tier]))
        else:
            # Support flat suffix keys like pe_max, roe_min, trailingPE_max
            suffix = None
            base_k = k_lo
            for sfx, bound_k in (("_min", "gte"), ("_max", "lte"), ("_gt", "gt"), ("_lt", "lt")):
                if k_lo.endswith(sfx):
                    base_k = k_lo[: -len(sfx)]
                    suffix = bound_k
                    break
            canonical = METRIC_ALIASES.get(base_k) or (k_str if k_str in NUMERIC_METRICS else None)
            if not canonical:
                continue
            if suffix:
                val = _clean_num(raw_v, decimals=None)
                if val is not None:
                    numeric.setdefault(canonical, {})[suffix] = val
            else:
                bounds = _parse_bound(raw_v)
                if bounds:
                    numeric.setdefault(canonical, {}).update(bounds)

    if numeric:
        norm["metrics"] = numeric
    return norm


def _local_metric_value(row: dict[str, Any], canonical: str) -> float | None:
    local_key, _, _, is_dec_pct = NUMERIC_METRICS[canonical]
    raw = row.get(local_key)
    val = _clean_num(raw, decimals=None)
    if val is None:
        return None
    # Convert decimal percentages in index_data.json (e.g. 0.27) to percentage points (27.0)
    return val * 100.0 if is_dec_pct else val


def _format_local_row(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "symbol": str(row.get("symbol", "")).upper(),
        "name": row.get("name") or row.get("symbol"),
        "price": _clean_num(row.get("price")),
        "change_pct": _clean_num(row.get("change_pct")),
        "market_cap": _clean_num(row.get("market_cap"), decimals=0),
        "sector": _norm_sector(row.get("sector")),
        "industry": row.get("industry"),
        "country": row.get("country"),
        "exchange": row.get("exchange"),
    }
    for canonical, (_, res_key, _, _) in NUMERIC_METRICS.items():
        if res_key == "market_cap":
            continue
        val = _local_metric_value(row, canonical)
        out[res_key] = _clean_num(val)
    return out


def _get_fx_rate(currency: str | None) -> float:
    if not currency or currency.upper() == "USD":
        return 1.0
    try:
        from services.market_data import get_usd_conversion_rate
        rate = get_usd_conversion_rate(currency)
        return float(rate) if rate and rate > 0 else 1.0
    except Exception:
        return 1.0


def _format_live_quote(quote: dict[str, Any], by_symbol: dict[str, dict[str, Any]], norm: dict[str, Any]) -> dict[str, Any]:
    sym = str(quote.get("symbol", "")).upper()
    local = by_symbol.get(sym)
    local_fmt = _format_local_row(local) if local else {}

    currency = quote.get("currency") or quote.get("financialCurrency") or "USD"
    fx = _get_fx_rate(currency)
    raw_price = _clean_num(quote.get("regularMarketPrice"), decimals=None)
    price_usd = _clean_num(raw_price * fx) if raw_price is not None else None
    raw_mcap = _clean_num(quote.get("marketCap"), decimals=None)
    mcap_usd = _clean_num(raw_mcap * fx, decimals=0) if raw_mcap is not None else local_fmt.get("market_cap")
    raw_div_rate = _clean_num(quote.get("dividendRate"), decimals=None)
    if raw_div_rate is None and local_fmt.get("dividend_rate") is not None:
        raw_div_rate = local_fmt["dividend_rate"]
    div_rate_usd = _clean_num(raw_div_rate * fx) if raw_div_rate is not None else None

    market_code = str(quote.get("market", "")).split("_")[0].lower()
    inferred_country = REGION_TO_COUNTRY.get(market_code) or (
        REGION_TO_COUNTRY.get(_norm_region(norm.get("country")) or "") if norm.get("country") else None
    )

    div_yield = _clean_num(quote.get("dividendYield"))
    if div_yield is None and quote.get("trailingAnnualDividendYield") is not None:
        raw_dy = _clean_num(quote.get("trailingAnnualDividendYield"), decimals=None)
        if raw_dy is not None:
            div_yield = _clean_num(raw_dy * 100.0 if raw_dy < 1 else raw_dy)

    return {
        "symbol": sym,
        "name": quote.get("longName") or quote.get("shortName") or local_fmt.get("name") or sym,
        "price": price_usd,
        "change_pct": _clean_num(quote.get("regularMarketChangePercent")),
        "market_cap": mcap_usd,
        "sector": local_fmt.get("sector") or norm.get("sector"),
        "industry": local_fmt.get("industry"),
        "country": local_fmt.get("country") or inferred_country,
        "exchange": quote.get("exchange") or local_fmt.get("exchange"),
        "pe": _clean_num(quote.get("trailingPE")) if quote.get("trailingPE") is not None else local_fmt.get("pe"),
        "forward_pe": _clean_num(quote.get("forwardPE")) if quote.get("forwardPE") is not None else local_fmt.get("forward_pe"),
        "pb": _clean_num(quote.get("priceToBook")) if quote.get("priceToBook") is not None else local_fmt.get("pb"),
        "ps": local_fmt.get("ps"),
        "ev_ebitda": local_fmt.get("ev_ebitda"),
        "profit_margin": local_fmt.get("profit_margin"),
        "operating_margin": local_fmt.get("operating_margin"),
        "roe": local_fmt.get("roe"),
        "roa": local_fmt.get("roa"),
        "debt_to_equity": local_fmt.get("debt_to_equity"),
        "current_ratio": local_fmt.get("current_ratio"),
        "revenue_growth": local_fmt.get("revenue_growth"),
        "earnings_growth": local_fmt.get("earnings_growth"),
        "dividend_yield": div_yield if div_yield is not None else local_fmt.get("dividend_yield"),
        "dividend_rate": div_rate_usd,
        "payout_ratio": local_fmt.get("payout_ratio"),
    }


def _build_equity_query(norm: dict[str, Any]) -> yf.EquityQuery | None:
    """Build a yf.EquityQuery if every requested filter is natively supported; else return None."""
    if norm.get("industry"):
        return None  # EquityQuery has no industry field -> fall back to local index data

    operands: list[yf.EquityQuery] = []

    if norm.get("country"):
        region = _norm_region(norm["country"])
        if not region:
            return None
        operands.append(yf.EquityQuery("eq", ["region", region]))

    if norm.get("sector"):
        sec = norm["sector"]
        if sec not in VALID_YF_SECTORS:
            return None
        operands.append(yf.EquityQuery("eq", ["sector", sec]))

    if norm.get("exchange"):
        operands.append(yf.EquityQuery("eq", ["exchange", norm["exchange"]]))

    for canonical, bounds in norm.get("metrics", {}).items():
        yf_field = NUMERIC_METRICS[canonical][2]
        if not yf_field:
            return None  # Unsupported by EquityQuery -> trigger graceful local fallback
        for op, val in bounds.items():
            if op == "eq":
                operands.append(yf.EquityQuery("btwn", [yf_field, val * 0.99, val * 1.01]))
            else:
                operands.append(yf.EquityQuery(op, [yf_field, val]))

    if not operands:
        operands.append(yf.EquityQuery("gt", ["intradaymarketcap", 1_000_000_000]))

    return operands[0] if len(operands) == 1 else yf.EquityQuery("and", operands)


def _satisfies_bounds(val: float, bounds: dict[str, float]) -> bool:
    for op, target in bounds.items():
        if op == "gt" and not (val > target):
            return False
        if op == "gte" and not (val >= target):
            return False
        if op == "lt" and not (val < target):
            return False
        if op == "lte" and not (val <= target):
            return False
        if op == "eq" and abs(val - target) > 1e-6:
            return False
    return True


def _matches_live_row(row: dict[str, Any], norm: dict[str, Any]) -> bool:
    """Enforce requested numeric bounds on any non-null displayed value (handles Yahoo TTM vs trailing mismatch)."""
    for canonical, bounds in norm.get("metrics", {}).items():
        res_key = NUMERIC_METRICS[canonical][1]
        val = row.get(res_key)
        if val is not None and not _satisfies_bounds(float(val), bounds):
            return False
    return True


def _matches_local(row: dict[str, Any], norm: dict[str, Any]) -> bool:
    if norm.get("country"):
        want = norm["country"].lower()
        want_region = _norm_region(want)
        want_full = REGION_TO_COUNTRY.get(want_region, want).lower() if want_region else want
        have = str(row.get("country") or "").lower()
        if have != want_full and want not in have:
            return False

    if norm.get("sector"):
        if _norm_sector(row.get("sector")) != norm["sector"]:
            return False

    if norm.get("industry"):
        if norm["industry"].lower() not in str(row.get("industry") or "").lower():
            return False

    if norm.get("exchange"):
        if str(row.get("exchange") or "").upper() != norm["exchange"]:
            return False

    for canonical, bounds in norm.get("metrics", {}).items():
        val = _local_metric_value(row, canonical)
        if val is None or not _satisfies_bounds(val, bounds):
            return False
    return True


def _run_local_screener(norm: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    stocks, _ = _stock_catalog()
    matched = [_format_local_row(s) for s in stocks if _matches_local(s, norm)]
    sort_key = norm.get("sort") or "market_cap"
    reverse = not norm.get("sort_asc", False)
    matched.sort(key=lambda r: (r.get(sort_key) is None, -(r.get(sort_key) or 0) if reverse else (r.get(sort_key) or 0)))
    return matched[:limit]


def run_screener(filters: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run hybrid equity screener: live Yahoo EquityQuery first, local index_data.json fallback."""
    norm = _normalize_filters(filters)
    limit = norm.get("limit", 50)
    _, by_symbol = _stock_catalog()

    cache_key = f"screener:{json.dumps(norm, sort_keys=True)}"
    try:
        from services.cache import cache
        cached = cache.get(cache_key)
        if cached is not None:
            return cached
    except Exception:
        cache = None

    query = None
    try:
        query = _build_equity_query(norm)
    except Exception:
        query = None

    if query is not None:
        try:
            fetch_size = min(limit * 2, 250) if norm.get("metrics") else limit
            res = yf.screen(query, size=fetch_size, sortField="intradaymarketcap", sortAsc=False)
            quotes = res.get("quotes") or []
            formatted = [_format_live_quote(q, by_symbol, norm) for q in quotes]
            results = [r for r in formatted if _matches_live_row(r, norm)][:limit]
            if results or not quotes:
                payload = {
                    "source": "live",
                    "count": len(results),
                    "total": int(res.get("total") or len(results)),
                    "filters": filters or {},
                    "results": results,
                }
                if cache is not None:
                    cache.set(cache_key, payload, ttl=180)
                return payload
        except Exception:
            pass

    results = _run_local_screener(norm, limit)
    payload = {
        "source": "local",
        "count": len(results),
        "total": len(results),
        "filters": filters or {},
        "results": results,
    }
    return payload
