# Open Equity Analyst

Equity research skills for AI assistants, where **the AI writes the words and code writes the numbers**.

Ask how a company's quarter went and get a report you can share. Every figure comes from
the company's filings and is numbered back to its source. If the AI types a number itself,
or uses one with no source, the report is refused.

> **Early version.** Two skills so far. For information only, not investment advice.

## Skills

| Skill | What you get |
|---|---|
| `earnings-review` | The latest quarter against a year earlier: results, segments, KPIs, cash and debt, and what to watch |
| `company-snapshot` | The last five full years: growth, profitability, cash, debt, and where the money comes from |

Planned: peer comparison, segment and KPI trends, valuation at your price,
and investor-style checklists.

## Install in Claude Code

You need Python 3.9 or newer and a [Vitati360](https://vitati360.com) API key.

```
/plugin marketplace add Vitati360/open-equity-analyst
/plugin install equity-analyst@open-equity-analyst
```

Save your key once, in your own terminal, from a copy of this repository:

```bash
python3 plugins/equity-analyst/scripts/analyst.py login
```

Or set `VITATI360_API_KEY`. The key is sent only to the Vitati360 API. Then ask:

> How was Cummins' latest quarter?
>
> Give me a snapshot of Cummins.

Reports are saved in `equity-analyst-reports/` in your current folder.

## How it works

1. A script fetches the data and gives each value an id, such as `revenue.now`.
2. The AI writes: `Revenue rose {{revenue.change}} to {{revenue.now}}.`
3. The checker refuses typed numbers, unknown ids, wording that contradicts the number, and
   claims the data can't support.
4. Code fills in the numbers, numbers the sources and writes one HTML file.

The checks cover the report file. They can't control what an assistant says in chat.

## What it doesn't do

No share prices, news, analyst estimates or management comments. It never recommends
buying or selling.

## Development

No packages to install. Run the tests with:

```bash
python3 -m unittest discover tests
```

MIT licence.
