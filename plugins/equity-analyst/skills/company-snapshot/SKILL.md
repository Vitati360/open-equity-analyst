---
name: company-snapshot
description: One-page picture of a company from its last five full years - growth, profitability, cash, debt and where the money comes from - as a shareable HTML report where every number is sourced. Use when the user asks for an overview, snapshot or profile of a company's financials, or whether a business is healthy. For the latest quarter use earnings-review.
---

# Company snapshot

You write the words. Code writes the numbers. The report is refused if you type one.
The reader is new to this company: help them see quickly whether it is a healthy business.

## Steps

1. Get the facts. The country is `us` unless the user says otherwise.

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/analyst.py" snapshot TICKER --country us
   ```

   If the API key is missing or refused, ask the user to run
   `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/analyst.py" login` in their own terminal.
   Never ask for the key in chat.

2. Read every table it prints. Decide the main strength and the main weakness.

3. Create the draft with the Write tool, at the path it printed, using this shape. Keep each section to two to four
   sentences.

   ```markdown
   ## In short
   The main strength, the main weakness, and what decides which one wins.

   ## Growth
   [[growth]]

   ## Profitability
   [[profitability]]

   ## Cash
   [[cash]]
   Whether profit becomes cash, and where the cash goes.

   ## Debt
   [[debt]]

   ## Where the money comes from
   [[segments-1]]
   Leave out this section if there is no segment table.

   ## What to watch
   - **Claim.** The evidence. Wrong if: something a later filing would show.
   ```

4. Publish. If it lists problems, fix the draft and run it again.

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/analyst.py" report FACTS_FILE DRAFT_FILE
   ```

5. Give the user the report path and a two-sentence takeaway. Take any number in chat from
   the facts list exactly as shown. End with: "For information only, not investment advice."
   If the user asks whether to buy, sell or hold, say this tool does not give advice.

## Writing with facts

- Write ids, not values: `Revenue grew {{revenue.change}} to {{revenue.2025}}.`
- `revenue.change` already says "a year". Percentages show their total change in points (`pp`).
- After "fell" or "paid", the minus sign is dropped for you.
- If you need a number that is not in the list, leave the point out. Don't work it out yourself.

## Judgement

- Yearly change uses only the first and last year. Look at the years between, and say so when
  growth came in one jump, reversed, or started from an unusual year.
- A single odd year can be a one-off. Call it unusual, but don't give a reason: this data has
  no explanation from management.
- High return on equity can come from high debt. Check it against return on invested capital.
- Compare free cash flow with dividends and buybacks. Say so if the company pays out more
  than it generates.
- A table marked "part of the company only" must not be described as the whole company.
- Segment tables can include subtotals and sales between segments. Never add rows together.
- Don't describe products or history from memory. Only this data can be checked.
- No buy, sell or hold recommendation, and no comment on whether the shares are cheap.
