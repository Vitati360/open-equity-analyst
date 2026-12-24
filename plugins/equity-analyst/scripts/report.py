"""Checks a draft and turns it into a report.

A draft is Markdown where every number is a fact id: "Revenue was {{revenue.now}}".
The report is only written when every check passes.
"""
import html
import re

PLACEHOLDER = re.compile(r"\{\{\s*([^{}]*?)\s*\}\}")
TABLE = re.compile(r"^\[\[([a-z0-9-]+)\]\]$")
# Digits allowed in prose: periods, years and form names.
ALLOWED = re.compile(r"\b(?:Q[1-4]\s+(?:FY\s?)?20\d\d|Q[1-4]|FY\s?20\d\d|20\d\d|10-[KQ]|8-K|20-F|6-K)\b")
NUMBER_WORDS = re.compile(r"\b(twofold|threefold|fourfold|fivefold|tenfold|doubled|tripled|quadrupled|halved|(?:hundred|thousand|million|billion|trillion)s?|per ?cent|percentage points?)\b", re.I)
NO_DATA = re.compile(r"\b(consensus|analysts? expect\w*|(?:beat|miss\w*|above|below|topp\w*) (?:the )?(?:estimates|expectations|forecasts)|management (?:said|expects|noted|attributed))\b", re.I)
PRICE = re.compile(r"\b(?:share|stock) price\b", re.I)
# Never in any report: this project gives no advice.
ADVICE = re.compile(r"\b(under-?valued|over-?valued|mispriced|price targets?|target prices?|upside|(?:strong|clear) (?:buy|sell)|(?:rate|rated|call) it a (?:buy|sell|hold)|(?:buying|selling) opportunity|(?:investors?|you|we) (?:should|could|may want to) (?:accumulate|avoid|own|invest)|(?:should|must|recommend\w*) (?:to )?(?:buy|sell|hold)\w*|(?:buy|sell|hold) (?:rating|recommendation|the (?:shares|stock)))\b", re.I)
WORTH = re.compile(r"\b(cheap\w*|expensive\w*|bargain|fair(?:ly)? valued?|intrinsic value|margin of safety)\b", re.I)
# Never put words or wishes in the mouth of a real person.
ENDORSED = re.compile(r"\b(?:Graham|Buffett|Lynch)(?: \w+)? (?:would|likes?|loves?|buys?|bought|owns?|approves?|recommends?)\b")
PAID = re.compile(r"\b(paid|spent|returned|bought back|repurchased|of|by|to|was|were|totall?ed)\s*$", re.I)
UP = re.compile(r"\b(added|rose|grew|increased|climbed|gained|expanded|up)(?:\s+(?:by|to))?\s*$", re.I)
DOWN = re.compile(r"\b(fell|declined|decreased|dropped|shrank|contracted|narrowed|slipped|down)(?:\s+by)?\s*$", re.I)


def _without(text, names):
    for name in names:
        text = re.sub(r"(?<!\w)%s(?!\w)" % re.escape(name), " ", text)
    return text


def _names(book):
    """Names with digits in them, such as "3M" or "A220-300", which may be written as words."""
    names = {book["company"]["name"]}
    for table in book["tables"]:
        if table["id"].startswith(("segments", "kpis", "growth")):
            names.update(row["label"].split(" (")[0] for row in table["rows"])
    names.update([word for name in names for word in name.split() if re.match(r"\d+[A-Z]|[A-Z]+\d", word)])
    return sorted((n for n in names if re.search(r"\d", n) and re.search(r"[A-Za-z]", n)), key=len, reverse=True) + ["COVID-19"]


