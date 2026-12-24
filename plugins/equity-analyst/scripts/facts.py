"""Turns API data into facts: values with an id, a display text and a source.

The writer (an AI) refers to a fact by id. Only this file decides how a number
reads, so a number in a report cannot be mistyped.
"""

SUMMARY = "summaryFinancials"
SEGMENTS = "segmentDetails"
KPIS = "operatingKpis"

EARNINGS_METRICS = [
    "revenue", "grossProfit", "grossMargin", "ebitda", "ebitdaMargin", "ebit", "ebitMargin",
    "net_profit_to_parent", "epsDiluted", "cashFromOperations", "capitalExpenditure",
    "freeCashFlow", "cashAndEquivalents", "totalDebt", "netDebt",
]
TREND_METRICS = ["revenue", "ebitdaMargin", "freeCashFlow"]
TREND_QUARTERS = 5
MAX_TABLES = 5
MAX_ROWS = 10

SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥", "INR": "₹"}


def _scaled(value):
    size = abs(value)
    for limit, suffix in ((1e12, "tn"), (1e9, "bn"), (1e6, "m")):
        if size >= limit:
            return "{:,.{d}f}{s}".format(size / limit, d=1 if suffix == "m" else 2, s=suffix)
    return "{:,.0f}".format(size)


def display(value, unit_class, unit, currency):
    sign = "-" if value < 0 else ""
    money = SYMBOLS.get(currency, (currency or "") + " ")
    if unit_class == "MONETARY":
        return sign + money + _scaled(value)
    if unit_class == "MONETARY_PER_SHARE":
        return "%s%s%.2f" % (sign, money, abs(value))
    if unit_class == "DIMENSIONLESS":
        return "%s%.2fx" % (sign, abs(value)) if unit == "unscaled" else "%s%.1f%%" % (sign, abs(value) * 100)
    if unit_class == "DAYS":
        return "%s%.0f days" % (sign, abs(value))
    text = sign + (_scaled(value) if abs(value) >= 1e6 else "{:,.10g}".format(abs(value)))
    return text + (" " + unit if unit and unit != "unscaled" else "")


def period_name(report):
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
            "display": display(value, meta.get("unitClass"), meta.get("unit"), self.currency),
            "kind": "calculated" if meta.get("calculated") else "reported",
            "sources": [source],
        }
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

    groups = {}
    for key, meta in book.meta.get(SEGMENTS, {}).items():
        if meta.get("table") and _is_number(now.get(SEGMENTS, {}).get(key)):
            groups.setdefault(meta["table"], []).append(key)
    if now.get(SEGMENTS) and not groups:
        notes.append("Segment figures were left out: the data does not say which table they belong to.")
    ranked = sorted(groups.items(), key=lambda g: ("revenue" not in g[0].lower() and "sales" not in g[0].lower()))
    for number, (name, keys) in enumerate(ranked[:MAX_TABLES], 1):
        keys.sort(key=lambda k: -abs(now[SEGMENTS][k]))
        rows = [book.row("seg%d.%d" % (number, i), now, prior, SEGMENTS, k) for i, k in enumerate(keys[:MAX_ROWS], 1)]
        tables.append({"id": "segments-%d" % number, "title": name, "heads": heads, "rows": [r for r in rows if r]})

    rows = [book.row("kpi." + key, now, prior, KPIS, key) for key in book.meta.get(KPIS, {})]
    rows = [r for r in rows if r]
    if rows:
        tables.append({"id": "kpis", "title": "Operating KPIs", "heads": heads, "rows": rows})

    if book.unsourced:
        notes.append("Left out because no source filing is recorded: " + ", ".join(sorted(book.unsourced)) + ".")
    linked = any("document" in s for f in book.facts.values() for s in f["sources"])
    if not linked:
        notes.append("Filing links are not available, so sources show the filing date only.")
    return {
        "skill": "earnings-review",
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
