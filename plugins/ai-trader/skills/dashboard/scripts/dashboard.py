#!/usr/bin/env python3
"""The AI Trader dashboard: one HTML page with the whole bot (Python standard library only).

  build [--open]      write ~/ai-trader/dashboard.html from the bot's own files and print a short summary (JSON)

Everything comes from ~/ai-trader (config, positions, journal, daily_books, decisions, learning, backtests): no
broker login, no internet. All data and charts are inside the one file, which stays on this computer.
The trading-day skill rebuilds it after every run.
"""
import argparse
import datetime as dt
import html
import json
import re
import sys
import webbrowser
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scanner" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import engine  # noqa: E402
import books  # noqa: E402

HOME = engine.HOME
OUT = HOME / "dashboard.html"
J = HOME / "journal"
L = HOME / "learning"


def num(x):
    return books.num(x)


def _csv(path):
    return books.rows(path)


def _scan_date():
    runs = sorted((HOME / "runs").glob("scan_*.json"), key=lambda f: f.stat().st_mtime) if (HOME / "runs").exists() else []
    for f in reversed(runs):
        try:
            return json.loads(f.read_text()).get("as_of")
        except (OSError, ValueError):
            continue
    return None


def _latest_backtest(sid, version):
    """The newest backtest of this strategy (same version first) from ~/ai-trader/backtests/*/summary.json."""
    best = None
    root = HOME / "backtests"
    for f in root.glob("*/summary.json") if root.exists() else []:
        try:
            d = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if d.get("strategy") != sid or d.get("settings_overridden"):
            continue
        key = (d.get("strategy_version") == version, f.stat().st_mtime)
        if best is None or key > best[0]:
            best = (key, d, f.parent)
    if not best:
        return None
    _, d, folder = best
    fl = d.get("full") or {}
    years = fl.get("years") or 0
    return {"version": d.get("strategy_version"), "same_version": d.get("strategy_version") == version,
            "from": fl.get("from"), "to": fl.get("to"), "cagr_pct": fl.get("cagr_pct"),
            "max_drawdown_pct": fl.get("max_drawdown_pct"), "win_rate_pct": fl.get("win_rate_pct"),
            "avg_r": fl.get("avg_r"), "avg_hold_days": fl.get("avg_hold_days"),
            "trades_per_month": round(fl["trades"] / (years * 12), 2) if years and fl.get("trades") else None,
            "worst_week_pct": fl.get("worst_week_pct"), "avg_win_pct": fl.get("avg_win_pct"),
            "avg_loss_pct": fl.get("avg_loss_pct"),
            "report": str(folder / "report.html") if (folder / "report.html").exists() else None}


def _live_stats(sid, mode, c, trades, since):
    closed = [t for t in trades if t["strategy"] == sid and books.trade_mode(t, c) == mode and t.get("status") == "CLOSED"]
    pnl = [num(t.get("net_pnl")) or 0 for t in closed]
    rs = [num(t.get("r_multiple")) for t in closed if num(t.get("r_multiple")) is not None]
    days = [num(t.get("calendar_days_held")) for t in closed if num(t.get("calendar_days_held")) is not None]
    wins = [num(t.get("net_return_pct")) or num(t.get("return_pct")) or 0 for t, p in zip(closed, pnl) if p > 0]
    losses = [num(t.get("net_return_pct")) or num(t.get("return_pct")) or 0 for t, p in zip(closed, pnl) if p <= 0]
    months = max(((dt.date.today() - dt.date.fromisoformat(since)).days / 30.44), 0.25) if since else None
    opened = [t for t in trades if t["strategy"] == sid and books.trade_mode(t, c) == mode]
    return {"trades": len(closed), "win_rate_pct": round(100 * sum(1 for p in pnl if p > 0) / len(closed), 1) if closed else None,
            "avg_r": round(sum(rs) / len(rs), 2) if rs else None,
            "avg_hold_days": round(sum(days) / len(days), 1) if days else None,
            "trades_per_month": round(len(opened) / months, 2) if months and opened else None,
            "avg_win_pct": round(sum(wins) / len(wins), 2) if wins else None,
            "avg_loss_pct": round(sum(losses) / len(losses), 2) if losses else None,
            "net_pnl": round(sum(pnl), 2), "months": round(months, 1) if months else None}


def _risk_lines(st, amount, bid=None):
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "strategies" / "scripts"))
        import strategy as S  # noqa: E402
        return [" ".join(x for x in r if x) for r in S.risk_words(st.data["risk"], amount, bid)], \
            S.sells_words(st.data)[:3]
    except Exception:  # noqa: BLE001 - words are a nice-to-have
        return [], []


def _kept_words(p, prof):
    """How this position's stop / target are really kept: from its own stop, target and broker order id, not only
    the broker's protection level (a strategy without a stop has no stop order, whatever the broker supports)."""
    prof = prof or {}
    stop, target, order = p.get("stop") is not None, p.get("target") is not None, bool(p.get("gtt_id"))
    prot = p.get("protection") or prof.get("protection")
    if not stop and not target:
        return "no stop or target"
    what = "stop + target" if stop and target else "stop" if stop else "target"
    if prot == "bot_watch" or (prot == "day_sl" and not stop):
        return f"bot checks the {what} each run"
    tail = "; bot checks the target" if stop and target and prot != "two_leg" else ""
    if prot == "day_sl":
        return "day stop-loss order" + tail
    held = what if prot == "two_leg" else "stop" if stop else "target"  # what the broker's order holds
    if order:
        return held + " at broker" + tail
    if prof.get("execution") == "manual":
        return f"you place the {held} order" + tail
    return f"no {held} order recorded at broker" + tail


