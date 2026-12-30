import concurrent.futures
from datetime import datetime
import difflib
import re

import numpy as np
import pandas as pd
import yfinance as yf

from services.cache import cache
from services.market_data import (
    format_value,
    get_usd_conversion_rate,
    safe_float,
    sanitize_json,
)

PERIOD_ALIASES = {
    "1m": "1mo", "1mo": "1mo",
    "3m": "3mo", "3mo": "3mo",
    "6m": "6mo", "6mo": "6mo",
    "ytd": "ytd", "1y": "1y", "5y": "5y", "max": "max",
}

METRIC_ALIASES = {
    "ocf": ("operating cash flow", "cash flow from continuing operating activities"),
    "fcf": ("free cash flow",),
    "capex": ("capital expenditure",),
    "ebitda": ("ebitda", "normalized ebitda"),
    "rev": ("total revenue", "operating revenue", "revenue"),
    "revenue": ("total revenue", "operating revenue", "revenue"),
    "ni": ("net income", "net income common stockholders", "net income continuous operations"),
    "net income": ("net income", "net income common stockholders", "net income continuous operations"),
    "eps": ("diluted eps", "basic eps"),
    "debt": ("total debt", "long term debt"),
    "cash": ("cash and cash equivalents", "end cash position"),
    "assets": ("total assets",),
    "equity": ("stockholders equity", "common stock equity", "total equity gross minority interest"),
}


def _norm_period(period: str | None) -> str:
    return PERIOD_ALIASES.get((period or "1y").strip().lower(), "1y")


def _format_timestamp(val) -> str:
    v = safe_float(val)
    if v is None:
        return "N/A"
    try:
        return datetime.fromtimestamp(v).strftime("%Y-%m-%d")
    except Exception:
        return "N/A"


def _clean_label(label: str) -> str:
    if not label:
        return ""
    s = label.replace("_", " ")
    if " " not in s:
        s = re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", s)
    words = re.sub(r"\s+", " ", s).split()
    return " ".join(w if (w.isupper() and len(w) >= 2) else w.capitalize() for w in words)


def _format_series_values(series, label_name: str, fx_rate: float = 1.0) -> list[str]:
    lbl = label_name.lower()
    is_shares = any(k in lbl for k in ("shares", "share number", "average shares", "shares outstanding"))
    is_pct = any(k in lbl for k in ("tax rate", "rate for calcs", "margin", "yield", "percent"))
    is_ratio = bool(re.search(r"\b(ratio|multiple|factor)s?\b", lbl))
    is_eps = "eps" in lbl or "earnings per share" in lbl

    out = []
    for raw in series:
        v = safe_float(raw)
        if v is None:
            out.append("-")
            continue
        if is_pct:
            out.append(f"{v * 100:.2f}%" if abs(v) < 1.0 else f"{v:.2f}%")
        elif is_shares:
            av = abs(v)
            if av >= 1e9:
                out.append(f"{v / 1e9:,.2f}B")
            elif av >= 1e6:
                out.append(f"{v / 1e6:,.2f}M")
            else:
                out.append(f"{v:,.0f}")
        elif is_eps:
            out.append(format_value(v, "currency", fx_rate))
        elif is_ratio:
            out.append(f"{v:.2f}x")
        else:
            out.append(format_value(v, "currency", fx_rate))
    return out


def _totals_last(rows: list[dict], keyword: str) -> list[dict]:
    totals = [r for r in rows if keyword in r["label"].lower()]
    others = [r for r in rows if keyword not in r["label"].lower()]
    return others + totals


def _prep_statement_df(df) -> tuple[pd.DataFrame, list[str]] | tuple[None, None]:
    if df is None or df.empty:
        return None, None
    df = df.reindex(columns=sorted(df.columns, reverse=True)).iloc[:, :3]
    cols = [str(c.date()) if hasattr(c, "date") else str(c) for c in df.columns]
    return df, cols


def _process_income_statement(df, fx_rate: float = 1.0) -> dict | None:
    df, cols = _prep_statement_df(df)
    if df is None:
        return None
    major_set = {
        "total revenue", "revenue", "gross profit", "operating income",
        "pretax income", "pre-tax income", "net income", "ebit", "ebitda",
        "operating revenue", "total operating income as reported", "total expenses",
    }
    rev_rows, exp_rows, ni_rows, ni_row = [], [], [], None
    for label, series in df.iterrows():
        s_lbl = str(label)
        lo = s_lbl.lower()
        is_major = lo in major_set or lo.rstrip("s") in major_set
        is_summary = is_major or any(k in lo for k in ("total", "net", "ebit", "ebitda", "profit", "income", "expense"))
        row = {
            "label": _clean_label(s_lbl),
            "values": _format_series_values(series, s_lbl, fx_rate),
            "is_summary": is_summary,
            "is_major_total": is_major,
        }
        if lo == "net income":
            ni_row = row
        elif lo in ("total revenue", "revenue", "operating revenue"):
            rev_rows.append(row)
        elif (
            any(k in lo for k in (
                "cost of revenue", "reconciled cost of revenue", "operating expense",
                "research and development", "selling general and administration",
                "total expenses", "interest expense", "tax provision",
            ))
            and "non operating" not in lo
        ):
            exp_rows.append(row)
        else:
            ni_rows.append(row)

    def hdr(title):
        return {"label": title, "values": [""] * len(cols), "is_category_header": True, "is_summary": True, "is_major_total": False}

    ordered = [
        hdr("1. REVENUE"), *_totals_last(rev_rows, "total revenue"),
        hdr("2. OPERATING EXPENSES"), *_totals_last(exp_rows, "total expenses"),
        hdr("3. NET INCOME & EARNINGS"), *_totals_last(ni_rows, "net income common stockholders"),
    ]
    if ni_row:
        ordered.append(ni_row)
    return {"columns": cols, "rows": ordered}


