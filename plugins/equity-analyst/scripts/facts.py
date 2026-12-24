"""Turns API data into facts: values with an id, a display text and a source.

The writer (an AI) refers to a fact by id. Only this file decides how a number
reads, so a number in a report cannot be mistyped.
"""

import re
from datetime import date
from statistics import median

SUMMARY = "summaryFinancials"
SEGMENTS = "segmentDetails"
KPIS = "operatingKpis"

EARNINGS_METRICS = [
    "revenue", "grossProfit", "grossMargin", "ebitda", "ebitdaMargin", "ebit", "ebitMargin",
    "net_profit_to_parent", "epsDiluted", "cashFromOperations", "capitalExpenditure",
    "freeCashFlow", "cashAndEquivalents", "totalDebt", "netDebt",
]
SNAPSHOT_YEARS = 5
SNAPSHOT_TABLES = [
    ("growth", "Growth", ["revenue", "ebitda", "net_profit_to_parent", "epsDiluted"]),
    ("profitability", "Profitability", ["grossMargin", "ebitdaMargin", "ebitMargin", "netProfitMargin", "roic", "roe"]),
    ("cash", "Cash", ["cashFromOperations", "capitalExpenditure", "freeCashFlow", "fcfConversion", "dividendsPaidCf", "shareBuybacks"]),
    ("debt", "Debt", ["cashAndEquivalents", "totalDebt", "netDebt", "netDebtToEbitda", "eBITDAInterestExpenseX"]),
]
TREND_METRICS = ["revenue", "ebitdaMargin", "freeCashFlow"]
TREND_QUARTERS = 5
PEER_YEARS = 3  # years to ask for, so an earlier year is there when the newest is not filed
MAX_PEERS = 8
PEER_TABLES = [
    ("growth", "Growth", [("revenueYoYGrowth", "Revenue, 1 year"), ("revenue3yrCagr", "Revenue, 3 years, a year"), ("ebitda3yrCagr", "EBITDA, 3 years, a year")]),
    ("profitability", "Profitability", [("grossMargin", "Gross margin"), ("ebitdaMargin", "EBITDA margin"), ("ebitMargin", "EBIT margin"), ("roic", "ROIC"), ("roe", "ROE")]),
    ("cash", "Cash", [("fcfMargin", "FCF / revenue"), ("fcfConversion", "FCF / EBITDA"), ("capexRevenue", "Capex / revenue")]),
    ("debt", "Debt", [("netDebtToEbitda", "Net debt / EBITDA"), ("eBITDAInterestExpenseX", "EBITDA / interest")]),
]
GROWTH_RATES = {"revenueYoYGrowth", "revenue3yrCagr", "ebitda3yrCagr"}
# Say nothing useful when EBITDA is zero or negative.
NEEDS_EBITDA = {"netDebtToEbitda", "fcfConversion"}
# Stored as negative because money leaves the company.
OUTFLOWS = {"dividendsPaidCf", "shareBuybacks"}
MAX_TABLES = 5
MAX_ROWS = 10

SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥", "INR": "₹"}


def _scaled(value):
    size = abs(value)
    for limit, suffix in ((1e12, "tn"), (1e9, "bn"), (1e6, "m")):
        if size >= limit:
            return "{:,.{d}f}{s}".format(size / limit, d=1 if suffix == "m" else 2, s=suffix)
    return "{:,.0f}".format(size)


def display(value, unit_class, unit, currency, label=""):
    sign = "-" if value < 0 else ""
    if unit_class == "MONETARY_PER_SHARE" and "cents" in label.lower():
        return "%s%.2f cents" % (sign, abs(value))
    money = SYMBOLS.get(currency, (currency or "") + " ")
    if unit_class in ("MONETARY", "MONETARY_PER_SHARE") and (unit_class == "MONETARY" or abs(value) >= 1e6):
        return sign + money + _scaled(value)
    if unit_class == "MONETARY_PER_SHARE" and abs(value) < 1e6:
        return "%s%s%.2f" % (sign, money, abs(value))
    if unit_class == "DIMENSIONLESS":
        return "%s%.2fx" % (sign, abs(value)) if unit == "unscaled" else "%s%.1f%%" % (sign, abs(value) * 100)
    if unit_class == "DAYS":
        return "%s%.0f days" % (sign, abs(value))
    text = sign + (_scaled(value) if abs(value) >= 1e6 else ("{:,.0f}" if value == int(value) else "{:,.2f}").format(abs(value)))
    if "(million" in label.lower():
        text += " million"
    return text + (" " + unit if unit and unit != "unscaled" else "")


def period_name(report):
    if report["fiscalPeriod"] == "FY":
        return "FY%s" % report["fiscalYear"]
    return "%s %s" % (report["fiscalPeriod"], report["fiscalYear"])


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


