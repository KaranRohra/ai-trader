---
name: brokers
description: Connect, show or switch the AI Trader's brokers (each strategy can trade through its own) - Zerodha is ready-made (Kite MCP bundled, tested); Dhan is ready-made too (MCP bundled, the user signs in, read-only checks, confirm); FYERS's MCP is bundled; Groww is added as a claude.ai connector; Upstox or any other broker with an official MCP is added for the user; then its tools are matched and tested read-only, charges asked, review, confirm); brokers without an MCP, or with a read-only one, use Manual mode (the bot lists the orders, the user places them). Use when the user wants another broker, asks which brokers work, or trading-setup reaches the broker step.
---

# Brokers

`BROKER` = `python3 <this skill's base directory>/scripts/broker.py`. Every command prints JSON.

**Each strategy trades through its own broker** (`config.json` → `strategies[].broker`; several strategies may share one), so the user can connect several brokers. The **default broker** (`config.json` → `broker`, default `zerodha`) is only the one suggested for new strategies. A **broker profile** records five things:
- which MCP server to use;
- which of its tools does each job;
- how stops are kept (`protection`);
- whether the MCP places orders or the user does (`execution`: `mcp` or `manual`);
- the broker's charges.

The other skills read it with `BROKER capability --id <broker>`.

**Safety while connecting:**
- Never call a tool that places, changes or cancels an order or a GTT. Only the read-only checks.
- An access token is a secret. Don't print it back, don't write it into any file in `~/ai-trader`, and prefer the broker's sign-in route.
- On a broker that the plugin's author hasn't tested, its first LIVE order is shown to the user before it's placed.

## Show
`BROKER list` lists the profiles, the default one and which strategies use each (`used_by`). `BROKER capability --id <broker>` shows one broker, its protection level (`protection_words`), the strategies on it and any `problems`. Explain it in plain words.

## Connect or switch: the flow
Keep the user's effort to clicks: one question at a time, with AskUserQuestion.

### 1. Pick
Run `BROKER catalog`. Ask: **Zerodha** (ready-made) · **Another broker with an official MCP** · **Any other broker / no MCP** (Manual mode).
- For the second option, ask a follow-up listing the catalog brokers (Dhan, FYERS, Groww, Upstox). Show each one's `can_trade`, `prerequisites` and "not tested by the author yet". Upstox's MCP is read-only, so it runs in Manual mode with live data from the MCP.
- A broker that isn't listed but has an MCP: ask for its MCP URL, then run `BROKER draft --id <short name> --url <url> --transport http|sse --name "<Broker>"`.

**Zerodha:** run `BROKER use --id zerodha` (it becomes the default broker). That's all; the Kite MCP comes with the plugin.

**Ready-made but untested (Dhan; `catalog` shows `ready_made: true`):** the profile and notes file are already written, so the flow is short. `BROKER draft --id dhan` (step 2) → sign in (step 3) → **check the tool list instead of matching**: load the server's tools (ToolSearch `+dhan`) and confirm that every tool named in the draft's `tools` exists and that its inputs still look like the notes file. If one is missing or changed, fall back to step 4 for that slot and fix the notes. Then step 5 (read-only checks), step 7 (show the pre-filled charges and ask "still right?"), and step 9. Skip steps 4, 6 and 8.