def _process_balance_sheet(df, fx_rate: float = 1.0) -> dict | None:
    df, cols = _prep_statement_df(df)
    if df is None:
        return None
    major_set = {
        "total assets", "total non current assets", "total current assets",
        "total liabilities net minority interest", "total liabilities",
        "total non current liabilities net minority interest", "total current liabilities",
        "stockholders equity", "common stock equity", "total equity gross minority interest",
        "working capital", "invested capital", "net debt", "total debt",
    }
    cur_a, lt_a, tot_a = [], [], None
    cur_l, lt_l, tot_l = [], [], None
    ret_e, oth_e, tot_e = [], [], None

    for label, series in df.iterrows():
        s_lbl = str(label)
        lo = s_lbl.lower()
        is_major = lo in major_set or lo.rstrip("s") in major_set
        is_summary = is_major or any(k in lo for k in ("total", "net", "retained earnings", "working capital"))
        row = {
            "label": _clean_label(s_lbl),
            "values": _format_series_values(series, s_lbl, fx_rate),
            "is_summary": is_summary,
            "is_major_total": is_major,
        }
        if lo in ("total assets", "total assets net minority interest"):
            tot_a = row
        elif lo in ("total liabilities net minority interest", "total liabilities"):
            tot_l = row
        elif lo in ("stockholders equity", "total equity gross minority interest", "total equity"):
            tot_e = row
        elif "working capital" in lo:
            cur_a.append(row)
        elif any(k in lo for k in ("liabilit", "payable", "debt", "accrued", "unearned", "borrowing", "commercial paper", "lease obligation", "deferred revenue", "deferred liabilit")):
            is_cur = any(k in lo for k in ("current", "accrued", "payable", "paper", "short term", "short-term", "unearned", "deferred revenue", "deferred liabilit"))
            is_lt = any(k in lo for k in ("non current", "non-current", "long term", "long-term"))
            (cur_l if is_cur and not is_lt else lt_l).append(row)
        elif any(k in lo for k in ("equity", "stock", "retained", "surplus", "capital", "treasury", "share")):
            (ret_e if lo == "retained earnings" else oth_e).append(row)
        else:
            is_cur = any(k in lo for k in ("current", "cash", "receivable", "inventor", "prepaid", "short term", "short-term")) and "non current" not in lo
            (cur_a if is_cur else lt_a).append(row)

    def sub(title):
        return {"label": title, "values": [""] * len(cols), "is_sub_header": True, "is_summary": True, "is_major_total": False}

    assets = [sub("1. Current Assets"), *_totals_last(cur_a, "current assets"), sub("2. Long Term Assets"), *_totals_last(lt_a, "total non current assets")]
    if tot_a:
        assets.append(tot_a)
    liabilities = [sub("1. Current Liabilities"), *_totals_last(cur_l, "current liabilities"), sub("2. Long Term Liabilities"), *_totals_last(lt_l, "total non current liabilities")]
    if tot_l:
        liabilities.append(tot_l)
    equity = [sub("1. Retained Earnings"), *ret_e, sub("2. Other Stockholders' Equity"), *oth_e]
    if tot_e:
        equity.append(tot_e)

    return {"columns": cols, "assets": assets, "liabilities": liabilities, "equity": equity}