def check(draft, book):
    """Every reason the draft cannot be published. Empty means it passes."""
    problems = []
    facts = book["facts"]
    tables = {t["id"] for t in book["tables"]}
    headings = [line[3:].strip() for line in draft.splitlines() if line.startswith("## ")]
    for name in book.get("requiredSections", []):
        if name not in headings:
            problems.append('Section "## %s" is missing.' % name)
    if not any(PLACEHOLDER.search(line) for line in draft.splitlines()):
        problems.append("The draft uses no facts.")

    names = _names(book)
    previous = ""
    for number, line in enumerate(draft.splitlines(), 1):
        where = "Line %d: " % number
        table = TABLE.match(line.strip())
        if table:
            if table.group(1) not in tables:
                problems.append(where + "there is no table [[%s]]." % table.group(1))
            continue
        for match in PLACEHOLDER.finditer(line):
            fact = facts.get(match.group(1))
            if fact is None:
                problems.append(where + "unknown fact {{%s}}." % match.group(1))
                continue
            if not fact["sources"]:
                problems.append(where + "{{%s}} has no source and cannot be used." % match.group(1))
            if fact["kind"] in ("change", "points"):
                before = previous + " " + line[: match.start()]  # the verb may end the line above
                if fact["value"] < 0 and UP.search(before) or fact["value"] > 0 and DOWN.search(before):
                    problems.append(where + "the wording says the opposite of {{%s}} (%s)." % (match.group(1), fact["display"]))
        previous = line
        prose = PLACEHOLDER.sub(" ", line)
        if "{{" in prose or "}}" in prose:
            problems.append(where + "a fact id is not closed properly.")
        left = re.search(r"\S*\d\S*", ALLOWED.sub(" ", _without(prose, names)))
        if left:
            problems.append(where + 'typed number "%s". Use a fact id.' % left.group(0))
        rules = [(NUMBER_WORDS, "states an amount in words. Use a fact id."), (NO_DATA, "is something this data does not cover."),
                 (ENDORSED, "speaks for a real person. Say which test the company met."),
                 (ADVICE, "reads as investment advice. This tool gives none.")]
        # Only the valuation check knows a price, and it must not judge it.
        rules.append((WORTH, "judges the price. Say what the price assumes instead.") if "price" in facts else (PRICE, "is something this data does not cover."))
        for pattern, reason in rules:
            word = pattern.search(prose)
            if word:
                problems.append(where + '"%s" %s' % (word.group(0), reason))
    return problems


WARNING = (
    "<strong>Not investment advice. For information and education only.</strong> "
    "AI wrote the text and may have made mistakes. Check the figures against the original filings."
)
DISCLAIMER = (
    "<strong>Disclaimer.</strong> This report is not investment, financial, legal, tax or accounting advice, and not a "
    "recommendation or offer to buy, sell or hold any security. The text and figures may be wrong, incomplete or out of date, "
    "and are provided as is, without warranty of any kind. Past results do not predict future results. Speak to a licensed "
    "professional before you make an investment decision. You use this report at your own risk. To the fullest extent permitted "
    "by law, Vitati360 and the contributors to Open Equity Analyst are not liable for any loss or damage that comes from using it. "
    "The companies named have not reviewed or endorsed it."
)
STYLE = """
:root{--ink:#1c2430;--soft:#5b6675;--line:#dfe3e8;--link:#1f5fa8;--bg:#fff}
@media(prefers-color-scheme:dark){:root{--ink:#e4e8ee;--soft:#9aa5b4;--line:#2f3844;--link:#86b6ee;--bg:#12171e}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 Georgia,serif;font-variant-numeric:lining-nums}
main{max-width:760px;margin:0 auto;padding:48px 20px}h1{font-size:30px;line-height:1.2;margin:0 0 6px}
h2{font-size:20px;margin:36px 0 8px}h3,table,.meta,.notes,footer,sup{font-family:system-ui,sans-serif}
h3{font-size:14px;margin:24px 0 6px}.meta,.notes,footer{color:var(--soft);font-size:14px}
a{color:var(--link)}sup{font-size:11px;line-height:0}sup a{text-decoration:none}.wrap{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:14px;font-variant-numeric:tabular-nums}
th,td{padding:6px 8px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
.text td{white-space:normal}.text td:last-child{min-width:84px}.text sup{white-space:nowrap}th:first-child,td:first-child{text-align:left;white-space:normal}th{color:var(--soft);font-weight:600}
.warn{border:1px solid var(--line);border-left:4px solid var(--ink);padding:10px 14px;margin:18px 0 0;font:14px/1.5 system-ui,sans-serif}
footer{margin-top:40px;border-top:1px solid var(--line);padding-top:12px}
@media print{:root{--ink:#000;--soft:#444;--line:#bbb;--link:#000;--bg:#fff}main{padding:0;max-width:none}h2,h3{break-after:avoid}tr{break-inside:avoid}}
"""