class FactBook:
    def __init__(self, financials, metric_sections):
        self.currency = financials.get("displayCurrency") or financials.get("reportedCurrency")
        self.documents = financials.get("documents") or []
        self.facts = {}
        self.unsourced = set()
        self.meta = {}
        for section in metric_sections:
            rows = self.meta.setdefault(section["section"], {})
            for metric in section["metrics"]:
                # A metric can be listed twice; the entry naming its table says more.
                if metric["key"] not in rows or metric.get("table"):
                    rows[metric["key"]] = metric

    def _source(self, report, section, key):
        sources = report.get("sources")
        if sources:
            index = sources.get("other", {}).get(section, {}).get(key, sources.get("main"))
            if index is not None and 0 <= index < len(self.documents):
                return {"document": index}
            return None
        if report.get("filedAt"):  # API answers without source links: name the filing date only
            return {"filedAt": report["filedAt"], "period": period_name(report)}
        return None

    def reported(self, fact_id, report, section, key):
        value = report.get(section, {}).get(key)
        meta = self.meta.get(section, {}).get(key)
        if not _is_number(value) or meta is None:
            return None
        source = self._source(report, section, key)
        if source is None:  # a number nobody can check does not enter a report
            self.unsourced.add("%s (%s)" % (meta["label"], period_name(report)))
            return None
        self.facts[fact_id] = {
            "label": meta["label"],
            "period": period_name(report),
            "value": value,
            "display": display(value, meta.get("unitClass"), meta.get("unit"), self.currency, meta["label"]),
            "kind": "calculated" if meta.get("calculated") else "reported",
            "sources": [source],
        }
        if key in OUTFLOWS:
            self.facts[fact_id]["outflow"] = True
        return self.facts[fact_id]

    def change(self, fact_id, now, prior, meta):
        """Growth for amounts, percentage points for percentages."""
        percent = meta.get("unitClass") == "DIMENSIONLESS" and meta.get("unit") != "unscaled"
        if percent:
            value = (now["value"] - prior["value"]) * 100
            text = "%.1f pp" % value
        elif prior["value"] > 0 and now["value"] >= 0:
            value = (now["value"] / prior["value"] - 1) * 100
            text = "%.1f%%" % value
        else:
            return None  # growth from or to a negative number means nothing
        if text.startswith("-0.0 ") or text == "-0.0%":
            text = text[1:]
        sources = []
        for source in now["sources"] + prior["sources"]:
            if source not in sources:
                sources.append(source)
        self.facts[fact_id] = {
            "label": "%s, change on a year earlier" % now["label"],
            "period": now["period"],
            "value": value,
            "display": text,
            "kind": "change",
            "sources": sources,
        }
        return self.facts[fact_id]

    def yearly(self, fact_id, first, last, years, meta):
        """Average yearly growth for amounts, total change in points for percentages."""
        if meta.get("unitClass") == "DIMENSIONLESS":
            if meta.get("unit") == "unscaled":
                return None
            fact = self.change(fact_id, last, first, meta)
        elif first["value"] > 0 and last["value"] > 0:
            fact = self.change(fact_id, last, first, meta)
            fact["value"] = ((last["value"] / first["value"]) ** (1.0 / years) - 1) * 100
            text = "%.1f%%" % fact["value"]
            fact["display"] = (text[1:] if text == "-0.0%" else text) + " a year"
        else:
            return None
        fact["label"] = "%s, change from %s to %s" % (last["label"], first["period"], last["period"])
        return fact

    def row(self, prefix, now_report, prior_report, section, key):
        now = self.reported(prefix + ".now", now_report, section, key)
        if not now:
            return None
        cells = [prefix + ".now", None, None]
        prior = self.reported(prefix + ".prior", prior_report, section, key)
        if prior:
            cells[1] = prefix + ".prior"
            if self.change(prefix + ".change", now, prior, self.meta[section][key]):
                cells[2] = prefix + ".change"
        return {"label": now["label"], "cells": cells}


def pick_quarters(reports):
    """Newest quarter that has results, and the same quarter a year earlier."""
    by_period = {(r["fiscalYear"], r["fiscalPeriod"]): r for r in reports}
    order = {"Q1": 1, "Q2": 2, "Q3": 3, "Q4": 4}
    for year, quarter in sorted((k for k in by_period if k[1] in order), key=lambda k: (k[0], order[k[1]]), reverse=True):
        summary = by_period[(year, quarter)].get(SUMMARY, {})
        prior = by_period.get((year - 1, quarter))
        if prior and _is_number(summary.get("revenue")) and _is_number(prior.get(SUMMARY, {}).get("revenue")):
            return by_period[(year, quarter)], prior
    raise ValueError("This company has no quarter with revenue here that can be compared with a year earlier.")


def _covers_part(book, now, keys, revenue):
    """True when a sales table clearly adds up to less than the company's revenue."""
    if not _is_number(revenue):
        return False
    totals = [now[SEGMENTS][k] for k in keys if book.meta[SEGMENTS][k]["label"].lower().startswith("total")]
    covered = max(totals) if totals else sum(now[SEGMENTS][k] for k in keys)
    return covered < revenue * 0.95


def segment_groups(book, now, notes):
    """Segment tables as (rank, name, metric keys): whole-company sales 0, partial sales 1, the rest 2.

    Rows whose table is unknown are left out: they cannot be told apart.
    """
    groups = {}
    for key, meta in book.meta.get(SEGMENTS, {}).items():
        if meta.get("table") and _is_number(now.get(SEGMENTS, {}).get(key)):
            groups.setdefault(meta["table"], []).append(key)
    if now.get(SEGMENTS) and not groups:
        notes.append("Segment figures were left out: the data does not say which table they belong to.")
    revenue = now.get(SUMMARY, {}).get("revenue")
    ranked, seen = [], set()
    for name, keys in groups.items():
        values = frozenset(now[SEGMENTS][k] for k in keys)
        if len(values) > 1 and values in seen:  # filings often print one table twice
            continue
        seen.add(values)
        is_sales = "revenue" in name.lower() or ("sales" in name.lower() and "cost of" not in name.lower())
        partial = is_sales and _covers_part(book, now, keys, revenue)
        ranked.append((0 if is_sales and not partial else 1 if is_sales else 2,
                       name + (" (part of the company only)" if partial else ""), keys))
    ranked.sort(key=lambda t: t[0])
    return ranked


def segment_tables(book, now, prior, heads, notes):
    tables = []
    for number, (_, name, keys) in enumerate(segment_groups(book, now, notes)[:MAX_TABLES], 1):
        keys.sort(key=lambda k: -abs(now[SEGMENTS][k]))
        rows = [book.row("seg%d.%d" % (number, i), now, prior, SEGMENTS, k) for i, k in enumerate(keys[:MAX_ROWS], 1)]
        tables.append({"id": "segments-%d" % number, "title": name, "heads": heads, "rows": [r for r in rows if r]})
    return tables