def _process_cash_flow(df, fx_rate: float = 1.0) -> dict | None:
    df, cols = _prep_statement_df(df)
    if df is None:
        return None
    major_set = {
        "operating cash flow", "investing cash flow", "financing cash flow",
        "free cash flow", "cash flow from continuing operating activities",
        "cash flow from continuing investing activities",
        "cash flow from continuing financing activities",
        "changes in cash", "end cash position", "beginning cash position",
    }
    op, inv, fin, rec = [], [], [], []
    for label, series in df.iterrows():
        s_lbl = str(label)
        lo = s_lbl.lower()
        is_major = lo in major_set or lo.rstrip("s") in major_set
        is_summary = is_major or any(k in lo for k in ("total", "net", "cash flow", "position", "changes in cash"))
        row = {
            "label": _clean_label(s_lbl),
            "values": _format_series_values(series, s_lbl, fx_rate),
            "is_summary": is_summary,
            "is_major_total": is_major,
        }
        if any(k in lo for k in ("changes in cash", "end cash position", "beginning cash position")):
            rec.append(row)
        elif any(k in lo for k in ("investing", "capital expenditure", "acquisition", "disposal", "purchase of", "sale of", "investment")):
            inv.append(row)
        elif any(k in lo for k in ("financing", "borrowing", "issuance", "repayment", "dividend", "repurchase", "stock option", "share buyback")):
            fin.append(row)
        else:
            op.append(row)

    op = _totals_last(_totals_last(op, "operating cash flow"), "operating activities")
    inv = _totals_last(_totals_last(inv, "investing cash flow"), "investing activities")
    fin = _totals_last(_totals_last(fin, "financing cash flow"), "financing activities")
    rec_sorted = []
    for kw in ("beginning", "changes", "end"):
        for r in rec:
            if kw in r["label"].lower() and r not in rec_sorted:
                rec_sorted.append(r)
                break
    rec_sorted.extend(r for r in rec if r not in rec_sorted)
    return {"columns": cols, "operating": op, "investing": inv, "financing": fin, "reconciliation": rec_sorted}


def _compute_historical_metrics(q_fin, q_cf, fx_rate: float = 1.0) -> dict:
    fin = q_fin.T.sort_index() if q_fin is not None and not q_fin.empty else pd.DataFrame()
    cf = q_cf.T.sort_index() if q_cf is not None and not q_cf.empty else pd.DataFrame()
    if fin.empty and cf.empty:
        return {}

    def pick(df, keys):
        for k in keys:
            if k in df.columns:
                return df[k]
        return pd.Series(dtype=float)

    rev = pick(fin, ("Total Revenue", "Operating Revenue"))
    ni = pick(fin, ("Net Income", "Net Income Common Stockholders", "Net Income Continuous Operations"))
    ebit = pick(fin, ("EBIT", "Operating Income"))
    ocf = pick(cf, ("Operating Cash Flow", "Cash Flow From Operating Activities"))
    fcf = pick(cf, ("Free Cash Flow",))

    margin = pd.Series(dtype=float)
    if not rev.empty and not ebit.empty:
        aligned_rev, aligned_ebit = rev.align(ebit, join="inner")
        if not aligned_rev.empty:
            margin = pd.Series(
                np.where(aligned_rev != 0, aligned_ebit / aligned_rev, np.nan),
                index=aligned_rev.index,
            )

    def summarize(series, is_pct=False):
        if series.empty:
            return None
        points = []
        mult = 1.0 if is_pct else fx_rate
        for dt, raw in series.items():
            v = safe_float(raw)
            if v is None:
                continue
            label = f"Q{(dt.month - 1) // 3 + 1} '{dt.strftime('%y')}" if isinstance(dt, pd.Timestamp) else str(dt)
            points.append({"date": label, "value": round(v * mult, 4 if is_pct else 2)})
        if not points:
            return None
        vals = np.array([p["value"] for p in points], dtype=float)
        yoy = None
        if len(vals) >= 5 and vals[-5] != 0:
            yoy = safe_float((vals[-1] - vals[-5]) / abs(vals[-5]))
        return {
            "is_pct": is_pct,
            "data": points,
            "stats": {
                "avg": safe_float(np.mean(vals)),
                "std": safe_float(np.std(vals)),
                "avg_change": yoy,
            },
        }

    out = {
        "Revenue": summarize(rev),
        "Net Income": summarize(ni),
        "EBIT": summarize(ebit),
        "Operating Cash Flow": summarize(ocf),
        "Free Cash Flow": summarize(fcf),
        "Operating Margin": summarize(margin, is_pct=True),
    }
    return {k: v for k, v in out.items() if v is not None}


def _build_ohlcv(hist, fx_rate: float = 1.0) -> list[dict]:
    if hist is None or hist.empty:
        return []
    by_day = {}
    for dt, row in hist.iterrows():
        c = safe_float(row.get("Close"))
        if c is None:
            continue
        o = safe_float(row.get("Open"), c)
        h = safe_float(row.get("High"), max(o, c))
        lo = safe_float(row.get("Low"), min(o, c))
        v = int(safe_float(row.get("Volume"), 0.0))
        by_day[dt.strftime("%Y-%m-%d")] = {
            "time": dt.strftime("%Y-%m-%d"),
            "open": round(o * fx_rate, 2),
            "high": round(h * fx_rate, 2),
            "low": round(lo * fx_rate, 2),
            "close": round(c * fx_rate, 2),
            "volume": v,
        }
    return [by_day[k] for k in sorted(by_day)]


def _get_symbol_currency(symbol: str, ticker=None) -> str:
    cached = cache.get(f"currency_{symbol}")
    if cached:
        return cached
    try:
        t = ticker or yf.Ticker(symbol)
        cur = getattr(t.fast_info, "currency", None) or "USD"
    except Exception:
        cur = "USD"
    cache.set(f"currency_{symbol}", cur, ttl=3600)
    return cur


