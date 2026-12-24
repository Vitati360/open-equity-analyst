---
name: earnings-review
description: Review a company's latest quarter against the same quarter a year earlier, with segments, KPIs, cash and debt, as a shareable HTML report where every number is sourced. Use when the user asks how a company's latest quarter, results or earnings went.
---

# Earnings review

You write the words. Code writes the numbers. The report is refused if you type one.

## Steps

1. Get the facts. The country is `us` unless the user says otherwise.

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/analyst.py" earnings TICKER --country us
   ```

   If the API key is missing or refused, ask the user to run
   `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/analyst.py" login` in their own terminal.
   Never ask for the key in chat.

2. Read every table it prints. Decide the two or three things that matter most this quarter.

3. Create the draft with the Write tool, at the path it printed, using this shape:

   ```markdown
   ## Summary
   The answer first: was it a good quarter, and why.

   ## Results
   [[key-figures]]
   What moved revenue, margins and profit.

   ## Segments
   [[segments-1]]
   Which parts grew and which held the company back. Leave out if there is no table.

   ## Cash and debt
   Whether profit turned into cash, and what happened to debt.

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

- Write ids, not values: `Revenue rose {{revenue.change}} to {{revenue.now}}.`
- After "fell" or "down", the minus sign is dropped for you.
- `pp` means percentage points and is already in the fact. Don't add units.
- Place a table with its id on its own line, such as `[[trend]]` or `[[kpis]]`.
- If you need a number that is not in the list, leave the point out. Don't work it out yourself.

## Judgement

- Say what the numbers show, not why management thinks it happened. This data has no
  management comments, analyst estimates, news or share prices.
- One quarter can mislead. Check it against `[[trend]]` before calling something a trend.
- Segment tables can include subtotals, and the same sales can appear by product and by region.
  Never add rows together.
- Compare profit with cash. If profit rose and cash fell, say so in the summary.
- Every point under "What to watch" needs a "Wrong if" that a later filing could prove.
- Mention missing figures the notes list, if they matter to the conclusion.
- Don't explain a result from memory, in the report or in chat. Only this data can be checked.
- No buy, sell or hold recommendation.