class _Sources:
    """Numbers sources in the order a reader meets them."""

    def __init__(self, book):
        self.documents = book["documents"]
        self.order = []

    def refs(self, fact):
        for source in fact["sources"]:
            if source not in self.order:
                self.order.append(source)
        numbers = sorted({self.order.index(source) + 1 for source in fact["sources"]})
        out = []
        while numbers:
            first = last = numbers.pop(0)
            while numbers and numbers[0] == last + 1:
                last = numbers.pop(0)
            links = ['<a href="#s%d">%d</a>' % (n, n) for n in ((first, last) if last > first else (first,))]
            out.append(("–" if last > first + 1 else ",").join(links))  # 1,2 but 1–5
        return "<sup>%s</sup>" % ",".join(out) if out else ""

    def listing(self):
        items = []
        for n, source in enumerate(self.order, 1):
            if "document" in source:
                doc = self.documents[source["document"]]
                text = " ".join(x for x in (doc.get("company"), doc.get("form") or "Filing", doc.get("filedAt") and "filed " + doc["filedAt"]) if x)
                url = doc.get("url") or ""
                body = html.escape(text)
                if url.startswith("https://"):
                    body = '<a href="%s" rel="noopener">%s</a>' % (html.escape(url, quote=True), body)
            elif "note" in source:
                body = html.escape(source["note"])
            else:
                body = html.escape(" ".join(x for x in (source.get("company"), "%s results, filed %s" % (source["period"], source["filedAt"])) if x))
            items.append('<li id="s%d">%s</li>' % (n, body))
        return "<h2>Sources</h2><ol>%s</ol>" % "".join(items) if items else ""


def _inline(text, book, sources):
    """Escapes prose, then fills in facts. A negative change after "fell" loses its minus sign."""
    out, last = [], 0
    for match in PLACEHOLDER.finditer(text):
        before = text[last: match.start()]
        fact = book["facts"][match.group(1)]
        shown = fact["display"]
        if fact["kind"] in ("change", "points") and DOWN.search(text[: match.start()]):
            shown = shown.lstrip("-")
        elif fact.get("outflow") and PAID.search(text[: match.start()]):
            shown = shown.lstrip("-")
        out.append(html.escape(before))
        out.append("%s%s" % (html.escape(shown), sources.refs(fact)))
        last = match.end()
    out.append(html.escape(text[last:]))
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", "".join(out))


def _table(table, book, sources):
    rows = ["<tr><th></th>%s</tr>" % "".join("<th>%s</th>" % html.escape(h) for h in table["heads"])]
    for row in table["rows"]:
        cells = []
        for column, fact_id in enumerate(row["cells"]):
            fact = book["facts"].get(fact_id) if fact_id else None
            # The change column repeats the sources of the two cells beside it.
            refs = sources.refs(fact) if fact and (fact["kind"] != "change" or table.get("showSources")) and fact["kind"] not in ("gap", "rank", "result") else ""
            cells.append("<td>%s%s</td>" % (html.escape(fact["display"]) if fact else "" if table.get("blank") else "n/a", refs))
        rows.append("<tr><td>%s</td>%s</tr>" % (html.escape(row["label"]), "".join(cells)))
    return "<h3>%s</h3><div class=wrap><table%s>%s</table></div>" % (html.escape(table["title"]), " class=text" if table.get("blank") else "", "".join(rows))


def render(draft, book):
    sources = _Sources(book)
    tables = {t["id"]: t for t in book["tables"]}
    body, paragraph, bullets = [], [], []

    def flush():
        if paragraph:
            body.append("<p>%s</p>" % _inline(" ".join(paragraph), book, sources))
            paragraph.clear()
        if bullets:
            body.append("<ul>%s</ul>" % "".join("<li>%s</li>" % _inline(b, book, sources) for b in bullets))
            bullets.clear()

    for raw in draft.splitlines():
        line = raw.strip()
        table = TABLE.match(line)
        if not line:
            flush()
        elif table:
            flush()
            body.append(_table(tables[table.group(1)], book, sources))
        elif line.startswith("## "):
            flush()
            body.append("<h2>%s</h2>" % html.escape(line[3:]))
        elif line.startswith(("- ", "* ")):
            if paragraph:
                flush()
            bullets.append(line[2:])
        elif bullets:
            bullets[-1] += " " + line
        else:
            paragraph.append(line)
    flush()

    company = book["company"]
    title = "%s: %s" % (company["name"], book["title"])
    meta = " · ".join(str(x) for x in (
        "%s: %s" % (company.get("exchange") or "Ticker", company["ticker"].upper()),
        company.get("sector"), "%s, ended %s" % (book["period"], book["periodEnd"]) if book.get("periodEnd") else None) if x)
    notes = "".join("<p class=notes>%s</p>" % html.escape(n) for n in book["notes"])
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1"><title>%s</title><style>%s</style></head>'
        "<body><main><h1>%s</h1><p class=meta>%s</p><p class=warn>%s</p>%s%s%s"
        "<footer>Text written by AI. Numbers filled in by code from company filings. Data: "
        '<a href="https://vitati360.com">Vitati360</a>.<p>%s</p></footer>'
        "</main></body></html>"
    ) % (html.escape(title), STYLE, html.escape(title), html.escape(meta), WARNING + ("<br><strong>%s</strong>" % html.escape(book["warning"]) if book.get("warning") else ""), "".join(body), notes, sources.listing(), DISCLAIMER)