def get_chart_data(symbol: str, period: str = "1y") -> list[dict]:
    """Return USD-converted OHLCV bars formatted for TradingView Lightweight Charts."""
    sym = symbol.strip().upper()
    per = _norm_period(period)
    key = f"chart_{sym}_{per}"
    cached = cache.get(key)
    if cached is not None:
        return cached

    try:
        ticker = yf.Ticker(sym)
        fx = get_usd_conversion_rate(_get_symbol_currency(sym, ticker))
        bars = _build_ohlcv(ticker.history(period=per), fx)
        if bars:
            cache.set(key, bars, ttl=300)
        return bars
    except Exception:
        return []


def _run_dcf_math(
    fcf_usd: float,
    growth_pct: float,
    discount_pct: float,
    terminal_pct: float,
    net_debt_usd: float,
    shares: float,
    current_price_usd: float,
    cash_usd: float = 0.0,
    debt_usd: float = 0.0,
) -> dict:
    if fcf_usd is None or fcf_usd <= 0:
        return {
            "available": False,
            "error": "Company has negative or unavailable Free Cash Flow (FCF); DCF cannot be computed.",
            "inputs": {
                "fcf_base_m": round((fcf_usd or 0.0) / 1e6, 2),
                "growth_rate": round(growth_pct, 2),
                "discount_rate": round(discount_pct, 2),
                "terminal_growth_rate": round(terminal_pct, 2),
            },
        }
    if not shares or shares <= 0:
        return {
            "available": False,
            "error": "Shares outstanding unavailable; per-share fair value cannot be computed.",
            "inputs": {
                "fcf_base_m": round(fcf_usd / 1e6, 2),
                "growth_rate": round(growth_pct, 2),
                "discount_rate": round(discount_pct, 2),
                "terminal_growth_rate": round(terminal_pct, 2),
            },
        }

    g = growth_pct / 100.0
    r = discount_pct / 100.0
    g_t = terminal_pct / 100.0
    if r <= g_t:
        g_t = max(0.01, r - 0.02)

    projections = []
    cur_fcf = fcf_usd
    sum_pv = 0.0
    for yr in range(1, 6):
        cur_fcf *= 1.0 + g
        pv = cur_fcf / ((1.0 + r) ** yr)
        sum_pv += pv
        projections.append({
            "year": yr,
            "fcf": round(cur_fcf, 2),
            "fcf_formatted": format_value(cur_fcf, "currency"),
            "pv": round(pv, 2),
            "pv_formatted": format_value(pv, "currency"),
        })

    tv = projections[-1]["fcf"] * (1.0 + g_t) / (r - g_t)
    pv_tv = tv / ((1.0 + r) ** 5)
    ev = sum_pv + pv_tv
    equity_val = ev - net_debt_usd
    fair_value = equity_val / shares
    upside_pct = ((fair_value - current_price_usd) / current_price_usd) * 100.0 if current_price_usd > 0 else None

    return sanitize_json({
        "available": True,
        "error": None,
        "inputs": {
            "fcf_base_m": round(fcf_usd / 1e6, 2),
            "fcf_base_formatted": format_value(fcf_usd, "currency"),
            "growth_rate": round(growth_pct, 2),
            "discount_rate": round(discount_pct, 2),
            "terminal_growth_rate": round(g_t * 100.0, 2),
        },
        "projections": projections,
        "sum_pv_fcf": round(sum_pv, 2),
        "sum_pv_fcf_formatted": format_value(sum_pv, "currency"),
        "terminal_value": round(tv, 2),
        "terminal_value_formatted": format_value(tv, "currency"),
        "pv_terminal_value": round(pv_tv, 2),
        "pv_terminal_value_formatted": format_value(pv_tv, "currency"),
        "enterprise_value": round(ev, 2),
        "enterprise_value_formatted": format_value(ev, "currency"),
        "cash": round(cash_usd, 2),
        "cash_formatted": format_value(cash_usd, "currency"),
        "debt": round(debt_usd, 2),
        "debt_formatted": format_value(debt_usd, "currency"),
        "net_debt": round(net_debt_usd, 2),
        "net_debt_formatted": format_value(net_debt_usd, "currency"),
        "equity_value": round(equity_val, 2),
        "equity_value_formatted": format_value(equity_val, "currency"),
        "shares": round(shares, 2),
        "shares_formatted": format_value(shares, "number"),
        "fair_value": round(fair_value, 2),
        "fair_value_formatted": format_value(fair_value, "currency"),
        "current_price": round(current_price_usd, 2),
        "current_price_formatted": format_value(current_price_usd, "currency"),
        "upside_pct": round(upside_pct, 2) if upside_pct is not None else None,
        "upside_formatted": f"{upside_pct:+.1f}%" if upside_pct is not None else "N/A",
    })


