"""Comprehensive test suite for Schwerpunkt command parser, screener, autocomplete, and Flask API."""

from __future__ import annotations

import json
import math
import unittest
from unittest.mock import patch

import app as flask_app_module
from services import command_parser, screener

EXPECTED_SCREENER_KEYS = {
    "symbol", "name", "price", "change_pct", "market_cap",
    "sector", "industry", "country", "exchange",
    "pe", "forward_pe", "pb", "ps", "ev_ebitda",
    "profit_margin", "operating_margin", "roe", "roa",
    "debt_to_equity", "current_ratio", "revenue_growth", "earnings_growth",
    "dividend_yield", "dividend_rate", "payout_ratio",
}


class TestAutocomplete(unittest.TestCase):
    def test_empty_query_returns_starters_and_tickers(self):
        items = screener.autocomplete("", limit=10)
        self.assertEqual(len(items), 10)
        for item in items:
            self.assertEqual(set(item.keys()), {"type", "cmd", "label", "subtitle"})

    def test_ticker_prefix_and_company_matches(self):
        aap = screener.autocomplete("aap", limit=5)
        self.assertTrue(any(i["cmd"] == "AAPL" and i["type"] == "ticker" for i in aap))
        self.assertEqual(aap[0]["cmd"], "AAPL")

        toyota = screener.autocomplete("toyota", limit=5)
        self.assertTrue(any(i["cmd"] == "7203.T" for i in toyota))

        volvo = screener.autocomplete("volvo", limit=5)
        self.assertTrue(any(i["cmd"] == "VOLV-B.ST" for i in volvo))

    def test_command_and_index_matches(self):
        scr = screener.autocomplete("scr", limit=5)
        self.assertEqual(scr[0]["cmd"], "screen")
        self.assertEqual(scr[0]["type"], "command")

        nik = screener.autocomplete("nik", limit=5)
        self.assertEqual(nik[0]["cmd"], "nikkei")
        self.assertEqual(nik[0]["type"], "index")