def collect():
    c = books.cfg()
    books.ensure_history(c)
    bs, accts = books.all_books(c)
    hist = _csv(books.DAILY_BOOKS)
    trades = books.trades()
    pos = books.positions()
    daily = _csv(J / "daily.csv")
    n500 = {r["date"]: num(r.get("nifty500_close")) for r in daily if num(r.get("nifty500_close"))}
    ar = c.get("account_risk") or {}
    bnames = {}

    def bname(bid):
        if bid not in bnames:
            pr = engine.broker_profile(bid) or {}
            bnames[bid] = pr.get("short_name") or pr.get("name") or bid
        return bnames[bid]

    curves = {}
    for m in books.MODES:
        ser = books.account_series(m, c, hist)
        if not ser:
            continue
        nb = [n500.get(d) for d, *_ in ser]
        first = next((x for x in nb if x), None)
        curves[m] = {"dates": [d for d, *_ in ser], "equity": [round(e, 2) for _, e, _, _ in ser],
                     "ret": [round((g - 1) * 100, 3) for _, _, g, _ in ser], "dd": [round(x, 3) for *_, x in ser],
                     "n500": [round((x / first - 1) * 100, 3) if x and first else None for x in nb]}

    strategies = []
    entries = books.entries(c)
    keys = [(e["id"], e["mode"].upper()) for e in entries] + \
           [(b["strategy"], b["mode"]) for b in bs if (b["strategy"], b["mode"]) not in [(e["id"], e["mode"].upper()) for e in entries]]
    for r in hist:  # finished books (e.g. a PAPER run before the strategy went LIVE): kept for their history
        k = (r["strategy"], r.get("mode", "").upper())
        if k not in keys:
            keys.append(k)
    for n, (sid, mode) in enumerate(keys, 1):
        e = books.entry(sid, c, removed=True) or {}
        b = next((x for x in bs if x["strategy"] == sid and x["mode"] == mode), None) or books.book(sid, mode, c)
        try:
            st = engine.load(sid)
        except engine.StrategyError:
            st = None
        risk = (st.risk if st and st.risk_confirmed else None) or {}
        pts = books.history(sid, mode, hist)
        pf = books.perf(pts, books.funding_events(sid, mode, c))
        ev = books.funding_events(sid, mode, c)
        since = ev[0][0] if ev else None
        rl, sells = _risk_lines(st, books.amount(sid, c) or b["funded"], b["broker"]) if st and st.risk_confirmed \
            else ([], [])
        on_list = e in entries
        strategies.append({
            "priority": n if on_list else None, "id": sid, "name": st.name if st else sid,
            "version": st.version if st else "", "mode": mode, "broker": bname(b["broker"]),
            "status": e.get("status", "removed") if on_list else
            ("closing" if b["open_positions"] else "finished"),
            "since": since, "funded": b["funded"], "equity": b["equity"], "cash": b["cash"], "invested": b["invested"],
            "pnl": b["pnl"], "return_pct": b["return_pct"], "day_pnl": b["day_pnl"], "week_pnl": b["week_pnl"],
            "week_pnl_pct": b["week_pnl_pct"], "drawdown_pct": b["drawdown_pct"],
            "max_drawdown_pct": round(min([x["drawdown_pct"] for x in pf] + [b["drawdown_pct"] or 0]), 2),
            "open_positions": b["open_positions"], "max_positions": risk.get("max_positions"),
            "weekly_limit": risk.get("weekly_loss_limit_pct"), "halt": risk.get("halt_drawdown_pct"),
            "risk_lines": rl, "sells": sells,
            "curve": {"dates": [x["date"] for x in pf], "ret": [round((x["growth"] - 1) * 100, 3) for x in pf]},
            "live": _live_stats(sid, mode, c, trades, since),
            "backtest": _latest_backtest(sid, st.version if st else ""),
            "flows": [{"date": d, "change": ch} for d, ch in ev],
        })

    positions = []
    for p in pos:
        px = float(p.get("last_price") or p["entry_price"])
        pb = books.pos_broker(p, c)
        positions.append({"symbol": p["symbol"], "strategy": books.pos_sid(p), "mode": books.pos_mode(p, c),
                          "broker": bname(pb),
                          "qty": p["qty"], "entry": p["entry_price"], "entry_date": p["entry_date"], "last": px,
                          "pnl": round((px - p["entry_price"]) * p["qty"], 2),
                          "pnl_pct": round((px / p["entry_price"] - 1) * 100, 2),
                          "stop": p.get("stop"), "initial_stop": p.get("initial_stop"), "target": p.get("target"),
                          "kept": _kept_words(p, engine.broker_profile(pb)),
                          "days": (dt.date.today() - dt.date.fromisoformat(p["entry_date"])).days})

    tcols = ("trade_id", "status", "symbol", "strategy", "mode", "broker", "entry_date", "qty", "entry_price", "initial_stop",
             "target", "current_stop", "last_price", "unrealized_pnl", "exit_date", "exit_price", "exit_reason",
             "net_pnl", "net_return_pct", "return_pct", "r_multiple", "calendar_days_held", "total_charges", "outcome",
             "sector")
    trs = []
    for t in trades:
        r = {k: t.get(k) for k in tcols}
        r["mode"] = books.trade_mode(t, c)
        r["broker"] = bname(t.get("broker") or books.broker_of(t["strategy"], c))
        trs.append(r)
    decs = _csv(J / "decisions.csv")[-400:]
    pending = engine.read_json(L / "pending.json", []) or []
    waiting = [x for x in pending if x.get("status") in ("pending", "trial")]
    lessons = (L / "lessons.md").read_text() if (L / "lessons.md").exists() else ""

    return {
        "generated": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "as_of": _scan_date(),
        "brokers": [bname(x) for x in dict.fromkeys([b["broker"] for b in bs] + [e.get("broker") for e in entries])
                    if x] or [bname(engine.default_broker_id(c))],
        "accounts": {m: dict(a, by_broker={bname(k): v for k, v in a["by_broker"].items()}) for m, a in accts.items()},
        "curves": curves,
        "account_limits": {"weekly": ar.get("weekly_loss_limit_pct"), "halt": ar.get("halt_drawdown_pct"),
                           "confirmed": ar.get("confirmed"), "needed": books.account_limits_needed(c)},
        "strategies": strategies, "positions": positions, "trades": trs,
        "decisions": [{k: d.get(k) for k in ("date", "time", "strategy", "symbol", "decision", "reason", "mode")} for d in decs],
        "pending": [{k: x.get(k) for k in ("id", "type", "title", "strategy", "status", "created", "evidence")} for x in waiting],
        "lessons": lessons[-6000:],
    }