def _extract_dcf_base(symbol: str, info: dict, bal_df, cf_df, price_usd: float, fin_fx: float) -> dict:
    fcf_raw = safe_float(info.get("freeCashflow"))
    if not fcf_raw or fcf_raw <= 0:
        ocf = safe_float(info.get("operatingCashflow"))
        capex = safe_float(info.get("capitalExpenditure"), 0.0)
        if ocf is not None:
            fcf_raw = ocf + capex if capex < 0 else ocf - capex
    if (not fcf_raw or fcf_raw <= 0) and cf_df is not None and not cf_df.empty:
        for idx in cf_df.index:
            if "free cash flow" in str(idx).lower():
                fcf_raw = safe_float(cf_df.loc[idx].iloc[0])
                break

    cash_raw = safe_float(info.get("totalCash"), 0.0)
    debt_raw = safe_float(info.get("totalDebt"), 0.0)
    if (cash_raw == 0.0 or debt_raw == 0.0) and bal_df is not None and not bal_df.empty:
        for idx in bal_df.index:
            lo = str(idx).lower()
            if "cash and cash equivalents" in lo and cash_raw == 0.0:
                cash_raw = safe_float(bal_df.loc[idx].iloc[0], 0.0)
            elif "total debt" in lo and debt_raw == 0.0:
                debt_raw = safe_float(bal_df.loc[idx].iloc[0], 0.0)

    growth_raw = safe_float(info.get("earningsGrowth")) or safe_float(info.get("revenueGrowth"))
    default_growth = 10.0
    if growth_raw is not None and 0 < growth_raw * 100.0 <= 60.0:
        default_growth = round(growth_raw * 100.0, 1)

    base = {
        "fcf_usd": (fcf_raw * fin_fx) if fcf_raw is not None else 0.0,
        "cash_usd": cash_raw * fin_fx,
        "debt_usd": debt_raw * fin_fx,
        "net_debt_usd": (debt_raw - cash_raw) * fin_fx,
        "shares": safe_float(info.get("sharesOutstanding"), 0.0),
        "default_growth": default_growth,
        "current_price_usd": price_usd,
    }
    cache.set(f"dcf_base_{symbol}", base, ttl=600)
    return base


def compute_dcf(
    symbol: str,
    fcf_base=None,
    growth_rate=None,
    discount_rate=None,
    terminal_growth_rate=None,
) -> dict:
    """Compute 5Y DCF valuation in USD.

    Overrides accept: fcf_base in USD millions ($M), growth_rate/discount_rate/
    terminal_growth_rate in percent (e.g. 12.0, 9.0, 2.5). None uses defaults.
    """
    sym = symbol.strip().upper()
    base = cache.get(f"dcf_base_{sym}")
    if base is None:
        ticker = yf.Ticker(sym)
        info = ticker.info or {}
        if not info or ("symbol" not in info and "longName" not in info and "shortName" not in info):
            return {"available": False, "error": f"Ticker '{sym}' not found."}
        price_cur = info.get("currency") or "USD"
        fin_cur = info.get("financialCurrency") or price_cur
        price_fx = get_usd_conversion_rate(price_cur)
        fin_fx = get_usd_conversion_rate(fin_cur)
        price_raw = safe_float(info.get("currentPrice") or info.get("regularMarketPrice") or info.get("previousClose"), 0.0)
        try:
            bal_df, cf_df = ticker.balance_sheet, ticker.cashflow
        except Exception:
            bal_df, cf_df = pd.DataFrame(), pd.DataFrame()
        base = _extract_dcf_base(sym, info, bal_df, cf_df, price_raw * price_fx, fin_fx)

    fcf_override = safe_float(fcf_base)
    fcf_usd = (fcf_override * 1e6) if (fcf_override is not None and fcf_override > 0) else base["fcf_usd"]

    g_pct = safe_float(growth_rate, base["default_growth"])
    if g_pct < -50 or g_pct > 200:
        g_pct = base["default_growth"]
    r_pct = safe_float(discount_rate, 9.0)
    if r_pct < 2 or r_pct > 30:
        r_pct = 9.0
    t_pct = safe_float(terminal_growth_rate, 2.5)
    if t_pct < 0 or t_pct > 10:
        t_pct = 2.5

    return _run_dcf_math(
        fcf_usd=fcf_usd,
        growth_pct=g_pct,
        discount_pct=r_pct,
        terminal_pct=t_pct,
        net_debt_usd=base["net_debt_usd"],
        shares=base["shares"],
        current_price_usd=base["current_price_usd"],
        cash_usd=base["cash_usd"],
        debt_usd=base["debt_usd"],
    )


