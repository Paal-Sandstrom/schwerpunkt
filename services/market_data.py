import concurrent.futures
import datetime
import json
import math
from pathlib import Path
import threading

from bs4 import BeautifulSoup
import numpy as np
import pandas as pd
import requests
import yfinance as yf

from services.cache import cache

INDEX_SYMBOLS = ["^GSPC", "^IXIC", "^N225", "^OMX"]
INDEX_NAMES = {
    "^GSPC": "S&P 500",
    "^IXIC": "Nasdaq",
    "^N225": "Nikkei 225",
    "^OMX": "OMX Stockholm 30",
}
INDEX_SYMBOL_TO_ID = {
    "^GSPC": "sp500",
    "^IXIC": "nasdaq100",
    "^N225": "nikkei225",
    "^OMX": "omxs30",
}
INDEX_WATCHLIST_NAMES = {
    "sp500": "S&P 500",
    "nasdaq100": "Nasdaq 100",
    "dow30": "Dow Jones 30",
    "russell3000": "Russell 3000",
    "nikkei225": "Nikkei 225",
    "omxs30": "OMX Stockholm 30",
}
INDEX_TICKER_MAP = {
    "sp500": "^GSPC",
    "nasdaq100": "^IXIC",
    "dow30": "^DJI",
    "russell3000": "^RUA",
    "nikkei225": "^N225",
    "omxs30": "^OMX",
}
INDEX_ALIASES = {
    "sp500": "sp500",
    "s&p500": "sp500",
    "s&p": "sp500",
    "nasdaq": "nasdaq100",
    "nasdaq100": "nasdaq100",
    "ndx": "nasdaq100",
    "dow": "dow30",
    "dow30": "dow30",
    "dji": "dow30",
    "russell": "russell3000",
    "russell3000": "russell3000",
    "nikkei": "nikkei225",
    "nikkei225": "nikkei225",
    "omx": "omxs30",
    "omxs30": "omxs30",
}

SECTOR_ETFS = {
    "Technology": "XLK",
    "Healthcare": "XLV",
    "Financials": "XLF",
    "Energy": "XLE",
    "Consumer Disc": "XLY",
    "Industrials": "XLI",
    "Consumer Staples": "XLP",
    "Utilities": "XLU",
    "Materials": "XLB",
    "Real Estate": "XLRE",
    "Communication": "XLC",
}

FALLBACK_TICKERS = {
    "AAPL": "Apple Inc.",
    "MSFT": "Microsoft Corporation",
    "NVDA": "NVIDIA Corporation",
    "AMZN": "Amazon.com, Inc.",
    "GOOGL": "Alphabet Inc.",
    "META": "Meta Platforms, Inc.",
    "TSLA": "Tesla, Inc.",
    "BRK-B": "Berkshire Hathaway Inc.",
    "V": "Visa Inc.",
    "JNJ": "Johnson & Johnson",
    "WMT": "Walmart Inc.",
    "JPM": "JPMorgan Chase & Co.",
    "PG": "Procter & Gamble Co.",
    "MA": "Mastercard Incorporated",
    "UNH": "UnitedHealth Group Inc.",
    "HD": "Home Depot, Inc.",
    "XOM": "Exxon Mobil Corporation",
    "LLY": "Eli Lilly and Company",
    "ABBV": "AbbVie Inc.",
    "BAC": "Bank of America Corporation",
    "COST": "Costco Wholesale Corporation",
    "MRK": "Merck & Co., Inc.",
    "CRM": "Salesforce, Inc.",
    "AVGO": "Broadcom Inc.",
    "AMD": "Advanced Micro Devices, Inc.",
    "NFLX": "Netflix, Inc.",
    "QCOM": "QUALCOMM Incorporated",
    "ADBE": "Adobe Inc.",
    "T": "AT&T Inc.",
    "DIS": "Walt Disney Company",
    "NKE": "NIKE, Inc.",
    "INTC": "Intel Corporation",
    "CSCO": "Cisco Systems, Inc.",
    "CVX": "Chevron Corporation",
    "PEP": "PepsiCo, Inc.",
    "KO": "Coca-Cola Company",
}

_INDEX_DATA_PATH = Path(__file__).resolve().parent.parent / "static" / "index_data.json"
_index_data_cache = None
_index_data_lock = threading.Lock()


