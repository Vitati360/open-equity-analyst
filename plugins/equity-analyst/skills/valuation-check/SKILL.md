---
name: valuation-check
description: Shows what a share price the user enters means for a company - P/E, EV multiples, free cash flow yield - and how much growth that price assumes (a reverse DCF), as a shareable HTML report where every number is sourced. Use when the user gives a share price and asks what they would be paying, what is priced in, or about valuation. It never gives a price target or a view on whether to buy.
---

# Valuation check

You write the words. Code writes the numbers. The report is refused if you type one.
This answers "what would have to be true at this price?" It never answers "is it worth it?"

## Steps

1. Get the share price from the user. If they gave none, ask for it. Never use a price from
   memory, and never guess one: this data has no prices.

2. Get the facts.

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/analyst.py" value TICKER PRICE --country us
   ```

   Outside the US, add `--currency` with the currency of the price, such as `--currency EUR`.
   The price must be in the currency the company reports in. Don't convert it yourself.

   If the API key is missing or refused, ask the user to run
   `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/analyst.py" login` in their own terminal.
   Never ask for the key in chat.

3. Read the notes. If the result looks far off, such as a P/E many times what you would expect,
   ask the user to check the price and any recent stock split before you write.

4. Create the draft with the Write tool, at the path it printed, using this shape. Keep each section to two to four
   sentences.

   ```markdown
   ## In short
   What the price assumes, next to what the company has done.

   ## What you pay
   [[price]]
   [[multiples]]

   ## What the price assumes
   [[implied]]
   [[past]]
   Compare the assumed growth with the past change.

   ## What to watch
   - **Claim.** The evidence. Wrong if: something a later filing would show.
   ```

5. Publish. If it lists problems, fix the draft and run it again.

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/analyst.py" report FACTS_FILE DRAFT_FILE
   ```

6. Give the user the report path and a two-sentence takeaway. Take any number in chat from
   the facts list exactly as shown. End with: "For information only, not investment advice or a
   price target." If the user asks whether to buy, sell or hold, or what the shares are worth,
   say this tool does not give advice or a value.

## Writing with facts

- Write ids, not values: `At {{price}}, free cash flow would need to grow {{fcf.growth10}}.`
- Always name the discount rate beside an assumed growth rate. Discount rates are in the table
  heading, so point to the table: "at the middle discount rate".
- If you need a number that is not in the list, leave the point out. Don't work it out yourself.

## Judgement

- Give the range across discount rates, not one answer. No rate is the right one.
- When the two starting cash flows give very different growth rates, say why the starting point
  matters. The latest year may be unusually high or low.
- Assumed growth is for free cash flow. Compare it with past free cash flow first, then revenue.
- Past growth is not a forecast. Say the price assumes more or less than the past, and stop there.
- The checker refuses words such as "cheap", "expensive", "fair value" and "undervalued". Don't
  look for another way to say them.