def get_ticker_dossier(symbol: str, period: str = "1y") -> dict:
    """Fetch complete USD-converted ticker dossier (snapshot, charts, statements, metrics, ratios, DCF)."""
    sym = symbol.strip().upper()
    per = _norm_period(period)
    key = f"dossier_{sym}_{per}"
    cached = cache.get(key)
    if cached is not None:
        return cached

    try:
        ticker = yf.Ticker(sym)
        info = ticker.info or {}
        has_meta = any(k in info for k in ("symbol", "longName", "shortName", "regularMarketPrice"))
        hist = ticker.history(period=per)
        if not has_meta and hist.empty:
            return {"error": f"Ticker symbol '{sym}' was not found."}

        price_cur = info.get("currency") or "USD"
        fin_cur = info.get("financialCurrency") or price_cur
        cache.set(f"currency_{sym}", price_cur, ttl=3600)
        price_fx = get_usd_conversion_rate(price_cur)
        fin_fx = get_usd_conversion_rate(fin_cur)

        last_close = safe_float(hist["Close"].dropna().iloc[-1], 0.0) if not hist.empty else 0.0
        price_native = safe_float(info.get("currentPrice") or info.get("regularMarketPrice") or info.get("previousClose"), last_close)
        prev_native = safe_float(info.get("previousClose") or info.get("regularMarketPreviousClose"), price_native)

        price_usd = price_native * price_fx
        prev_usd = prev_native * price_fx
        change_usd = price_usd - prev_usd
        change_pct = (change_usd / prev_usd * 100.0) if prev_usd else 0.0

        snapshot = {
            "symbol": sym,
            "name": info.get("longName") or info.get("shortName") or sym,
            "sector": info.get("sector") or "N/A",
            "industry": info.get("industry") or "N/A",
            "summary": info.get("longBusinessSummary") or "No description available.",
            "exchange": info.get("exchange") or "N/A",
            "currency": "USD",
            "native_currency": price_cur,
            "fx_rate": round(price_fx, 6),
            "price": round(price_usd, 2),
            "change": round(change_usd, 2),
            "change_pct": round(change_pct, 2),
            "price_formatted": format_value(price_usd, "currency"),
            "change_formatted": f"{change_usd:+,.2f}",
            "change_pct_formatted": f"{change_pct:+.2f}%",
        }

        market_cap_raw = safe_float(info.get("marketCap"))
        market_cap_usd = market_cap_raw * price_fx if market_cap_raw is not None else None
        fcf_raw = safe_float(info.get("freeCashflow") or info.get("operatingCashflow"))
        fcf_usd = fcf_raw * fin_fx if fcf_raw is not None else None
        fcf_yield = f"{(fcf_usd / market_cap_usd) * 100.0:.2f}%" if (market_cap_usd and fcf_usd and market_cap_usd > 0 and fcf_usd > 0) else "N/A"
        pe_fmt = format_value(info.get("trailingPE"), "ratio")

        metrics = {
            "market_cap": format_value(market_cap_usd, "currency"),
            "market_cap_raw": market_cap_usd,
            "fcf_yield": fcf_yield,
            "current_price": snapshot["price_formatted"],
            "pe_ratio": pe_fmt,
        }

        div_yield_raw = safe_float(info.get("dividendYield"))
        div_yield_dec = (div_yield_raw / 100.0) if div_yield_raw is not None else None
        ratios = {
            "Trailing P/E": pe_fmt,
            "Forward P/E": format_value(info.get("forwardPE"), "ratio"),
            "Price-to-Book (P/B)": format_value(info.get("priceToBook"), "ratio"),
            "Price-to-Sales (P/S)": format_value(info.get("priceToSalesTrailing12Months"), "ratio"),
            "Net Profit Margin": format_value(info.get("profitMargins"), "pct"),
            "Operating Margin": format_value(info.get("operatingMargins"), "pct"),
            "Return on Equity (ROE)": format_value(info.get("returnOnEquity"), "pct"),
            "Return on Assets (ROA)": format_value(info.get("returnOnAssets"), "pct"),
            "Dividend Rate": format_value(info.get("dividendRate"), "currency", price_fx),
            "Dividend Yield": format_value(div_yield_dec, "pct"),
            "Ex-Dividend Date": _format_timestamp(info.get("exDividendDate")),
            "Next Earnings Date": _format_timestamp(info.get("earningsTimestamp") or info.get("earningsTimestampStart")),
        }

        chart_data = _build_ohlcv(hist, price_fx)
        if chart_data:
            cache.set(f"chart_{sym}_{per}", chart_data, ttl=300)

        try:
            inc_df = ticker.income_stmt
            bal_df = ticker.balance_sheet
            cf_df = ticker.cashflow
            q_fin = ticker.quarterly_financials
            q_cf = ticker.quarterly_cashflow
        except Exception:
            inc_df = bal_df = cf_df = q_fin = q_cf = pd.DataFrame()

        statements = {
            "income_stmt": _process_income_statement(inc_df, fin_fx),
            "balance_sheet": _process_balance_sheet(bal_df, fin_fx),
            "cashflow": _process_cash_flow(cf_df, fin_fx),
        }
        historical_metrics = _compute_historical_metrics(q_fin, q_cf, fin_fx)
        dcf_base = _extract_dcf_base(sym, info, bal_df, cf_df, price_usd, fin_fx)
        dcf = _run_dcf_math(
            fcf_usd=dcf_base["fcf_usd"],
            growth_pct=dcf_base["default_growth"],
            discount_pct=9.0,
            terminal_pct=2.5,
            net_debt_usd=dcf_base["net_debt_usd"],
            shares=dcf_base["shares"],
            current_price_usd=price_usd,
            cash_usd=dcf_base["cash_usd"],
            debt_usd=dcf_base["debt_usd"],
        )

        dossier = sanitize_json({
            "symbol": sym,
            "period": per,
            "snapshot": snapshot,
            "metrics": metrics,
            "chart_data": chart_data,
            "statements": statements,
            "historical_metrics": historical_metrics,
            "ratios": ratios,
            "dcf": dcf,
        })
        cache.set(key, dossier, ttl=300)
        return dossier
    except Exception as e:
        return {"error": f"Failed to fetch dossier for '{sym}': {e}"}


