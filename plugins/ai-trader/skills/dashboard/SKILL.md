---
name: dashboard
description: Open the AI Trader dashboard - one page on this computer with the whole bot - the LIVE and PAPER accounts, every strategy's money, broker, P&L, limits and live results next to its backtest, open positions between stop and target, all trades, every decision and pending suggestions. Rebuilt after every trading day. Use when the user says "dashboard", runs /dashboard, or asks to see how the bot or a strategy is doing.
---

# Dashboard

`DASH` = `<this skill's base directory>/scripts/dashboard.py`.

1. `python3 DASH build --open`. It reads the bot's own files in `~/ai-trader` (no broker login, no internet), writes `~/ai-trader/dashboard.html` and opens it in the browser. All data and charts are inside that one file, which stays on this computer.
2. Tell the user in 3–5 lines what's on it, from the JSON it prints:
   - each account (LIVE and PAPER apart; never add paper money to real money): money given, worth now, P&L, drawdown;
   - each strategy: mode, money, return, open positions;
   - pending suggestions waiting for their decision, if any.
   Then give the `url` as a link.

What the page shows (tabs):
- **Top:** the LIVE account (real money) and the PAPER account (simulated) separately: money given, worth now, P&L, this week, drawdown from the best level, open positions, the account-wide LIVE limits used so far, and a line splitting the money by broker.
- **Overview:** where the money is (each strategy's share), account growth vs NIFTY 500 with the drawdown below it, and every strategy's return side by side. Returns are time-weighted: money added or taken out isn't counted as profit or loss.
- **Strategies:** one card per strategy in priority order: money, worth now, P&L, week, positions used, its own weekly loss limit and drawdown halt used so far, its return curve, and **live so far vs its latest backtest** (win rate, average R, average win/loss, days held, buys per month, worst drawdown). With few live trades these numbers swing a lot; say so.
- **Open positions:** each with its strategy and mode, P&L, and where the price sits between the stop and the target.
- **Trades:** every trade, with filters for strategy, mode and open/closed.
- **Decisions:** every signal taken, vetoed, skipped or blocked, with the reason.
- **Learning:** suggestions waiting for Apply / Reject, and the lessons the user approved.

The `trading-day` skill rebuilds it after every run (without opening it), and the `weekly-review` after every review. Tone: neutral; the page reports what happened and is not investment advice.
