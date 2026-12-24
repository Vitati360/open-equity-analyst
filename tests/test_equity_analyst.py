"""Run: python3 -m unittest discover tests"""
import copy
import http.server
import os
import sys
import threading
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "plugins/equity-analyst/scripts"))
import api  # noqa: E402
import facts  # noqa: E402
import report  # noqa: E402

PROFILE = {"ticker": "exm", "name": "Example & Sons", "exchange": "NYSE", "sector": "Industrials"}
METRICS = [
    {"section": "summaryFinancials", "label": "Summary", "metrics": [
        {"key": "revenue", "label": "Total Revenue", "unitClass": "MONETARY", "unit": None, "table": "Income"},
        {"key": "ebitdaMargin", "label": "EBITDA Margin", "unitClass": "DIMENSIONLESS", "unit": None, "calculated": True},
        {"key": "netDebt", "label": "Net Debt", "unitClass": "MONETARY", "unit": None, "calculated": True},
        {"key": "net_profit_to_parent", "label": "Net Profit", "unitClass": "MONETARY", "unit": None},
        {"key": "epsDiluted", "label": "EPS", "unitClass": "MONETARY_PER_SHARE", "unit": "unscaled"},
    ]},
    {"section": "segmentDetails", "label": "Segments", "metrics": [
        {"key": "pumps", "label": "Pumps", "unitClass": "MONETARY", "unit": None, "table": "Revenue by Segment"},
        {"key": "lost", "label": "Lost", "unitClass": "MONETARY", "unit": None, "table": None},
    ]},
    {"section": "operatingKpis", "label": "KPIs", "metrics": [
        {"key": "book_to_bill", "label": "Book-to-Bill", "unitClass": "DIMENSIONLESS", "unit": "unscaled"},
    ]},
]
FINANCIALS = {
    "displayCurrency": "USD",
    "documents": [{"form": "10-Q", "filedAt": "2026-11-05", "url": "https://www.sec.gov/new"},
                  {"form": "10-Q", "filedAt": "2025-11-06", "url": "https://www.sec.gov/old"}],
    "quarterlyReports": [
        {"fiscalYear": 2026, "fiscalPeriod": "Q3", "periodEnd": "2026-09-30", "filedAt": "2026-11-05",
         "summaryFinancials": {"revenue": 1100e6, "ebitdaMargin": 0.2, "netDebt": 90e6, "net_profit_to_parent": 5e6, "epsDiluted": 2.0},
         "segmentDetails": {"pumps": 600e6, "lost": 1}, "operatingKpis": {"book_to_bill": 1.05},
         "sources": {"main": 0, "other": {}}},
        {"fiscalYear": 2025, "fiscalPeriod": "Q3", "periodEnd": "2025-09-30", "filedAt": "2025-11-06",
         "summaryFinancials": {"revenue": 1000e6, "ebitdaMargin": 0.225, "netDebt": 100e6, "net_profit_to_parent": -5e6, "epsDiluted": 1.0},
         "segmentDetails": {"pumps": 500e6}, "operatingKpis": {"book_to_bill": 0.98},
         "sources": {"main": 1, "other": {"summaryFinancials": {"epsDiluted": None}}}},
    ],
}
GOOD = """## Summary
Revenue rose {{revenue.change}} to {{revenue.now}} in Q3 2026.
## Results
[[key-figures]]
Margin fell {{ebitdaMargin.change}}, per the 10-Q.
## Cash and debt
Net debt was {{netDebt.now}}.
## What to watch
- **Pumps.** Sales were {{seg1.1.now}}. Wrong if: they shrink in FY2027.
"""


def build(financials=FINANCIALS):
    return facts.build_earnings(PROFILE, METRICS, copy.deepcopy(financials))


