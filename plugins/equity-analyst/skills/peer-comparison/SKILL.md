---
name: peer-comparison
description: Compares a company with peers on growth, margins, returns, cash and debt, with peer medians and ranks, as a shareable HTML report where every number is sourced. Use when the user asks to compare companies, how a company stacks up against competitors, or which of several has better margins, growth or debt. For one company alone use company-snapshot.
---

# Peer comparison

You write the words. Code writes the numbers. The report is refused if you type one.

## Steps

1. Settle the peers. Use the companies the user named. If they named none, suggest three to six
   with similar businesses and ask before fetching. The data has no peer list, so say the
   suggestion is yours.

2. Get the facts. The first ticker is the company in question. One to eight peers follow.

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/analyst.py" peers TICKER PEER PEER PEER --country us
   ```

   Write `TICKER:COUNTRY` for a peer listed elsewhere, such as `EW:PH`.

   If the API key is missing or refused, ask the user to run
   `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/analyst.py" login` in their own terminal.
   Never ask for the key in chat.

3. Read the notes first: they name peers that were left out, belong to another industry or have
   a different year end. Then find where the company differs most from its peers.

4. Create the draft with the Write tool, at the path it printed, using this shape. Keep each section to two to four
   sentences.

   ```markdown
   ## In short
   Where the company leads, where it trails, and what connects the two.
   [[standing]]

   ## Growth
   [[growth]]

   ## Profitability
   [[profitability]]

   ## Cash and debt
   [[cash]]
   [[debt]]

   ## What to watch
   - **Claim.** The evidence. Wrong if: something a later filing would show.
   ```

5. Publish. If it lists problems, fix the draft and run it again.

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/analyst.py" report FACTS_FILE DRAFT_FILE
   ```

6. Give the user the report path and a two-sentence takeaway. Take any number in chat from
   the facts list exactly as shown. End with: "For information only, not investment advice."
   If the user asks whether to buy, sell or hold, say this tool does not give advice.

## Writing with facts

- Write ids, not values: `EBITDA margin was {{cmi.ebitdaMargin}}, {{cmi.ebitdaMargin.gap}} the peer median.`
- `.gap` already says "above", "below" or "level with". `.rank` already says "2nd highest of 5".
- The checker can't test words like "best" or "largest gap". Look at the table before using one.
- If you need a number that is not in the list, leave the point out. Don't work it out yourself.

## Judgement

- A high rank is not always good. High net debt or capital spending can be a weakness or a choice.
- Different business models explain many gaps. Two companies in one industry can still differ:
  don't call a lower margin worse without saying so.
- High return on equity can come from high debt. Check it against return on invested capital.
- One-year growth can be an odd year. Set it beside the three-year rate.
- With two or three peers, the median moves a lot when one changes. Say so if it matters.
- Don't explain a gap from memory. Only this data can be checked.
- No buy, sell or hold recommendation, and no comment on which shares are cheap.
