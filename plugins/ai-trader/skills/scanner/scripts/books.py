#!/usr/bin/env python3
"""The bot's books when it runs several strategies (Python standard library only).

Each strategy gets its own money (an amount in ₹ the user picks) and its own mode (PAPER or LIVE). A *book* is
one strategy in one mode: its money, its trades and its open positions. Everything a strategy decides is
measured on its own book - position sizes, its position count, its weekly loss limit and its drawdown halt -
so one strategy can never spend another's money. The account is the sum of its books, LIVE and PAPER
counted separately (paper money isn't real). The account-wide limits the user chose count LIVE books only.

Each strategy also trades through its own broker (the user's pick; several strategies may share one). Its money
sits in that broker account, so the account totals are also split by broker. Two LIVE strategies never hold the
same stock at the same broker (one holding there, two stop orders would clash); at different brokers they may.

Money added to or taken from a strategy later is a deposit / withdrawal, not profit: returns and drawdowns
are time-weighted (each day's return is measured on the money that was there that day).

config.json -> "broker": the default broker, suggested for new strategies
              "strategies": [ {"id", "mode": PAPER|LIVE, "status": active|paused, "added", "broker",
                                "funding": [{"date", "mode", "change", "note"}]} ]   (list order = priority)
              "removed_strategies": [...]      finished strategies, kept for their history
              "account_risk": {"weekly_loss_limit_pct", "halt_drawdown_pct", "confirmed"}
journal/daily_books.csv   one row per run day per book (written by journal.py snapshot)
"""
import csv
import datetime as dt
import json

import engine

HOME = engine.HOME
CONFIG = engine.CONFIG
POSITIONS = HOME / "positions.json"
J = HOME / "journal"
TRADES = J / "trades.csv"
DAILY = J / "daily.csv"
DAILY_BOOKS = J / "daily_books.csv"
MODES = ("LIVE", "PAPER")
BOOK_COLS = ["date", "strategy", "mode", "status", "funded", "flow", "equity", "cash", "invested", "open_positions",
             "unrealized", "realized", "day_pnl", "day_pnl_pct", "week_pnl", "week_pnl_pct", "growth", "drawdown_pct",
             "open_risk", "trades_closed", "version"]
ACCOUNT_RISK_FIELDS = {
    "weekly_loss_limit_pct": "no new LIVE buys by any strategy for the rest of the week after the LIVE account loses "
                             "this % in a week (null = no account weekly limit)",
    "halt_drawdown_pct": "no new LIVE buys by any strategy while the LIVE account is this % below its best level "
                         "(null = no account halt)",
}


class BookError(ValueError):
    pass


def today():
    return dt.date.today().isoformat()


def num(x):
    if x is None or x == "":
        return None
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def r2(x):
    return None if x is None else round(x, 2)


def rows(path):
    if not path.exists():
        return []
    with path.open() as fh:
        return list(csv.DictReader(fh))