class Facts(unittest.TestCase):
    def setUp(self):
        self.book = build()

    def shown(self, fact_id):
        return self.book["facts"][fact_id]["display"]

    def test_numbers_read_correctly(self):
        self.assertEqual(self.shown("revenue.now"), "$1.10bn")
        self.assertEqual(self.shown("revenue.change"), "10.0%")
        self.assertEqual(self.shown("ebitdaMargin.now"), "20.0%")
        self.assertEqual(self.shown("ebitdaMargin.change"), "-2.5 pp")
        self.assertEqual(self.shown("kpi.book_to_bill.now"), "1.05x")
        self.assertEqual(self.shown("epsDiluted.now"), "$2.00")

    def test_no_growth_from_a_loss(self):
        self.assertIn("net_profit_to_parent.prior", self.book["facts"])
        self.assertNotIn("net_profit_to_parent.change", self.book["facts"])

    def test_each_value_keeps_its_own_filing(self):
        self.assertEqual(self.book["facts"]["revenue.prior"]["sources"], [{"document": 1}])
        self.assertEqual(self.book["facts"]["revenue.change"]["sources"], [{"document": 0}, {"document": 1}])

    def test_unsourced_value_is_left_out_and_named(self):
        self.assertNotIn("epsDiluted.prior", self.book["facts"])
        self.assertNotIn("epsDiluted.change", self.book["facts"])
        self.assertTrue(any("EPS (Q3 2025)" in n for n in self.book["notes"]))

    def test_segment_without_a_table_is_left_out(self):
        labels = [r["label"] for t in self.book["tables"] for r in t["rows"]]
        self.assertIn("Pumps", labels)
        self.assertNotIn("Lost", labels)

    def test_api_without_source_links_names_the_filing_date(self):
        plain = copy.deepcopy(FINANCIALS)
        plain.pop("documents")
        for r in plain["quarterlyReports"]:
            r.pop("sources")
        book = build(plain)
        self.assertEqual(book["facts"]["revenue.now"]["sources"], [{"filedAt": "2026-11-05", "period": "Q3 2026"}])
        self.assertIn("filed 2026-11-05", report.render(GOOD, book))

    def test_no_comparable_quarter(self):
        with self.assertRaises(ValueError):
            build({**FINANCIALS, "quarterlyReports": FINANCIALS["quarterlyReports"][:1]})


class Check(unittest.TestCase):
    def setUp(self):
        self.book = build()

    def refused(self, sentence, reason):
        found = report.check(GOOD + "\n" + sentence, self.book)
        self.assertTrue(any(reason in p for p in found), found)

    def test_good_draft_passes(self):
        self.assertEqual(report.check(GOOD, self.book), [])

    def test_typed_numbers(self):
        for text in ("Revenue was $1.1bn.", "Margin rose 5%.", "It grew 3x.", "In 1999 it began."):
            self.refused(text, "typed number")

    def test_amounts_in_words(self):
        self.refused("Profit doubled.", "in words")
        self.refused("Revenue was over a billion.", "in words")

    def test_unknown_fact_and_table(self):
        self.refused("{{revenue.next}}", "unknown fact")
        self.refused("[[estimates]]", "no table")

    def test_unclosed_fact(self):
        self.refused("Revenue was {{revenue.now", "not closed")

    def test_wrong_direction(self):
        self.refused("Revenue fell {{revenue.change}}.", "opposite")
        self.refused("Net debt rose by {{netDebt.change}}.", "opposite")

    def test_topics_without_data(self):
        self.refused("Revenue beat consensus.", "does not cover")
        self.refused("Management said demand was strong.", "does not cover")

    def test_missing_section(self):
        self.assertTrue(any("What to watch" in p for p in report.check(GOOD.split("## What")[0], self.book)))


class Render(unittest.TestCase):
    def setUp(self):
        self.page = report.render(GOOD, build())

    def test_facts_filled_with_links(self):
        self.assertIn("$1.10bn", self.page)
        self.assertIn('href="https://www.sec.gov/new"', self.page)
        self.assertNotIn("{{", self.page)

    def test_minus_sign_dropped_after_fell(self):
        self.assertIn("Margin fell 2.5 pp", self.page)

    def test_text_is_escaped(self):
        self.assertIn("Example &amp; Sons", self.page)
        page = report.render(GOOD + "\n<script>alert()</script>", build())
        self.assertNotIn("<script>", page)

    def test_disclaimer_is_always_there(self):
        self.assertIn("Not investment advice", self.page.split("<h2>")[0])  # before the first section
        self.assertIn("not liable for any loss", self.page)

    def test_both_disclaimer_files_match(self):
        root = Path(__file__).parent.parent
        for name in ("DISCLAIMER.md", "LICENSE"):
            self.assertEqual((root / name).read_text(encoding="utf-8"), (root / "plugins/equity-analyst" / name).read_text(encoding="utf-8"))

    def test_only_https_links(self):
        unsafe = copy.deepcopy(FINANCIALS)
        unsafe["documents"][0]["url"] = "javascript:alert()"
        self.assertNotIn("javascript:", report.render(GOOD, build(unsafe)))


def year(number, revenue, margin, buyback, main):
    return {"fiscalYear": number, "fiscalPeriod": "FY", "periodEnd": "%d-12-31" % number, "filedAt": "%d-02-10" % (number + 1),
            "summaryFinancials": {"revenue": revenue, "ebitdaMargin": margin, "shareBuybacks": buyback},
            "segmentDetails": {"pumps": revenue * 0.3, "valves": revenue * 0.1, "total": revenue, "a": revenue * 0.6, "b": revenue * 0.4, "c": revenue * 0.6, "d": revenue * 0.4},
            "sources": {"main": main, "other": {}}}


