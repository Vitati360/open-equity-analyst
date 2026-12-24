"""Run: python3 -m unittest discover tests"""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "plugins/equity-analyst/scripts"))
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


if __name__ == "__main__":
    unittest.main()