def kpi_table(book, now, prior, heads):
    rows = [book.row("kpi." + key, now, prior, KPIS, key) for key in book.meta.get(KPIS, {})]
    rows = [r for r in rows if r]
    return [{"id": "kpis", "title": "Operating KPIs", "heads": heads, "rows": rows}] if rows else []


def finish_notes(book, notes):
    if book.unsourced:
        notes.append("Left out because no source filing is recorded: " + ", ".join(sorted(book.unsourced)) + ".")
    if not any("document" in s for f in book.facts.values() for s in f["sources"]):
        notes.append("Filing links are not available, so sources show the filing date only.")


def build_earnings(profile, metric_sections, financials):
    reports = financials.get("quarterlyReports") or []
    now, prior = pick_quarters(reports)
    book = FactBook(financials, metric_sections)
    tables, notes = [], []
    heads = [period_name(now), period_name(prior), "Change"]

    rows, missing = [], []
    for key in EARNINGS_METRICS:
        row = book.row(key, now, prior, SUMMARY, key)
        if row:
            rows.append(row)
        else:
            missing.append(book.meta.get(SUMMARY, {}).get(key, {}).get("label", key))
    tables.append({"id": "key-figures", "title": "Key figures", "heads": heads, "rows": rows})
    if missing:
        notes.append("Not available for this quarter: " + ", ".join(missing) + ".")

    order = {"Q1": 1, "Q2": 2, "Q3": 3, "Q4": 4}
    rank = lambda r: r["fiscalYear"] * 4 + order[r["fiscalPeriod"]]
    recent = {rank(r): r for r in reports if r["fiscalPeriod"] in order}
    run = [recent[n] for n in range(rank(now) - TREND_QUARTERS + 1, rank(now) + 1) if n in recent]
    trend = []
    for key in TREND_METRICS:
        cells = []
        for report in run:
            fact_id = "%s.%s%s" % (key, report["fiscalYear"], report["fiscalPeriod"])
            cells.append(fact_id if book.reported(fact_id, report, SUMMARY, key) else None)
        if any(cells):
            trend.append({"label": book.meta[SUMMARY][key]["label"], "cells": cells})
    tables.append({"id": "trend", "title": "Last quarters", "heads": [period_name(r) for r in run], "rows": trend})

    tables += segment_tables(book, now, prior, heads, notes)
    tables += kpi_table(book, now, prior, heads)
    finish_notes(book, notes)
    return {
        "skill": "earnings-review",
        "title": "%s earnings review" % period_name(now),
        "company": profile,
        "currency": book.currency,
        "period": period_name(now),
        "periodEnd": now.get("periodEnd"),
        "prior": period_name(prior),
        "documents": book.documents,
        "facts": book.facts,
        "tables": [t for t in tables if t["rows"]],
        "notes": notes,
        "requiredSections": ["Summary", "Results", "Cash and debt", "What to watch"],
    }


def full_year_run(financials):
    """Up to five full years in a row, oldest first."""
    by_year = {r["fiscalYear"]: r for r in financials.get("annualReports") or [] if _is_number(r.get(SUMMARY, {}).get("revenue"))}
    if not by_year or max(by_year) - 1 not in by_year:
        raise ValueError("This company does not have two full years of revenue here to compare.")
    last = max(by_year)
    years = [last]
    while len(years) < SNAPSHOT_YEARS and years[0] - 1 in by_year:  # no gaps, or yearly growth is wrong
        years.insert(0, years[0] - 1)
    return [by_year[y] for y in years]


def build_snapshot(profile, metric_sections, financials):
    run = full_year_run(financials)
    book = FactBook(financials, metric_sections)
    tables, notes, missing = [], [], []

    for table_id, title, keys in SNAPSHOT_TABLES:
        rows = []
        for key in keys:
            meta = book.meta.get(SUMMARY, {}).get(key)
            cells = ["%s.%s" % (key, r["fiscalYear"]) if book.reported("%s.%s" % (key, r["fiscalYear"]), r, SUMMARY, key) else None for r in run]
            if not any(cells):
                missing.append(meta["label"] if meta else key)
                continue
            change = None
            if cells[0] and cells[-1] and book.yearly(key + ".change", book.facts[cells[0]], book.facts[cells[-1]], len(run) - 1, meta):
                change = key + ".change"
            rows.append({"label": meta["label"], "cells": cells + [change]})
        tables.append({"id": table_id, "title": title, "heads": [period_name(r) for r in run] + ["Change"], "rows": rows})

    now, prior = run[-1], run[-2]
    heads = [period_name(now), period_name(prior), "Change"]
    segments = segment_tables(book, now, prior, heads, notes)
    tables += segments + kpi_table(book, now, prior, heads)
    if missing:
        notes.append("Not available for this company: " + ", ".join(missing) + ".")
    if len(run) > 2:
        notes.append("Yearly change compares %s with %s only; the years between can differ a lot." % (period_name(run[0]), period_name(now)))
    notes.append("Covers full years up to %s. Newer quarters are not included." % period_name(now))
    finish_notes(book, notes)
    sections = ["In short", "Growth", "Profitability", "Cash", "Debt", "What to watch"]
    if any(t["rows"] for t in segments):
        sections.insert(5, "Where the money comes from")
    return {
        "skill": "company-snapshot",
        "title": "company snapshot",
        "company": profile,
        "currency": book.currency,
        "period": period_name(now),
        "periodEnd": now.get("periodEnd"),
        "prior": period_name(run[0]),
        "documents": book.documents,
        "facts": book.facts,
        "tables": [t for t in tables if t["rows"]],
        "notes": notes,
        "requiredSections": sections,
    }