class TestScreener(unittest.TestCase):
    def setUp(self):
        try:
            from services.cache import cache
            cache._store.clear()
        except Exception:
            pass

    def test_load_index_data_contains_global_indices(self):
        data = screener.load_index_data()
        for idx in ("sp500", "nasdaq100", "dow30", "nikkei225", "omxs30"):
            self.assertIn(idx, data)
            self.assertGreater(len(data[idx]["constituents"]), 0)

    def test_live_yf_screen_success_and_enrichment(self):
        mock_resp = {
            "total": 42,
            "quotes": [
                {
                    "symbol": "7203.T",
                    "longName": "Toyota Motor Corporation",
                    "currency": "JPY",
                    "market": "jp_market",
                    "exchange": "JPX",
                    "regularMarketPrice": 2800.0,
                    "regularMarketChangePercent": 1.25,
                    "marketCap": 40_000_000_000_000,
                    "trailingPE": 10.5,
                    "forwardPE": 9.8,
                    "priceToBook": 1.1,
                    "dividendYield": 3.4,
                    "dividendRate": 90.0,
                },
                {
                    # Yahoo TTM screener mismatch: displayed trailingPE exceeds filter (<15) -> must be dropped
                    "symbol": "7267.T",
                    "longName": "Honda Motor Co., Ltd.",
                    "currency": "JPY",
                    "market": "jp_market",
                    "exchange": "JPX",
                    "regularMarketPrice": 1500.0,
                    "regularMarketChangePercent": 0.5,
                    "marketCap": 8_000_000_000_000,
                    "trailingPE": 20.0,
                    "dividendYield": 3.7,
                    "dividendRate": 68.0,
                },
            ],
        }
        with patch("services.screener.yf.screen", return_value=mock_resp) as mock_screen, \
             patch("services.screener._get_fx_rate", return_value=0.0067):
            res = screener.run_screener({
                "country": "Japan",
                "trailingPE": {"lt": 15},
                "dividendYield": {"gt": 3},
            })

        mock_screen.assert_called_once()
        self.assertEqual(res["source"], "live")
        self.assertEqual(res["count"], 1)
        self.assertEqual(res["total"], 42)
        row = res["results"][0]
        self.assertEqual(set(row.keys()), EXPECTED_SCREENER_KEYS)
        self.assertEqual(row["symbol"], "7203.T")
        self.assertEqual(row["country"], "Japan")
        self.assertEqual(row["price"], round(2800.0 * 0.0067, 2))
        self.assertEqual(row["dividend_rate"], round(90.0 * 0.0067, 2))
        self.assertEqual(row["pe"], 10.5)
        self.assertEqual(row["dividend_yield"], 3.4)
        self.assertGreater(row["market_cap"], 200_000_000_000)

    def test_fallback_to_local_on_yahoo_error(self):
        with patch("services.screener.yf.screen", side_effect=RuntimeError("HTTP 429 rate limit")):
            res = screener.run_screener({"country": "Japan", "trailingPE": {"lt": 20}})

        self.assertEqual(res["source"], "local")
        self.assertGreater(res["count"], 0)
        for row in res["results"]:
            self.assertEqual(set(row.keys()), EXPECTED_SCREENER_KEYS)
            self.assertEqual(row["country"], "Japan")
            self.assertIsNotNone(row["pe"])
            self.assertLess(row["pe"], 20)

    def test_fallback_to_local_for_unsupported_equity_query_fields(self):
        with patch("services.screener.yf.screen") as mock_screen:
            res = screener.run_screener({
                "country": "United States",
                "sector": "Financial Services",
                "forwardPE": {"lt": 25},
                "operatingMargins": {"gt": 15},
            })
        mock_screen.assert_not_called()
        self.assertEqual(res["source"], "local")
        self.assertGreater(res["count"], 0)
        for row in res["results"]:
            self.assertEqual(row["country"], "United States")
            self.assertEqual(row["sector"], "Financial Services")
            self.assertLess(row["forward_pe"], 25)
            self.assertGreater(row["operating_margin"], 15)

    def test_local_sweden_and_cap_tier_filtering(self):
        with patch("services.screener.yf.screen", side_effect=ConnectionError("offline")):
            se_res = screener.run_screener({"country": "Sweden"})
            mega_res = screener.run_screener({"country": "US", "cap": "mega"})

        self.assertEqual(se_res["source"], "local")
        self.assertGreater(se_res["count"], 0)
        self.assertTrue(all(r["country"] == "Sweden" for r in se_res["results"]))

        self.assertGreater(mega_res["count"], 0)
        self.assertTrue(all(r["market_cap"] >= 200e9 for r in mega_res["results"]))