def safe_float(val, default=None):
    """Convert numeric input to finite Python float, or return default."""
    if val is None:
        return default
    try:
        if pd.isna(val):
            return default
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def sanitize_json(obj):
    """Recursively replace NaN/Inf and numpy scalars for strict JSON output."""
    if obj is None or isinstance(obj, (str, bool)):
        return obj
    if isinstance(obj, (int, np.integer)):
        return int(obj)
    if isinstance(obj, (float, np.floating)):
        f = float(obj)
        return f if math.isfinite(f) else None
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, dict):
        return {str(k): sanitize_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [sanitize_json(v) for v in obj]
    try:
        if pd.isna(obj):
            return None
    except Exception:
        pass
    return obj


def _format_volume(vol) -> str:
    v = safe_float(vol, 0.0)
    if v >= 1e9:
        return f"{v / 1e9:.1f}B"
    if v >= 1e6:
        return f"{v / 1e6:.1f}M"
    if v >= 1e3:
        return f"{v / 1e3:.1f}K"
    return str(int(v))


def get_usd_conversion_rate(currency: str) -> float:
    """Return FX multiplier converting `currency` into USD, cached daily."""
    if not currency:
        return 1.0
    # Yahoo quotes London stocks in pence ("GBp"/"GBX")
    if currency in ("GBp", "GBX"):
        return get_usd_conversion_rate("GBP") / 100.0
    code = currency.strip().upper()
    if code == "USD":
        return 1.0

    key = f"fx_{code}_{datetime.date.today().isoformat()}"
    cached = cache.get(key)
    if cached is not None:
        return cached

    try:
        hist = yf.Ticker(f"{code}USD=X").history(period="5d")
        closes = hist["Close"].dropna() if not hist.empty else pd.Series(dtype=float)
        rate = safe_float(closes.iloc[-1]) if not closes.empty else None
        if rate and rate > 0:
            cache.set(key, rate, ttl=86400)
            return rate
    except Exception:
        pass
    return 1.0


def format_value(val, fmt_type: str, conversion_rate: float = 1.0) -> str:
    """Safely format financial metrics into clean USD/ratio/percent strings."""
    v = safe_float(val)
    if v is None:
        return "N/A"
    if fmt_type == "pct":
        return f"{v * 100:.2f}%"
    if fmt_type == "currency":
        v *= conversion_rate
        sign = "-" if v < 0 else ""
        av = abs(v)
        if av >= 1e12:
            return f"{sign}${av / 1e12:.2f}T"
        if av >= 1e9:
            return f"{sign}${av / 1e9:.2f}B"
        if av >= 1e6:
            return f"{sign}${av / 1e6:.2f}M"
        return f"{sign}${av:,.2f}"
    if fmt_type == "number":
        return f"{v:,.2f}"
    if fmt_type == "ratio":
        return f"{v:.2f}x"
    if fmt_type == "debt_equity":
        return f"{v:.2f}%" if abs(v) > 5 else f"{v * 100:.2f}%"
    return str(val)


def fetch_index_quote(symbol: str) -> dict:
    """Fetch index price & daily change, rolling back if latest session has 0 volume."""
    try:
        ticker = yf.Ticker(symbol)
        hist = ticker.history(period="5d")
        if not hist.empty:
            hist = hist.dropna(subset=["Close"])

        idx_curr, idx_prev = -1, -2
        if len(hist) >= 3 and "Volume" in hist and safe_float(hist["Volume"].iloc[-1], 0.0) == 0.0:
            idx_curr, idx_prev = -2, -3

        if len(hist) >= abs(idx_prev):
            current = safe_float(hist["Close"].iloc[idx_curr], 0.0)
            prev = safe_float(hist["Close"].iloc[idx_prev], current)
            change = current - prev
            pct_change = (change / prev) * 100.0 if prev else 0.0
        elif len(hist) == 1:
            current = safe_float(hist["Close"].iloc[0], 0.0)
            change, pct_change = 0.0, 0.0
        else:
            info = ticker.info or {}
            current = safe_float(info.get("regularMarketPrice") or info.get("previousClose"), 0.0)
            prev = safe_float(info.get("regularMarketPreviousClose"), current)
            change = current - prev
            pct_change = (change / prev) * 100.0 if prev else 0.0

        return {
            "symbol": symbol,
            "index_id": INDEX_SYMBOL_TO_ID.get(symbol),
            "name": INDEX_NAMES.get(symbol, symbol),
            "price": round(current, 2),
            "change": round(change, 2),
            "pct_change": round(pct_change, 2),
        }
    except Exception:
        return {
            "symbol": symbol,
            "index_id": INDEX_SYMBOL_TO_ID.get(symbol),
            "name": INDEX_NAMES.get(symbol, symbol),
            "price": 0.0,
            "change": 0.0,
            "pct_change": 0.0,
            "error": True,
        }


def get_indices_data() -> list[dict]:
    """Retrieve global market index quotes in parallel with a 5-minute TTL."""
    cached = cache.get("market_indices")
    if cached is not None:
        return cached

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        by_sym = {sym: fut for sym, fut in ((s, ex.submit(fetch_index_quote, s)) for s in INDEX_SYMBOLS)}
        ordered = [by_sym[sym].result() for sym in INDEX_SYMBOLS]

    cache.set("market_indices", ordered, ttl=300)
    return ordered


def _fetch_area_series(symbol: str, period: str = "1y") -> list[dict]:
    try:
        hist = yf.Ticker(symbol).history(period=period)
        if hist.empty:
            return []
        points = {}
        for dt, row in hist.iterrows():
            val = safe_float(row.get("Close"))
            if val is not None:
                points[dt.strftime("%Y-%m-%d")] = round(val, 2)
        return [{"time": k, "value": points[k]} for k in sorted(points)]
    except Exception:
        return []


def get_index_charts() -> dict:
    """Return S&P 500 timeseries formatted for TradingView Lightweight Charts."""
    cached = cache.get("index_chart_data")
    if cached is not None:
        return cached

    sp_data = _fetch_area_series("VOO", "1y") or _fetch_area_series("^GSPC", "1y")
    result = {"sp500_data": sp_data}
    if sp_data:
        cache.set("index_chart_data", result, ttl=600)
    return result


def get_sector_performance() -> list[dict]:
    """Fetch 1-day percentage change for the 11 SPDR sector ETFs."""
    cached = cache.get("sector_performance")
    if cached is not None:
        return cached

    results = []
    try:
        data = yf.download(list(SECTOR_ETFS.values()), period="5d", progress=False, auto_adjust=True)
        closes = data["Close"] if not data.empty and "Close" in data else pd.DataFrame()
        for name, ticker in SECTOR_ETFS.items():
            pct = 0.0
            if ticker in closes:
                series = closes[ticker].dropna()
                if len(series) >= 2:
                    prev, curr = safe_float(series.iloc[-2]), safe_float(series.iloc[-1])
                    if prev and curr is not None:
                        pct = ((curr - prev) / prev) * 100.0
            results.append({"name": name, "ticker": ticker, "pct_change": round(pct, 2)})
    except Exception:
        results = [{"name": n, "ticker": t, "pct_change": 0.0} for n, t in SECTOR_ETFS.items()]

    cache.set("sector_performance", results, ttl=1800)
    return results


def _fetch_movers_screener(predefined_key: str) -> list[dict] | None:
    try:
        resp = yf.screen(predefined_key)
        quotes = resp.get("quotes", []) if isinstance(resp, dict) else []
        out = []
        for q in quotes[:10]:
            sym = q.get("symbol")
            if not sym:
                continue
            price = safe_float(q.get("regularMarketPrice"), 0.0)
            change = safe_float(q.get("regularMarketChange"), 0.0)
            pct = safe_float(q.get("regularMarketChangePercent"), 0.0)
            out.append({
                "symbol": sym,
                "name": q.get("shortName") or q.get("longName") or sym,
                "price": round(price, 2),
                "change": round(change, 2),
                "pct_val": round(pct, 2),
                "pct_change": f"{pct:+.2f}%",
                "volume_formatted": _format_volume(q.get("regularMarketVolume", 0)),
            })
        return out or None
    except Exception:
        return None


def _fetch_movers_local() -> tuple[list[dict], list[dict], list[dict]]:
    try:
        tickers = list(FALLBACK_TICKERS.keys())
        data = yf.download(tickers, period="5d", group_by="ticker", progress=False, auto_adjust=True)
        rows = []
        top_levels = set(data.columns.levels[0]) if isinstance(data.columns, pd.MultiIndex) else set()
        for sym in tickers:
            if sym not in top_levels:
                continue
            df = data[sym].dropna(subset=["Close"])
            idx_curr, idx_prev = -1, -2
            if len(df) >= 3 and safe_float(df["Volume"].iloc[-1], 0.0) == 0.0:
                idx_curr, idx_prev = -2, -3
            if len(df) < abs(idx_prev):
                continue
            curr = safe_float(df["Close"].iloc[idx_curr])
            prev = safe_float(df["Close"].iloc[idx_prev])
            vol = int(safe_float(df["Volume"].iloc[idx_curr], 0.0))
            if not curr or not prev:
                continue
            chg = curr - prev
            pct = (chg / prev) * 100.0
            rows.append({
                "symbol": sym,
                "name": FALLBACK_TICKERS[sym],
                "price": round(curr, 2),
                "change": round(chg, 2),
                "pct_val": round(pct, 2),
                "pct_change": f"{pct:+.2f}%",
                "volume": vol,
                "volume_formatted": _format_volume(vol),
            })
        if not rows:
            return [], [], []
        gainers = sorted((r for r in rows if r["pct_val"] > 0), key=lambda x: x["pct_val"], reverse=True)[:10]
        losers = sorted((r for r in rows if r["pct_val"] < 0), key=lambda x: x["pct_val"])[:10]
        active = sorted(rows, key=lambda x: x["volume"], reverse=True)[:10]
        for group in (gainers, losers, active):
            for r in group:
                r.pop("volume", None)
        return gainers, losers, active
    except Exception:
        return [], [], []


def get_market_movers() -> dict:
    """Retrieve daily gainers, losers, and most active stocks with 10-min cache."""
    cached = cache.get("market_movers")
    if cached is not None:
        return cached

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
        f_g = ex.submit(_fetch_movers_screener, "day_gainers")
        f_l = ex.submit(_fetch_movers_screener, "day_losers")
        f_a = ex.submit(_fetch_movers_screener, "most_actives")
        gainers, losers, active = f_g.result(), f_l.result(), f_a.result()

    stale = bool(gainers) and all(abs(g["pct_val"]) < 0.01 for g in gainers[:3])
    if not gainers or not losers or not active or stale:
        gainers, losers, active = _fetch_movers_local()

    result = {"gainers": gainers or [], "losers": losers or [], "active": active or []}
    cache.set("market_movers", result, ttl=600)
    return result


def _economic_calendar_fallback() -> list[dict]:
    return [
        {"date": "Mon 08:30", "event": "[US] Core CPI (MoM)", "impact": "High", "actual": "0.3%", "forecast": "0.3%"},
        {"date": "Mon 08:30", "event": "[US] CPI (YoY)", "impact": "High", "actual": "3.1%", "forecast": "3.1%"},
        {"date": "Tue 10:00", "event": "[US] CB Consumer Confidence", "impact": "Med", "actual": "104.2", "forecast": "101.5"},
        {"date": "Wed 14:00", "event": "[US] FOMC Economic Projections", "impact": "High", "actual": "-", "forecast": "-"},
        {"date": "Wed 14:00", "event": "[US] Fed Interest Rate Decision", "impact": "High", "actual": "-", "forecast": "5.50%"},
        {"date": "Thu 08:30", "event": "[US] Initial Jobless Claims", "impact": "Med", "actual": "-", "forecast": "215K"},
        {"date": "Thu 08:30", "event": "[US] Retail Sales (MoM)", "impact": "High", "actual": "-", "forecast": "0.4%"},
        {"date": "Fri 09:45", "event": "[US] S&P Global Manufacturing PMI", "impact": "Med", "actual": "-", "forecast": "50.2"},
    ]


def get_economic_calendar_live() -> list[dict]:
    """Fetch upcoming macro economic events from Yahoo Finance, with fallback."""
    cached = cache.get("economic_calendar_live")
    if cached is not None:
        return cached

    events = []
    base = datetime.date.today()
    high_kw = ("GDP", "CPI", "Fed", "Interest", "Employment", "Payroll", "Jobless", "FOMC", "PCE")
    try:
        for offset in range(7):
            day = base + datetime.timedelta(days=offset)
            if day.weekday() >= 5:
                continue
            url = f"https://finance.yahoo.com/calendar/economic?day={day.strftime('%Y-%m-%d')}"
            res = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=3)
            if res.status_code != 200:
                continue
            table = BeautifulSoup(res.text, "html.parser").find("table")
            if not table:
                continue
            for row in table.find_all("tr")[1:]:
                cols = row.find_all("td")
                if len(cols) < 7:
                    continue
                event = cols[0].text.strip()
                country = cols[1].text.strip()
                if country not in ("US", "EU", "GB", "JP", "DE"):
                    continue
                time_val = cols[2].text.strip().replace("UTC", "").strip()
                impact = "High" if any(k in event for k in high_kw) else "Med"
                events.append({
                    "date": f"{day.strftime('%a')} {time_val}".strip(),
                    "event": f"[{country}] {event[:42]}",
                    "impact": impact,
                    "actual": cols[4].text.strip() or "-",
                    "forecast": cols[5].text.strip() or "-",
                })
                if len(events) >= 8:
                    break
            if len(events) >= 8:
                break
    except Exception:
        pass

    if not events:
        events = _economic_calendar_fallback()

    cache.set("economic_calendar_live", events, ttl=3600)
    return events