def write_rows(path, cols, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(data)
    tmp.replace(path)

# ---------------------------------------------------------------- config: the strategies the bot runs


def cfg():
    c = engine.config()
    if c is None:
        raise BookError("not set up yet - run the trading-setup skill first")
    return c


def entries(c=None, removed=False):
    return engine.strategy_entries(c if c is not None else cfg(), removed=removed)


def entry(sid, c=None, removed=False):
    return next((e for e in entries(c, removed=removed) if e["id"] == sid), None)


def legacy_mode(c=None):
    return ((c if c is not None else cfg()).get("legacy_mode") or "PAPER").upper()


def pos_sid(p):
    return p.get("strategy") or engine.LEGACY_ID


def pos_mode(p, c=None):
    return (p.get("mode") or legacy_mode(c)).upper()


def trade_mode(t, c=None):
    return (t.get("mode") or legacy_mode(c)).upper()


def broker_of(sid, c=None):
    return engine.strategy_broker_id(sid, c if c is not None else cfg())


def pos_broker(p, c=None):
    return p.get("broker") or broker_of(pos_sid(p), c)


def mode_of(sid, c=None):
    e = entry(sid, c, removed=True)
    return (e or {}).get("mode", "PAPER").upper()


def funding_events(sid, mode, c=None):
    e = entry(sid, c, removed=True) or {}
    return sorted((f["date"], float(f["change"])) for f in e.get("funding") or [] if f.get("mode", "").upper() == mode)


def funded(sid, mode, c=None, upto=None):
    return sum(ch for d, ch in funding_events(sid, mode, c) if not upto or d <= upto)


def amount(sid, c=None):
    """The money the strategy has now in its current mode (what the user gave it, before profit or loss)."""
    return funded(sid, mode_of(sid, c), c)


def save(c):
    engine.write_json(CONFIG, c)

# ---------------------------------------------------------------- data


def positions():
    return (engine.read_json(POSITIONS, {}) or {}).get("positions", [])


def trades():
    res = rows(TRADES)
    for t in res:
        t["strategy"] = t.get("strategy") or engine.LEGACY_ID
    return res


def book_keys(c=None, pos=None):
    """(strategy, mode) books in use: every strategy's current mode, plus any book that still has open positions
    (e.g. PAPER trades still open after a strategy moved to LIVE). Priority order."""
    c = c if c is not None else cfg()
    pos = positions() if pos is None else pos
    keys = []
    for e in entries(c, removed=True):
        k = (e["id"], e.get("mode", "PAPER").upper())
        if e in entries(c) and k not in keys:
            keys.append(k)
    for e in entries(c, removed=True):
        for m in MODES:
            k = (e["id"], m)
            if k not in keys and any(pos_sid(p) == e["id"] and pos_mode(p, c) == m for p in pos):
                keys.append(k)
    for p in pos:  # a position whose strategy isn't listed at all (shouldn't happen): still counted
        k = (pos_sid(p), pos_mode(p, c))
        if k not in keys:
            keys.append(k)
    return keys

# ---------------------------------------------------------------- performance with deposits / withdrawals


def perf(points, events):
    """Time-weighted performance. points = [(date, equity)] sorted; events = [(date, change)] (money added / taken).
    Each point gets: flow (money moved since the previous point), base (previous equity + flow), ret, growth
    (1.0 = the start), peak growth and drawdown %."""
    out, g, peak, prev_d, prev_eq = [], 1.0, 1.0, None, None
    for d, eq in points:
        flow = sum(ch for ed, ch in events if ed <= d and (prev_d is None or ed > prev_d))
        base = (prev_eq or 0.0) + flow
        r = eq / base - 1 if base > 0 else 0.0
        g *= 1 + r
        peak = max(peak, g)
        out.append({"date": d, "equity": eq, "flow": flow, "base": base, "ret": r, "growth": g, "peak": peak,
                    "drawdown_pct": (g / peak - 1) * 100})
        prev_d, prev_eq = d, eq
    return out


def _since(points, events, eq_now, start_date, day):
    """P&L since the last point before start_date, net of money moved in between."""
    before = [p for p in points if p[0] < start_date]
    base_eq = before[-1][1] if before else 0.0
    after = before[-1][0] if before else None
    flows = sum(ch for ed, ch in events if ed <= day and (after is None or ed > after))
    denom = base_eq + flows
    pnl = eq_now - denom
    return pnl, (100 * pnl / denom if denom > 0 else 0.0), denom


def week_start(d):
    return d - dt.timedelta(days=d.weekday())


def history(sid, mode, hist=None):
    hist = rows(DAILY_BOOKS) if hist is None else hist
    return [(r["date"], float(r["equity"])) for r in hist
            if r.get("strategy") == sid and r.get("mode", "").upper() == mode and num(r.get("equity")) is not None]

# ---------------------------------------------------------------- one book, now


def book(sid, mode, c=None, prices=None, pos=None, trs=None, hist=None, day=None):
    """A strategy's book in one mode right now: money, cash, invested, equity, P&L, drawdown, its positions."""
    c = c if c is not None else cfg()
    prices = prices or {}
    pos = positions() if pos is None else pos
    trs = trades() if trs is None else trs
    day = day or today()
    events = funding_events(sid, mode, c)
    fund = sum(ch for d, ch in events if d <= day)
    own = [p for p in pos if pos_sid(p) == sid and pos_mode(p, c) == mode]
    closed = [t for t in trs if t["strategy"] == sid and trade_mode(t, c) == mode and t.get("status") == "CLOSED"]
    realized = sum(num(t.get("net_pnl")) or 0.0 for t in closed)
    cost = sum(float(p.get("cost_basis") or p["qty"] * p["entry_price"]) for p in own)
    cash = fund + realized - cost
    invested, unreal, missing, open_risk = 0.0, 0.0, [], 0.0
    for p in own:
        px = prices.get(p["symbol"])
        if px is None:
            px = p.get("last_price") or p["entry_price"]
            missing.append(p["symbol"])
        px = float(px)
        invested += p["qty"] * px
        unreal += (px - float(p["entry_price"])) * p["qty"]
        if p.get("stop") is not None:
            open_risk += max(0.0, (px - float(p["stop"])) * p["qty"])
    equity = cash + invested
    points = [pt for pt in history(sid, mode, hist) if pt[0] < day] + [(day, equity)]
    pf = perf(points, events)
    week_pnl, week_pct, week_base = _since(points, events, equity, week_start(dt.date.fromisoformat(day)).isoformat(), day)
    day_pnl, day_pct, _ = _since(points, events, equity, day, day)
    e = entry(sid, c, removed=True) or {}
    wins = [t for t in closed if (num(t.get("net_pnl")) or 0) > 0]
    return {
        "strategy": sid, "mode": mode, "broker": broker_of(sid, c), "status": e.get("status", "unlisted"),
        "week_base": r2(week_base),
        "current_mode": (e.get("mode") or mode).upper() == mode,
        "funded": r2(fund), "cash": r2(cash), "invested": r2(invested), "equity": r2(equity),
        "realized": r2(realized), "unrealized": r2(unreal), "pnl": r2(equity - fund),
        "return_pct": r2((pf[-1]["growth"] - 1) * 100) if pf else 0.0,
        "day_pnl": r2(day_pnl), "day_pnl_pct": r2(day_pct), "week_pnl": r2(week_pnl), "week_pnl_pct": r2(week_pct),
        "growth": pf[-1]["growth"] if pf else 1.0, "drawdown_pct": r2(pf[-1]["drawdown_pct"]) if pf else 0.0,
        "open_positions": len(own), "open_risk": r2(open_risk), "symbols": [p["symbol"] for p in own],
        "trades_closed": len(closed), "win_rate_pct": r2(100 * len(wins) / len(closed)) if closed else None,
        "prices_missing_for": missing,
    }


def account(mode, books_now, c=None, hist=None, day=None):
    """The account in one mode = the sum of its books (LIVE and PAPER are never mixed)."""
    c = c if c is not None else cfg()
    hist = rows(DAILY_BOOKS) if hist is None else hist
    day = day or today()
    bs = [b for b in books_now if b["mode"] == mode]
    if not bs:
        return None
    # time-weighted account return: each day, the books present that day (their equity vs. the money they started it with)
    per_book = {}
    for b in bs:
        pts = [pt for pt in history(b["strategy"], mode, hist) if pt[0] < day] + [(day, b["equity"])]
        per_book[b["strategy"]] = {x["date"]: x for x in perf(pts, funding_events(b["strategy"], mode, c))}
    g, peak, dd = 1.0, 1.0, 0.0
    for d in sorted({d for v in per_book.values() for d in v}):
        here = [v[d] for v in per_book.values() if d in v]
        base = sum(x["base"] for x in here)
        r = sum(x["equity"] for x in here) / base - 1 if base > 0 else 0.0
        g *= 1 + r
        peak = max(peak, g)
        dd = (g / peak - 1) * 100
    tot = lambda k: r2(sum(b[k] or 0 for b in bs))  # noqa: E731
    wk_den = sum(b["week_base"] or 0 for b in bs)
    return {"mode": mode, "strategies": [b["strategy"] for b in bs], "funded": tot("funded"), "equity": tot("equity"),
            "cash": tot("cash"), "invested": tot("invested"), "realized": tot("realized"), "unrealized": tot("unrealized"),
            "pnl": tot("pnl"), "day_pnl": tot("day_pnl"), "week_pnl": tot("week_pnl"),
            "week_pnl_pct": r2(100 * sum(b["week_pnl"] for b in bs) / wk_den) if wk_den else 0.0,
            "return_pct": r2((g - 1) * 100), "growth": g, "drawdown_pct": r2(dd),
            "open_positions": sum(b["open_positions"] for b in bs), "open_risk": tot("open_risk"),
            "by_broker": by_broker(bs)}


def by_broker(bs):
    """The account's money split by the broker each strategy trades through."""
    res = {}
    for b in bs:
        x = res.setdefault(b["broker"], {"strategies": [], "funded": 0.0, "equity": 0.0, "cash": 0.0, "invested": 0.0,
                                         "pnl": 0.0, "open_positions": 0})
        x["strategies"].append(b["strategy"])
        for k in ("funded", "equity", "cash", "invested", "pnl"):
            x[k] = r2(x[k] + (b[k] or 0))
        x["open_positions"] += b["open_positions"]
    return res


def account_series(mode, c=None, hist=None, keys=None):
    """The account's history in one mode from daily_books.csv: [(date, equity, growth, drawdown %)].
    Growth is time-weighted (money added or taken out is not a gain or loss)."""
    c = c if c is not None else cfg()
    hist = rows(DAILY_BOOKS) if hist is None else hist
    keys = keys or sorted({r["strategy"] for r in hist if r.get("mode", "").upper() == mode})
    per = [{x["date"]: x for x in perf(history(sid, mode, hist), funding_events(sid, mode, c))} for sid in keys]
    out, g, peak = [], 1.0, 1.0
    for d in sorted({d for v in per for d in v}):
        here = [v[d] for v in per if d in v]
        base = sum(x["base"] for x in here)
        eq = sum(x["equity"] for x in here)
        g *= (eq / base) if base > 0 else 1.0
        peak = max(peak, g)
        out.append((d, eq, g, (g / peak - 1) * 100))
    return out


def all_books(c=None, prices=None, day=None):
    c = c if c is not None else cfg()
    pos, trs, hist = positions(), trades(), rows(DAILY_BOOKS)
    bs = [book(sid, m, c, prices, pos, trs, hist, day) for sid, m in book_keys(c, pos)]
    accts = {m: account(m, bs, c, hist, day) for m in MODES}
    return bs, {m: a for m, a in accts.items() if a}


def live_held(pos=None, c=None, broker=None):
    """symbol -> strategy for every LIVE bot position at one broker (a broker account sees one holding per stock);
    broker=None: {broker: {symbol: strategy}} for all of them."""
    pos = positions() if pos is None else pos
    res = {}
    for p in pos:
        if pos_mode(p, c) == "LIVE":
            res.setdefault(pos_broker(p, c), {})[p["symbol"]] = pos_sid(p)
    return res if broker is None else res.get(broker, {})

# ---------------------------------------------------------------- history from before multi-strategy


def ensure_history(c=None):
    """Once: copy the single-strategy daily.csv rows into daily_books.csv for the strategy that ran then,
    so its equity curve, week P&L and drawdown carry on."""
    if DAILY_BOOKS.exists() or not DAILY.exists():
        return
    c = c if c is not None else cfg()
    ents = entries(c, removed=True)
    if not ents:
        return
    sid = ents[0]["id"]
    out = []
    for r in rows(DAILY):
        if num(r.get("equity")) is None:
            continue
        m = (r.get("mode") or legacy_mode(c)).upper()
        out.append({"date": r["date"], "strategy": r.get("strategy") or sid, "mode": m, "status": "active",
                    "funded": funded(r.get("strategy") or sid, m, c, upto=r["date"]), "equity": r["equity"],
                    "cash": r.get("cash"), "invested": r.get("invested"), "open_positions": r.get("open_positions"),
                    "unrealized": r.get("unrealized_total"), "realized": r.get("realized_total"),
                    "day_pnl": r.get("day_pnl"), "day_pnl_pct": r.get("day_pnl_pct"), "week_pnl": r.get("week_pnl"),
                    "week_pnl_pct": r.get("week_pnl_pct"), "drawdown_pct": r.get("drawdown_pct"),
                    "open_risk": r.get("open_risk"), "trades_closed": r.get("trades_closed_total"),
                    "version": r.get("version")})
    if out:
        write_rows(DAILY_BOOKS, BOOK_COLS, out)

# ---------------------------------------------------------------- changing the strategy list


def _check_amount(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        raise BookError("the amount must be a number of rupees, e.g. 50000")
    if v <= 0:
        raise BookError("the amount must be more than ₹0")
    return v


def _check_mode(m):
    m = (m or "").upper()
    if m not in MODES:
        raise BookError("mode must be PAPER or LIVE")
    return m


def add(sid, amount_rs, mode, position=None, c=None, broker=None):
    """Put a confirmed strategy on the bot with its money, mode and broker (at the end of the priority list by
    default)."""
    c = c if c is not None else cfg()
    amount_rs, mode = _check_amount(amount_rs), _check_mode(mode)
    broker = _check_broker(broker or engine.default_broker_id(c))
    if entry(sid, c):
        raise BookError(f"'{sid}' is already on the bot - use set-amount / set-mode / resume")
    gone = next((e for e in c.get("removed_strategies") or [] if e["id"] == sid), None)
    e = gone or {"id": sid, "added": today(), "funding": []}
    if gone:
        c["removed_strategies"].remove(gone)
        e.pop("removed", None)
        for m in MODES:  # whatever was left in its old books goes out with it; the new money starts fresh
            left = funded(sid, m, {"strategies": [gone]}) + _realized(sid, m, c)
            if abs(left) > 0.005:
                e["funding"].append({"date": today(), "mode": m, "change": -round(left, 2),
                                     "note": "closing the old book before the strategy was added again"})
    e.update(mode=mode, status="active", broker=broker, readded=today() if gone else None)
    e = {k: v for k, v in e.items() if v is not None}
    e["funding"].append({"date": today(), "mode": mode, "change": round(amount_rs, 2), "note": "starting amount"})
    lst = c.setdefault("strategies", [])
    lst.insert(len(lst) if position is None else max(0, int(position) - 1), e)
    save(c)
    return e


def _check_broker(bid):
    prof = engine.broker_profile(bid)
    if not prof or not prof.get("confirmed"):
        raise BookError(f"'{bid}' isn't a connected broker: connect it first with the brokers skill")
    return prof["id"] if prof.get("id") else bid


def set_broker(sid, bid, c=None):
    """Trade a strategy through another broker from now on. Refused while it has open LIVE positions: their
    stop orders live at the old broker. Its PAPER positions keep the broker they were opened with."""
    c = c if c is not None else cfg()
    e = entry(sid, c)
    if not e:
        raise BookError(f"'{sid}' isn't on the bot")
    bid = _check_broker(bid)
    old = e.get("broker") or engine.default_broker_id(c)
    if bid == old:
        raise BookError(f"'{sid}' already trades through {bid}")
    live = [p["symbol"] for p in positions() if pos_sid(p) == sid and pos_mode(p, c) == "LIVE"]
    if live:
        raise BookError(f"'{sid}' still has open LIVE positions at {old} ({', '.join(live)}): their stop orders are "
                        f"there. Change its broker after they close (pause it meanwhile if you like)")
    e["broker"] = bid
    e.setdefault("history", []).append({"date": today(), "broker": bid})
    save(c)
    b = book(sid, e["mode"].upper(), c)
    return {"strategy": sid, "from": old, "to": bid, "mode": e["mode"].upper(), "cash": b["cash"],
            "note": (f"its money (₹{b['cash']:,.0f}) now trades from the {bid} account: move it there from {old} "
                     "if it isn't there yet") if e["mode"].upper() == "LIVE" else None}


def _realized(sid, mode, c):
    return sum(num(t.get("net_pnl")) or 0.0 for t in trades()
               if t["strategy"] == sid and trade_mode(t, c) == mode and t.get("status") == "CLOSED")


def set_status(sid, status, c=None):
    c = c if c is not None else cfg()
    e = entry(sid, c)
    if not e:
        raise BookError(f"'{sid}' isn't on the bot")
    e["status"] = status
    e.setdefault("history", []).append({"date": today(), "status": status})
    save(c)
    return e


def set_amount(sid, new_amount, c=None, prices=None):
    """Change the money a strategy has: the difference is added / taken out as a deposit / withdrawal."""
    c = c if c is not None else cfg()
    e = entry(sid, c)
    if not e:
        raise BookError(f"'{sid}' isn't on the bot")
    new_amount = _check_amount(new_amount)
    mode = e["mode"].upper()
    b = book(sid, mode, c, prices)
    change = round(new_amount - b["equity"], 2)
    if b["cash"] + change < 0:
        raise BookError(f"{sid} has {b['invested']:,.0f} in open positions and {b['cash']:,.0f} cash: the most that "
                        f"can be taken out now is its cash, so the new amount must be at least ₹{b['equity'] - b['cash']:,.0f}")
    e["funding"].append({"date": today(), "mode": mode, "change": change,
                         "note": f"amount set to ₹{new_amount:,.0f} (equity was ₹{b['equity']:,.0f})"})
    save(c)
    return {"strategy": sid, "mode": mode, "equity_before": b["equity"], "change": change, "equity_after": new_amount}


def set_mode(sid, mode, amount_rs=None, c=None, note=""):
    """Move a strategy to PAPER or LIVE. Its new book starts with amount_rs (default: what its current book is
    worth now). Open positions stay in the mode they were opened in until they close."""
    c = c if c is not None else cfg()
    e = entry(sid, c)
    if not e:
        raise BookError(f"'{sid}' isn't on the bot")
    mode = _check_mode(mode)
    old = e["mode"].upper()
    if old == mode:
        raise BookError(f"'{sid}' is already {mode}")
    b = book(sid, old, c)
    nb = book(sid, mode, c)  # a book from an earlier time in this mode: usually closed out (worth ₹0)
    amt = _check_amount(amount_rs if amount_rs is not None else b["equity"])
    if nb["invested"] > amt:
        raise BookError(f"{sid} still has ₹{nb['invested']:,.0f} in open {mode} positions: give it at least that much")
    if b["open_positions"] == 0:  # the old book is done: its money leaves it
        if abs(b["cash"]) > 0.005:
            e["funding"].append({"date": today(), "mode": old, "change": -round(b["cash"], 2),
                                 "note": f"moved to {mode}"})
    elif old not in (e.get("close_when_flat") or []):
        e.setdefault("close_when_flat", []).append(old)
    if mode in (e.get("close_when_flat") or []):
        e["close_when_flat"].remove(mode)
    e["mode"] = mode
    e["funding"].append({"date": today(), "mode": mode, "change": round(amt - nb["equity"], 2),
                         "note": note or f"moved from {old}"})
    e.setdefault("history", []).append({"date": today(), "mode": mode})
    save(c)
    return {"strategy": sid, "from": old, "to": mode, "amount": amt,
            "still_open_in_" + old.lower(): b["symbols"],
            "note": (f"{len(b['symbols'])} {old} position(s) stay {old} until they close") if b["symbols"] else None}


def remove(sid, c=None):
    c = c if c is not None else cfg()
    e = entry(sid, c)
    if not e:
        raise BookError(f"'{sid}' isn't on the bot")
    held = [p["symbol"] for p in positions() if pos_sid(p) == sid]
    if held:
        raise BookError(f"'{sid}' still has open positions ({', '.join(held)}). Pause it instead: no new buys, and "
                        "its positions keep their stops, targets and sell rules until they close; remove it after that")
    c["strategies"].remove(e)
    e.update(status="removed", removed=today())
    c.setdefault("removed_strategies", []).append(e)
    save(c)
    return e


def reorder(ids, c=None):
    c = c if c is not None else cfg()
    have = [e["id"] for e in c["strategies"]]
    if sorted(ids) != sorted(have):
        raise BookError(f"give every strategy on the bot exactly once: {', '.join(have)}")
    c["strategies"] = [next(e for e in c["strategies"] if e["id"] == i) for i in ids]
    save(c)
    return ids


def set_account_risk(weekly, halt, c=None):
    c = c if c is not None else cfg()
    vals = {}
    for k, v in (("weekly_loss_limit_pct", weekly), ("halt_drawdown_pct", halt)):
        if v in (None, "", "none", "null"):
            vals[k] = None
            continue
        try:
            x = abs(float(v))
        except (TypeError, ValueError):
            raise BookError(f"{k}: a % like 8, or none")
        if not 0 < x < 100:
            raise BookError(f"{k}: between 0 and 100 %, or none")
        vals[k] = x
    c["account_risk"] = dict(vals, confirmed=today())
    save(c)
    return c["account_risk"]


def account_limits_needed(c=None):
    """Account-wide limits are asked once two or more strategies trade LIVE."""
    c = c if c is not None else cfg()
    return sum(1 for e in entries(c) if e.get("mode", "").upper() == "LIVE") >= 2


def settle(c=None):
    """Close finished old books: a strategy that moved mode while it still had open positions there - once the
    last of them closes, the old book's cash leaves it. Called after every close."""
    c = c if c is not None else cfg()
    pos = positions()
    changed = False
    for e in entries(c, removed=True):
        for m in list(e.get("close_when_flat") or []):
            if any(pos_sid(p) == e["id"] and pos_mode(p, c) == m for p in pos):
                continue
            b = book(e["id"], m, c, pos=pos)
            if abs(b["cash"]) > 0.005:
                e["funding"].append({"date": today(), "mode": m, "change": -round(b["cash"], 2),
                                     "note": f"last {m} position closed after the move to {e['mode']}"})
            e["close_when_flat"].remove(m)
            changed = True
    if changed:
        save(c)


if __name__ == "__main__":
    b, a = all_books()
    print(json.dumps({"books": b, "accounts": a}, indent=1, default=str))
