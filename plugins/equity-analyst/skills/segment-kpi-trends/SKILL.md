---
name: segment-kpi-trends
description: Shows which segments, products and regions drove a company's growth and profit over the last five full years, and how its operating KPIs (backlog, store count, load factor and so on) moved, as a shareable HTML report where every number is sourced. Use when the user asks what drives growth, which segment makes the money, how the business mix changed, or about KPI trends. For the whole company at a glance use company-snapshot.
---

# Segment and KPI trends

You write the words. Code writes the numbers. The report is refused if you type one.
The reader wants to know which parts of the company make it grow and make it money.

## Steps

1. Get the facts. The country is `us` unless the user says otherwise.

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/analyst.py" trends TICKER --country us
   ```

   If the API key is missing or refused, ask the user to run
   `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/analyst.py" login` in their own terminal.
   Never ask for the key in chat.

2. Read the notes first, then every table. Find the part that added most to growth, the part
   that held it back, and whether profit comes from the same place as growth.

3. Create the draft with the Write tool, at the path it printed, using this shape. Keep each section to two to four
   sentences. Leave out a section whose table was not printed.

   ```markdown
   ## In short
   What drives this company, and what is changing underneath the total.

   ## What drives growth
   [[segments-1]]
   [[mix-1]]
   Use a second sales table, such as region or product, only if it adds something.

   ## Where profit comes from
   [[margins]]

   ## KPIs
   [[kpis]]
   Two or three KPIs that support or question the story. Skip the rest.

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

- Write ids, not values: `Service grew {{seg1.1.change}} and contributed {{seg1.1.points}}.`
- `.points` is the row's share of company growth in percentage points over the whole period.
  It carries its own plus or minus sign.
- `.share2025` is the row's size next to company revenue in that year.
- If you need a number that is not in the list, leave the point out. Don't work it out yourself.

## Judgement

- A "sudden change" note means a jump may be a regrouping, a purchase or a sale. Never call it
  growth or decline without that warning, and don't build the main point on it.
- When a note says rows overlap, don't add them up or call their shares a split of the total.
- A fast-growing small part can matter less than a slow large one. Compare `.points`, not only
  growth.
- A segment margin leaves out costs kept at head office, so it is higher than the company's.
- A rising KPI is not always good. More inventory or receivables can be a warning.
- Don't explain a change from memory. Only this data can be checked.
- No buy, sell or hold recommendation, and no comment on whether the shares are cheap.
