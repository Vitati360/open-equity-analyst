#!/usr/bin/env python3
"""Commands the skills use.

  analyst.py login                       save your Vitati360 API key
  analyst.py earnings TICKER             latest quarter: fetch data, list the facts to write with
  analyst.py snapshot TICKER             last five full years: the same
  analyst.py report FACTS DRAFT          check the draft and write the HTML report
"""
import argparse
import getpass
import json
import re
import sys
from datetime import date
from pathlib import Path

import api
import facts
import report

OUT = Path("equity-analyst-reports")


def cmd_login(_args):
    key = getpass.getpass("Vitati360 API key (hidden): ").strip()
    if not key:
        raise api.ApiError("No key entered.")
    api.save_key(key)
    print("Saved to %s" % api.KEY_FILE)


def find_company(args):
    path = api.company_path(args.ticker, args.country)
    try:
        return path, api.get(path)
    except api.ApiError as error:
        if "not found" not in str(error) or len(args.ticker) < 2:
            raise
        found = api.get("/companies", q=args.ticker, limit=5)
        names = ", ".join("%s (%s, %s)" % (c["name"], c["ticker"].upper(), c["country"]) for c in found)
        raise api.ApiError("No company with ticker %s.%s" % (args.ticker.upper(), " Did you mean: %s?" % names if names else "")) from None


def cmd_facts(args):
    path, profile = find_company(args)
    financials = api.get(
        path + "/financials", period=args.period, fromYear=date.today().year - args.years, include="sources",
        sections=",".join((facts.SUMMARY, facts.SEGMENTS, facts.KPIS)),
    )
    show(args.build(profile, api.get(path + "/metrics"), financials), args.command)


def show(book, kind):
    """Saves the facts and prints them for the writer."""
    OUT.mkdir(exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9.-]", "_", book["company"]["ticker"].upper())
    stem = "%s-%s-%s" % (safe, book["period"].replace(" ", "-"), kind)
    target = OUT / (stem + ".facts.json")
    target.write_text(json.dumps(book, indent=1, ensure_ascii=False), encoding="utf-8")

    print("%s, %s compared with %s" % (book["company"]["name"], book["period"], book["prior"]))
    print("Facts file: %s\nWrite the draft to: %s\n" % (target, OUT / (stem + ".draft.md")))
    for table in book["tables"]:
        print("[[%s]] %s" % (table["id"], table["title"]))
        for row in table["rows"]:
            cells = ["%s = %s" % (c, book["facts"][c]["display"]) for c in row["cells"] if c]
            print("  %s: %s" % (row["label"], " | ".join(cells)))
        print()
    for note in book["notes"]:
        print("Note: " + note)


def cmd_report(args):
    book = json.loads(Path(args.facts).read_text(encoding="utf-8"))
    draft = Path(args.draft).read_text(encoding="utf-8")
    problems = report.check(draft, book)
    if problems:
        print("Not published. Fix these and run it again:", file=sys.stderr)
        for problem in problems:
            print("- " + problem, file=sys.stderr)
        return 1
    target = Path(args.facts).with_name(Path(args.facts).name.replace(".facts.json", "") + ".html")
    target.write_text(report.render(draft, book), encoding="utf-8")
    print("Report: %s" % target.resolve())
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("login").set_defaults(run=cmd_login)
    # Years to ask for: one more than needed, because the newest year may not be filed yet.
    for name, build, period, years in (("earnings", facts.build_earnings, "quarterly", 3),
                                       ("snapshot", facts.build_snapshot, "annual", facts.SNAPSHOT_YEARS + 1)):
        command = commands.add_parser(name)
        command.add_argument("ticker")
        command.add_argument("--country", default="us")
        command.set_defaults(run=cmd_facts, build=build, period=period, years=years)
    publish = commands.add_parser("report")
    publish.add_argument("facts")
    publish.add_argument("draft")
    publish.set_defaults(run=cmd_report)
    args = parser.parse_args()
    try:
        return args.run(args) or 0
    except (api.ApiError, ValueError, OSError) as error:
        print("Error: %s" % error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
