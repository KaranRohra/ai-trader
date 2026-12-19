---
name: risk-manager
description: Risk rules and position-sizing math for the AI Trader - each strategy's own money and risk settings chosen by the user (sizing, max positions, weekly loss limit, drawdown halt, market filter, broker-side stop, stops only up), the account-wide LIVE limits, plus the rules for every strategy (bot-only positions, one LIVE strategy per stock at each broker). Read before placing any order; use when the user asks about risk, sizing or limits.
---

# Risk Manager

## Where the rules come from
Every strategy has its own **risk block**, answered by the user in the `strategies` skill's setup flow (risk questions → review screen → Start). It's stored in `~/ai-trader/strategies/<id>.json` → `risk`, with the date it was `confirmed`. The bot never invents, assumes or relaxes a risk rule:
- A strategy whose risk isn't confirmed is **not traded** (`journal.py status` → `block_reasons: risk_not_confirmed`; the scan says `risk_confirmed: false`).
- Claude and the strategy-lab can't change a risk answer during a run. The lab may *suggest* a change; it applies only when the user picks Apply.
- `null` means the user chose "no limit" for that rule. Respect that; don't add your own.

`python3 <base>/../strategies/scripts/strategy.py show --id <id>` → `your_risk_rules` shows the current answers.

## Each strategy has its own money
Every strategy on the bot has an amount in ₹ the user gave it and a mode (PAPER or LIVE): its *book* (`journal.py status` → `strategies[]`: `amount`, `equity`, `cash`). **Everything in the table below is measured on the strategy's own book**: sizes use its equity, `max_positions` counts its positions, the weekly loss limit and drawdown halt use its own week P&L and its own drawdown. A strategy never spends another's cash: `journal.py open` refuses a buy that costs more than its cash. Money the user adds or takes out later (`set-amount`) is not profit or loss; returns and drawdowns are time-weighted.

## The account-wide limits (LIVE)
When two or more strategies trade LIVE, the user also answers two limits for the whole LIVE account (`config.json` → `account_risk`, set with `strategy.py account-risk`; each can be none):
- `weekly_loss_limit_pct`: the LIVE strategies together lose this % in a week → no LIVE strategy buys until Monday (`account_weekly_loss_limit`).
- `halt_drawdown_pct`: the LIVE money together falls this % from its best level → no LIVE strategy buys (`account_drawdown_halt`).
Until they are answered, new LIVE buys are blocked (`account_limits_not_confirmed`). PAPER strategies never count toward them. Exits and stops always run. They cover all real money together, **at every broker** (one set, not one per broker).

## The rules for every strategy
**One LIVE strategy per stock at each broker.** A broker account sees one holding per stock, and two stop orders on the same shares would clash, so a stock held by one LIVE strategy can't be bought by another LIVE strategy **that trades through the same broker** (`journal.py open` refuses; log `held_by_other_strategy`). When two want it the same day, the one higher in the priority order buys first. LIVE strategies at different brokers may both hold it (separate demat accounts, separate stop orders). PAPER strategies may hold the same stock as others.

**Bot-only positions.** The bot's positions are the ones in `positions.json`; its order ids are in the journal, and its orders are tagged `CLAUDEBOT` where the broker supports tags. Never sell any other holding, and never modify or delete a GTT or stop order that isn't the bot's, even if it has the same symbol. If the user already owns a stock outside the bot, the bot does not buy it (log `vetoed: already_held_outside_bot`).

## What the engine supports today
NSE cash equity, delivery (CNC), long only, LIMIT entries, the broker's stop/target orders (GTT/OCO, or a day stop-loss order) and MARKET exits. That's a limit of the current engine, not a risk rule: never place MIS, MTF, NRML, F&O, BSE, AMO or short orders.

## The strategy's risk rules (as the user answered them)
| Setting | What the bot does |
|---|---|
| `sizing` | `risk`: qty = floor(equity × pct ÷ stop distance). `fixed_pct`: qty = floor(equity × pct ÷ limit price) |
| `max_positions` | no new entry when this many bot positions are open (null = no limit; cash still limits it) |
| `max_position_pct` | qty × limit price at most this % of equity (null = no cap) |
| `weekly_loss_limit_pct` | week P&L at or below −this % → no new entries until next Monday (`new_entries_blocked`, reason `weekly_loss_limit`) |
| `halt_drawdown_pct` | equity this % or more below its highest level → no new entries (reason `drawdown_halt`). Tell the user clearly at the top of the summary. Exits and stops keep running |
| `regime` | the market filter fails → no new entries (scan → `regime.new_entries_allowed: false`) |
| `broker_stop_required` | true: every position gets a stop order **kept at the broker** (GTT/OCO) right after the fill; if it can't be placed after 2 attempts, sell the position. On a broker whose stop only lasts a day (`day_sl`) or that has none (`bot_watch`), LIVE entries are blocked (`broker_stop_unavailable`) until the user changes this answer. false: the strategy may have no broker stop; the bot's checks at each run and the strategy's exit rules close positions |
| `stops_only_up` | true: `journal.py stop` refuses a lower stop. false: a trailing stop may also move down |

All counts and P&L use the strategy's own book (its money, its positions). The account-wide limits above use the whole LIVE account.

**When in doubt, don't trade.** For an unknown error, odd data or an unexpected holding, skip the trade, log why, and tell the user.

## Sizing details
- Equity comes from `journal.py status` → the strategy's `equity`: its money + its realized P&L + its open positions at market.
- Stop distance: `stop_distance` from the scan (pct and ATR stops, measured from the fill), or limit price − `stop_level` (chart-level stops).
- Cap: also at most the strategy's own `cash` (`journal.py status`, or `strategy_cash_left` after each fill). In LIVE also at most **the strategy's broker's** free cash (`funds` tool; Zerodha: `get_margins` → equity → available cash; none → the bot's own books, or ask the user in Manual mode), since the strategies at that broker share its account.
- If qty < 1, skip with `skipped_cash`. The scan's `qty_est` already applies the sizing with the equity you passed; recompute only if the cash check changes it.

**Worked example (risk sizing, 2% of the strategy's equity, 14% stop).** The strategy's equity ₹1,00,000, risk ₹2,000. Signal close ₹990, limit ₹1,000, stop distance 14% × 990 = ₹138.6 → qty = floor(2,000 ÷ 138.6) = 14 (₹14,000). If it fills at ₹995: stop = 995 − 138.6 = ₹856.40 and a 1:2 target = 995 + 2 × 138.6 = ₹1,272.20, tick-rounded.