def _date(report):
    try:
        return date.fromisoformat(report.get("periodEnd") or "")
    except ValueError:
        return None


def _closest_year(reports, target):
    """The full year ending nearest to the target date, if within nine months."""
    dated = [(abs((_date(r) - target).days), r) for r in reports if _date(r)]
    if not dated:
        return None
    gap, report = min(dated, key=lambda g: g[0])
    return report if gap <= 275 else None


def _ordinal(n):
    return "%d%s" % (n, "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th"))


def _gap(value, middle, unit):
    size = abs(value - middle)
    text = "%.2fx" % size if unit == "unscaled" else "%.1f pp" % (size * 100)
    if float(text.split(" ")[0].rstrip("x")) == 0:
        return "level with"
    return "%s %s" % (text, "above" if value > middle else "below")


def build_peers(companies):
    """Compares companies on ratios. Each item is (profile, metric sections, financials); the first is the subject."""
    def full_years(financials):
        return [r for r in financials.get("annualReports") or [] if _is_number(r.get(SUMMARY, {}).get("revenue"))]

    profile, _, own = companies[0]
    own_years = [r for r in full_years(own) if _date(r)]
    if not own_years:
        raise ValueError("%s has no full year with revenue here to compare." % profile["name"])
    now = max(own_years, key=_date)

    documents, all_facts, notes, columns, taken = [], {}, [], [], set()
    for company, metric_sections, financials in companies:
        report = now if company is profile else _closest_year(full_years(financials), _date(now))
        if report is None:
            notes.append("%s was left out: it has no full year with revenue that ends close to %s." % (company["name"], now["periodEnd"]))
            continue
        slug = re.sub(r"[^a-z0-9]", "-", company["ticker"].lower())
        if slug in taken:  # the same ticker in two countries
            slug += "-" + company["country"].lower()
        taken.add(slug)
        book = FactBook(financials, metric_sections)
        ebitda = report[SUMMARY].get("ebitda")
        for _, _, metrics in PEER_TABLES:
            for key, _ in metrics:
                if key in NEEDS_EBITDA and _is_number(ebitda) and ebitda <= 0:
                    continue
                fact = book.reported("%s.%s" % (slug, key), report, SUMMARY, key)
                if not fact:
                    continue
                fact["label"] = "%s, %s" % (company["name"], fact["label"])
                if key in GROWTH_RATES:
                    fact["kind"] = "change"
                for source in fact["sources"]:
                    if "document" in source:
                        document = {**book.documents[source["document"]], "company": company["name"]}
                        if document not in documents:
                            documents.append(document)
                        source["document"] = documents.index(document)
                    else:
                        source["company"] = company["name"]
        all_facts.update(book.facts)
        if _is_number(ebitda) and ebitda <= 0:
            notes.append("%s had no positive EBITDA, so ratios to EBITDA are not shown for it." % company["name"])
        if book.unsourced:
            notes.append("%s: left out because no source filing is recorded: %s." % (company["name"], ", ".join(sorted(book.unsourced))))
        columns.append((slug, company, report))

    subject, peers = columns[0][0], columns[1:]
    if not peers:
        raise ValueError("Nothing to compare %s with. %s" % (profile["name"], " ".join(notes)))
    middle_name = "Peer median" if len(peers) > 1 else peers[0][1]["name"]
    standing, tables = [], []
    for table_id, title, metrics in PEER_TABLES:
        middle_row = []
        for key, label in metrics:
            mine = all_facts.get("%s.%s" % (subject, key))
            others = [all_facts["%s.%s" % (s, key)] for s, _, _ in peers if "%s.%s" % (s, key) in all_facts]
            middle_id = None
            if others and len(others) >= min(2, len(peers)):
                unit = next(m for _, sections, _ in companies for m in _summary_metrics(sections) if m["key"] == key).get("unit")
                middle = median(f["value"] for f in others)
                sources = []
                for source in (s for f in others for s in f["sources"]):
                    if source not in sources:
                        sources.append(source)
                middle_id = "peers.%s" % key
                all_facts[middle_id] = {
                    "label": "%s, %s" % (middle_name, label), "period": others[0]["period"], "value": middle,
                    "display": display(middle, "DIMENSIONLESS", unit, None),
                    "kind": "change" if key in GROWTH_RATES else "calculated", "sources": sources,
                }
                if mine:
                    both = mine["sources"] + [s for s in sources if s not in mine["sources"]]
                    base = {"label": "%s, %s" % (mine["label"], "against " + middle_name), "period": mine["period"], "sources": both}
                    rank = 1 + sum(f["value"] > mine["value"] for f in others)
                    size = len(others) + 1
                    place = "highest" if rank == 1 else "lowest" if rank == size else _ordinal(rank) + " highest"
                    all_facts[_id(subject, key, "gap")] = {**base, "value": mine["value"] - middle, "display": _gap(mine["value"], middle, unit), "kind": "gap"}
                    all_facts[_id(subject, key, "rank")] = {**base, "value": rank, "display": "%s of %d" % (place, size), "kind": "rank"}
            middle_row.append(middle_id)
            if mine:
                extra = [_id(subject, key, k) if middle_id else None for k in ("gap", "rank")]
                standing.append({"label": label, "cells": ["%s.%s" % (subject, key), middle_id] + extra})
        rows = []
        for slug, company, report in columns:
            cells = ["%s.%s" % (slug, key) if "%s.%s" % (slug, key) in all_facts else None for key, _ in metrics]
            rows.append({"label": "%s (%s)" % (company["name"], _date(report).strftime("%b %Y")), "cells": cells})
        if len(peers) > 1:
            rows.append({"label": middle_name, "cells": middle_row})
        tables.append({"id": table_id, "title": title, "heads": [label for _, label in metrics], "rows": rows if any(c for r in rows for c in r["cells"]) else [], "showSources": True})
    tables.insert(0, {"id": "standing", "title": "%s against its peers" % profile["name"], "rows": standing,
                      "heads": [profile["ticker"].upper(), middle_name, "Difference", "Rank"], "showSources": True})

    notes.append("Peers were chosen by the user. The date after each name is the end of the full year used.")
    if len(peers) > 1:
        notes.append("The peer median leaves out %s. A rank says who is highest, not who is best." % profile["name"])
    if any(abs((_date(r) - _date(now)).days) > 45 for _, _, r in columns):
        notes.append("Financial years end at different times, so the figures cover partly different months.")
    odd = [c["name"] for _, c, _ in peers if c.get("subsector") and profile.get("subsector") and c["subsector"] != profile["subsector"]]
    if odd:
        notes.append("In a different industry group from %s: %s." % (profile["name"], ", ".join(odd)))
    if not any("document" in s for f in all_facts.values() for s in f["sources"]):
        notes.append("Filing links are not available, so sources show the filing date only.")
    names = [c["ticker"].upper() for _, c, _ in peers]
    return {
        "skill": "peer-comparison",
        "title": "peer comparison",
        "company": profile,
        "currency": None,
        "period": period_name(now),
        "periodEnd": now.get("periodEnd"),
        "prior": ", ".join(names),
        "fileTag": "peers-" + "-".join(names),
        "documents": documents,
        "facts": all_facts,
        "tables": [t for t in tables if t["rows"]],
        "notes": notes,
        "requiredSections": ["In short", "Growth", "Profitability", "Cash and debt", "What to watch"],
    }


