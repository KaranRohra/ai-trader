---
name: trade-journal
description: The AI Trader's books - a detailed record of every trade from signal to exit (why it was bought, plan, fill, charges, risk, broker stop, best/worst price while open, exit, net P&L, R-multiple), every order/GTT/stop event, every decision (taken, vetoed, skipped) with the signal's numbers, and daily equity for each strategy's own money and for the LIVE and PAPER accounts. Use to log anything the bot does, or when the user asks about a trade, positions, P&L, charges, history or why a trade was skipped.
---

# Trade Journal

The bot keeps its **own** books in `~/ai-trader/journal/`, separate from the rest of the broker account. All writes go through `scripts/journal.py`; never edit the CSV/JSON files by hand.

**One book per strategy.** Each strategy on the bot has its own money, mode (PAPER or LIVE) and broker; each position and trade records the broker it was bought at. Its *book* = that money + its closed trades' net P&L + its open positions; sizes, position counts and its limits use its own book. The LIVE account and the PAPER account are the sums of their books and are never mixed; each is also split by broker (`by_broker`). Money added or taken out (`strategy.py set-amount` / `set-mode`) isn't P&L: returns and drawdowns are time-weighted. The money moves are in `config.json` → `strategies[].funding`.

## Files
| File | One row per | What's in it |
|---|---|---|
| `trades.csv` | trade | Written when the buy fills (status `OPEN`), updated every run, finished at the exit (`CLOSED`). Columns, in groups: **trade** (id, symbol, sector, strategy and version, mode, broker) · **why bought** (signal date and close, rank, score, rules passed, RSI, volume ratio, breakout %, extension %, ATR, turnover, SMA 50/200, 6-month return, market filter, NIFTY 500, Claude's check note) · **plan** (limit, skip-if-open-above, planned qty/stop/target, sizing rule) · **entry** (date, time, order id, qty, avg fill, day open, fill vs limit, fill vs signal close, value, STT, exchange, SEBI, stamp, GST, total charges, cost) · **risk at entry** (stop and stop %, risk per share, ₹ at risk, % of equity at risk, target and target %, reward:risk, position % of equity, equity, open positions) · **broker protection** (`gtt_id` = the id of the stop order at the broker: a GTT/OCO, or the day stop-loss order; `gtt_type` = two_leg, stop_only, target_only, day_sl, bot_watch or none; current stop, stop moves, last move date) · **while open** (last price, unrealized ₹ and %, sessions held, highest close, best and worst price with date, % and R) · **exit** (date, time, order id, via, reason, trigger price, fill, slippage, value, charges itemized incl. DP) · **result** (gross P&L, total charges, net P&L, return %, net return %, R-multiple, net R, days held, % of best move captured, win/loss, equity after) · **exit note** |
| `trade_events.csv` | event | Every step of every trade with date and time: `signal`, `order_placed`, `order_partial`, `order_cancelled`, `order_rejected`, `entry_filled`, `gtt_placed`, `gtt_modified`, `gtt_deleted`, `gtt_replaced`, `gtt_triggered`, `stop_order_placed`, `stop_order_cancelled`, `stop_order_triggered` (day stop-loss orders), `manual_instruction` (Manual mode: what the user was asked to place), `stop_moved` (old → new, why), `exit_order_placed`, `exit_filled`, `closed`, `error`, `note` |
| `decisions.csv` | signal decision | taken / vetoed / skipped / blocked, with the reason and the signal's numbers (close, rank, score, sector, limit, stop, target, qty, value) |
| `daily_books.csv` | run day × strategy book | the strategy's money given, equity, cash, invested, open positions, unrealized, realized, day and week P&L, growth (1.0 = its start), drawdown, open risk, trades closed, version |
| `daily.csv` | run day × account (LIVE / PAPER) | equity, cash, invested, unrealized, realized, day P&L, week P&L, peak, drawdown, open risk (₹ lost if every stop hit now), charges paid, trades closed, NIFTY 500 close, money given, return % |

## Commands
| Command | When |
|---|---|
| `status [--prices JSON]` | start of every run: per strategy (priority order) its mode, broker, money, equity, cash, week P&L, drawdown, limits, `slots_free`, `new_entries_blocked` and `block_reasons`; the LIVE and PAPER `accounts` (with `by_broker`); `account_limits`; `brokers` (each broker in use: its strategies, `login_needed`, `live_positions`, `live_cash_needed`, `first_live_order_pending`); `live_symbols_held` (per broker); open positions |
| `decision --symbol X --strategy ID --decision D --reason "..."` | every signal not taken: `vetoed`, `skipped_gap`, `skipped_slots`, `skipped_cash`, `unfilled`, `blocked_regime`, `blocked_limits`, `blocked_strategy_rule`, `held_by_other_strategy`. The signal's numbers are filled in from that strategy's latest scan |
| `event --symbol X --event E [--price] [--qty] [--order-id] [--gtt-id] [--old] [--new] [--note] [--time]` | each order / broker-stop step that `open`, `stop` and `close` don't log themselves: `order_placed`, `order_partial`, `order_cancelled`, `order_rejected`, `gtt_modified`, `gtt_deleted`, `gtt_replaced`, `stop_order_placed` (also saves its id as the position's protection id), `stop_order_cancelled`, `manual_instruction`, `exit_order_placed`, `error`, `note`. Events logged before the fill attach to the trade when it opens |
| `open --symbol X --qty N --price P [--stop S] [--target T] --strategy ID [--gtt-id] [--order-id] --time HH:MM:SS [--day-open P] --note "..." [--scan FILE]` | after the fill. The position takes the strategy's mode and broker, and its cost (with that broker's charges) comes out of the strategy's cash. Refuses a LIVE buy of a stock another LIVE strategy holds at the same broker, and a buy that costs more than the strategy's cash (`strategy_cash_left` says what's left after each fill). `--price` = average fill, `--time` = the order's exchange time, `--note` = the judgment checks done (one line, e.g. "no results within 5 days; no adverse news; broker close matched scan"). Signal, plan and risk columns come from the scan automatically. Also logs `taken`, `signal`, `entry_filled`, `gtt_placed` |
| `stop --symbol X --stop S [--strategy ID] [--gtt-id] --reason R [--highest-close C]` | after moving a stop. `--reason`: `trail`, `breakeven`, or the strategy's rule name. Refuses a lower stop if the strategy's stops only move up. Logs `stop_moved` |
| `close --symbol X --price P --reason R --via V [--strategy ID] [--trigger-price P] [--order-id] [--time] [--note] [--date]` | after the exit. `--price` = average exit fill; `--via` = `gtt_stop`, `gtt_target` (the broker's GTT/OCO fired), `day_sl` (the day stop-loss order filled), `market_sell`, `manual` (the user sold in the broker's app) or `paper`; `--trigger-price` = the stop/target trigger (or the price the exit was planned at), for slippage. Logs `gtt_triggered`, `exit_filled`, `closed` |
| `snapshot --prices JSON [--scan FILE]` | end of every run: updates each open trade's live columns (last price, unrealized, best/worst since entry from NSE data, sessions held) and writes the day's rows in `daily_books.csv` (one per strategy) and `daily.csv` (one per account) |
| `trade --symbol X` or `trade --id ID` | the user asks about a trade: the whole row by group plus its events |
| `trades [--status OPEN|CLOSED] [--strategy ID]` | a short list of trades |
| `weekly [--week 2026-W45]` | weekly stats, also saved to `weekly/<week>.json` |

When the user asks about a trade, run `trade` and present it as a short trade card (why bought, plan vs fill, risk, broker stop, while open, exit and result, then the events as a timeline). Use only the numbers in the journal.

**Reason format for vetoes:** `<code>: <evidence>`, for example `results_within_5_days: Q2 results on 2026-11-05 (company filing)`. The learning loop groups vetoes by the code before the colon, so keep the codes from the `trading-day` list.

**Charges** are itemized estimates for equity delivery. Brokerage and the DP charge come from the profile of the broker each trade went through (`brokers` skill); the rest is statutory and the same at every broker. Zerodha's: brokerage ₹0, STT 0.1% each side, NSE transaction charge 0.00297% each side, SEBI ₹10 per crore, stamp duty 0.015% on buys, GST 18% on brokerage + exchange + SEBI, DP charge ₹15.34 per stock per sell day. Rates change; override any of them in `~/ai-trader/config.json` → `"charges"` (keys: `brokerage_per_order`, `stt_pct`, `exchange_pct`, `sebi_per_crore`, `stamp_buy_pct`, `gst_pct`, `dp_per_sell`). The contract note is the final word.

**R-multiple.** (exit − entry) ÷ (entry − initial stop); −1R means a full stop-out. **Net R** = net P&L after charges ÷ ₹ at risk.

**Best / worst price** = the highest high and lowest low from the day after entry (official NSE data), and the exit price. **Captured % of best** = (exit − entry) ÷ (best − entry).

`--strategy` on `event` / `stop` / `close` is only needed when two strategies hold the same stock (PAPER books may); the journal says so when it is.

**Upgrade from a single-strategy bot (before Part 6).** The first command after updating moves `config.json` to the strategies list once (backup `config.v4.backup.json`): the bot's capital becomes its strategy's money, in the mode the bot was in, from the day it started, and the old `daily.csv` rows become that strategy's history in `daily_books.csv`. Equity, P&L and drawdown carry on unchanged.

**Upgrade from an older journal.** The first command after updating converts it once: the old files are copied to `journal/backup_before_v2.1/`, closed trades keep their numbers (charges weren't itemized then), and each open position becomes an `OPEN` trade filled in from the bot's saved scan, positions and decisions.