class Snapshot(unittest.TestCase):
    def setUp(self):
        self.metrics = copy.deepcopy(METRICS)
        self.metrics[0]["metrics"].append({"key": "shareBuybacks", "label": "Share Buybacks", "unitClass": "MONETARY", "unit": None})
        money = {"unitClass": "MONETARY", "unit": None}
        self.metrics[1]["metrics"] = [
            {"key": "pumps", "label": "Pumps", "table": "Sales by Region", **money},
            {"key": "valves", "label": "Valves", "table": "Sales by Region", **money},
            {"key": "a", "label": "A", "table": "Sales by Product", **money}, {"key": "b", "label": "B", "table": "Sales by Product", **money},
            {"key": "c", "label": "A", "table": "Sales by Product (Details)", **money}, {"key": "d", "label": "B", "table": "Sales by Product (Details)", **money},
        ]
        self.financials = {"displayCurrency": "USD", "documents": FINANCIALS["documents"], "annualReports": [
            year(2025, 1210e6, 0.22, -40e6, 0), year(2024, 900e6, 0.1, -30e6, 1), year(2023, 1000e6, 0.2, -20e6, 1), year(2021, 10e6, 0.2, 0, 1)]}
        self.book = facts.build_snapshot(PROFILE, self.metrics, self.financials)

    def test_yearly_growth(self):
        self.assertEqual(self.book["facts"]["revenue.change"]["display"], "10.0% a year")
        self.assertEqual(self.book["facts"]["ebitdaMargin.change"]["display"], "2.0 pp")

    def test_stops_at_a_missing_year(self):
        self.assertEqual(self.book["prior"], "FY2023")
        self.assertNotIn("revenue.2021", self.book["facts"])

    def test_partial_table_is_named_and_comes_last(self):
        titles = [t["title"] for t in self.book["tables"] if t["id"].startswith("segments")]
        self.assertEqual(titles, ["Sales by Product", "Sales by Region (part of the company only)"])

    def test_money_paid_out_reads_naturally(self):
        self.assertEqual(self.book["facts"]["shareBuybacks.2025"]["display"], "-$40.0m")
        draft = "\n".join("## " + s for s in self.book["requiredSections"]) + "\nIt spent {{shareBuybacks.2025}} on buybacks."
        self.assertEqual(report.check(draft, self.book), [])
        page = report.render(draft, self.book)
        self.assertIn("It spent $40.0m", page)
        self.assertIn("Example &amp; Sons: company snapshot", page)

    def test_one_year_is_not_enough(self):
        with self.assertRaises(ValueError):
            facts.build_snapshot(PROFILE, self.metrics, {**self.financials, "annualReports": self.financials["annualReports"][:1]})


def peer(ticker, margin, growth=0.1, leverage=1.0, end="2025-12-31", ebitda=10e6, subsector="Machinery", country="us"):
    profile = {"ticker": ticker, "name": ticker.upper() + " Inc", "country": country, "subsector": subsector}
    rows = [{"key": k, "label": k, "unitClass": "DIMENSIONLESS", "unit": u} for k, u in
            (("ebitdaMargin", None), ("revenueYoYGrowth", None), ("netDebtToEbitda", "unscaled"))]
    values = {"revenue": 100e6, "ebitda": ebitda, "ebitdaMargin": margin, "revenueYoYGrowth": growth, "netDebtToEbitda": leverage}
    return profile, [{"section": "summaryFinancials", "metrics": rows}], {
        "documents": [{"form": "10-K", "filedAt": "2026-02-10", "url": "https://www.sec.gov/" + ticker}],
        "annualReports": [{"fiscalYear": int(end[:4]), "fiscalPeriod": "FY", "periodEnd": end, "summaryFinancials": values,
                           "sources": {"main": 0, "other": {}}}]}