def _summary_metrics(sections):
    return [m for s in sections if s["section"] == SUMMARY for m in s["metrics"]]


def _id(slug, key, kind):
    return "%s.%s.%s" % (slug, key, kind)


TREND_TABLES = 3
MAX_KPIS = 20
MIN_KPI_YEARS = 3
PROFIT = [re.compile(p, re.I) for p in (r"operating (income|profit|earnings)", r"\bebitda\b", r"\bebit\b", r"gross profit", r"income.*before.*tax")]
NOT_PROFIT = re.compile(r"\bother\b|interest|non-?operating|margin", re.I)
# A row this far from company growth in one year may be a regrouping, a purchase or a sale.
JUMP = 0.25


def _calculated(book, fact_id, label, period, value, shown, inputs, kind="calculated"):
    sources = []
    for fact in inputs:
        sources += [s for s in fact["sources"] if s not in sources]
    book.facts[fact_id] = {"label": label, "period": period, "value": value, "display": shown, "kind": kind, "sources": sources}
    return fact_id


def _percent(value):
    text = "%.1f%%" % (value * 100)
    return text[1:] if text == "-0.0%" else text


def _yearly_table(book, table_id, title, prefix, section, keys, run):
    """One row per metric, one column per year. Leading years nobody reported are dropped."""
    run = list(run)
    while len(run) > 1 and not any(_is_number(run[0].get(section, {}).get(k)) for k in keys):
        run.pop(0)
    rows = []
    for number, key in enumerate(keys, 1):
        name = "%s.%s" % (prefix, number if prefix.startswith("seg") else key)
        cells = []
        for report in run:
            fact_id = "%s.%s" % (name, report["fiscalYear"])
            cells.append(fact_id if book.reported(fact_id, report, section, key) else None)
        if not any(cells):
            continue
        change = None
        if len(run) > 1 and cells[0] and cells[-1] and book.yearly(name + ".change", book.facts[cells[0]], book.facts[cells[-1]], len(run) - 1, book.meta[section][key]):
            change = name + ".change"
        rows.append({"label": book.meta[section][key]["label"], "cells": cells + [change], "name": name})
    return {"id": table_id, "title": title, "heads": [period_name(r) for r in run] + ["Change"], "rows": rows}, run


