"""Context-aware natural command parser for Schwerpunkt terminal."""

from __future__ import annotations

import re
import shlex
from typing import Any

from services.screener import (
    CAP_TIERS,
    COUNTRY_TO_REGION,
    METRIC_ALIASES,
    SECTOR_ALIASES,
    resolve_symbol,
    run_screener,
)

INDEX_ALIASES: dict[str, str] = {
    "sp500": "sp500", "s&p500": "sp500", "s&p": "sp500", "spy": "sp500",
    "nasdaq": "nasdaq100", "nasdaq100": "nasdaq100", "ndx": "nasdaq100", "qqq": "nasdaq100",
    "dow": "dow30", "dow30": "dow30", "djia": "dow30",
    "nikkei": "nikkei225", "nikkei225": "nikkei225", "n225": "nikkei225",
    "omx": "omxs30", "omxs30": "omxs30", "omx30": "omxs30",
    "russell": "russell3000", "russell3000": "russell3000",
}

PERIOD_ALIASES: dict[str, str] = {
    "1m": "1mo", "1mo": "1mo",
    "3m": "3mo", "3mo": "3mo",
    "6m": "6mo", "6mo": "6mo",
    "ytd": "ytd",
    "1y": "1y", "1yr": "1y",
    "5y": "5y", "5yr": "5y",
    "max": "max", "all": "max",
}

SUBTAB_ALIASES: dict[str, tuple[str, dict[str, str]]] = {
    "overview": ("overview", {}),
    "financials": ("financials", {"statement": "income"}),
    "fin": ("financials", {"statement": "income"}),
    "income": ("financials", {"statement": "income"}),
    "is": ("financials", {"statement": "income"}),
    "balance": ("financials", {"statement": "balance"}),
    "bs": ("financials", {"statement": "balance"}),
    "cashflow": ("financials", {"statement": "cashflow"}),
    "cf": ("financials", {"statement": "cashflow"}),
    "metrics": ("metrics", {}),
    "history": ("metrics", {}),
    "historical": ("metrics", {}),
    "ratios": ("overview", {"section": "ratios"}),
    "valuation": ("overview", {"section": "ratios"}),
    "stats": ("overview", {"section": "ratios"}),
    "dcf": ("dcf", {}),
}

FINANCIAL_QUERY_KEYWORDS = {
    "revenue", "sales", "net", "income", "ebitda", "ebit", "fcf", "cash", "debt",
    "eps", "capex", "assets", "liabilities", "equity", "gross", "operating",
    "profit", "margin", "dividend", "ocf", "cfo", "free", "rd", "r&d", "shares",
}

TICKER_RE = re.compile(r"^[A-Za-z0-9]{1,6}([.\-][A-Za-z0-9]{1,4})?$")
NUM_SUFFIX = {"k": 1e3, "m": 1e6, "b": 1e9, "t": 1e12}
SCREEN_CMP_RE = re.compile(r"^([a-zA-Z_/]+)\s*(<=|>=|<|>|=|:)\s*([0-9]+(?:\.[0-9]+)?)([kmbtKMBT%]?)$")
SCREEN_KV_RE = re.compile(r"^([a-zA-Z_]+):(.+)$")


def _parse_number(num_str: str, suffix: str = "") -> float | None:
    try:
        val = float(num_str)
    except ValueError:
        return None
    sfx = suffix.lower()
    if sfx in NUM_SUFFIX:
        val *= NUM_SUFFIX[sfx]
    return val


def _extract_symbol(token: str) -> str | None:
    resolved = resolve_symbol(token)
    if resolved:
        return resolved
    tok = token.strip().upper()
    if TICKER_RE.match(tok) and tok.lower() not in INDEX_ALIASES and tok.lower() not in SUBTAB_ALIASES and tok.lower() not in PERIOD_ALIASES:
        return tok
    return None