def get_market_overview() -> dict:
    """Bundle indices, S&P 500 chart, sectors, movers, and calendar in parallel."""
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
        f_idx = ex.submit(get_indices_data)
        f_chr = ex.submit(get_index_charts)
        f_sec = ex.submit(get_sector_performance)
        f_mov = ex.submit(get_market_movers)
        f_cal = ex.submit(get_economic_calendar_live)
        return sanitize_json({
            "indices": f_idx.result(),
            "sp500_chart": f_chr.result().get("sp500_data", []),
            "sector_performance": f_sec.result(),
            "movers": f_mov.result(),
            "economic_calendar": f_cal.result(),
        })


def _load_index_data() -> dict:
    global _index_data_cache
    with _index_data_lock:
        if _index_data_cache is not None:
            return _index_data_cache
        if _INDEX_DATA_PATH.exists():
            with open(_INDEX_DATA_PATH, "r", encoding="utf-8") as f:
                _index_data_cache = json.load(f)
                return _index_data_cache
        return {}


def get_index_constituents(index_id: str) -> dict:
    """Load precompiled constituents and compute quote, sector weights, and top holdings."""
    canonical = INDEX_ALIASES.get((index_id or "").strip().lower())
    if not canonical or canonical not in INDEX_WATCHLIST_NAMES:
        return {
            "error": f"Index '{index_id}' is not supported.",
            "supported": list(INDEX_WATCHLIST_NAMES.keys()),
        }

    dataset = _load_index_data().get(canonical, {})
    raw_constituents = dataset.get("constituents", [])
    growth_data = dataset.get("growth", [])
    index_quote = fetch_index_quote(INDEX_TICKER_MAP[canonical])
    index_quote["name"] = INDEX_WATCHLIST_NAMES[canonical]

    constituents = []
    sector_caps = {}
    total_cap = 0.0
    for s in raw_constituents:
        cap = safe_float(s.get("market_cap"))
        pe = safe_float(s.get("pe_ratio"))
        sector = s.get("sector") or "Other"
        constituents.append({
            "symbol": s["symbol"],
            "name": s.get("name", s["symbol"]),
            "market_cap": cap,
            "market_cap_formatted": format_value(cap, "currency") if cap else "N/A",
            "pe_ratio": pe,
            "pe_ratio_formatted": format_value(pe, "number") if pe else "N/A",
            "sector": sector,
        })
        if cap and cap > 0:
            sector_caps[sector] = sector_caps.get(sector, 0.0) + cap
            total_cap += cap

    sector_concentration = []
    if total_cap > 0:
        for sector, cap in sorted(sector_caps.items(), key=lambda kv: kv[1], reverse=True):
            sector_concentration.append({
                "sector": sector,
                "market_cap": cap,
                "market_cap_formatted": format_value(cap, "currency"),
                "percentage": round((cap / total_cap) * 100.0, 2),
            })

    top_holdings = []
    accum = 0.0
    if total_cap > 0:
        for idx, c in enumerate(raw_constituents):
            cap = safe_float(c.get("market_cap"), 0.0)
            remaining_pct = 100.0 - (accum / total_cap * 100.0)
            if idx >= 15 or (remaining_pct < 5.0 and idx < len(raw_constituents)):
                other_cap = sum(safe_float(x.get("market_cap"), 0.0) for x in raw_constituents[idx:])
                if other_cap > 0:
                    top_holdings.append({
                        "symbol": "Others",
                        "name": f"Other {len(raw_constituents) - idx} Constituents",
                        "market_cap": other_cap,
                        "percentage": round((other_cap / total_cap) * 100.0, 2),
                    })
                break
            top_holdings.append({
                "symbol": c["symbol"],
                "name": c.get("name", c["symbol"]),
                "market_cap": cap,
                "percentage": round((cap / total_cap) * 100.0, 2),
            })
            accum += cap

    return sanitize_json({
        "index_id": canonical,
        "index_name": INDEX_WATCHLIST_NAMES[canonical],
        "supported_indices": INDEX_WATCHLIST_NAMES,
        "index_quote": index_quote,
        "constituents": constituents,
        "sector_concentration": sector_concentration,
        "top_holdings": top_holdings,
        "growth_data": growth_data,
    })
