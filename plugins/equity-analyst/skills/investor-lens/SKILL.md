---
name: investor-lens
description: Checks a company against checklists based on published ideas of Benjamin Graham, Warren Buffett and Peter Lynch, showing which tests it meets with the numbers behind each, as a shareable HTML report where every number is sourced. Use when the user asks for a value-investing check, a Graham, Buffett or Lynch style check, or an investor checklist. It gives no overall score and no view on whether to buy.
---

# Investor lens

You write the words. Code runs the tests and writes the numbers. The report is refused if you
type one. The checklists are our reading of published ideas. Never speak for the people named.

## Steps

1. Ask for a share price if the user did not give one, and say it is optional. Without it, three
   tests are not run. Never use a price from memory.

2. Get the facts. Leave out `--price` if there is none.

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/analyst.py" lens TICKER --price PRICE --country us
   ```

   Outside the US, add `--currency` with the currency of the price, such as `--currency EUR`.
   The price must be in the currency the company reports in. Don't convert it yourself.

   If the API key is missing or refused, ask the user to run
   `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/analyst.py" login` in their own terminal.
   Never ask for the key in chat.

3. Read the results and the record. Find what the missed tests have in common.

4. Create the draft with the Write tool, at the path it printed, using this shape. Keep each section to two to four
   sentences.

   ```markdown
   ## In short
   Where the checklists agree, where they differ, and why.

   ## Ideas from Benjamin Graham
   [[graham]]

   ## Ideas from Warren Buffett
   [[buffett]]

   ## Ideas from Peter Lynch
   [[lynch]]

   ## What to watch
   [[record]]
   - **Claim.** The evidence. Wrong if: something a later filing would show.
   ```

5. Publish. If it lists problems, fix the draft and run it again.

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/analyst.py" report FACTS_FILE DRAFT_FILE
   ```

6. Give the user the report path and a two-sentence takeaway. Take any number in chat from
   the facts list exactly as shown. End with: "For information only, not investment advice. The
   people named have not endorsed this." If the user asks whether to buy, sell or hold, say this
   tool does not give advice.

## Writing with facts

- Write ids, not values: `It met {{graham.met}} tests. Current assets were {{graham.currentRatio}} of current liabilities.`
- The result of a test is its own id: `{{graham.pe.result}}`. In a sentence, plain words read better.
- If you need a number that is not in the list, leave the point out. Don't work it out yourself.

## Judgement

- Explain the tests that matter most for this business. Don't walk through every row.
- One bad year can fail several tests at once. Say so instead of counting it several times.
- "Not tested" is not a fail. Never write it as one.
- A near miss is still a miss, but say it was close.
- The tests are old and ignore industry. Software firms and firms that buy back many shares often
  miss the balance sheet tests for reasons other than weakness.
- Don't add the three counts into one score or rank the company with them.
- Write "the test based on Graham's book", not "Graham would" or "Buffett likes". The checker
  refuses the second kind.
- Don't explain a result from memory, in the report or in chat. Only this data can be checked.
- No buy, sell or hold recommendation.