def build_trends(profile, metric_sections, financials):
    run = full_year_run(financials)
    now = run[-1]
    book = FactBook(financials, metric_sections)
    tables, notes = [], []
    revenue = {r["fiscalYear"]: book.reported("revenue.%s" % r["fiscalYear"], r, SUMMARY, "revenue") for r in run}
    groups = segment_groups(book, now, notes)
    is_total = lambda key: book.meta[SEGMENTS][key]["label"].lower().startswith("total")

    sales = [g for g in groups if g[0] == 0 and sum(not is_total(k) for k in g[2]) > 1]
    sales.sort(key=lambda g: not g[1].lower().endswith("by segment"))
    if len(sales) > TREND_TABLES:
        notes.append("Other sales tables not shown: %s." % "; ".join(g[1] for g in sales[TREND_TABLES:]))
    jumps, overlaps = [], []
    segment_rows = {}
    for number, (_, title, keys) in enumerate(sales[:TREND_TABLES], 1):
        keys.sort(key=lambda k: (is_total(k), -abs(now[SEGMENTS][k])))
        if len(keys) > MAX_ROWS:
            notes.append("%s: smaller rows not shown: %d." % (title, len(keys) - MAX_ROWS))
        shown = [k for k in keys if not is_total(k)]
        table, years = _yearly_table(book, "segments-%d" % number, title, "seg%d" % number, SEGMENTS, keys[:MAX_ROWS], run)
        tables.append(table)
        if title.lower().endswith("by segment") and not segment_rows:
            segment_rows = {r["label"]: r for r in table["rows"]}
        first, last = years[0]["fiscalYear"], now["fiscalYear"]
        if sum(now[SEGMENTS][k] for k in shown) > now[SUMMARY]["revenue"] * 1.02:
            overlaps.append(title)

        mix = []
        for row in table["rows"]:
            if row["label"].lower().startswith("total"):
                continue
            old, new = book.facts.get("%s.%s" % (row["name"], first)), book.facts.get("%s.%s" % (row["name"], last))
            cells = []
            for year, fact in ((first, old), (last, new)):
                base = revenue.get(year)
                cells.append(_calculated(book, "%s.share%s" % (row["name"], year), row["label"] + ", share of company revenue", "FY%s" % year,
                                         fact["value"] / base["value"], _percent(fact["value"] / base["value"]), (fact, base))
                             if fact and base and base["value"] > 0 else None)
            points = None
            if old and new and first != last and revenue.get(first) and revenue[first]["value"] > 0:
                value = (new["value"] - old["value"]) / revenue[first]["value"] * 100
                text = "%+.1f pp" % value
                points = _calculated(book, row["name"] + ".points", row["label"] + ", points of company growth", "FY%s to FY%s" % (first, last),
                                     value, "0.0 pp" if text in ("+0.0 pp", "-0.0 pp") else text, (old, new, revenue[first]), "points")
            mix.append({"label": row["label"], "cells": cells + [points]})
            for before, after in zip(years, years[1:]):
                a, b = (book.facts.get("%s.%s" % (row["name"], r["fiscalYear"])) for r in (before, after))
                base, top = revenue.get(before["fiscalYear"]), revenue.get(after["fiscalYear"])
                if a and b and base and top and a["value"] > 0 and max(a["value"] / base["value"], b["value"] / top["value"]) >= 0.05:
                    if abs(b["value"] / a["value"] - top["value"] / base["value"]) > JUMP:
                        jumps.append("%s in FY%s" % (row["label"], after["fiscalYear"]))
        if len(years) > 1:
            tables.append({"id": "mix-%d" % number, "title": "What drove growth: " + title, "showSources": True, "rows": mix,
                           "heads": ["Share FY%s" % first, "Share FY%s" % last, "Added to growth"]})

    margins = _segment_margins(book, groups, segment_rows, run)
    if margins:
        tables.append(margins)
    kpis = [k for k in book.meta.get(KPIS, {}) if _is_number(now.get(KPIS, {}).get(k))
            and sum(_is_number(r.get(KPIS, {}).get(k)) for r in run) >= min(MIN_KPI_YEARS, len(run))]
    if len(kpis) > MAX_KPIS:
        notes.append("More KPIs not shown: %d." % (len(kpis) - MAX_KPIS))
    if kpis:
        tables.append(_yearly_table(book, "kpis", "Operating KPIs", "kpi", KPIS, kpis[:MAX_KPIS], run)[0])
    tables = [t for t in tables if any(c for r in t["rows"] for c in r["cells"])]
    if not tables:
        raise ValueError("%s has no segment or KPI history here. %s" % (profile["name"], " ".join(notes)))

    if sales:
        notes.append("Added to growth is the change in a row's sales, in percentage points of the first year's company revenue.")
    else:
        notes.append("No sales table covers the whole company by part, so growth is not split.")
    if overlaps:
        notes.append("Rows overlap or include sales between segments, so they add up to more than company revenue: %s." % "; ".join(overlaps))
    if jumps:
        notes.append("Sudden change, far from company growth: %s. It may be real, or come from regrouping, a purchase or a sale. The data does not say which." % "; ".join(dict.fromkeys(jumps)))
    notes.append("Covers full years up to %s. Newer quarters are not included." % period_name(now))
    finish_notes(book, notes)
    ids = {t["id"] for t in tables}
    sections = ["In short"] + (["What drives growth"] if "segments-1" in ids else []) + (["Where profit comes from"] if "margins" in ids else []) \
        + (["KPIs"] if "kpis" in ids else []) + ["What to watch"]
    return {
        "skill": "segment-kpi-trends",
        "title": "segment and KPI trends",
        "company": profile,
        "currency": book.currency,
        "period": period_name(now),
        "periodEnd": now.get("periodEnd"),
        "prior": period_name(run[0]),
        "documents": book.documents,
        "facts": book.facts,
        "tables": tables,
        "notes": notes,
        "requiredSections": sections,
    }


def _segment_margins(book, groups, segment_rows, run):
    """Segment profit divided by segment sales, when both are reported for the same segments."""
    if not segment_rows:
        return None
    for pattern in PROFIT:
        for _, title, keys in groups:
            measure = title[: -len(" by Segment")] if title.lower().endswith(" by segment") else ""
            if not pattern.search(measure) or NOT_PROFIT.search(measure):
                continue
            by_label = {book.meta[SEGMENTS][k]["label"]: k for k in keys}
            rows = []
            for label, sales_row in segment_rows.items():
                if label.lower().startswith("total") or label not in by_label:
                    continue
                name = sales_row["name"].replace("seg", "margin")
                cells = []
                for report in run:
                    sold = book.facts.get("%s.%s" % (sales_row["name"], report["fiscalYear"]))
                    profit_id = "%s.profit%s" % (name, report["fiscalYear"])
                    earned = book.reported(profit_id, report, SEGMENTS, by_label[label])
                    if not (sold and earned and sold["value"] > 0):
                        book.facts.pop(profit_id, None)
                        cells.append(None)
                        continue
                    ratio = earned["value"] / sold["value"]
                    cells.append(_calculated(book, "%s.%s" % (name, report["fiscalYear"]), "%s, %s margin" % (label, measure.strip(" :")),
                                             period_name(report), ratio, _percent(ratio), (earned, sold)))
                change = None
                if len(run) > 1 and cells[0] and cells[-1]:
                    fact = book.change(name + ".change", book.facts[cells[-1]], book.facts[cells[0]], {"unitClass": "DIMENSIONLESS"})
                    fact["label"] = "%s, change since %s" % (book.facts[cells[-1]]["label"], period_name(run[0]))
                    change = name + ".change"
                profit = name + ".profit%s" % run[-1]["fiscalYear"]
                rows.append({"label": label, "cells": [profit if profit in book.facts else None] + cells + [change]})
            if any(c for r in rows for c in r["cells"]):
                return {"id": "margins", "title": "%s margin by segment" % measure.strip(" :"), "rows": rows, "heads":
                        ["Profit " + period_name(run[-1])] + [period_name(r) for r in run] + ["Change"]}
    return None