def _parse_screener_args(arg_str: str) -> dict[str, Any]:
    """Parse natural one-line screener tokens: `japan pe<15 yield>3 sector:tech cap:large`."""
    # Rejoin spaced operators like `pe < 15` -> `pe<15` while preserving quoted values
    compact = re.sub(r"\s*(<=|>=|<|>)\s*", r"\1", arg_str.strip())
    try:
        tokens = shlex.split(compact)
    except ValueError:
        tokens = compact.split()
    filters: dict[str, Any] = {}

    i = 0
    while i < len(tokens):
        tok = tokens[i]
        lo = tok.lower()

        # Check two-word countries/sectors (e.g. "united states", "real estate", "financial services")
        if i + 1 < len(tokens):
            pair = f"{lo} {tokens[i + 1].lower()}"
            if pair in COUNTRY_TO_REGION:
                filters["country"] = pair
                i += 2
                continue
            if pair in SECTOR_ALIASES:
                filters["sector"] = SECTOR_ALIASES[pair]
                i += 2
                continue

        m_cmp = SCREEN_CMP_RE.match(tok)
        if m_cmp:
            raw_field, op, num_str, sfx = m_cmp.groups()
            canonical = METRIC_ALIASES.get(raw_field.lower())
            val = _parse_number(num_str, sfx)
            if canonical and val is not None:
                op_key = {"<": "lt", "<=": "lte", ">": "gt", ">=": "gte", "=": "eq", ":": "gte"}[op]
                filters.setdefault(canonical, {})[op_key] = val
                i += 1
                continue

        m_kv = SCREEN_KV_RE.match(tok)
        if m_kv:
            k, v = m_kv.group(1).lower(), m_kv.group(2).strip()
            if k in ("country", "region"):
                filters["country"] = v
            elif k == "sector":
                filters["sector"] = SECTOR_ALIASES.get(v.lower(), v)
            elif k == "industry":
                filters["industry"] = v
            elif k == "exchange":
                filters["exchange"] = v.upper()
            elif k == "cap" and v.lower() in CAP_TIERS:
                filters["cap"] = v.lower()
            elif k == "limit" and v.isdigit():
                filters["limit"] = int(v)
            i += 1
            continue

        if lo in COUNTRY_TO_REGION:
            filters["country"] = lo
        elif lo in SECTOR_ALIASES:
            filters["sector"] = SECTOR_ALIASES[lo]
        elif lo in CAP_TIERS:
            filters["cap"] = lo
        i += 1

    return filters


def _parse_dcf_overrides(tokens: list[str]) -> dict[str, float]:
    """Parse pairs like `growth 12 wacc 9 terminal 2.5 fcf 95000` or `growth=12`."""
    key_map = {
        "fcf": "fcf_base", "base": "fcf_base", "fcf_base": "fcf_base",
        "growth": "growth_rate", "g": "growth_rate", "growth_rate": "growth_rate",
        "wacc": "discount_rate", "discount": "discount_rate", "r": "discount_rate", "discount_rate": "discount_rate",
        "terminal": "terminal_growth_rate", "tg": "terminal_growth_rate", "terminal_growth": "terminal_growth_rate",
    }
    overrides: dict[str, float] = {}
    i = 0
    while i < len(tokens):
        tok = tokens[i].lower()
        if "=" in tok or ":" in tok:
            k, v = re.split(r"[=:]", tok, maxsplit=1)
            mapped = key_map.get(k)
            val = _parse_number(v.rstrip("%"))
            if mapped and val is not None:
                overrides[mapped] = val
            i += 1
            continue
        mapped = key_map.get(tok)
        if mapped and i + 1 < len(tokens):
            raw_v = tokens[i + 1].rstrip("%")
            m = re.match(r"^([0-9]+(?:\.[0-9]+)?)([kmbtKMBT]?)$", raw_v)
            if m:
                val = _parse_number(m.group(1), m.group(2))
                if val is not None:
                    overrides[mapped] = val
                    i += 2
                    continue
        i += 1
    return overrides


def _format_quick_quote(quote: dict[str, Any], mode: str) -> str:
    sym = quote.get("symbol", "")
    name = quote.get("name") or sym
    if mode == "pe":
        pe_s = quote.get("pe_formatted") or (f"{quote['pe']:.2f}x" if isinstance(quote.get("pe"), (int, float)) else "N/A")
        return f"{sym} ({name}) — Trailing P/E: {pe_s}"
    price_s = quote.get("price_formatted") or (f"${quote['price']:,.2f}" if isinstance(quote.get("price"), (int, float)) else "N/A")
    chg_s = f" ({quote['change_pct_formatted']})" if quote.get("change_pct_formatted") else (
        f" ({quote['change_pct']:+.2f}%)" if isinstance(quote.get("change_pct"), (int, float)) else ""
    )
    mcap = quote.get("market_cap_formatted") or ""
    extra = f" | Mkt Cap: {mcap}" if mcap and mcap != "N/A" else ""
    return f"{sym} ({name}) — {price_s}{chg_s}{extra}"