def _style():
    """The backtest report's look (same colours, cards, tables, dark mode)."""
    import report
    m = re.search(r"<style>(.*?)</style>", report.TEMPLATE, re.S)
    return m.group(1) if m else ""


def build(open_after=False):
    data = collect()
    page = TEMPLATE.replace("{{STYLE}}", _style()).replace(
        "{{DATA}}", json.dumps(data, separators=(",", ":"), default=str).replace("</", "<\\/"))
    page = page.replace("{{TITLE}}", html.escape(f"AI Trader · {data['generated']}"))
    OUT.write_text(page)
    if open_after:
        webbrowser.open(OUT.as_uri())
    acc = data["accounts"]
    return {"ok": True, "dashboard": str(OUT), "url": OUT.as_uri(),
            "accounts": {m: {k: a[k] for k in ("funded", "equity", "pnl", "return_pct", "week_pnl", "drawdown_pct",
                                                "open_positions")} for m, a in acc.items()},
            "strategies": [{k: s[k] for k in ("priority", "id", "mode", "status", "funded", "equity", "return_pct",
                                              "open_positions")} for s in data["strategies"]],
            "open_positions": len(data["positions"]), "pending_suggestions": len(data["pending"])}


TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{TITLE}}</title>
<style>{{STYLE}}
.badge{display:inline-block;font-size:11px;font-weight:650;padding:2px 8px;border-radius:99px;letter-spacing:.03em;vertical-align:middle}
.b-LIVE{background:var(--pos-bg);color:var(--pos)}.b-PAPER{background:var(--grid);color:var(--mute)}
.b-paused,.b-closing{background:#fff1d6;color:#8a5a00}.b-finished,.b-removed{background:var(--grid);color:var(--mute)}
.acc{margin-top:18px}.acc h2{display:flex;gap:10px;align-items:center}.bybroker{margin-top:8px}
.kpis.k6{grid-template-columns:repeat(6,1fr)}
.scards{display:grid;grid-template-columns:repeat(auto-fill,minmax(520px,1fr));gap:16px}
.scard h3{margin:0 0 2px;font-size:17px;color:var(--ink);text-transform:none;letter-spacing:0}
.mrow{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin:12px 0}
.mrow .kpi{padding:8px 10px}.mrow .kv{font-size:16px;white-space:nowrap}
.bar{height:8px;border-radius:99px;background:var(--grid);overflow:hidden;margin:4px 0 2px}
.bar i{display:block;height:100%;background:var(--acc)}
.bar.warn i{background:#d08a00}.bar.bad i{background:var(--neg)}
.cmp td:nth-child(2),.cmp td:nth-child(3),.cmp th:nth-child(2),.cmp th:nth-child(3){text-align:right}
.alloc{display:flex;height:26px;border-radius:8px;overflow:hidden;margin:8px 0}
.alloc div{color:#fff;font-size:12px;display:flex;align-items:center;padding:0 8px;white-space:nowrap;overflow:hidden}
.range{position:relative;height:10px;border-radius:99px;background:linear-gradient(90deg,var(--neg-bg),var(--grid) 40%,var(--pos-bg));min-width:140px}
.range b{position:absolute;top:-3px;width:4px;height:16px;border-radius:2px;background:var(--ink)}
.range span{position:absolute;top:12px;font-size:10px;color:var(--mute)}
pre.lessons{white-space:pre-wrap;font:13px/1.5 ui-monospace,Menlo,monospace;background:var(--grid);padding:12px;border-radius:10px}
td.num,th.num{text-align:right}
footer{color:var(--mute);font-size:12px;margin-top:30px;text-align:center}
@media (max-width:760px){.kpis.k6,.mrow{grid-template-columns:repeat(2,1fr)}.scards{grid-template-columns:1fr}}
</style>
</head>
<body>
<main>
<header>
 <div><h1>AI Trader</h1><div class="sub" id="sub"></div></div>
 <div><button type="button" id="theme">Light / dark</button></div>
</header>
<div id="accounts"></div>
<nav class="tabs" id="tabs">
 <button type="button" data-tab="overview" class="on">Overview</button>
 <button type="button" data-tab="strategies">Strategies</button>
 <button type="button" data-tab="positions">Open positions</button>
 <button type="button" data-tab="trades">Trades</button>
 <button type="button" data-tab="decisions">Decisions</button>
 <button type="button" data-tab="learning">Learning</button>
</nav>

<div class="tab on" id="tab-overview">
 <section class="card"><div class="head"><h2>Where the money is</h2><span class="note">each strategy trades only its own money</span></div><div id="alloc"></div></section>
 <section class="card"><div class="head"><h2>Account growth</h2><div class="legend" id="eqlegend"></div></div>
  <p class="note" style="margin-top:0">Return on the money that was in the account each day (money added or taken out isn't counted as profit or loss).</p>
  <div id="eqchart"></div><div id="ddchart"></div></section>
 <section class="card"><div class="head"><h2>Strategies side by side</h2><div class="legend" id="cmplegend"></div></div>
  <p class="note" style="margin-top:0">Each strategy's return on its own money since it started.</p><div id="cmpchart"></div></section>
</div>
<div class="tab" id="tab-strategies"><div class="scards" id="scards" style="margin-top:16px"></div></div>
<div class="tab" id="tab-positions"><section class="card"><div class="head"><h2>Open positions</h2><span class="note" id="pcount"></span></div><div class="wrap" id="ptable"></div></section></div>
<div class="tab" id="tab-trades"><section class="card"><div class="head"><h2>Trades</h2><span class="note" id="tcount"></span></div>
 <div class="filters"><select id="fs"></select><select id="fm"><option value="">LIVE and PAPER</option><option>LIVE</option><option>PAPER</option></select>
 <select id="fst"><option value="">Open and closed</option><option>OPEN</option><option>CLOSED</option></select>
 <input id="fq" type="search" placeholder="Search stock" style="width:150px"></div><div class="wrap" id="ttable"></div></section></div>
<div class="tab" id="tab-decisions"><section class="card"><div class="head"><h2>Every decision</h2><span class="note">taken, vetoed, skipped and blocked signals with the reason (newest first)</span></div>
 <div class="filters"><select id="ds"></select><select id="dd"></select></div><div class="wrap" id="dtable"></div></section></div>
<div class="tab" id="tab-learning"><section class="card"><h2>Waiting for your decision</h2><div id="pending"></div></section>
 <section class="card"><h2>Lessons you approved</h2><div id="lessons"></div></section></div>
<footer>Made by the AI Trader plugin · built from the bot's own files on this computer · not investment advice</footer>
</main>
<div class="tip" id="tip"></div>
<script>
const D={{DATA}};
const $=s=>document.querySelector(s);
const NS="http://www.w3.org/2000/svg";
const inr=v=>v==null?"–":(v<0?"−":"")+"₹"+Math.abs(Math.round(v)).toLocaleString("en-IN");
const pct=v=>v==null?"–":(v>0?"+":v<0?"−":"")+Math.abs(v).toFixed(2)+"%";
const num=(v,d=2)=>v==null||v===""?"–":(+(+v).toFixed(d)<0?"−":"")+Math.abs(+v).toFixed(d);
const cls=v=>v>0?"pos":v<0?"neg":"";
const css=n=>getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const esc=s=>String(s==null?"":s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const PAL=["#2f6fed","#e07b39","#13a07a","#a35ad8","#d4456b","#3aa7c9","#8a8f1f","#6b6f80"];
const SNAME={};D.strategies.forEach(s=>SNAME[s.id]=s.name);
const scol={};[...new Set(D.strategies.map(s=>s.id))].forEach((id,i)=>scol[id]=PAL[i%PAL.length]);
function el(t,a,p){const e=document.createElementNS(NS,t);for(const k in a)e.setAttribute(k,a[k]);if(p)p.appendChild(e);return e}
const tip=$("#tip");
function showTip(ev,h){tip.innerHTML=h;tip.style.display="block";const x=Math.min(ev.clientX+14,innerWidth-tip.offsetWidth-8);tip.style.left=x+"px";tip.style.top=(ev.clientY+14)+"px"}
function hideTip(){tip.style.display="none"}
function niceTicks(lo,hi,n){const span=hi-lo||1,step0=span/n,mag=Math.pow(10,Math.floor(Math.log10(step0)));
 const step=[1,2,2.5,5,10].map(m=>m*mag).find(s=>s>=step0);const out=[];for(let v=Math.ceil(lo/step)*step;v<=hi+1e-9;v+=step)out.push(+v.toFixed(10));return out}
function lineChart(box,dates,series,opts){
 box.innerHTML="";const W=box.clientWidth||900,H=opts.h||300,L=62,R=12,T=10,B=26;const n=dates.length;
 if(!n){box.innerHTML="<p class='note'>No history yet: the chart starts after the first trading-day snapshot.</p>";return}
 const svg=el("svg",{viewBox:`0 0 ${W} ${H}`,height:H},box);
 let vals=[0];series.forEach(s=>s.v.forEach(v=>{if(v!=null)vals.push(v)}));
 let lo=Math.min(...vals),hi=Math.max(...vals);if(hi-lo<0.5){hi+=0.25;lo-=0.25}
 const pad=(hi-lo)*0.05;const y=v=>T+(H-T-B)*(1-(v-lo+pad)/(hi-lo+2*pad));const x=i=>L+(W-L-R)*i/Math.max(n-1,1);
 niceTicks(lo,hi,5).forEach(t=>{el("line",{x1:L,x2:W-R,y1:y(t),y2:y(t),stroke:css("--grid")},svg);const tx=el("text",{x:L-8,y:y(t)+4,"text-anchor":"end"},svg);tx.textContent=opts.fmt(t)});
 el("line",{x1:L,x2:W-R,y1:y(0),y2:y(0),stroke:css("--mute"),opacity:.5},svg);
 let lastX=-1e9;dates.forEach((d,i)=>{if(x(i)-lastX>=70){lastX=x(i);const t=el("text",{x:x(i),y:H-6,"text-anchor":"middle"},svg);t.textContent=d.slice(2)}});
 series.forEach(s=>{let p="",dn=false;s.v.forEach((v,i)=>{if(v==null){dn=false;return}p+=(dn?"L":"M")+x(i).toFixed(1)+","+y(v).toFixed(1);dn=true});
  if(s.fill)el("path",{d:p+`L${x(n-1)},${y(0)}L${x(0)},${y(0)}Z`,fill:s.color,opacity:.16},svg);
  el("path",{d:p,fill:"none",stroke:s.color,"stroke-width":s.w||2,"stroke-linejoin":"round","stroke-dasharray":s.dash||""},svg);
  if(n===1&&s.v[0]!=null)el("circle",{cx:x(0),cy:y(s.v[0]),r:4,fill:s.color},svg)});
 const cross=el("line",{y1:T,y2:H-B,stroke:css("--mute"),"stroke-dasharray":"3 3",opacity:0},svg);
 const hit=el("rect",{x:L,y:T,width:W-L-R,height:H-T-B,fill:"transparent"},svg);
 hit.addEventListener("mousemove",ev=>{const r=svg.getBoundingClientRect();const i=Math.max(0,Math.min(n-1,Math.round(((ev.clientX-r.left)/r.width*W-L)/(W-L-R)*(n-1))));
  cross.setAttribute("x1",x(i));cross.setAttribute("x2",x(i));cross.setAttribute("opacity",1);
  let h=`<b>${dates[i]}</b>`;series.forEach(s=>{const v=s.v[i];if(v!=null)h+=`<br><span style="color:${s.color}">●</span> ${esc(s.name)}: ${opts.fmt(v)}`});showTip(ev,h)});
 hit.addEventListener("mouseleave",()=>{hideTip();cross.setAttribute("opacity",0)});
}
function legend(box,items){box.innerHTML=items.map(i=>`<span><i style="background:${i.color}"></i>${esc(i.name)}</span>`).join("")}
function badge(t){return `<span class="badge b-${esc(t)}">${esc(t)}</span>`}
function kpi(l,v,s,c){return `<div class="kpi ${c||""}"><div class="kl">${l}</div><div class="kv">${v}</div><div class="ks">${s||""}</div></div>`}
function meter(used,limit,label){if(!limit)return `<div class="ks">${label}: none</div>`;const f=Math.max(0,Math.min(1,-Math.min(used||0,0)/limit));
 return `<div class="ks">${label}: ${pct(used)} of −${limit}%</div><div class="bar ${f>.75?"bad":f>.5?"warn":""}"><i style="width:${(f*100).toFixed(0)}%"></i></div>`}

/* ---------- header + accounts ---------- */
$("#sub").innerHTML=`Updated ${esc(D.generated)} · market data to ${esc(D.as_of||"–")} · ${D.brokers.length>1?"brokers":"broker"} ${esc(D.brokers.join(", "))}`;
(function(){let h="";["LIVE","PAPER"].forEach(m=>{const a=D.accounts[m];if(!a)return;
 const lim=m==="LIVE"&&D.account_limits.needed?`<div class="kpi">${meter(a.week_pnl_pct,D.account_limits.weekly,"Account week")}${meter(a.drawdown_pct,D.account_limits.halt,"Account drawdown")}${D.account_limits.confirmed?"":"<div class='ks neg'>Account limits not answered yet</div>"}</div>`:"";
 h+=`<section class="acc"><h2>${badge(m)} ${m==="LIVE"?"Real money":"Paper money (simulated)"}</h2><div class="kpis k6">
 ${kpi("Money given",inr(a.funded),a.strategies.length+" strateg"+(a.strategies.length>1?"ies":"y"))}
 ${kpi("Worth now",inr(a.equity),"cash "+inr(a.cash)+" · invested "+inr(a.invested))}
 ${kpi("Profit / loss",inr(a.pnl),pct(a.return_pct)+" on the money",cls(a.pnl))}
 ${kpi("This week",inr(a.week_pnl),pct(a.week_pnl_pct),cls(a.week_pnl))}
 ${kpi("Drawdown",pct(a.drawdown_pct),"from its best level",a.drawdown_pct<0?"neg":"")}
 ${lim||kpi("Open positions",a.open_positions,"open risk "+inr(a.open_risk))}</div>
 <div class="note bybroker">${Object.entries(a.by_broker||{}).map(([b,x])=>`<b>${esc(b)}</b> ${inr(x.equity)} <span class="mini">(${x.strategies.length} strateg${x.strategies.length>1?"ies":"y"} · money given ${inr(x.funded)} · cash ${inr(x.cash)})</span>`).join(" &nbsp;·&nbsp; ")}</div></section>`});
 $("#accounts").innerHTML=h||"<p class='note'>No strategy on the bot yet.</p>"})();

/* ---------- overview ---------- */
function drawAlloc(){let h="";["LIVE","PAPER"].forEach(m=>{const ss=D.strategies.filter(s=>s.mode===m&&s.equity>0);if(!ss.length)return;const tot=ss.reduce((a,s)=>a+s.equity,0);
 h+=`<div class="note">${m} · ${inr(tot)}</div><div class="alloc">`+ss.map(s=>`<div style="width:${(100*s.equity/tot).toFixed(1)}%;background:${scol[s.id]}" title="${esc(s.name)}: ${inr(s.equity)}">${esc(s.name)} · ${inr(s.equity)}</div>`).join("")+"</div>"});
 $("#alloc").innerHTML=h||"<p class='note'>Nothing yet.</p>"}
function drawOverview(){drawAlloc();const ser=[],ddser=[],leg=[];let dates=[];
 const ms=["LIVE","PAPER"].filter(m=>D.curves[m]);dates=[...new Set(ms.flatMap(m=>D.curves[m].dates))].sort();
 const at=(m,k)=>dates.map(d=>{const i=D.curves[m].dates.indexOf(d);return i<0?null:D.curves[m][k][i]});
 ms.forEach((m,j)=>{const c=m==="LIVE"?css("--acc"):"#9a6bd8";ser.push({name:m+" account",v:at(m,"ret"),color:c,w:2.2});ddser.push({name:m+" drawdown",v:at(m,"dd"),color:m==="LIVE"?css("--neg"):"#9a6bd8",fill:m==="LIVE",w:1.6});leg.push({name:m+" account",color:c})});
 const nb=ms.length?at(ms[0],"n500"):[];if(nb.some(v=>v!=null)){ser.unshift({name:"NIFTY 500",v:nb,color:css("--bench"),w:1.5,dash:"5 4"});leg.unshift({name:"NIFTY 500",color:css("--bench")})}
 legend($("#eqlegend"),leg);lineChart($("#eqchart"),dates,ser,{fmt:v=>v.toFixed(1)+"%",h:300});lineChart($("#ddchart"),dates,ddser,{fmt:v=>v.toFixed(1)+"%",h:150});
 const sd=[...new Set(D.strategies.flatMap(s=>s.curve.dates))].sort();
 const cs=D.strategies.filter(s=>s.curve.dates.length).map(s=>({name:s.name+" ("+s.mode+")",v:sd.map(d=>{const i=s.curve.dates.indexOf(d);return i<0?null:s.curve.ret[i]}),color:scol[s.id],dash:s.mode==="PAPER"?"6 4":"",w:2}));
 legend($("#cmplegend"),cs);lineChart($("#cmpchart"),sd,cs,{fmt:v=>v.toFixed(1)+"%",h:280})}

/* ---------- strategies ---------- */
function cmpRow(l,b,v,f){return `<tr><td>${l}</td><td>${b==null?"–":f(b)}</td><td>${v==null?"–":f(v)}</td></tr>`}
function drawStrategies(){$("#scards").innerHTML=D.strategies.map((s,k)=>{const bt=s.backtest,lv=s.live;
 const head=`<div class="head"><div><h3><span style="color:${scol[s.id]}">●</span> ${s.priority?s.priority+". ":""}${esc(s.name)} <span class="mini">${esc(s.version)}</span></h3>
  <div>${badge(s.mode)} ${s.status!=="active"?badge(s.status):""} <span class="note">${esc(s.broker)} · since ${esc(s.since||"–")}</span></div></div></div>`;
 const m=`<div class="mrow">${kpi("Money given",inr(s.funded))}${kpi("Worth now",inr(s.equity))}${kpi("P&L",inr(s.pnl),pct(s.return_pct),cls(s.pnl))}${kpi("This week",inr(s.week_pnl),pct(s.week_pnl_pct),cls(s.week_pnl))}</div>`;
 const pos=s.max_positions?Math.min(1,s.open_positions/s.max_positions):0;
 const lim=`<div class="ks">Positions: ${s.open_positions}${s.max_positions?" of "+s.max_positions:" (no limit)"} · cash ${inr(s.cash)}</div><div class="bar"><i style="width:${(pos*100).toFixed(0)}%"></i></div>${meter(s.week_pnl_pct,s.weekly_limit,"Week vs its weekly limit")}${meter(s.drawdown_pct,s.halt,"Drawdown vs its halt")}`;
 const cmp=`<h3 style="font-size:12px">Live so far vs its backtest</h3><table class="cmp"><tr><th></th><th>Backtest${bt&&!bt.same_version?" ("+esc(bt.version)+")":""}</th><th>Live (${lv.trades} closed)</th></tr>
  ${cmpRow("Win rate",bt&&bt.win_rate_pct,lv.win_rate_pct,v=>num(v,1)+"%")}${cmpRow("Average R",bt&&bt.avg_r,lv.avg_r,v=>num(v,2))}
  ${cmpRow("Avg win / loss",bt&&bt.avg_win_pct!=null?[bt.avg_win_pct,bt.avg_loss_pct]:null,lv.avg_win_pct!=null||lv.avg_loss_pct!=null?[lv.avg_win_pct,lv.avg_loss_pct]:null,v=>pct(v[0])+" / "+pct(v[1]))}
  ${cmpRow("Days held",bt&&bt.avg_hold_days,lv.avg_hold_days,v=>num(v,0))}${cmpRow("Buys per month",bt&&bt.trades_per_month,lv.trades_per_month,v=>num(v,1))}
  ${cmpRow("Worst drawdown",bt&&bt.max_drawdown_pct,s.max_drawdown_pct,v=>pct(v))}</table>
  <p class="note">${bt?`Backtest ${esc(bt.from)} to ${esc(bt.to)}: CAGR ${num(bt.cagr_pct,1)}%.`:"Not backtested yet (/ai-trader:backtest)."} ${lv.trades<20?"Few live trades so far: early numbers swing a lot.":""}</p>`;
 const rules=s.risk_lines.length?`<details><summary class="note">Its rules</summary><ul>${s.risk_lines.concat(s.sells).map(r=>"<li>"+esc(r)+"</li>").join("")}</ul></details>`:"";
 return `<section class="card scard">${head}${m}${lim}<div id="sc${k}"></div>${cmp}${rules}</section>`}).join("")||"<p class='note'>No strategies yet.</p>";
 D.strategies.forEach((s,k)=>lineChart($("#sc"+k),s.curve.dates,[{name:"Return",v:s.curve.ret,color:scol[s.id],fill:true}],{fmt:v=>v.toFixed(1)+"%",h:140}))}

/* ---------- positions ---------- */
function range(p){if(p.stop==null||p.target==null)return p.stop!=null?`stop ${num(p.stop)}`:"–";const lo=Math.min(p.stop,p.last),hi=Math.max(p.target,p.last);
 const at=v=>((v-lo)/((hi-lo)||1)*100).toFixed(1);return `<div class="range" title="stop ${p.stop} · entry ${p.entry} · now ${p.last} · target ${p.target}"><b style="left:calc(${at(p.last)}% - 2px)"></b>
 <span style="left:0">${num(p.stop,0)}</span><span style="right:0">${num(p.target,0)}</span></div>`}
function drawPositions(){const P=D.positions;$("#pcount").textContent=P.length+" open";
 $("#ptable").innerHTML=P.length?`<table><tr><th>Strategy</th><th>Mode</th><th>Stock</th><th class="num">Qty</th><th class="num">Bought</th><th class="num">Now</th><th class="num">P&amp;L</th><th>Stop → target</th><th class="num">Days</th><th>Broker · stop kept</th></tr>`+
 P.map(p=>`<tr><td><span style="color:${scol[p.strategy]||"inherit"}">●</span> ${esc(SNAME[p.strategy]||p.strategy)}</td><td>${badge(p.mode)}</td><td><b>${esc(p.symbol)}</b></td><td class="num">${p.qty}</td><td class="num">${num(p.entry)}<div class="mini">${esc(p.entry_date)}</div></td><td class="num">${num(p.last)}</td>
 <td class="num ${cls(p.pnl)}">${inr(p.pnl)}<div class="mini">${pct(p.pnl_pct)}</div></td><td style="padding-bottom:18px">${range(p)}</td><td class="num">${p.days}</td><td class="mini">${esc(p.broker)} · ${p.mode==="PAPER"?"simulated":esc(p.kept)}</td></tr>`).join("")+"</table>":"<p class='note'>No open positions.</p>"}

/* ---------- trades ---------- */
function opts(sel,first,vals){sel.innerHTML=`<option value="">${first}</option>`+vals.map(v=>`<option value="${esc(v)}">${esc(SNAME[v]||v)}</option>`).join("")}
opts($("#fs"),"Every strategy",[...new Set(D.trades.map(t=>t.strategy))]);
function drawTrades(){const fs=$("#fs").value,fm=$("#fm").value,fst=$("#fst").value,q=$("#fq").value.trim().toUpperCase();
 const T=D.trades.filter(t=>(!fs||t.strategy===fs)&&(!fm||t.mode===fm)&&(!fst||t.status===fst)&&(!q||t.symbol.includes(q))).slice().reverse();
 const closed=T.filter(t=>t.status==="CLOSED"),net=closed.reduce((a,t)=>a+(+t.net_pnl||0),0),w=closed.filter(t=>+t.net_pnl>0).length;
 $("#tcount").textContent=`${T.length} trades · ${closed.length} closed · net ${inr(net)}${closed.length?" · win rate "+(100*w/closed.length).toFixed(0)+"%":""}`;
 $("#ttable").innerHTML=`<table><tr><th>Strategy</th><th>Mode</th><th>Stock</th><th>Status</th><th>Bought</th><th class="num">Buy ₹</th><th class="num">Qty</th><th>Sold</th><th class="num">Sell ₹</th><th class="num">Net P&amp;L</th><th class="num">R</th><th class="num">Days</th><th>Exit</th></tr>`+
 T.map(t=>{const p=t.status==="CLOSED"?+t.net_pnl:+t.unrealized_pnl;return `<tr><td>${esc(SNAME[t.strategy]||t.strategy)}</td><td>${badge(t.mode)}<div class="mini">${esc(t.broker||"")}</div></td><td><b>${esc(t.symbol)}</b></td><td>${esc(t.status)}</td><td>${esc(t.entry_date)}</td><td class="num">${num(t.entry_price)}</td><td class="num">${esc(t.qty)}</td>
 <td>${esc(t.exit_date||"")}</td><td class="num">${t.exit_price?num(t.exit_price):(t.last_price?"<span class='mini'>now</span> "+num(t.last_price):"")}</td><td class="num ${cls(p)}">${isNaN(p)?"–":inr(p)}</td><td class="num">${num(t.r_multiple)}</td><td class="num">${esc(t.calendar_days_held||"")}</td><td>${esc((t.exit_reason||"").replace(/_/g," "))}</td></tr>`}).join("")+"</table>"}
["#fs","#fm","#fst","#fq"].forEach(s=>$(s).addEventListener("input",drawTrades));

/* ---------- decisions ---------- */
opts($("#ds"),"Every strategy",[...new Set(D.decisions.map(d=>d.strategy))]);
$("#dd").innerHTML=`<option value="">Every decision</option>`+[...new Set(D.decisions.map(d=>d.decision))].map(v=>`<option>${esc(v)}</option>`).join("");
function drawDecisions(){const s=$("#ds").value,k=$("#dd").value;const X=D.decisions.filter(d=>(!s||d.strategy===s)&&(!k||d.decision===k)).slice().reverse();
 $("#dtable").innerHTML=X.length?`<table><tr><th>Date</th><th>Strategy</th><th>Stock</th><th>Decision</th><th>Why</th></tr>`+X.map(d=>`<tr><td style="white-space:nowrap">${esc(d.date)} <span class="mini">${esc(d.time||"")}</span></td><td>${esc(SNAME[d.strategy]||d.strategy)} ${d.mode?badge(d.mode):""}</td><td><b>${esc(d.symbol)}</b></td><td>${esc((d.decision||"").replace(/_/g," "))}</td><td style="white-space:normal">${esc(d.reason)}</td></tr>`).join("")+"</table>":"<p class='note'>No decisions yet.</p>"}
["#ds","#dd"].forEach(s=>$(s).addEventListener("input",drawDecisions));

/* ---------- learning ---------- */
$("#pending").innerHTML=D.pending.length?"<ul>"+D.pending.map(p=>`<li><b>${esc(p.title)}</b> <span class="mini">${esc(p.type)} · ${esc(SNAME[p.strategy]||p.strategy||"")} · ${esc(p.created||"")}</span><div class="note">${esc(p.evidence||"")}</div></li>`).join("")+"</ul><p class='note'>You'll be asked Apply / Reject at the start of the next trading day.</p>":"<p class='note'>Nothing waiting.</p>";
$("#lessons").innerHTML=D.lessons.trim()?`<pre class="lessons">${esc(D.lessons)}</pre>`:"<p class='note'>No lessons yet.</p>";

/* ---------- tabs ---------- */
const DRAW={overview:drawOverview,strategies:drawStrategies,positions:drawPositions,trades:drawTrades,decisions:drawDecisions,learning:()=>{}};
let cur="overview";
function show(t){if(!DRAW[t])t="overview";cur=t;document.querySelectorAll(".tab").forEach(x=>x.classList.toggle("on",x.id==="tab-"+t));
 document.querySelectorAll("#tabs button").forEach(b=>b.classList.toggle("on",b.dataset.tab===t));DRAW[t]();if(location.hash!=="#"+t)history.replaceState(null,"","#"+t)}
document.querySelectorAll("#tabs button").forEach(b=>b.addEventListener("click",()=>show(b.dataset.tab)));
addEventListener("hashchange",()=>show(location.hash.slice(1)));
$("#theme").addEventListener("click",()=>{const r=document.documentElement;const dark=r.dataset.theme?r.dataset.theme==="dark":matchMedia("(prefers-color-scheme:dark)").matches;r.dataset.theme=dark?"light":"dark";DRAW[cur]()});
let rt;addEventListener("resize",()=>{clearTimeout(rt);rt=setTimeout(()=>DRAW[cur](),120)});
show(location.hash.slice(1)||"overview");
</script>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--open", action="store_true", help="open the page in the browser")
    a = ap.parse_args()
    try:
        res = build(a.open)
    except books.BookError as e:
        sys.exit(str(e))
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