DISCOUNT_RATES = (0.08, 0.10, 0.12)
TERMINAL_GROWTH = 0.025
GROWTH_YEARS = 10
NOT_FOR = re.compile(r"\b(bank|insur|lend)", re.I)
VALUATION_WARNING = "This is not a price target or an opinion on what the shares are worth. It shows what the price entered would mean under stated assumptions."


def present_value(cash, growth, rate, terminal=TERMINAL_GROWTH, years=GROWTH_YEARS):
    total = 0.0
    for year in range(1, years + 1):
        cash *= 1 + growth
        total += cash / (1 + rate) ** year
    return total + cash * (1 + terminal) / (rate - terminal) / (1 + rate) ** years


def implied_growth(target, cash, rate):
    """Yearly growth over ten years that makes the cash flows worth the target. None when outside -50% to +100%."""
    if cash <= 0 or target <= 0:
        return None
    low, high = -0.5, 1.0
    if not present_value(cash, low, rate) <= target <= present_value(cash, high, rate):
        return None
    for _ in range(80):
        middle = (low + high) / 2
        if present_value(cash, middle, rate) < target:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def _last_four_quarters(financials):
    order = {"Q1": 1, "Q2": 2, "Q3": 3, "Q4": 4}
    by_rank = {r["fiscalYear"] * 4 + order[r["fiscalPeriod"]]: r for r in financials.get("quarterlyReports") or []
               if r["fiscalPeriod"] in order and _is_number(r.get(SUMMARY, {}).get("revenue"))}
    if not by_rank:
        return None
    newest = max(by_rank)
    run = [by_rank.get(newest - n) for n in (3, 2, 1, 0)]
    return run if all(run) else None


