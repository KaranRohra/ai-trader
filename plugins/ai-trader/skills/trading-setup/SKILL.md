---
name: trading-setup
description: One-time setup for the AI Trader - checks Python, creates ~/ai-trader, connects the broker (Zerodha ready-made, any broker with an MCP, or Manual mode; more can be added later, one per strategy if the user likes), downloads NSE data, has the user add a first strategy with its money (₹), PAPER/LIVE mode, broker and risk answers, and explains daily use. Use on first install, or when the user asks to set up, reset, or switch a strategy between PAPER and LIVE.
---

# Trading Setup

Scripts: `JOURNAL` = `<this skill's base directory>/../trade-journal/scripts/journal.py`, `SCAN` = `<base>/../scanner/scripts/scan.py`, `STRAT` = `<base>/../strategies/scripts/strategy.py`, `LAB` = `<base>/../strategy-lab/scripts/lab.py`, `BROKER` = `<base>/../brokers/scripts/broker.py`.

## Steps
1. **Python check.** Run `python3 --version`; 3.8 or newer is needed (on Windows try `python` / `py`). If it's missing, tell the user how to install it from python.org and stop. No pip packages are needed.
2. **Say this to the user first, plainly:**
   - This is an experiment, not investment advice. Trading can lose money.
   - Use a **separate broker account**, or keep only the money you are willing to give the bot in it. The broker's MCP connection can see and trade the whole account. The bot only touches its own positions, but the account balance is your real backstop.
   - Each strategy gets its own money and its own mode: **PAPER** (real data, simulated orders) or **LIVE** (real orders). You choose both when you add a strategy, and you can run several strategies at once.
3. **Ask** (AskUserQuestion): the broker (the first one; it becomes the default for new strategies, and each strategy can trade through a different one later). Options come from `python3 BROKER catalog`: **Zerodha** (ready-made), **Another broker with an official MCP**, and **Any other broker / no MCP** (Manual mode). For the second, ask a follow-up question listing Dhan, FYERS, Groww and Upstox. Each option says whether that broker's MCP can place orders and that it isn't tested by the author yet.
4. `python3 JOURNAL init` (Zerodha is the default broker; `--broker <id>` for a ready-made other one).
   **Another broker:** run the `brokers` skill's connect flow now. For Dhan and FYERS the MCP comes with the plugin, so the user only signs in through `/mcp` (Dhan also has a ready-made profile, so there's no tool matching). Groww is added once as a claude.ai connector. Any other broker's MCP is added for the user. Groww and the others need one Claude Code restart. Either way it saves a broker profile. If a restart is needed, tell the user to run `/ai-trader:trading-setup` again afterwards; the steps already done are skipped (`init` says "already set up", and the broker draft resumes). On an untested broker, the first real order is shown to the user before it's placed.
5. **Data:** `python3 SCAN update`. This downloads about 15 months of free NSE end-of-day files, takes ~2 minutes the first time, and after that one file per day.
6. **Strategy and its rules:** run the `strategies` skill's setup flow:
   - pick a ready-made strategy or describe your own;
   - see what it does, with real recent examples;
   - its money (₹), mode (PAPER or LIVE) and broker (the one just connected; another can be connected for it);
   - keep or change its settings;
   - answer every risk question (nothing assumed);
   - add any more rules;
   - optionally backtest it on years of past data (the user's choice);
   - review screen → Start.
   The bot can't place a trade until this is done. More strategies can be added the same way, now or later.
7. **Test scan:** `python3 SCAN scan-all --no-shadow`. Show each strategy, its market filter, and how many signals there are today.
8. **Broker connection:** log in as `trading-day` step 2 describes (Zerodha: the `login` link, then `get_profile`). That confirms the connection works. Manual mode with no MCP: skip this step.
9. **Daily use, tell them:** every trading day around 9:20–10:30 AM IST, run `/trading-day` and log in to the broker when asked. Everything else is automatic. How stops are kept depends on the broker (`BROKER capability` → `protection_words`): with a GTT/OCO they sit at the broker, so the computer doesn't need to stay on. With a day stop-loss order or bot-watched stops, they only protect on days the bot runs, so say that clearly. In Manual mode, the bot lists the orders and the user places them in the broker's app. To connect another broker later, ask for the `brokers` skill; to move a strategy to it, the `strategies` skill. To add, pause, change or switch strategies, their money or risk rules later, ask for the `strategies` skill. To test any strategy on past data any time, run `/ai-trader:backtest`. To see everything on one page, `/ai-trader:dashboard` (it's also rebuilt after every run).

## Moving a strategy to LIVE later
Only when the user explicitly asks, one strategy at a time:
1. Confirm in a question that real orders will be placed for that strategy. Show its money, its rules and risk answers in plain words (`STRAT show --id <id>`), and ask the amount for LIVE (default: what its paper money is worth now).
2. `python3 STRAT set-mode --id <id> --mode LIVE --amount <₹>`. Its open paper positions stay paper until they close (they are never carried into LIVE); its new buys are real.
   It goes LIVE at its own broker (`STRAT show` → `broker`); its money must be in that broker account. If that broker isn't tested yet (`BROKER capability --id <broker>` → `first_live_order_pending`), say that the first real order will be shown to them before it's placed.
3. If `account_limits_needed` comes back true (two or more LIVE strategies), ask the account-wide limits (`strategies` skill → step 8).