class Peers(unittest.TestCase):
    def shown(self, book, fact_id):
        return book["facts"][fact_id]["display"]

    def test_median_leaves_out_the_subject(self):
        book = facts.build_peers([peer("aa", 0.5), peer("bb", 0.1), peer("cc", 0.2), peer("dd", 0.4)])
        self.assertEqual(self.shown(book, "peers.ebitdaMargin"), "20.0%")
        self.assertEqual(self.shown(book, "aa.ebitdaMargin.gap"), "30.0 pp above")
        self.assertEqual(self.shown(book, "aa.ebitdaMargin.rank"), "highest of 4")

    def test_middle_and_last_rank(self):
        book = facts.build_peers([peer("aa", 0.2, leverage=0.5), peer("bb", 0.1, leverage=1), peer("cc", 0.3, leverage=2)])
        self.assertEqual(self.shown(book, "aa.ebitdaMargin.rank"), "2nd highest of 3")
        self.assertEqual(self.shown(book, "aa.netDebtToEbitda.rank"), "lowest of 3")
        self.assertEqual(self.shown(book, "aa.netDebtToEbitda.gap"), "1.00x below")

    def test_equal_reads_as_level(self):
        book = facts.build_peers([peer("aa", 0.2), peer("bb", 0.2)])
        self.assertEqual(self.shown(book, "aa.ebitdaMargin.gap"), "level with")

    def test_one_peer_has_no_median(self):
        book = facts.build_peers([peer("aa", 0.2), peer("bb", 0.1)])
        self.assertNotIn("Peer median", str(book["tables"]))

    def test_nearest_year_is_used_and_a_distant_one_left_out(self):
        near, far = peer("bb", 0.1, end="2026-06-30"), peer("cc", 0.1, end="2023-12-31")
        book = facts.build_peers([peer("aa", 0.2), near, far])
        self.assertEqual(book["prior"], "BB")
        self.assertTrue(any("CC Inc was left out" in n for n in book["notes"]))
        self.assertTrue(any("end at different times" in n for n in book["notes"]))

    def test_no_debt_ratio_without_positive_ebitda(self):
        book = facts.build_peers([peer("aa", 0.2), peer("bb", -0.1, ebitda=-1e6)])
        self.assertNotIn("bb.netDebtToEbitda", book["facts"])
        self.assertTrue(any("BB Inc had no positive EBITDA" in n for n in book["notes"]))

    def test_same_ticker_in_two_countries(self):
        book = facts.build_peers([peer("ew", 0.2), peer("ew", 0.1, country="ph")])
        self.assertEqual(self.shown(book, "ew.ebitdaMargin"), "20.0%")
        self.assertEqual(self.shown(book, "ew-ph.ebitdaMargin"), "10.0%")

    def test_other_industry_is_named(self):
        book = facts.build_peers([peer("aa", 0.2), peer("bb", 0.1, subsector="Retail")])
        self.assertTrue(any("different industry group" in n for n in book["notes"]))

    def test_nobody_left(self):
        with self.assertRaisesRegex(ValueError, "BB Inc was left out"):
            facts.build_peers([peer("aa", 0.2), peer("bb", 0.1, end="2020-12-31")])

    def test_long_runs_of_sources_are_shortened(self):
        book = facts.build_peers([peer("aa", 0.2), peer("bb", 0.1), peer("cc", 0.3), peer("dd", 0.4)])
        draft = "\n".join("## " + s for s in book["requiredSections"]) + "\nIt is {{aa.ebitdaMargin.gap}} the median."
        self.assertIn('<sup><a href="#s1">1</a>–<a href="#s4">4</a></sup>', report.render(draft, book))

    def test_each_company_links_to_its_own_filing(self):
        book = facts.build_peers([peer("aa", 0.2, growth=-0.05), peer("bb", 0.1)])
        draft = "\n".join("## " + s for s in book["requiredSections"])
        draft += "\n[[growth]]\nSales fell {{aa.revenueYoYGrowth}}. BB earned {{bb.ebitdaMargin}}."
        self.assertEqual(report.check(draft, book), [])
        page = report.render(draft, book)
        self.assertIn("Sales fell 5.0%", page)
        self.assertIn('<a href="https://www.sec.gov/bb" rel="noopener">BB Inc 10-K filed', page)
        self.assertTrue(report.check(draft + "\nSales rose {{aa.revenueYoYGrowth}}.", book))