def get_quick_quote(symbol: str) -> dict:
    """Fast USD quote + P/E summary for terminal `price` and `pe` lookups."""
    sym = symbol.strip().upper()
    cached = cache.get(f"quote_{sym}")
    if cached is not None:
        return cached

    try:
        ticker = yf.Ticker(sym)
        info = ticker.info or {}
        if not info or ("symbol" not in info and "longName" not in info and "shortName" not in info):
            return {"error": f"Could not fetch quote for '{sym}'."}
        cur = info.get("currency") or "USD"
        fx = get_usd_conversion_rate(cur)
        price_raw = safe_float(info.get("currentPrice") or info.get("regularMarketPrice") or info.get("previousClose"))
        if price_raw is None:
            return {"error": f"Could not fetch price for '{sym}'."}
        prev_raw = safe_float(info.get("previousClose") or info.get("regularMarketPreviousClose"), price_raw)
        price_usd = price_raw * fx
        chg_usd = (price_raw - prev_raw) * fx
        chg_pct = ((price_raw - prev_raw) / prev_raw * 100.0) if prev_raw else 0.0
        pe = safe_float(info.get("trailingPE"))
        mcap = safe_float(info.get("marketCap"))
        res = sanitize_json({
            "symbol": sym,
            "name": info.get("longName") or info.get("shortName") or sym,
            "currency": "USD",
            "native_currency": cur,
            "price": round(price_usd, 2),
            "price_formatted": format_value(price_usd, "currency"),
            "change": round(chg_usd, 2),
            "change_pct": round(chg_pct, 2),
            "change_pct_formatted": f"{chg_pct:+.2f}%",
            "pe": round(pe, 2) if pe is not None else None,
            "pe_formatted": format_value(pe, "ratio"),
            "market_cap": round(mcap * fx, 2) if mcap is not None else None,
            "market_cap_formatted": format_value(mcap, "currency", fx),
        })
        cache.set(f"quote_{sym}", res, ttl=120)
        return res
    except Exception as e:
        return {"error": f"Quote lookup failed for '{sym}': {e}"}


def _match_metric_key(raw_query: str, lower_map: dict[str, str]) -> str | None:
    candidates = list(METRIC_ALIASES.get(raw_query, ()))
    if raw_query not in candidates:
        candidates.append(raw_query)

    for term in candidates:
        if term in lower_map:
            return lower_map[term]

    # Substring match before fuzzy fallback; avoid matching "cost of revenue" for "revenue"
    for term in [raw_query, *candidates]:
        hits = [
            k for k in lower_map
            if term in k and ("cost" in term or "cost of" not in k)
        ]
        if hits:
            return lower_map[min(hits, key=len)]

    keys = list(lower_map.keys())
    for term in [raw_query, *candidates]:
        close = difflib.get_close_matches(term, keys, n=1, cutoff=0.5)
        if close:
            return lower_map[close[0]]
    return None


def query_financial_metric(symbol: str, metric_query: str, year: str | None = None) -> dict:
    """Fuzzy-search any line item across Income, Balance Sheet, and Cash Flow (USD)."""
    sym = symbol.strip().upper()
    raw_query = (metric_query or "").strip().lower()
    if not raw_query:
        return {"error": "No financial metric specified."}

    try:
        ticker = yf.Ticker(sym)
        info = ticker.info or {}
        fin_cur = info.get("financialCurrency") or info.get("currency") or "USD"
        fx = get_usd_conversion_rate(fin_cur)

        all_rows = {}
        for attr in ("income_stmt", "balance_sheet", "cashflow"):
            try:
                df = getattr(ticker, attr)
                if df is not None and not df.empty:
                    for idx in df.index:
                        all_rows[str(idx)] = df.loc[idx]
            except Exception:
                continue
        if not all_rows:
            return {"error": f"No financial statements found for {sym}."}

        lower_map = {k.lower(): k for k in all_rows}
        actual_key = _match_metric_key(raw_query, lower_map)
        if not actual_key:
            return {"error": f"No metric matching '{metric_query}' found for {sym}."}
        series = all_rows[actual_key]
        is_eps = "eps" in actual_key.lower() or "earnings per share" in actual_key.lower()
        is_shares = "share" in actual_key.lower() and not is_eps
        fmt_fx = 1.0 if is_shares else fx
        fmt_type = "number" if is_shares else "currency"

        values = []
        for col in sorted(series.index, reverse=True):
            yr_str = str(col)[:4]
            if year and yr_str != str(year):
                continue
            v = safe_float(series[col])
            values.append({
                "year": yr_str,
                "value": round(v * fmt_fx, 2) if v is not None else None,
                "formatted": format_value(v, fmt_type, fmt_fx),
            })

        if year and not values:
            return {"error": f"Found {actual_key} for {sym}, but no data for {year}."}

        summary = " | ".join(f"{v['year']}: {v['formatted']}" for v in values)
        text = f"{sym} {actual_key} ({year}): {values[0]['formatted']}" if year else f"{sym} {actual_key} -> {summary}"
        return sanitize_json({
            "symbol": sym,
            "metric": actual_key,
            "year": year,
            "values": values,
            "text": text,
        })
    except Exception as e:
        return {"error": f"Metric lookup failed for {sym}: {e}"}