def build_valuation(profile, metric_sections, financials, price, currency, today):
    if NOT_FOR.search("%s %s" % (profile.get("sector") or "", profile.get("subsector") or "")):
        raise ValueError("This check does not suit banks, insurers or lenders: free cash flow and net debt mean something else for them.")
    if not 0 < price < float("inf"):
        raise ValueError("The price must be a number above zero.")
    book = FactBook(financials, metric_sections)
    if currency.upper() != (book.currency or "").upper():
        raise ValueError("%s reports in %s, but the price is in %s. This check needs both in the same currency." % (profile["name"], book.currency, currency.upper()))
    years = full_year_run(financials)
    quarters = _last_four_quarters(financials)
    # Quarters older than the newest full year would be out of date.
    if quarters and _date(quarters[-1]) and _date(years[-1]) and _date(quarters[-1]) < _date(years[-1]):
        quarters = None
    basis = quarters or [years[-1]]
    newest = basis[-1]
    span = "Last 12 months to %s" % period_name(newest) if quarters else period_name(newest)
    notes, facts = [], book.facts
    money = lambda v: display(v, "MONETARY", None, book.currency)

    facts["price"] = {"label": "Share price entered", "period": today, "value": price, "kind": "input",
                      "display": display(price, "MONETARY_PER_SHARE", "unscaled", book.currency),
                      "sources": [{"note": "Share price entered by the user on %s, not checked" % today}]}
    assumed = {"sources": [{"note": "Assumptions of this check: growth for %d years, then %s a year for ever, discounted at the rate shown" % (GROWTH_YEARS, _percent(TERMINAL_GROWTH))}]}

    def add(fact_id, label, value, shown, inputs, kind="calculated"):
        return _calculated(book, fact_id, label, span, value, shown, inputs, kind)

    def twelve_months(fact_id, key):
        meta = book.meta.get(SUMMARY, {}).get(key)
        parts = [book.reported("_%s%d" % (key, n), r, SUMMARY, key) for n, r in enumerate(basis)]
        for n in range(len(basis)):
            facts.pop("_%s%d" % (key, n), None)
        if not meta or not all(parts):
            return None
        value = sum(p["value"] for p in parts)
        add(fact_id, "%s, %s" % (meta["label"], span[0].lower() + span[1:] if quarters else span), value, money(value), parts)
        return facts[fact_id]

    shares = book.reported("shares", newest, SUMMARY, "sharesDiluted")
    if not shares or shares["value"] <= 0:
        raise ValueError("%s has no recent share count here, so the price cannot be turned into a company value." % profile["name"])
    shares["display"] = _scaled(shares["value"])
    cap = facts[add("marketCap", "Market value of the shares", price * shares["value"], money(price * shares["value"]), (facts["price"], shares))]
    debt = book.reported("netDebt", newest, SUMMARY, "netDebt")
    others = [f for f in (book.reported("minorities", newest, SUMMARY, "nonControllingInterest"),
                          book.reported("preferred", newest, SUMMARY, "preferredStock")) if f]
    ev = None
    if debt:
        value = cap["value"] + debt["value"] + sum(f["value"] for f in others)
        ev = facts[add("ev", "Enterprise value", value, money(value), [cap, debt] + others)]

    flows = {name: twelve_months(name, key) for name, key in (
        ("revenue", "revenue"), ("ebitda", "ebitda"), ("ebit", "ebit"), ("netProfit", "net_profit_to_parent"), ("fcf", "freeCashFlow"))}
    rows = [{"label": label, "cells": [i]} for i, label in (
        ("price", "Share price entered"), ("shares", "Diluted shares"), ("marketCap", "Market value of the shares"),
        ("netDebt", "Net debt"), ("minorities", "Non-controlling interest"), ("preferred", "Preferred stock"), ("ev", "Enterprise value")) if i in facts]
    tables = [{"id": "price", "title": "From share price to company value", "heads": [period_name(newest)], "rows": rows}]

    multiples, skipped = [], []
    for fact_id, label, top, bottom in (
            ("pe", "Price / earnings", cap, flows["netProfit"]), ("evEbitda", "EV / EBITDA", ev, flows["ebitda"]),
            ("evEbit", "EV / EBIT", ev, flows["ebit"]), ("evSales", "EV / revenue", ev, flows["revenue"])):
        if not top or not bottom:
            skipped.append(label + " (missing data)")
        elif top["value"] <= 0 or bottom["value"] <= 0:
            skipped.append(label + " (zero or negative)")
        else:
            ratio = top["value"] / bottom["value"]
            base = next(name for name, fact in flows.items() if fact is bottom)
            multiples.append({"label": label, "cells": [add(fact_id, label, ratio, "%.1fx" % ratio, (top, bottom)), base]})
    if flows["fcf"]:
        value = flows["fcf"]["value"] / cap["value"]
        multiples.append({"label": "Free cash flow yield", "cells": [add("fcfYield", "Free cash flow / market value", value, _percent(value), (flows["fcf"], cap)), "fcf"]})
    else:
        skipped.append("Free cash flow yield (missing data)")
    tables.append({"id": "multiples", "title": "What the price means", "heads": ["At this price", span], "rows": multiples})
    if skipped:
        notes.append("Not shown: %s." % ", ".join(skipped))

    # Two starting points, because one year of free cash flow can be unusual.
    margins = []
    for report in years:
        cash, sold = (book.reported("_%s" % k, report, SUMMARY, k) for k in ("freeCashFlow", "revenue"))
        if cash and sold:
            margins.append((cash["value"] / sold["value"], cash, sold))
        facts.pop("_freeCashFlow", None)
        facts.pop("_revenue", None)
    starts = [("fcf", "Free cash flow, " + span[0].lower() + span[1:] if quarters else "Free cash flow, " + span, flows["fcf"])]
    if len(margins) >= 3 and flows["revenue"]:
        average = sum(m[0] for m in margins) / len(margins)
        value = average * flows["revenue"]["value"]
        inputs = [flows["revenue"]] + [f for m in margins for f in m[1:]]
        label = "Free cash flow at the %d-year average margin" % len(margins)
        starts.append(("fcfAverage", label, facts[add("fcfAverage", label, value, money(value), inputs)]))
    implied = []
    for start_id, label, start in starts:
        if not start:
            continue
        cells = [start_id]
        for rate in DISCOUNT_RATES:
            growth = implied_growth(cap["value"], start["value"], rate)
            cells.append(None if growth is None else add("%s.growth%d" % (start_id, round(rate * 100)), "%s: yearly growth the price assumes at a %d%% discount rate" % (label, round(rate * 100)),
                                                         growth, _percent(growth) + " a year", (start, cap, assumed), "change"))
        implied.append({"label": label, "cells": cells})
    if any(c for r in implied for c in r["cells"][1:]):
        tables.append({"id": "implied", "title": "Growth in free cash flow the price assumes, for %d years" % GROWTH_YEARS, "rows": implied, "showSources": True,
                       "heads": ["Starting cash flow"] + ["%d%% discount rate" % round(r * 100) for r in DISCOUNT_RATES]})
    if any(c is None for r in implied for c in r["cells"]):
        notes.append("Assumed growth is not shown when the starting cash flow is zero or negative, or the answer falls outside -50% to +100% a year.")

    past = []
    for key, name in (("revenue", "pastRevenue"), ("ebitda", "pastEbitda"), ("freeCashFlow", "pastFcf")):
        cells = []
        for report in (years[0], years[-1]):
            fact_id = "%s.%s" % (name, report["fiscalYear"])
            cells.append(fact_id if book.reported(fact_id, report, SUMMARY, key) else None)
        if not any(cells):
            continue
        change = name + ".change" if all(cells) and book.yearly(name + ".change", facts[cells[0]], facts[cells[1]], len(years) - 1, book.meta[SUMMARY][key]) else None
        past.append({"label": book.meta[SUMMARY][key]["label"], "cells": cells + [change]})
    tables.append({"id": "past", "title": "What the company has done", "heads": [period_name(years[0]), period_name(years[-1]), "Change"], "rows": past})

    notes.append("The share price was typed by the user and was not checked. The share count is the newest diluted average, so it must match the price: "
                 "check for a stock split since %s, and use the price of one ordinary share, not of a depositary receipt." % (newest.get("periodEnd") or period_name(newest)))
    notes.append("The assumed growth compares free cash flow with the market value of the shares. It uses %d years of steady growth, then %s a year for ever. "
                 "These are assumptions, not forecasts, and small changes move the answer a lot." % (GROWTH_YEARS, _percent(TERMINAL_GROWTH)))
    notes.append("Free cash flow is before the cost of paying staff in shares, which makes companies that do this look better.")
    if len(years) > 2:
        notes.append("Past change compares %s with %s only; the years between can differ a lot." % (period_name(years[0]), period_name(years[-1])))
    finish_notes(book, notes)
    return {
        "skill": "valuation-check",
        "title": "what the price assumes",
        "company": profile,
        "currency": book.currency,
        "period": period_name(newest),
        "periodEnd": newest.get("periodEnd"),
        "prior": "a price of " + facts["price"]["display"],
        "warning": VALUATION_WARNING,
        "documents": book.documents,
        "facts": facts,
        "tables": [t for t in tables if t["rows"]],
        "notes": notes,
        "requiredSections": ["In short", "What you pay", "What the price assumes", "What to watch"],
    }