class TestCommandParser(unittest.TestCase):
    def test_navigation_and_utilities(self):
        self.assertEqual(command_parser.parse_and_execute("market")["view"], "market")
        self.assertEqual(command_parser.parse_and_execute("home")["view"], "market")
        self.assertEqual(command_parser.parse_and_execute("help")["view"], "help")
        self.assertEqual(command_parser.parse_and_execute("?")["view"], "help")
        self.assertEqual(command_parser.parse_and_execute("clear")["action"], "clear")
        self.assertEqual(command_parser.parse_and_execute("theme light")["params"]["theme"], "light")
        self.assertEqual(command_parser.parse_and_execute("theme dark")["params"]["theme"], "dark")
        self.assertEqual(command_parser.parse_and_execute("theme")["params"]["theme"], "toggle")
        self.assertEqual(command_parser.parse_and_execute("export")["action"], "export_csv")
        self.assertEqual(command_parser.parse_and_execute("csv")["action"], "export_csv")
        self.assertFalse(command_parser.parse_and_execute("")["ok"])

    def test_indices_routing(self):
        for cmd, expected in [
            ("indices", "sp500"),
            ("sp500", "sp500"),
            ("nasdaq", "nasdaq100"),
            ("dow", "dow30"),
            ("nikkei", "nikkei225"),
            ("omx", "omxs30"),
            ("indices nikkei225", "nikkei225"),
        ]:
            res = command_parser.parse_and_execute(cmd)
            self.assertTrue(res["ok"], cmd)
            self.assertEqual(res["view"], "indices")
            self.assertEqual(res["params"]["index"], expected)

    def test_direct_ticker_and_company_lookup(self):
        for cmd, expected in [
            ("AAPL", "AAPL"),
            ("Apple", "AAPL"),
            ("7203.T", "7203.T"),
            ("Toyota", "7203.T"),
            ("VOLV-B.ST", "VOLV-B.ST"),
            ("Volvo", "VOLV-B.ST"),
            ("nav AAPL", "AAPL"),
            ("nav Microsoft", "MSFT"),
        ]:
            res = command_parser.parse_and_execute(cmd)
            self.assertTrue(res["ok"], cmd)
            self.assertEqual(res["view"], "ticker")
            self.assertEqual(res["params"]["symbol"], expected)

    def test_implicit_active_symbol_context(self):
        ctx = {"activeSymbol": "AAPL"}
        cases = [
            ("income", "financials", {"statement": "income"}),
            ("balance", "financials", {"statement": "balance"}),
            ("cashflow", "financials", {"statement": "cashflow"}),
            ("financials", "financials", {"statement": "income"}),
            ("metrics", "metrics", {}),
            ("ratios", "overview", {"section": "ratios"}),
            ("overview", "overview", {}),
            ("dcf", "dcf", {}),
        ]
        for cmd, subtab, extra in cases:
            res = command_parser.parse_and_execute(cmd, ctx)
            self.assertTrue(res["ok"], cmd)
            self.assertEqual(res["view"], "ticker")
            self.assertEqual(res["params"]["symbol"], "AAPL")
            self.assertEqual(res["params"]["subtab"], subtab)
            for k, v in extra.items():
                self.assertEqual(res["params"][k], v)

        for raw_p, norm_p in [("1m", "1mo"), ("3mo", "3mo"), ("6m", "6mo"), ("ytd", "ytd"), ("1y", "1y"), ("5y", "5y"), ("max", "max")]:
            res = command_parser.parse_and_execute(raw_p, ctx)
            self.assertTrue(res["ok"], raw_p)
            self.assertEqual(res["params"]["symbol"], "AAPL")
            self.assertEqual(res["params"]["period"], norm_p)

        # Without activeSymbol, `income` errors and `overview` goes to market
        self.assertFalse(command_parser.parse_and_execute("income", {})["ok"])
        self.assertEqual(command_parser.parse_and_execute("overview", {})["view"], "market")

    def test_explicit_ticker_subtabs_and_charts(self):
        r1 = command_parser.parse_and_execute("AAPL income")
        self.assertEqual(r1["params"], {"symbol": "AAPL", "subtab": "financials", "statement": "income"})

        r2 = command_parser.parse_and_execute("balance sheet MSFT")
        self.assertEqual(r2["params"], {"symbol": "MSFT", "subtab": "financials", "statement": "balance"})

        r3 = command_parser.parse_and_execute("chart TSLA 5y")
        self.assertEqual(r3["params"], {"symbol": "TSLA", "subtab": "overview", "period": "5y"})

        r4 = command_parser.parse_and_execute("dcf NVDA")
        self.assertEqual(r4["params"], {"symbol": "NVDA", "subtab": "dcf"})

    def test_screener_wizard_and_one_line_grammar(self):
        wiz = command_parser.parse_and_execute("screen")
        self.assertEqual(wiz["action"], "wizard")
        self.assertEqual(wiz["wizard"], "screen")

        with patch("services.command_parser.run_screener", return_value={"source": "local", "count": 2, "results": []}) as mock_run:
            res = command_parser.parse_and_execute("screen japan pe<15 yield>3 sector:tech cap:large")
        self.assertTrue(res["ok"])
        self.assertEqual(res["view"], "screener")
        passed_filters = mock_run.call_args[0][0]
        self.assertEqual(passed_filters["country"], "japan")
        self.assertEqual(passed_filters["trailingPE"], {"lt": 15.0})
        self.assertEqual(passed_filters["dividendYield"], {"gt": 3.0})
        self.assertEqual(passed_filters["sector"], "Technology")
        self.assertEqual(passed_filters["cap"], "large")

        # Quoted multi-word wizard output from main.js
        with patch("services.command_parser.run_screener", return_value={"source": "local", "count": 1, "results": []}) as mock_run2:
            res2 = command_parser.parse_and_execute('screen country:"United States" sector:"Financial Services" roe>=15')
        self.assertTrue(res2["ok"])
        f2 = mock_run2.call_args[0][0]
        self.assertEqual(f2["country"], "United States")
        self.assertEqual(f2["sector"], "Financial Services")
        self.assertEqual(f2["returnOnEquity"], {"gte": 15.0})

    def test_dcf_wizard_and_inline_overrides(self):
        wiz = command_parser.parse_and_execute("dcf edit", {"activeSymbol": "AAPL"})
        self.assertEqual(wiz["action"], "wizard")
        self.assertEqual(wiz["wizard"], "dcf")
        self.assertEqual(wiz["params"]["symbol"], "AAPL")

        fake_dcf = {"available": True, "fair_value": 245.5, "fair_value_formatted": "$245.50", "upside_formatted": "+12.0%"}
        with patch("services.financials.compute_dcf", return_value=fake_dcf) as mock_dcf:
            res = command_parser.parse_and_execute("dcf growth 12 wacc 9 terminal 2.5", {"activeSymbol": "AAPL"})
        mock_dcf.assert_called_once_with("AAPL", growth_rate=12.0, discount_rate=9.0, terminal_growth_rate=2.5)
        self.assertTrue(res["ok"])
        self.assertEqual(res["view"], "ticker")
        self.assertEqual(res["params"]["subtab"], "dcf")
        self.assertEqual(res["params"]["dcf"]["fair_value"], 245.5)

    def test_compare_wizard_and_mutations(self):
        self.assertEqual(command_parser.parse_and_execute("compare")["wizard"], "compare")
        r1 = command_parser.parse_and_execute("compare AAPL MSFT NVDA")
        self.assertEqual(r1["view"], "compare")
        self.assertEqual(r1["params"]["tickers"], ["AAPL", "MSFT", "NVDA"])

        r2 = command_parser.parse_and_execute("compare add TSLA", {"compareTickers": ["AAPL", "MSFT"]})
        self.assertEqual(r2["params"]["tickers"], ["AAPL", "MSFT", "TSLA"])

        r3 = command_parser.parse_and_execute("compare remove MSFT", {"compareTickers": ["AAPL", "MSFT", "TSLA"]})
        self.assertEqual(r3["params"]["tickers"], ["AAPL", "TSLA"])

    def test_quick_quotes_and_fuzzy_financial_metrics(self):
        fake_quote = {
            "symbol": "AAPL", "name": "Apple Inc.", "price": 225.0,
            "price_formatted": "$225.00", "change_pct": 1.2, "change_pct_formatted": "+1.20%",
            "pe": 32.5, "pe_formatted": "32.50x", "market_cap_formatted": "$3.40T",
        }
        with patch("services.financials.get_quick_quote", return_value=fake_quote):
            r_price = command_parser.parse_and_execute("price AAPL")
            r_pe = command_parser.parse_and_execute("pe AAPL")
        self.assertEqual(r_price["action"], "output")
        self.assertIn("$225.00", r_price["message"])
        self.assertEqual(r_pe["action"], "output")
        self.assertIn("32.50x", r_pe["message"])

        fake_metric = {
            "symbol": "AAPL", "metric": "Total Revenue", "year": "2024",
            "values": [{"year": "2024", "value": 391e9, "formatted": "$391.00B"}],
            "text": "AAPL Total Revenue (2024): $391.00B",
        }
        with patch("services.financials.query_financial_metric", return_value=fake_metric) as mock_qm:
            r_rev = command_parser.parse_and_execute("revenue 2024 AAPL")
        mock_qm.assert_called_once_with("AAPL", "revenue", year="2024")
        self.assertEqual(r_rev["action"], "output")
        self.assertIn("$391.00B", r_rev["message"])

        with patch("services.financials.query_financial_metric", return_value=fake_metric) as mock_fcf:
            r_fcf = command_parser.parse_and_execute("AAPL fcf")
        mock_fcf.assert_called_once_with("AAPL", "fcf", year=None)
        self.assertTrue(r_fcf["ok"])