def _fetch_compare_row(symbol: str) -> dict:
    try:
        info = yf.Ticker(symbol).info or {}
        if not info or ("symbol" not in info and "longName" not in info and "shortName" not in info):
            return {"symbol": symbol, "error": "Ticker not found"}
        price_cur = info.get("currency") or "USD"
        fin_cur = info.get("financialCurrency") or price_cur
        price_fx = get_usd_conversion_rate(price_cur)
        fin_fx = get_usd_conversion_rate(fin_cur)

        price_raw = safe_float(info.get("currentPrice") or info.get("regularMarketPrice") or info.get("previousClose"))
        prev_raw = safe_float(info.get("previousClose") or info.get("regularMarketPreviousClose"), price_raw)
        price_usd = price_raw * price_fx if price_raw is not None else None
        chg_pct = ((price_raw - prev_raw) / prev_raw * 100.0) if (price_raw is not None and prev_raw) else None

        mcap_raw = safe_float(info.get("marketCap"))
        mcap_usd = mcap_raw * price_fx if mcap_raw is not None else None
        fcf_raw = safe_float(info.get("freeCashflow"))
        fcf_usd = fcf_raw * fin_fx if fcf_raw is not None else None
        fcf_yield = f"{(fcf_usd / mcap_usd) * 100.0:.2f}%" if (mcap_usd and fcf_usd and mcap_usd > 0 and fcf_usd > 0) else "N/A"

        div_y = safe_float(info.get("dividendYield"))
        div_y_dec = (div_y / 100.0) if div_y is not None else None

        return {
            "symbol": symbol,
            "name": info.get("longName") or info.get("shortName") or symbol,
            "sector": info.get("sector") or "N/A",
            "price": format_value(price_usd, "currency"),
            "price_raw": round(price_usd, 2) if price_usd is not None else None,
            "change_pct": round(chg_pct, 2) if chg_pct is not None else None,
            "pe": format_value(info.get("trailingPE"), "ratio"),
            "fwd_pe": format_value(info.get("forwardPE"), "ratio"),
            "pb": format_value(info.get("priceToBook"), "ratio"),
            "ps": format_value(info.get("priceToSalesTrailing12Months"), "ratio"),
            "market_cap": format_value(mcap_usd, "currency"),
            "market_cap_raw": mcap_usd,
            "revenue": format_value(info.get("totalRevenue"), "currency", fin_fx),
            "net_income": format_value(info.get("netIncomeToCommon"), "currency", fin_fx),
            "profit_margin": format_value(info.get("profitMargins"), "pct"),
            "operating_margin": format_value(info.get("operatingMargins"), "pct"),
            "roe": format_value(info.get("returnOnEquity"), "pct"),
            "roa": format_value(info.get("returnOnAssets"), "pct"),
            "debt_to_equity": format_value(info.get("debtToEquity"), "debt_equity"),
            "dividend_yield": format_value(div_y_dec, "pct"),
            "dividend_rate": format_value(info.get("dividendRate"), "currency", price_fx),
            "fcf_yield": fcf_yield,
        }
    except Exception:
        return {"symbol": symbol, "error": "Failed to fetch data"}


def get_compare_data(tickers: list[str]) -> dict:
    """Fetch parallel USD-converted financial comparison metrics for up to 10 tickers."""
    clean = []
    for t in tickers or []:
        s = str(t).strip().upper()
        if s and s not in clean:
            clean.append(s)
        if len(clean) >= 10:
            break

    if not clean:
        return {"tickers": [], "data": {}, "rows": []}

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, len(clean))) as ex:
        futs = {sym: ex.submit(_fetch_compare_row, sym) for sym in clean}
        rows = [futs[sym].result() for sym in clean]

    return sanitize_json({
        "tickers": clean,
        "data": {r["symbol"]: r for r in rows},
        "rows": rows,
    })
