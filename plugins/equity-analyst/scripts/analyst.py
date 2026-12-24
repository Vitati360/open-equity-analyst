#!/usr/bin/env python3
"""Commands the skills use.

  analyst.py login                       save your Vitati360 API key
  analyst.py earnings TICKER             latest quarter: fetch data, list the facts to write with
  analyst.py snapshot TICKER             last five full years: the same
  analyst.py trends TICKER               segments and KPIs over five full years
  analyst.py peers TICKER PEER PEER...   compare with companies you name; add :COUNTRY if not --country
  analyst.py value TICKER PRICE          what a share price you enter assumes
  analyst.py lens TICKER [--price PRICE] checklists based on Graham, Buffett and Lynch
  analyst.py report FACTS DRAFT          check the draft and write the HTML report
"""
import argparse
import getpass
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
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


def find_company(ticker, country):
    path = api.company_path(ticker, country)
    try:
        return path, api.get(path)
    except api.ApiError as error:
        if "not found" not in str(error) or len(ticker) < 2:
            raise api.ApiError("%s: %s" % (ticker.upper(), error)) from None
        found = api.get("/companies", q=ticker, limit=5)
        names = ", ".join("%s (%s, %s)" % (c["name"], c["ticker"].upper(), c["country"]) for c in found)
        raise api.ApiError("No company with ticker %s.%s" % (ticker.upper(), " Did you mean: %s?" % names if names else "")) from None


def cmd_facts(args):
    path, profile = find_company(args.ticker, args.country)
    financials = api.get(
        path + "/financials", period=args.period, fromYear=date.today().year - args.years, include="sources",
        sections=",".join((facts.SUMMARY, facts.SEGMENTS, facts.KPIS)),
    )
    show(args.build(profile, api.get(path + "/metrics"), financials), args.command)


def cmd_peers(args):
    wanted = []
    for name in [args.ticker] + args.peers:
        ticker, _, country = name.lower().partition(":")
        if (ticker, country or args.country) not in wanted:
            wanted.append((ticker, country or args.country))
    if not 2 <= len(wanted) <= facts.MAX_PEERS + 1:
        raise ValueError("Name one to %d peers, different from the company itself." % facts.MAX_PEERS)

    def fetch(company):
        path, profile = find_company(*company)
        financials = api.get(path + "/financials", period="annual", fromYear=date.today().year - facts.PEER_YEARS,
                             include="sources", sections=facts.SUMMARY)
        return profile, api.get(path + "/metrics"), financials

    with ThreadPoolExecutor(3) as pool:  # a few at a time, to stay polite to the API
        show(facts.build_peers(list(pool.map(fetch, wanted))), args.command)


def cmd_priced(args):
    if args.price is not None and not args.currency and args.country.lower() != "us":
        raise ValueError("Add --currency with the currency of the price, such as --currency EUR.")
    path, profile = find_company(args.ticker, args.country)
    financials = api.get(path + "/financials", period="all", fromYear=date.today().year - args.years,
                         include="sources", sections=args.sections)
    show(args.build(profile, api.get(path + "/metrics"), financials, args.price, args.currency or "USD",
                    date.today().isoformat()), args.command)


def show(book, kind):
    """Saves the facts and prints them for the writer."""
    OUT.mkdir(exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9.-]", "_", book["company"]["ticker"].upper())
    stem = "%s-%s-%s" % (safe, book["period"].replace(" ", "-"), re.sub(r"[^A-Za-z0-9.-]", "_", book.get("fileTag") or kind))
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
    print("Note: For information only, not investment advice. See DISCLAIMER.md.")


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
                                       ("snapshot", facts.build_snapshot, "annual", facts.SNAPSHOT_YEARS + 1),
                                       ("trends", facts.build_trends, "annual", facts.SNAPSHOT_YEARS + 1)):
        command = commands.add_parser(name)
        command.add_argument("ticker")
        command.add_argument("--country", default="us")
        command.set_defaults(run=cmd_facts, build=build, period=period, years=years)
    peers = commands.add_parser("peers")
    peers.add_argument("ticker")
    peers.add_argument("peers", nargs="+", metavar="PEER")
    peers.add_argument("--country", default="us")
    peers.set_defaults(run=cmd_peers)
    value = commands.add_parser("value")
    value.add_argument("ticker")
    value.add_argument("price", type=float)
    value.add_argument("--currency", help="currency of the price; USD for US companies")
    value.add_argument("--country", default="us")
    value.set_defaults(run=cmd_priced, build=facts.build_valuation, years=facts.SNAPSHOT_YEARS + 1, sections=facts.SUMMARY)
    lens = commands.add_parser("lens")
    lens.add_argument("ticker")
    lens.add_argument("--price", type=float, help="a share price, for the tests that need one")
    lens.add_argument("--currency", help="currency of the price; USD for US companies")
    lens.add_argument("--country", default="us")
    lens.set_defaults(run=cmd_priced, build=facts.build_lens, years=facts.LENS_YEARS + 1, sections=facts.SUMMARY + "," + facts.BALANCE)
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
    except (KeyError, TypeError, AttributeError) as error:
        print("Error: the data has a form this version cannot read (%s: %s). Check for an update." % (type(error).__name__, error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