class Trends(unittest.TestCase):
    def build(self, **changes):
        money = {"unitClass": "MONETARY", "unit": None}
        metrics = [
            {"section": "summaryFinancials", "metrics": [{"key": "revenue", "label": "Revenue", **money}]},
            {"section": "segmentDetails", "metrics": [
                {"key": "a", "label": "Service", "table": "Sales by Segment", **money},
                {"key": "b", "label": "Equipment", "table": "Sales by Segment", **money},
                {"key": "t", "label": "Total Sales", "table": "Sales by Segment", **money},
                {"key": "x", "label": "Service", "table": "Other income by Segment", **money},
                {"key": "pa", "label": "Service", "table": "Operating profit by Segment", **money},
                {"key": "pb", "label": "Equipment", "table": "Operating profit by Segment", **money}]},
            {"section": "operatingKpis", "metrics": [
                {"key": "units", "label": "Units", "table": "Network", "unitClass": "COUNT", "unit": "unscaled"},
                {"key": "new", "label": "New KPI", "table": "Network", "unitClass": "COUNT", "unit": "unscaled"}]}]
        reports = []
        for y, a, b, pa, pb, units in ((2025, 70e6, 40e6, 21e6, 2e6, 1200), (2024, 60e6, 45e6, 15e6, 3e6, 1100), (2023, 50e6, 50e6, 10e6, 5e6, 1000)):
            reports.append({"fiscalYear": y, "fiscalPeriod": "FY", "periodEnd": "%d-12-31" % y,
                            "summaryFinancials": {"revenue": a + b}, "sources": {"main": 0, "other": {}},
                            "segmentDetails": {"a": a, "b": b, "t": a + b, "x": 1e6, "pa": pa, "pb": pb},
                            "operatingKpis": {"units": units, **({"new": 5} if y == 2025 else {})}})
        for (index, section, key), value in changes.get("change", {}).items():
            reports[index][section][key] = value
        if changes.get("no_tables"):
            for m in metrics[1]["metrics"]:
                m["table"] = None
        return facts.build_trends(PROFILE, metrics, {"displayCurrency": "USD", "documents": FINANCIALS["documents"], "annualReports": reports})

    def test_share_points_and_margin(self):
        book = self.build()
        shown = lambda i: book["facts"][i]["display"]
        self.assertEqual((shown("seg1.1.share2023"), shown("seg1.1.share2025")), ("50.0%", "63.6%"))
        self.assertEqual((shown("seg1.1.points"), shown("seg1.2.points")), ("+20.0 pp", "-10.0 pp"))  # company grew 10%
        self.assertEqual((shown("margin1.1.2023"), shown("margin1.1.2025"), shown("margin1.1.change")), ("20.0%", "30.0%", "10.0 pp"))
        self.assertEqual(next(t for t in book["tables"] if t["id"] == "margins")["title"], "Operating profit margin by segment")

    def test_total_is_not_a_part(self):
        mix = next(t for t in self.build()["tables"] if t["id"] == "mix-1")
        self.assertEqual([r["label"] for r in mix["rows"]], ["Service", "Equipment"])

    def test_short_kpi_history_is_left_out(self):
        kpis = next(t for t in self.build()["tables"] if t["id"] == "kpis")
        self.assertEqual([r["label"] for r in kpis["rows"]], ["Units"])

    def test_sudden_change_is_pointed_out(self):
        self.assertFalse(any("Sudden change" in n for n in self.build()["notes"]))
        book = self.build(change={(0, "segmentDetails", "a"): 100e6, (0, "segmentDetails", "b"): 10e6})
        self.assertTrue(any("Service in FY2025; Equipment in FY2025" in n for n in book["notes"]))

    def test_overlapping_rows_are_pointed_out(self):
        book = self.build(change={(0, "segmentDetails", "a"): 90e6})
        self.assertTrue(any("Rows overlap" in n for n in book["notes"]))

    def test_without_table_names_only_kpis_are_left(self):
        book = self.build(no_tables=True)
        self.assertEqual([t["id"] for t in book["tables"]], ["kpis"])
        self.assertEqual(book["requiredSections"], ["In short", "KPIs", "What to watch"])
        self.assertTrue(any("does not say which table" in n for n in book["notes"]))

    def test_added_must_be_positive(self):
        book = self.build()
        draft = "\n".join("## " + s for s in book["requiredSections"]) + "\nService added {{seg1.1.points}}."
        self.assertEqual(report.check(draft, book), [])
        self.assertTrue(report.check(draft + "\nEquipment added {{seg1.2.points}}.", book))


class Display(unittest.TestCase):
    def test_kpi_units(self):
        show = lambda *a: facts.display(a[0], a[1], "unscaled", "USD", a[2])
        self.assertEqual(show(20.744, "MONETARY_PER_SHARE", "Yield (cents/RPM)"), "20.74 cents")
        self.assertEqual(show(2.3, "MONETARY_PER_SHARE", "Fuel price ($/gallon)"), "$2.30")
        self.assertEqual(show(3104000, "MONETARY_PER_SHARE", "Average Unit Volume ($)"), "$3.1m")
        self.assertEqual(show(298045, "COUNT", "Seat Miles (millions)"), "298,045 million")
        self.assertEqual(show(69.816, "NUMBER", "Fuel Efficiency"), "69.82")


