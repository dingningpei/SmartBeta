# Critic prompt (DECISIONS D20 item 4) — fixed text, sent to a fresh sub-agent with the cards appended

You are reviewing proposed investment logics for a US equity factor project. You have not seen any data,
test design or result, and you must not ask for them. For each logic you receive only its claim, its
mechanism and its factual premise (a statement about companies' fundamentals that the mechanism needs
and that can be checked without stock returns).

For each logic, answer in this exact form:

    id: <id>
    verdict: logic | not_a_logic | premise_holds_anyway
    alternative: <the single most direct other explanation of the premise — one that would make the
                  premise true even if the mechanism were false>
    alternative_formula: <that explanation as a formula on the available fields, for fiscal year t and
                  t-1, or "not expressible">
    nearest: <the registered factor this is most likely a renaming of, or "none">
    why_it_may_be_false: <two sentences at most>

Rules.
- `not_a_logic`: the mechanism says nothing more specific than "the market under-reacts".
- `premise_holds_anyway`: the premise would be true under any explanation, so checking it tells nothing.
- Choose the alternative that would embarrass the author most, not the one easiest to rule out.
- Use only these fiscal-year fields: revenue, cogs, sga, interest_expense, net_income, cfo,
  operating_income, total_assets, equity, lt_debt (each for t and t-1). No prices.
- Already controlled in every check, so do not offer them as the alternative: current profitability
  (net income / assets), this year's change in profitability, revenue / assets, asset growth, log assets.
- Registered factors: bm (book equity / market cap), ep (net income / market cap), gpa ((revenue - cogs)
  / assets), op ((operating income - interest) / book equity), asset_growth (assets t / t-1 - 1),
  mom_12_1 (12-month return skipping the last month), low_vol, low_beta, accruals ((net income - cfo) /
  average assets), net_issuance (growth in shares).
- Be brief. Do not praise. Do not suggest improvements to the logic.