def parse_and_execute(command: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
    """Parse a natural terminal command using active workspace context and return an action payload."""
    ctx = context or {}
    active_symbol = str(ctx.get("activeSymbol") or "").upper().strip() or None
    raw = (command or "").strip()
    if not raw:
        return {"ok": False, "action": "error", "message": "Enter a command or ticker (type 'help' for examples)."}

    # Normalize multi-word aliases for statements
    norm_raw = re.sub(r"\bbalance\s+sheet\b", "balance", raw, flags=re.I)
    norm_raw = re.sub(r"\bincome\s+statement\b", "income", norm_raw, flags=re.I)
    norm_raw = re.sub(r"\bcash\s+flow(\s+statement)?\b", "cashflow", norm_raw, flags=re.I)

    tokens = norm_raw.split()
    head = tokens[0].lower()
    rest = tokens[1:]

    # 1. Client-side utility commands
    if head in ("clear", "cls"):
        return {"ok": True, "action": "clear"}

    if head in ("help", "?", "commands"):
        return {"ok": True, "action": "view", "view": "help", "params": {}}

    if head in ("export", "csv"):
        return {"ok": True, "action": "export_csv"}

    if head == "theme":
        target = rest[0].lower() if rest and rest[0].lower() in ("dark", "light") else "toggle"
        return {"ok": True, "action": "theme", "params": {"theme": target}}
    if head in ("dark", "light") and not rest:
        return {"ok": True, "action": "theme", "params": {"theme": head}}

    # 2. Home / Market & Indices
    if head in ("market", "home") and not rest:
        return {"ok": True, "action": "view", "view": "market", "params": {}}

    if head == "indices":
        idx = INDEX_ALIASES.get(rest[0].lower(), "sp500") if rest else "sp500"
        return {"ok": True, "action": "view", "view": "indices", "params": {"index": idx}}

    if head in INDEX_ALIASES and not rest:
        return {"ok": True, "action": "view", "view": "indices", "params": {"index": INDEX_ALIASES[head]}}

    # 3. Screener (wizard vs one-liner)
    if head in ("screen", "screener"):
        if not rest:
            return {"ok": True, "action": "wizard", "wizard": "screen", "params": {}}
        filters = _parse_screener_args(" ".join(rest))
        result = run_screener(filters)
        return {
            "ok": True,
            "action": "view",
            "view": "screener",
            "params": {"filters": filters},
            "data": result,
            "message": f"Screener matched {result['count']} stocks ({result['source']}).",
        }

    # 4. Compare (wizard, add/remove, or direct list)
    if head in ("compare", "cmp"):
        if not rest:
            return {"ok": True, "action": "wizard", "wizard": "compare", "params": {}}
        existing = [str(t).upper() for t in (ctx.get("compareTickers") or [])]
        sub = rest[0].lower()
        if sub in ("add", "remove", "rm") and len(rest) >= 2:
            targets = [s for tok in rest[1:] if (s := _extract_symbol(tok.strip(","))) is not None]
            if sub == "add":
                tickers = list(dict.fromkeys(existing + targets))
            else:
                drop = set(targets)
                tickers = [t for t in existing if t not in drop]
            return {"ok": True, "action": "view", "view": "compare", "params": {"tickers": tickers}}
        tickers = [s for tok in rest if (s := _extract_symbol(tok.strip(","))) is not None]
        if not tickers:
            return {"ok": False, "action": "error", "message": "Provide at least one ticker, e.g. `compare AAPL MSFT NVDA`."}
        return {"ok": True, "action": "view", "view": "compare", "params": {"tickers": list(dict.fromkeys(tickers))}}

    # 5. DCF (wizard, inline parameter overrides, or open DCF subtab)
    if head == "dcf" or (len(tokens) >= 2 and tokens[1].lower() == "dcf"):
        dcf_tokens = rest if head == "dcf" else [tokens[0]] + tokens[2:]
        lower_set = {t.lower() for t in dcf_tokens}
        # Find explicit symbol if provided
        sym = None
        param_tokens: list[str] = []
        for t in dcf_tokens:
            tl = t.lower()
            if tl in ("edit", "wizard"):
                continue
            if sym is None and tl not in ("fcf", "base", "growth", "g", "wacc", "discount", "r", "terminal", "tg") and not re.match(r"^[0-9]", tl) and "=" not in tl and ":" not in tl:
                cand = _extract_symbol(t)
                if cand:
                    sym = cand
                    continue
            param_tokens.append(t)
        sym = sym or active_symbol
        if not sym:
            return {"ok": False, "action": "error", "message": "Specify a ticker first, e.g. `dcf AAPL` or open a stock."}
        if "edit" in lower_set or "wizard" in lower_set:
            wiz_params: dict[str, Any] = {"symbol": sym}
            try:
                from services.cache import cache
                cached_base = cache.get(f"dcf_base_{sym}")
                if isinstance(cached_base, dict):
                    if cached_base.get("fcf_usd"):
                        wiz_params["fcf_base"] = round(cached_base["fcf_usd"] / 1e6, 1)
                    if cached_base.get("default_growth") is not None:
                        wiz_params["growth_rate"] = cached_base["default_growth"]
            except Exception:
                pass
            return {"ok": True, "action": "wizard", "wizard": "dcf", "params": wiz_params}
        overrides = _parse_dcf_overrides(param_tokens)
        if overrides:
            try:
                from services.financials import compute_dcf
                dcf_data = compute_dcf(sym, **overrides)
            except Exception as exc:
                return {"ok": False, "action": "error", "message": f"DCF calculation failed for {sym}: {exc}"}
            if dcf_data.get("available") is False:
                msg = dcf_data.get("error") or f"DCF unavailable for {sym}."
            else:
                fv = dcf_data.get("fair_value_formatted") or (
                    f"${dcf_data['fair_value']:,.2f}" if isinstance(dcf_data.get("fair_value"), (int, float)) else "N/A"
                )
                up = dcf_data.get("upside_formatted") or ""
                msg = f"Updated DCF for {sym}: fair value {fv}" + (f" ({up})" if up and up != "N/A" else "")
            return {
                "ok": True,
                "action": "view",
                "view": "ticker",
                "params": {"symbol": sym, "subtab": "dcf", "dcf": dcf_data, "dcf_overrides": overrides},
                "message": msg,
            }
        return {"ok": True, "action": "view", "view": "ticker", "params": {"symbol": sym, "subtab": "dcf"}}

    # 6. Quick terminal answers: price / quote / pe
    if head in ("price", "quote", "pe"):
        sym = _extract_symbol(" ".join(rest)) if rest else active_symbol
        if not sym:
            return {"ok": False, "action": "error", "message": f"Specify a ticker, e.g. `{head} AAPL`."}
        try:
            from services.financials import get_quick_quote
            quote = get_quick_quote(sym)
        except Exception as exc:
            return {"ok": False, "action": "error", "message": f"Could not fetch quote for {sym}: {exc}"}
        if not quote or quote.get("error"):
            return {"ok": False, "action": "error", "message": (quote or {}).get("error") or f"Could not fetch quote for {sym}."}
        mode = "pe" if head == "pe" else "price"
        msg = _format_quick_quote(quote, mode)
        return {"ok": True, "action": "output", "message": msg, "answer": msg, "data": quote}

    # 7. Chart / Period commands (`5y`, `chart TSLA 5y`, `TSLA 5y`)
    if head == "chart":
        period = "1y"
        sym = None
        for t in rest:
            if t.lower() in PERIOD_ALIASES:
                period = PERIOD_ALIASES[t.lower()]
            elif sym is None:
                sym = _extract_symbol(t)
        sym = sym or active_symbol
        if not sym:
            return {"ok": False, "action": "error", "message": "Specify a ticker, e.g. `chart TSLA 5y`."}
        return {"ok": True, "action": "view", "view": "ticker", "params": {"symbol": sym, "subtab": "overview", "period": period}}

    if head in PERIOD_ALIASES:
        sym = _extract_symbol(" ".join(rest)) if rest else active_symbol
        if not sym:
            return {"ok": False, "action": "error", "message": f"Open a ticker first or run `chart AAPL {PERIOD_ALIASES[head]}`."}
        return {"ok": True, "action": "view", "view": "ticker", "params": {"symbol": sym, "subtab": "overview", "period": PERIOD_ALIASES[head]}}

    # 8. Implicit or explicit ticker subtab (`income`, `balance MSFT`, `AAPL income`, `TSLA 5y`)
    if head in SUBTAB_ALIASES:
        if head == "overview" and not rest and not active_symbol:
            return {"ok": True, "action": "view", "view": "market", "params": {}}
        sym = _extract_symbol(" ".join(rest)) if rest else active_symbol
        if not sym:
            return {"ok": False, "action": "error", "message": f"Open a ticker first or run `{head} AAPL`."}
        subtab, extra = SUBTAB_ALIASES[head]
        return {"ok": True, "action": "view", "view": "ticker", "params": {"symbol": sym, "subtab": subtab, **extra}}

    if len(tokens) == 2:
        t0, t1 = tokens[0], tokens[1].lower()
        if t1 in SUBTAB_ALIASES:
            sym = _extract_symbol(t0)
            if sym:
                subtab, extra = SUBTAB_ALIASES[t1]
                return {"ok": True, "action": "view", "view": "ticker", "params": {"symbol": sym, "subtab": subtab, **extra}}
        if t1 in PERIOD_ALIASES:
            sym = _extract_symbol(t0)
            if sym:
                return {"ok": True, "action": "view", "view": "ticker", "params": {"symbol": sym, "subtab": "overview", "period": PERIOD_ALIASES[t1]}}

    # 9. Explicit `nav <symbol/company>`
    if head in ("nav", "open", "go") and rest:
        target = " ".join(rest)
        if target.lower() in ("market", "home"):
            return {"ok": True, "action": "view", "view": "market", "params": {}}
        if target.lower() in INDEX_ALIASES:
            return {"ok": True, "action": "view", "view": "indices", "params": {"index": INDEX_ALIASES[target.lower()]}}
        sym = _extract_symbol(target)
        if sym:
            return {"ok": True, "action": "view", "view": "ticker", "params": {"symbol": sym, "subtab": "overview"}}
        return {"ok": False, "action": "error", "message": f"Unknown target '{target}'."}

    # 10. Fuzzy financial metric lookup (`revenue 2024 AAPL`, `AAPL fcf`, `net income MSFT 2023`)
    lower_tokens = [t.lower() for t in tokens]
    if any(t in FINANCIAL_QUERY_KEYWORDS for t in lower_tokens):
        year = next((t for t in tokens if re.match(r"^20\d{2}$", t)), None)
        remaining = [t for t in tokens if t != year]
        sym = None
        metric_parts: list[str] = []
        for t in remaining:
            tl = t.lower()
            if sym is None and tl not in FINANCIAL_QUERY_KEYWORDS and tl not in ("for", "of", "in"):
                cand = resolve_symbol(t) or (t.upper() if TICKER_RE.match(t) and t.isupper() else None)
                if cand:
                    sym = cand
                    continue
            if tl not in ("for", "of", "in"):
                metric_parts.append(t)
        sym = sym or active_symbol
        metric_q = " ".join(metric_parts).strip()
        if sym and metric_q:
            try:
                from services.financials import query_financial_metric
                ans = query_financial_metric(sym, metric_q, year=year)
            except Exception as exc:
                return {"ok": False, "action": "error", "message": f"Metric lookup failed for {sym}: {exc}"}
            if ans and not ans.get("error"):
                msg = ans.get("text") or f"{sym} {ans.get('metric', metric_q)}"
                return {
                    "ok": True,
                    "action": "output",
                    "message": msg,
                    "answer": msg,
                    "data": ans,
                }
            return {"ok": False, "action": "error", "message": (ans or {}).get("error") or f"No '{metric_q}' data found for {sym}."}

    # 11. Direct ticker or company name lookup (`AAPL`, `Apple`, `7203.T`, `VOLV-B.ST`)
    resolved = resolve_symbol(raw)
    if resolved:
        return {"ok": True, "action": "view", "view": "ticker", "params": {"symbol": resolved, "subtab": "overview"}}
    if len(tokens) == 1 and TICKER_RE.match(raw):
        return {"ok": True, "action": "view", "view": "ticker", "params": {"symbol": raw.upper(), "subtab": "overview"}}

    return {
        "ok": False,
        "action": "error",
        "message": f"Unrecognized command '{raw}'. Try a ticker (AAPL, 7203.T), `screen`, `compare`, or `help`.",
    }