def valued(price=10.0, currency="USD", sector="Industrials", quarters=4, **last):
    money = {"unitClass": "MONETARY", "unit": None}
    keys = ("revenue", "ebitda", "ebit", "net_profit_to_parent", "freeCashFlow", "netDebt", "nonControllingInterest", "preferredStock")
    metrics = [{"section": "summaryFinancials", "metrics": [{"key": k, "label": k, **money} for k in keys]
                + [{"key": "sharesDiluted", "label": "Diluted", "unitClass": "SHARES", "unit": None}]}]

    def period(y, p, end, scale, shares):
        return {"fiscalYear": y, "fiscalPeriod": p, "periodEnd": end, "sources": {"main": 0, "other": {}}, "summaryFinancials": {
            "revenue": 100e6 * scale, "ebitda": 20e6 * scale, "ebit": 16e6 * scale, "net_profit_to_parent": 10e6 * scale,
            "freeCashFlow": 8e6 * scale, "netDebt": 50e6, "nonControllingInterest": 5e6, "sharesDiluted": shares}}
    # The company split its shares 4 for 1 before the newest quarter.
    q = [period(2026, "Q2", "2026-06-30", 0.3, 40e6), period(2026, "Q1", "2026-03-31", 0.3, 10e6),
         period(2025, "Q4", "2025-12-31", 0.3, 10e6), period(2025, "Q3", "2025-09-30", 0.3, 10e6)][:quarters]
    if q:
        q[0]["summaryFinancials"].update(last)
    years = [period(y, "FY", "%d-12-31" % y, 1, 10e6) for y in (2025, 2024, 2023)]
    return facts.build_valuation({**PROFILE, "sector": sector}, metrics, {
        "displayCurrency": "USD", "documents": FINANCIALS["documents"], "annualReports": years, "quarterlyReports": q}, price, currency, "2026-12-24")


class Valuation(unittest.TestCase):
    def test_multiples_use_newest_shares_and_twelve_months(self):
        book = valued()
        shown = lambda i: book["facts"][i]["display"]
        self.assertEqual(shown("marketCap"), "$400.0m")  # 40m shares after the split
        self.assertEqual(shown("ev"), "$455.0m")
        self.assertEqual((shown("pe"), shown("evEbitda"), shown("fcfYield")), ("33.3x", "19.0x", "2.4%"))

    def test_full_year_is_used_when_a_quarter_is_missing(self):
        book = valued(quarters=3)
        self.assertEqual(book["period"], "FY2025")
        self.assertEqual(book["facts"]["pe"]["display"], "10.0x")

    def test_growth_matches_the_constant_growth_formula(self):
        for rate in facts.DISCOUNT_RATES:  # growing at the terminal rate throughout has a one-line answer
            worth = 100 * 1.025 / (rate - 0.025)
            self.assertAlmostEqual(facts.present_value(100, 0.025, rate), worth, places=6)
            self.assertAlmostEqual(facts.implied_growth(worth, 100, rate), 0.025, places=9)

    def test_higher_price_assumes_more_growth(self):
        low, high = (valued(price=p)["facts"]["fcf.growth10"]["value"] for p in (5.0, 10.0))
        self.assertLess(low, high)
        self.assertIsNone(facts.implied_growth(1e15, 1, 0.1))

    def test_losses_are_left_out_not_shown_as_multiples(self):
        book = valued(net_profit_to_parent=-50e6, freeCashFlow=-50e6)
        self.assertNotIn("pe", book["facts"])
        self.assertNotIn("fcf.growth10", book["facts"])
        self.assertIn("fcfAverage.growth10", book["facts"])
        self.assertTrue(any("Price / earnings (zero or negative)" in n for n in book["notes"]))

    def test_refuses_what_it_cannot_do(self):
        for bad in ({"currency": "EUR"}, {"price": 0.0}, {"price": float("nan")}, {"sector": "Banking"}, {"sharesDiluted": None}):
            with self.assertRaises(ValueError):
                valued(**bad)

    def test_report_names_the_price_and_its_limits(self):
        book = valued()
        draft = "\n".join("## " + s for s in book["requiredSections"]) + "\nAt a share price of {{price}} the market assumes {{fcf.growth10}}."
        self.assertEqual(report.check(draft, book), [])
        page = report.render(draft, book)
        self.assertIn("not a price target", page.split("<h2>")[0])
        self.assertIn("entered by the user on 2026-12-24", page)
        for words in ("The shares look cheap.", "Fair value is higher.", "The stock is undervalued.", "Investors should buy.", "There is upside."):
            self.assertTrue(report.check(draft + "\n" + words, book), words)

    def test_no_report_gives_advice(self):
        for words in ("The stock is overvalued.", "We recommend buying.", "Hold the shares."):
            self.assertTrue(report.check(GOOD + "\n" + words, build()), words)


