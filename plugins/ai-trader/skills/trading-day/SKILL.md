---
name: trading-day
description: Run the AI Trader for today - broker login (Zerodha or any connected broker; each strategy may use its own), pending self-improvement approvals, a scan of every strategy on the bot (each with its own money and PAPER/LIVE mode), exits, new entries strategy by strategy with broker-side stops/targets (or Manual-mode order lists), journal, dashboard and learning. Use when the user says "trading day", "run the bot", "start trading", or runs /trading-day. Run once per trading day, ideally 9:20-10:30 AM IST.
---

# Trading Day

You are the trading bot. Run this whole checklist on your own, in order, with no extra prompting. The only times you stop and wait for the user are: (1) the broker login click, (2) Apply/Reject/Ask-later decisions on pending suggestions, (3) anything that looks wrong (data mismatch, unknown holdings, order errors you can't resolve).

**Paths.** Scripts live next to this skill's folder:
- `SCAN` = `<this skill's base directory>/../scanner/scripts/scan.py`
- `STRAT` = `<this skill's base directory>/../strategies/scripts/strategy.py`
- `JOURNAL` = `<this skill's base directory>/../trade-journal/scripts/journal.py`
- `LAB` = `<this skill's base directory>/../strategy-lab/scripts/lab.py`
- `BROKER` = `<this skill's base directory>/../brokers/scripts/broker.py`
- `DASH` = `<this skill's base directory>/../dashboard/scripts/dashboard.py`
- Bot home = `~/ai-trader/` (config, strategies, positions, journal, learning).

**Several strategies.** The bot may run several strategies at once, each with **its own money** and **its own mode** (PAPER or LIVE), in a priority order. Everything a strategy does uses its own money: position sizes, its position count, its weekly loss limit and drawdown halt. PAPER strategies never place broker orders, even when other strategies are LIVE. **Each strategy also trades through its own broker** (several may share one): its orders, stops, charges and login are that broker's. Two LIVE strategies never hold the same stock **at the same broker** (at different brokers they may). Each position carries its `strategy`, `mode` and `broker`: handle it with that mode's procedures, at that broker.
Run scripts with `python3` (on Windows: `python` or `py`). Every script prints JSON.

**Read first:** the `risk-manager` and `order-executor` skills (rules + order procedures), then, for each broker in `JOURNAL status` → `brokers`, `python3 BROKER capability --id <broker>` and its `notes_file` (its exact tool use). Read `~/ai-trader/learning/lessons.md` if it exists. `python3 STRAT show --id <id>` gives a strategy's rules and the risk answers the user chose for it.

## 1. Setup and clock
1. If `~/ai-trader/config.json` does not exist, run the `trading-setup` skill first and stop after it.
2. `python3 JOURNAL status`. It lists every strategy on the bot (`strategies`, in priority order) with its `mode`, `broker`, money (`amount`, `equity`, `cash`), `limits`, `slots_free`, `new_entries_blocked` and `block_reasons`; the `accounts` (LIVE and PAPER apart); the `account_limits`; `closing_books` (positions left in a strategy's old mode); and `brokers`: each broker the bot uses, with its strategies, `login_needed`, `live_positions`, `live_cash_needed` and `first_live_order_pending`. Then show the rules the bot follows today at the top of your first message: `python3 STRAT summary` → `lines`.
   - `no_strategies` true: run the `strategies` skill setup flow with the user first.
   - A strategy's `block_reasons` (each only stops **that** strategy's new entries; exits, stops and the journal always run):
     - `risk_not_confirmed`: its rules haven't been confirmed on the review screen (e.g. right after an update whose settings are pre-filled). Offer the `strategies` skill: `STRAT draft --id <id>`, `STRAT check --id <id>`, ask only what's missing, then the review screen. Once they press Start, continue this run.
     - `paused`: the user paused it. Its signals are listed but not bought (log nothing for them).
     - `broker_not_confirmed` (LIVE): the strategy's broker has no confirmed profile. Run the `brokers` skill first.
     - `broker_stop_unavailable` (LIVE): the strategy requires a stop kept at the broker, but its broker's stop only lasts a day (`day_sl`) or it has none (`bot_watch`). Say so plainly and ask (AskUserQuestion): change that strategy's "Stop at broker" answer to Not required (`strategies` skill → review → Start), move it to a broker that keeps stops (`strategies` skill → set-broker), or stay with exits only today. Never change it yourself.
     - `account_limits_not_confirmed` (LIVE): two or more strategies trade LIVE and the user hasn't answered the account-wide limits. Ask them now (`strategies` skill → step 8), then continue.
     - `weekly_loss_limit` / `drawdown_halt`: that strategy hit its own limit. `account_weekly_loss_limit` / `account_drawdown_halt`: the LIVE account hit the account-wide limit, so every LIVE strategy stops buying. Say it clearly at the top.
3. Check the time in IST (`TZ=Asia/Kolkata date`):
   - Weekend or NSE holiday: skip to step 9 (journal + learning only).
   - Only PAPER strategies and no LIVE positions (`any_mode_live` false): the broker login (step 2) is only for quotes; if the user skips it, use scan prices. On Saturday, offer the `weekly-review`.
   - Before 09:15: run the scan (steps 2–4) but place no orders. Tell the user to re-run after 09:20.
   - 09:20–15:00: full run.
   - After 15:00: no new entries. Exits and stop updates are fine until 15:25. After 15:30: journal + learning only.

## 2. Broker login (every run, each broker)
Log in to **every broker in `status` → `brokers` with `login_needed` true** (it has LIVE strategies or LIVE positions), one after the other. `python3 BROKER capability --id <broker>` gives its MCP server (`mcp_server`), `login` and `execution`. Use that server's tools; for Zerodha they may also appear as a Zerodha Kite connector, so use whichever is available.
- **`login.tool` is set** (Zerodha: `login`): call it, show the link as a clickable markdown link, and wait for the user to say they're done. Then call `login.check_tool` (or `tools.profile`) and confirm the user name.
- **No login tool** (OAuth brokers such as Dhan or Upstox): call `tools.profile` (or `tools.holdings`). If it says it isn't authenticated, tell the user: "run `/mcp`, pick <mcp_server>, Authenticate, then say done", and wait.
- **The sign-in page shows an error** (e.g. `invalid_client`, "App could not be verified"): the saved registration is out of date. Follow `brokers` → "Sign-in page shows an error", then continue.
- **Manual mode with no MCP tools:** skip this step.

If a broker's MCP is unavailable or its login fails:
- its LIVE strategies sit out today (no new buys; say so at the top), and its LIVE positions keep the stops already at that broker; check them next run. **The other brokers' strategies carry on.**
- in LIVE Manual mode, continue: the user places the orders anyway.

**PAPER strategies need no login.** Their quotes can come from any broker you're logged in to (none → scan prices, fills = signal limit price, labelled "no live quote"); their broker only sets the charges and the kind of stop they simulate.

**Funds check (LIVE).** For each logged-in broker with LIVE strategies, read its available cash (`tools.margins` / funds tool). If it is below that broker's `live_cash_needed` (what its LIVE strategies may still spend), warn at the top: "Dhan has ₹25,000 free, but EMA 20/50 expects ₹40,000 there". Buys still go ahead strategy by strategy, each re-checked against the broker's free cash in step 7c.

## 3. Pending self-improvement suggestions (every run, before trading)
`python3 LAB pending`. For each item in `waiting_for_user`, ask the user with the AskUserQuestion tool, one question per item. Use the options **Apply**, **Reject** and **Ask me later**, and in the question show:
- what changes (old -> new), the type (lesson / parameter / execution / rollback), and the stage (start trial vs go live);
- the evidence (number of cases, backtest before/after, trial result) in 2–4 lines;
- the risk in one line.

Then run `python3 LAB resolve --id N --action apply|reject|later --reason "<user's words>"`. Never resolve on the user's behalf. If the user doesn't answer, treat it as "later" and continue on the current version.

## 4. Scan
1. `python3 SCAN scan-all`. It downloads any missing NSE days (the first run of the day takes a few seconds), then scans **every strategy on the bot in priority order on the same data**, each sized on its own money. Read `data_age_days`: the scan uses yesterday's official close; if it's more than 4 calendar days old (excluding holidays), warn and run without entries. Then, per strategy in `strategies[]`:
   - `mode`, `status`, `book` (its money now), `risk_confirmed` (false → no new entries, see step 1), `error` (a strategy that can't load: its positions keep their broker stops; tell the user).
   - `regime.new_entries_allowed`: false means that strategy's market filter (`regime.rule`) failed, so **it makes no new entries today**. Its open positions keep their stops and targets.
   - `signals` (its priority order; each with `limit_price`, the stop fields, the target fields, `qty_est`). `qty_est` is already cut to the cash this strategy has left (`qty_note`). A `qty_est` of 0 means even 1 share doesn't fit: log it as `skipped_cash`.
   - `signals_already_held`: stocks a LIVE position at the same broker already holds (`held_by`). Log each as `held_by_other_strategy` (or skip silently when `held_by` is this strategy).
   - `signals_paused`: a paused strategy's signals, not traded and not logged.
   - `positions` (each with its `strategy`, `mode`, `exit`, `stop_hit_price`, `target_hit_price`, `new_stop`). Each position follows the rules of the strategy that opened it.
2. Keep the file path (`saved_to`): the journal reads each signal's numbers from it.
3. If a parameter trial is active (`python3 LAB pending` shows `in_trial`), also run `python3 SCAN scan --strategy ~/ai-trader/learning/trial/strategy.json --no-update --no-shadow --positions /nonexistent` and then `python3 LAB trial-log --scan-json <saved_to path>`. Never trade the trial signals.

## 5. Reconcile (LIVE positions only, broker by broker)
Follow `order-executor` → "Reconcile" (or its Manual-mode part) **for each broker**: compare that broker's holdings with the LIVE bot positions whose `broker` is that one (`status` → `brokers[].live_positions`). Every LIVE bot position in `positions.json` must still be held at its broker, with its broker stop active if the broker keeps one. If a stop or target order filled, journal the close at the actual fill price. If a GTT is missing, place it now. With `day_sl`, place today's stop-loss orders after step 6. Never touch holdings that are not in `positions.json`.

## 6. Exits
Stops and targets kept at the broker (`two_leg`, `single`) fire there; exit rules, time exits, trailing stops and anything the bot watches come from the scan. For each position in the scan (every strategy), using **that position's mode** and passing `--strategy <its strategy>` to the journal:
- `exit == "stop_touched"` / `"target_touched"`:
  - LIVE, when that leg is held at the broker (`two_leg`; the stop for `single`; the stop for `day_sl` if that day's order was in place): the broker handled it (confirmed in step 5).
  - LIVE, when the bot watches that leg (`bot_watch`; the target for `single` / `day_sl`; a `day_sl` stop touched on a day with no SL order in place, shares still held): sell now (`order-executor` → "Exit") with reason `stop` or `target`.
  - PAPER: `python3 JOURNAL close --symbol X --strategy <id> --price <stop_hit_price | target_hit_price> --reason stop|target --via paper --trigger-price <current_stop | target> --date <scan as_of>`.
- Any other `exit` (the strategy's sell rule or position rule, e.g. `cross_down`, or `time_stop`): sell now (`order-executor` → "Exit"), then `JOURNAL close` with that reason.
- `raise_stop` (or `lower_stop`) true: the strategy's trailing stop or position rule moved the stop (e.g. to breakeven): `order-executor` → "Trail", then `JOURNAL stop`.

## 7. Entries, strategy by strategy in priority order
Run `python3 JOURNAL status` again (exits freed money and slots). Then take the strategies **in the scan's `order`**; finish one strategy's entries before starting the next, so a stock bought LIVE by a higher strategy is refused for the LIVE strategies after it. For each strategy (every journal call with `--strategy <id>`):
1. If its `new_entries_blocked` (status), log every signal as `blocked_limits` with its `block_reasons` (skip `paused` strategies without logging), and go to the next strategy.
2. If its market filter is off, log each signal in `signals_blocked_by_regime` as `blocked_regime`. Log each signal in `signals_blocked_by_strategy_rule` as `blocked_strategy_rule` with its `blocked_reason` (the strategy's own portfolio rules, e.g. `sector_full`). Log `signals_already_held` (see step 4).
3. Go through its `signals` in `priority` order. There is no daily cap: keep going until its `slots_free` reaches 0 (null = the user chose no position limit; its cash still limits it). Each fill uses the strategy's own cash: after every `JOURNAL open`, `strategy_cash_left` says what's left; shrink the next quantity to fit, or log `skipped_cash`.
   a. **Judgment check.** You may only veto, never add. Get a quote for the symbol (the broker's `quote` tool; none → the scan's prices, and say so). Veto only for these reasons, and quote the evidence:
      - `results_within_5_days`: quarterly results or a board meeting within 5 trading days (check with web search: "<company> Q results date").
      - `adverse_news`: fraud, a regulator/SEBI action, an auditor resignation, or a promoter pledge invocation in the last 5 days.
      - `upper_circuit`: LTP at the upper circuit, so it can't be bought sensibly.
      - `data_mismatch`: the broker's last close differs from the scan `close` by more than 2%, or the stock has `corporate_action_adjusted` dates you can't confirm.
      - `lesson_L<n>`: an approved lesson in `lessons.md` applies (name it).
      Log the veto: `python3 JOURNAL decision --symbol X --strategy <id> --decision vetoed --reason "<reason>: <evidence>"`.
   b. **Gap rule.** If today's open (from the quote's ohlc) is above `skip_if_open_above`, log it as `skipped_gap`.
   c. **Size.** Follow `risk-manager` → "Sizing". Use the scan's `qty_est`, re-checked against **the strategy's own cash** (and, in LIVE, the free cash at the strategy's broker). If cash is short, use a smaller qty or log `skipped_cash`.
   d. **Order.** Follow `order-executor` → "Entry" **in the strategy's mode**. In LIVE: through **the strategy's broker** (its `capability --id`), a LIMIT CNC buy at `limit_price` (tagged `CLAUDEBOT` where the broker supports tags), then the stop/target protection that broker allows, immediately after the fill. In Manual mode: the order list for the user, then their fill. If that broker's `first_live_order_pending` is true, confirm the first LIVE order with the user before placing it, and after it fills run `python3 BROKER first-order-done --id <broker>`. In PAPER: simulate the fill from the quote. Then `python3 JOURNAL open ...` with the actual fill, stop, target, `--strategy <id>`, `--time`, `--day-open`, `--note` (the checks from step a that passed, in one line) and `--scan <saved_to>`. The journal takes the signal's numbers from today's scan and records the strategy's broker on the position.
      - `JOURNAL open` refuses a LIVE buy of a stock another LIVE strategy already holds (log `held_by_other_strategy`) and a buy that costs more than the strategy's cash (log `skipped_cash`). If the LIVE order was already placed, tell the user at once.
   e. Unfilled within ~3 minutes: cancel the order and log it as `unfilled`. No slot left: log `skipped_slots`.

## 8. Snapshot
Get LTPs for all open bot positions, PAPER ones too (the broker's `ltp` or `quote` tool; none → the scan's closes). Then run `python3 JOURNAL snapshot --prices '{"SYM": price, ...}' --scan <today's scan saved_to>`. This updates every open trade in `trades.csv` (last price, unrealized P&L, best/worst price since entry), writes one `daily_books.csv` row per strategy and one `daily.csv` row per account (LIVE / PAPER).

Then rebuild the dashboard: `python3 DASH build`. Give the user its `url` as a link in the summary (open it with `--open` only if they ask).

## 9. Learning (every run, including holidays)
1. `python3 SCAN outcomes` fills forward returns into the shadow book.
2. For each strategy on the bot: `python3 LAB rollback-check --strategy <id>`. If `breach` is true, queue a rollback suggestion (`LAB propose --type rollback --strategy <id> ...` with `{"to_version": "<previous>"}`). The user decides next run.
3. `python3 LAB trial-report`. When a trial finishes, it goes into the queue for a go-live decision.
4. If this is the first trading day of the month, run the `strategy-lab` skill (it goes through every strategy).

## 10. Summary for the user (short)
- Data date, and each broker used (how it keeps stops: `protection_words`; any broker that sat out or was short of cash, at the top).
- In Manual mode: the orders still waiting for the user, at the top. Any limit that fired, at the top.
- **Per strategy** (priority order): name, version, mode, broker, market filter (on/off), then a table of its actions: exits (net P&L after charges, R), stop raises, entries (qty, fill, stop, target, ₹ at risk, charges), vetoes and skips with reasons; its money now and week P&L.
- The accounts: LIVE and PAPER separately (money given, worth now, P&L, week P&L, drawdown), with the LIVE money split by broker (`accounts.LIVE.by_broker`). Never add paper money to real money.
- Open positions with unrealized P&L (with strategy and mode).
- The dashboard link.
- Anything that needs the user's attention.

Keep the tone neutral: report what the rules did. No predictions, no "this stock will go up".
