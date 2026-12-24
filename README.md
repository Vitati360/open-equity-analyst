# Open Equity Analyst

Equity research skills for AI assistants, where **the AI writes the words and code writes the numbers**.

Ask how a company's quarter went and get a report you can share. Every figure comes from
the company's filings, or is worked out from them, and is numbered back to its source. If the AI types a number itself,
or uses one with no source, the report is refused.

> **⚠️ NOT INVESTMENT ADVICE. For information and education only.**
> AI writes the text and can make mistakes, and the data can be wrong. Check everything against
> the original filings. **You use this software at your own risk. Vitati360 and the contributors
> are not liable for any loss that comes from using it.** Read the full [disclaimer](DISCLAIMER.md).

This is an early version, with six skills.

## Skills

| Skill | What you get |
|---|---|
| `earnings-review` | The latest quarter against a year earlier: results, segments, KPIs, cash and debt, and what to watch |
| `company-snapshot` | The last five full years: growth, profitability, cash, debt, and where the money comes from |
| `segment-kpi-trends` | Which segments, products and regions drove growth and profit over five full years, and how the KPIs moved |
| `valuation-check` | What a share price **you enter** means: P/E, EV multiples, cash flow yield, and the growth that price assumes. No price target |
| `investor-lens` | Which tests a company meets on checklists based on published ideas of Benjamin Graham, Warren Buffett and Peter Lynch |
| `peer-comparison` | A company against peers you name: growth, margins, returns, cash and debt, with medians and ranks |

The investor checklists are our own reading of published ideas. The people named have not reviewed
or endorsed them.

## Install in Claude Code

You need Python 3.9 or newer and a [Vitati360](https://vitati360.com) API key.

```
/plugin marketplace add Vitati360/open-equity-analyst
/plugin install equity-analyst@open-equity-analyst
```

Save your key once, in your own terminal:

```bash
git clone https://github.com/Vitati360/open-equity-analyst
cd open-equity-analyst
python3 plugins/equity-analyst/scripts/analyst.py login
```

Or set `VITATI360_API_KEY`. The key is sent only to the Vitati360 API. Then ask:

> How was Cummins' latest quarter?
>
> Give me a snapshot of Cummins.
>
> What is driving growth at Otis?
>
> What growth does a price of $500 assume for Cummins?
>
> Run the investor checklists on Cummins.
>
> Compare Cummins with Dover, Parker-Hannifin and Illinois Tool Works.

Reports are saved in `equity-analyst-reports/` in your current folder.

## How it works

1. A script fetches the data and gives each value an id, such as `revenue.now`.
2. The AI writes: `Revenue rose {{revenue.change}} to {{revenue.now}}.`
3. The checker refuses typed numbers, unknown ids, "rose" beside a fall, common advice wording,
   and topics the data doesn't cover.
4. Code fills in the numbers, numbers the sources and writes one HTML file.

The checks have limits. They can't tell when the AI picks the wrong figure, or draws a wrong
conclusion from a right one, and they don't cover what an assistant says in chat. So read the
report against its sources.

## What it doesn't do

No news, analyst estimates or management comments, and no share prices of its own: you enter the
price. It never gives a price target or recommends buying or selling.

## Development

No packages to install. Run the tests with:

```bash
python3 -m unittest discover tests
```

## Licence and disclaimer

[MIT licence](LICENSE). By using this software you accept the [disclaimer](DISCLAIMER.md).