### 2. Draft
Run `BROKER draft --id <id>`, or for Manual mode `BROKER draft --id <id> --manual --name "<Broker>"`. Running it again resumes the saved draft, so after a restart pick up where it stopped. It returns `errors` (what's still missing) and `notes_path` (where the exact tool use goes).

### 3. Add the MCP for the user (skip in Manual mode without an MCP)
- **Groww (claude.ai connector):** Groww's sign-in refuses Claude Code's own callback ("Invalid redirect URL"), so `connect-cmd` returns connector steps instead of a command. Show them: claude.ai → Settings → Connectors → Add custom connector → `https://mcp.groww.in/mcp` → Connect, then restart Claude Code signed in with the same claude.ai account. Its tools then show up in Claude Code under the connector's name; set `mcp_server` to that name.
- **Bundled (Dhan, FYERS):** the plugin already has the server, shown in `/mcp` as `plugin:ai-trader:<server>`. Nothing to add and no restart. If its tools aren't available yet (ToolSearch `+<server>` finds nothing), say: "Open `/mcp`, pick **plugin:ai-trader:<server>** and **Authenticate** (sign in to <Broker> in the browser). Then say *continue broker setup*." The user may also have the same broker as a claude.ai connector; use whichever one is signed in, and set `mcp_server` to that name.
- Not bundled: check whether it's already there:
  - its tools are available in this session (named like `mcp__<server>__…`, or as a claude.ai connector — load them with ToolSearch `+<server>`), or
  - `claude mcp list` shows it.
- If it isn't there: run `BROKER connect-cmd --id <id>` and show the user the command and the `prerequisites`. Ask "May I add the <Broker> MCP to your Claude Code?", then run the command with Bash.
  - FYERS: use the plain command first, which signs in with FYERS. Use `--alt` (an access-token header) only if that sign-in doesn't work and the user agrees. The token lasts a day.
  - Not in the catalog: `claude mcp add --transport <http|sse> --scope user <id> <url>`.
- Then say exactly this, and stop: "Restart Claude Code. Open `/mcp`, pick **<server>** and **Authenticate** if it asks (sign in to <Broker> in the browser). Then run `/ai-trader:brokers` (or say *continue broker setup*)."

**If the sign-in page itself shows an error** (any broker the user signs in to through `/mcp`), see "Sign-in page shows an error" below.

### 4. Match the tools
Load the server's tools (ToolSearch `+<server>`) and read every tool's description and input schema. Fill the slots with `BROKER set --id <id> --json '{"tools": {...}}'`:
- **Reading:** `profile`, `quote`, `ltp`, `funds`, `holdings`, `orders`, `order_status`.
- **Trading:** `place_order`, `cancel_order`.
- **Stop at the broker:** `protect_list`, `protect_place`, `protect_modify`, `protect_cancel`.

Rules for filling the slots:
- A slot the broker doesn't have is `null`. Catalog `known_tools` are hints; the real tool list wins.
- One tool may do several jobs (Dhan's `trading_agent_tool`, `portfolio_agent_tool` and so on). Put it in each slot it serves, and write in the notes which action or argument selects each job.
- Also set:
  - `login`: `{"tool": <a login tool or null>, "check_tool": <profile tool>, "daily": true|false|null, "how": "<one line>"}`;
  - `supports_tag`: whether `place_order` has a tag field;
  - `mcp_server`: the name in `/mcp`.
- If `place_order`, `cancel_order` or `holdings` is missing, the MCP can't trade for the bot: switch the draft to Manual (`set --json '{"execution": "manual"}'`).

### 5. Read-only checks
Call each of these:
- `profile`: the user name;
- `funds`: the free cash;
- `holdings`: the count;
- `quote` for RELIANCE: price and open;
- `orders`: today's count.

Record the results with `BROKER set --id <id> --json '{"checks": [{"check": "holdings", "ok": true, "note": "4 holdings"}, ...]}'`. A failed check: note why (e.g. "Data API plan not subscribed"). `holdings` must pass for an MCP broker.

### 6. Stop-loss: the protection level
Pick the best the broker really has, judged from the tool schemas and the catalog's `protection_to_check`:
- **`two_leg`:** a SELL-side order on shares you already hold that stays active across days with **both** a stop and a target trigger: an OCO / two-leg GTT, or a forever order with OCO.
- **`single`:** the same, but one trigger only: a single GTT or forever order.
- **`day_sl`:** `place_order` accepts a stop-loss (SL / SL-M / STOP_LOSS) SELL order for delivery, valid for the day. Also write `sl_order_args`: how to place it, e.g. `"order_type SL, trigger_price, price, validity DAY"`.
- **`bot_watch`:** none of these.

Orders that bundle a new entry with its exits (bracket / super / cover orders) don't count unless the docs say they can protect existing delivery holdings across days. If you're unsure, pick the lower level and say why.

In **Manual mode**, ask the user what their broker's app offers instead: GTT/OCO with stop + target, GTT single, only day stop-loss orders, or none.

Explain the result in plain words (the table in `order-executor` → "Protection levels"). With `day_sl` or `bot_watch`, say clearly that positions are unprotected between runs, and that strategies whose risk says "Stop at broker: Required" can't open LIVE positions on this broker. Then run `BROKER set --id <id> --json '{"protection": "...", "protection_available": [...]}'`.

### 7. Charges
Ask two questions, telling the user to check the broker's charges page:
- brokerage per delivery order in ₹ (₹0 at Zerodha, Dhan and others; ₹20 or 0.1% at some);
- the DP charge per stock sold in ₹ (about ₹13–20 incl. GST).

The statutory charges (STT, exchange, SEBI, stamp, GST) are the same everywhere. Run `BROKER set --id <id> --json '{"charges": {"brokerage_per_order": 0, "dp_per_sell": 15.93}}'`.

### 8. Notes file (MCP brokers)
Write the exact tool use to `notes_path`, in the same shape as `library/zerodha.md`:
- login;
- reading: which field holds the LTP, open, previous close, circuit limit, free cash and holdings qty;
- buy LIMIT, sell MARKET, cancel, and order status (fields for status, filled qty, average price, time);
- the SL order, if `day_sl`;
- GTT place, modify, delete and list, with each argument name and an example;
- quirks (DDPI, confirmations, expiry).

Write only what the schemas and docs show.

### 9. Check, review, confirm
1. `BROKER check --id <id>`: fix every `error`.
2. `BROKER review --id <id>`: show `settings`, `tools` and `read_only_checks` as tables, plus every `warning`.
3. Ask: **Confirm** · **Change something**.
4. On Confirm: `BROKER confirm --id <id>`. It saves the profile and makes it the default broker for new strategies (`--no-use`: keep the current default). **Strategies already on the bot keep their broker.**
5. Ask which strategies should trade through it now (multiSelect, from `STRAT bot`, plus "None for now"). For each pick: `python3 <base>/../strategies/scripts/strategy.py set-broker --id <id> --broker <new>`. It refuses while that strategy still has open LIVE positions at its old broker (their stop orders are there): say so, and suggest moving it once they've closed (pausing it meanwhile stops new buys). For a LIVE strategy, remind the user to move its money into the new broker account (`note`).

Then tell the user what changes day to day:
- the login (link, OAuth in `/mcp`, or none);
- how stops are kept;
- in Manual mode, that every order shows up as a list to place in their app.

## Sign-in page shows an error
Claude Code registers itself with a broker's MCP at the first sign-in and reuses that saved client ID every time. If the broker no longer recognises the ID, **Authenticate** opens an error page instead of the broker's login, and trying again gives the same error. The broker's MCP URL is fine. What the page says:

| Broker | Error |
|---|---|
| Dhan | `{"error":"invalid_client"}` |
| Zerodha (Kite) | "App could not be verified" |
| FYERS | `invalid client_id or redirect_uri` |
| Others | usually `invalid_client`, or an unknown client / app |

Fix: clear the saved sign-in, so that the next one registers again. Give the user this command to run, with the server's name exactly as `/mcp` shows it (`plugin:ai-trader:<server>` for the bundled ones: `kite`, `dhan`, `fyers`):
```
! claude mcp logout <name in /mcp>
```
Then they open `/mcp`, pick the server and **Authenticate**. If the same error comes back, restart Claude Code and Authenticate again. Don't suggest `! claude mcp login`: it needs an interactive terminal, so it fails inside Claude Code (it's for a normal terminal window, without the `!`).

- A claude.ai connector (Groww, or any broker added there) keeps its sign-in on claude.ai, so these commands don't apply: disconnect it in claude.ai → Settings → Connectors and connect it again.
- Opening the MCP URL itself in a browser always shows an "authentication required" / 401 error. That's normal, not this problem.

## Not supported
- Two accounts at the same broker (an MCP connects one account at a time).
- Exchanges other than NSE, and products other than delivery.
- Order types beyond a LIMIT buy, MARKET sell and the stop orders above.

Backtests still use NSE data, with the charges of the strategy's broker.
