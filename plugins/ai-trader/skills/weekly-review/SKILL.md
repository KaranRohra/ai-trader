---
name: weekly-review
description: Weekly report for the AI Trader - week and all-time P&L for the LIVE and PAPER accounts and for each strategy, equity vs NIFTY 500, trades closed, vetoes and how lessons performed, what the bot noticed. Use on weekends or when the user asks for the weekly review, results, or "how did the bot do".
---

# Weekly Review

Scripts: `JOURNAL` = `<base>/../trade-journal/scripts/journal.py`, `LAB` = `<base>/../strategy-lab/scripts/lab.py`, `SCAN` = `<base>/../scanner/scripts/scan.py`.

1. `python3 SCAN outcomes` to bring forward returns up to date.
2. `python3 JOURNAL weekly`. This defaults to the current week; pass `--week` for an earlier one. `accounts` has the LIVE and PAPER accounts apart (each with `by_broker`); `strategies` has each strategy's book (money, week P&L net of money added, since-start return, max drawdown, trades). The top-level numbers are the LIVE account (PAPER if nothing is LIVE).
3. `python3 LAB veto-report` and `python3 LAB features --min-n 10`. These are context only; don't propose changes here (that's `strategy-lab`).
4. NIFTY 500 for the same week: the first and last values in `~/ai-trader/data/index_nifty500.json` for those dates.
5. Write `~/ai-trader/weekly/<week>.md` with:
   - **Strategies:** each one's name, version, mode and money (and any positions left from a strategy that was removed or changed mode).
   - **Numbers:** for the LIVE account and the PAPER account separately (never added together): start → end equity, week P&L (₹ and %), since-start P&L and %, max drawdown; NIFTY 500 week %. When the bot uses more than one broker, one line per broker (equity, week P&L). Then a small table per strategy: money, broker, week P&L, since-start %, max drawdown, trades closed this week. Money added or taken out is shown as such, not as P&L.
   - **Trades closed:** symbol, entry → exit, exit reason, net P&L after charges, R, best/worst % while open, % of the best move captured, days held.
   - **Trades opened:** symbol, fill, stop, target, ₹ at risk.
   - **Open positions:** entry, current stop, unrealized P&L, best/worst % so far.
   - **Charges** paid this week, and all-time charges.
   - **Decisions:** taken / vetoed / skipped counts, with each veto reason.
   - **What the bot noticed:** 2–4 factual observations from the data (e.g. "3 of 4 entries came in one sector"). No predictions.
   - **Learning status:** pending suggestions, active trial, veto verdict.
6. Rebuild the dashboard (`python3 <base>/../dashboard/scripts/dashboard.py build`) and show the user a short version, with the file path and the dashboard link.

**Tone.** Neutral and factual. Report losses as plainly as gains. Never say a stock or the strategy "will" do anything, and never present it as advice.
