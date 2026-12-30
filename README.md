# Schwerpunkt v2

Command-driven institutional financial research terminal built with Flask, `yfinance`, and TradingView Lightweight Charts.

## Architecture

- `app.py` — Thin Flask SPA entry point registering `/api/*` and serving `templates/index.html`.
- `routes/api.py` — JSON API blueprint (`/api/command`, `/api/autocomplete`, `/api/market`, `/api/ticker/<symbol>`, `/api/indices/<id>`, `/api/screener`, `/api/compare`).
- `services/cache.py` — Thread-safe in-memory TTL cache.
- `services/market_data.py` — Global indices, SPDR sector heatmap, daily movers, macro economic calendar, and precompiled index constituents.
- `services/financials.py` — USD-converted ticker dossiers, OHLCV charts, 3-year statements, quarterly historical metrics, 5Y DCF calculator, fuzzy metric search, and multi-ticker comparison.
- `services/screener.py` — Hybrid live `yfinance` + local index fallback screener and ranked autocomplete.
- `services/command_parser.py` — Context-aware natural command parser and wizard router.
- `static/` — Modular Obsidian Dark / Light SPA shell, bottom command dock, interactive wizards, and view modules.

## Local Setup

```bash
pip install -r requirements.txt
python app.py
```

Open `http://localhost:8080`.

## Cloud Run / Docker

```bash
docker build -t schwerpunkt .
docker run -p 8080:8080 -e PORT=8080 schwerpunkt
```

## Core Terminal Commands

| Command | Action |
|---|---|
| `market` / `home` | Market overview (indices, S&P 500 chart, sectors, movers, macro calendar) |
| `AAPL` / `7203.T` / `VOLV-B.ST` | Open USD-converted ticker dossier |
| `income` / `balance` / `cashflow` / `metrics` / `dcf` | Switch active ticker subview (or `<SYMBOL> <subview>`) |
| `1mo` / `3mo` / `6mo` / `ytd` / `1y` / `5y` / `max` | Switch active chart timeframe |
| `dcf edit` / `dcf growth 12 wacc 9` | Interactive DCF wizard or one-line recalculation |
| `screen` / `screen japan pe<15 yield>3 sector:tech` | Guided screener wizard or instant one-line filter |
| `compare` / `compare AAPL MSFT NVDA` | Multi-ticker comparison matrix |
| `sp500` / `nasdaq` / `dow` / `nikkei` / `omx` | Index constituents, sector weights, and annual growth |
| `price AAPL` / `pe MSFT` / `revenue 2024 NVDA` | Quick inline terminal answers |
| `theme light` / `theme dark` / `help` / `clear` | Appearance and terminal utilities |