class TestFlaskApiRoutes(unittest.TestCase):
    def setUp(self):
        flask_app_module.app.config["TESTING"] = True
        self.client = flask_app_module.app.test_client()

    def _strict_json(self, resp):
        def reject_nan(val):
            raise AssertionError(f"Invalid JSON constant: {val}")
        return json.loads(resp.get_data(as_text=True), parse_constant=reject_nan)

    def test_shell_and_command_and_autocomplete_routes(self):
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)

        cmd_res = self.client.post("/api/command", json={"command": "AAPL"})
        self.assertEqual(cmd_res.status_code, 200)
        body = self._strict_json(cmd_res)
        self.assertEqual(body["view"], "ticker")
        self.assertEqual(body["params"]["symbol"], "AAPL")

        ac_res = self.client.get("/api/autocomplete?q=aap&limit=5")
        self.assertEqual(ac_res.status_code, 200)
        ac_body = self._strict_json(ac_res)
        self.assertIn("results", ac_body)
        self.assertIn("suggestions", ac_body)
        self.assertEqual(ac_body["results"][0]["cmd"], "AAPL")

    def test_market_sanitizes_nan_and_inf(self):
        dirty = {"indices": [{"price": float("nan"), "change_pct": float("inf")}], "movers": {}}
        with patch("routes.api.get_market_overview", return_value=dirty):
            res = self.client.get("/api/market")
        self.assertEqual(res.status_code, 200)
        body = self._strict_json(res)
        self.assertIsNone(body["indices"][0]["price"])
        self.assertIsNone(body["indices"][0]["change_pct"])

    def test_ticker_chart_and_dcf_routes(self):
        with patch("routes.api.get_ticker_dossier", return_value={"symbol": "AAPL", "snapshot": {"price": 225.0}}):
            res = self.client.get("/api/ticker/AAPL?period=1y")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self._strict_json(res)["symbol"], "AAPL")

        with patch("routes.api.get_ticker_dossier", return_value={"error": "Not found"}):
            res_404 = self.client.get("/api/ticker/ZZZZZZ")
        self.assertEqual(res_404.status_code, 404)

        with patch("routes.api.get_chart_data", return_value=[{"time": "2026-01-02", "open": 1, "high": 2, "low": 1, "close": 2, "volume": 100}]):
            chart_res = self.client.get("/api/ticker/AAPL/chart?period=5y")
        self.assertEqual(chart_res.status_code, 200)
        self.assertEqual(self._strict_json(chart_res)["period"], "5y")

        with patch("routes.api.compute_dcf", return_value={"available": True, "fair_value": 240.0}) as mock_dcf:
            dcf_res = self.client.post("/api/ticker/AAPL/dcf", json={"growth_rate": 12, "discount_rate": 9})
        self.assertEqual(dcf_res.status_code, 200)
        mock_dcf.assert_called_once_with("AAPL", fcf_base=None, growth_rate=12, discount_rate=9, terminal_growth_rate=None)

    def test_indices_screener_and_compare_routes(self):
        with patch("services.market_data.fetch_index_quote", return_value={"price": 38000.0, "change": 120.0, "change_pct": 0.32}):
            idx_res = self.client.get("/api/indices/nikkei225")
        self.assertEqual(idx_res.status_code, 200)
        idx_body = self._strict_json(idx_res)
        self.assertGreater(len(idx_body.get("constituents", [])), 200)

        bad_idx = self.client.get("/api/indices/not_an_index")
        self.assertEqual(bad_idx.status_code, 404)

        with patch("services.screener.yf.screen", side_effect=RuntimeError("offline")):
            scr_res = self.client.post("/api/screener", json={"country": "Japan", "trailingPE": {"lt": 15}})
        self.assertEqual(scr_res.status_code, 200)
        scr_body = self._strict_json(scr_res)
        self.assertEqual(scr_body["source"], "local")
        self.assertGreater(scr_body["count"], 0)

        cmp_bad = self.client.post("/api/compare", json={"tickers": []})
        self.assertEqual(cmp_bad.status_code, 400)

        with patch("routes.api.get_compare_data", return_value={"tickers": ["AAPL", "MSFT"], "rows": [], "data": {}}):
            cmp_ok = self.client.post("/api/compare", json={"tickers": ["aapl", "msft"]})
        self.assertEqual(cmp_ok.status_code, 200)
        self.assertEqual(self._strict_json(cmp_ok)["tickers"], ["AAPL", "MSFT"])


if __name__ == "__main__":
    unittest.main()