def lens(price=None, currency="USD", sector="Industrials", count=10, last=None, balance=True):
    money = {"unitClass": "MONETARY", "unit": None}
    share = {"unitClass": "DIMENSIONLESS", "unit": None}
    metrics = [{"section": "summaryFinancials", "metrics": [{"key": k, "label": k, **money} for k in (
        "revenue", "net_profit_to_parent", "freeCashFlow", "dividendsPaidCf", "equity", "totalDebt", "netDebt", "inventory")]
        + [{"key": k, "label": k, **share} for k in ("roe", "roic")]
        + [{"key": "epsDiluted", "label": "EPS", "unitClass": "MONETARY_PER_SHARE", "unit": "unscaled"},
           {"key": "sharesDiluted", "label": "Shares", "unitClass": "SHARES", "unit": None}]},
        {"section": "balanceSheet", "metrics": [{"key": k, "label": k, **money} for k in ("totalCurrentAssets", "totalCurrentLiabilities")]}]
    reports = []
    for n in range(count):  # n years ago; profit grows 15% a year
        profit = 100e6 / 1.15 ** n
        reports.append({"fiscalYear": 2025 - n, "fiscalPeriod": "FY", "periodEnd": "%d-12-31" % (2025 - n), "sources": {"main": 0, "other": {}},
                        "summaryFinancials": {"revenue": profit * 10, "net_profit_to_parent": profit, "freeCashFlow": profit, "dividendsPaidCf": -1e6,
                                              "equity": 500e6, "totalDebt": 100e6, "netDebt": 50e6, "inventory": 10e6, "roe": 0.2, "roic": 0.15,
                                              "epsDiluted": profit / 10e6, "sharesDiluted": 10e6},
                        "balanceSheet": {"totalCurrentAssets": 300e6, "totalCurrentLiabilities": 100e6} if balance else {}})
    for (years_ago, key), value in (last or {}).items():
        reports[years_ago]["summaryFinancials"][key] = value
    return facts.build_lens({**PROFILE, "sector": sector}, metrics, {
        "displayCurrency": "USD", "documents": FINANCIALS["documents"], "annualReports": reports, "quarterlyReports": []}, price, currency, "2026-12-24")


class Lens(unittest.TestCase):
    def result(self, book, name):
        return book["facts"][name + ".result"]["display"]

    def test_strong_company_meets_everything(self):
        book = lens(price=60.0)  # worth 600m: about 7x average earnings, 1.2x book, 6x profit
        self.assertEqual([book["facts"][n + ".met"]["display"] for n in ("graham", "buffett", "lynch")], ["7 of 7", "5 of 5", "4 of 4"])

    def test_without_a_price_those_tests_are_not_run(self):
        book = lens()
        self.assertEqual(self.result(book, "graham.pe"), "Not tested: no price entered")
        self.assertEqual(book["facts"]["graham.met"]["display"], "5 of 5")

    def test_high_price_misses_only_price_tests(self):
        book = lens(price=600.0)
        self.assertEqual([self.result(book, n) for n in ("graham.pe", "graham.pb", "lynch.peg", "graham.currentRatio")], ["Not met"] * 3 + ["Met"])

    def test_loss_year(self):
        book = lens(last={(3, "net_profit_to_parent"): -5e6})
        self.assertEqual(book["facts"]["graham.profitYears"]["display"], "9 of 10 years")
        self.assertEqual((self.result(book, "graham.profitYears"), self.result(book, "buffett.steady")), ("Not met", "Not met"))

    def test_missing_data_is_never_a_fail(self):
        book = lens(count=4, balance=False)
        for name in ("graham.currentRatio", "graham.profitYears", "graham.epsGrowth", "buffett.roe", "lynch.growth"):
            self.assertTrue(self.result(book, name).startswith("Not tested"), name)
        book = lens(last={(2, "dividendsPaidCf"): None})
        self.assertTrue(self.result(book, "graham.dividendYears").startswith("Not tested"))

    def test_no_per_share_growth_across_a_split(self):
        book = lens(last={(n, "sharesDiluted"): 40e6 for n in range(3)})
        self.assertIn("split or merger", self.result(book, "graham.epsGrowth"))

    def test_shrinking_profit_misses_the_growth_tests(self):
        book = lens(price=60.0, last={(0, "net_profit_to_parent"): 10e6})
        self.assertEqual((self.result(book, "lynch.growth"), self.result(book, "lynch.peg")), ("Not met", "Not met"))

    def test_negative_equity_is_not_scored(self):
        book = lens(price=60.0, last={(0, "equity"): -1e6})
        self.assertEqual((self.result(book, "graham.pb"), self.result(book, "lynch.debt")), ("Not tested: equity is negative",) * 2)

    def test_utilities_and_banks(self):
        self.assertIn("utilities", self.result(lens(sector="Utilities"), "graham.currentRatio"))
        with self.assertRaises(ValueError):
            lens(sector="Banking")

    def test_nobody_real_is_quoted(self):
        book = lens()
        draft = "\n".join("## " + s for s in book["requiredSections"]) + "\nIt met {{graham.met}} tests."
        self.assertEqual(report.check(draft, book), [])
        self.assertIn("not reviewed or endorsed", report.render(draft, book).split("<h2>")[0])
        for words in ("Buffett would like it.", "Warren Buffett loves such firms.", "Lynch buys these."):
            self.assertTrue(report.check(draft + "\n" + words, book), words)


class Key(unittest.TestCase):
    """The API key goes to the Vitati360 API and nowhere else."""

    def test_redirect_does_not_carry_the_key_away(self):
        seen = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):
                seen.append(self.path)
                self.send_response(302)
                self.send_header("Location", "http://localhost:%d/elsewhere" % self.server.server_port)
                self.end_headers()

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with mock.patch.dict(os.environ, {"VITATI360_API_KEY": "dummy", "VITATI360_API_BASE": "http://127.0.0.1:%d" % server.server_port}):
            with self.assertRaises(api.ApiError):
                api.get("/start")
        self.assertEqual(seen, ["/start"])

    def test_key_is_not_sent_unencrypted(self):
        with mock.patch.dict(os.environ, {"VITATI360_API_KEY": "dummy", "VITATI360_API_BASE": "http://example.com"}):
            with self.assertRaisesRegex(api.ApiError, "https"):
                api.get("/start")

    def test_refused_key_message_names_where_the_key_came_from(self):
        with mock.patch.dict(os.environ, {"VITATI360_API_KEY": "dummy", "VITATI360_API_BASE": "http://127.0.0.1:1"}):
            text = api._refused()
            self.assertIn("unset", text)
            self.assertIn("http://127.0.0.1:1", text)
            self.assertNotIn("dummy", text)
        with mock.patch.dict(os.environ):
            os.environ.pop("VITATI360_API_KEY", None)
            os.environ.pop("VITATI360_API_BASE", None)
            self.assertIn("login", api._refused())

    def test_ticker_cannot_change_the_address(self):
        self.assertEqual(api.company_path("../a?b", "us"), "/company/us/..%2Fa%3Fb")


class Review(unittest.TestCase):
    def test_rounding_at_the_edges(self):
        show = lambda v, c="MONETARY": facts.display(v, c, None, "USD")
        self.assertEqual([show(v) for v in (999_999_999, 999_900_000, 999_960, 999_999.7, 1e12 - 1)],
                         ["$1.00bn", "$999.9m", "$999,960", "$1.0m", "$1.00tn"])
        self.assertEqual((show(-0.0001, "DIMENSIONLESS"), show(-0.004, "MONETARY_PER_SHARE")), ("0.0%", "$0.00"))

    def test_no_per_share_change_across_a_split(self):
        split = copy.deepcopy(FINANCIALS)
        split["quarterlyReports"][1]["sources"] = {"main": 1, "other": {}}
        self.assertIn("epsDiluted.change", build(split)["facts"])
        for r, shares in zip(split["quarterlyReports"], (40e6, 10e6)):
            r["summaryFinancials"]["sharesDiluted"] = shares
        book = build(split)
        self.assertNotIn("epsDiluted.change", book["facts"])
        self.assertTrue(any("split or a merger" in n for n in book["notes"]))

    def test_verb_at_the_end_of_the_line_above(self):
        self.assertTrue(any("opposite" in p for p in report.check(GOOD + "\nThe margin rose\n{{ebitdaMargin.change}}.", build())))

    def test_names_with_digits(self):
        book = build()
        book["company"] = {**book["company"], "name": "3M Company"}
        self.assertEqual(report.check(GOOD + "\n3M sold more after COVID-19.", book), [])
        self.assertTrue(report.check(GOOD + "\nIt sold 3M units and 4M more.", book))

    def test_more_advice_wording(self):
        for words in ("We rate it a buy.", "A buying opportunity.", "Investors should accumulate.", "Profit rose twofold."):
            self.assertTrue(report.check(GOOD + "\n" + words, build()), words)


if __name__ == "__main__":
    unittest.main()
