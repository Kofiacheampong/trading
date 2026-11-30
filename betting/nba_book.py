#!/usr/bin/env python3
"""
NBA paper book — separate ledger (book_nba.json), same gate as the soccer lanes:
>=200 settled bets AND avg CLV >= 2% AND ROI >= 5% before any real money.

Market keys:
  spread_home / spread_away  (bet carries "line", the points for that side)
  total_over  / total_under  (bet carries "line", the game total)
  h2h_home    / h2h_away     (moneyline; no draws in the NBA)

Pushes (integer lines landing exactly) settle at pnl 0 and are counted apart
from wins/losses so they can't inflate the win rate.
"""
import json, os, datetime

BASE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(BASE, "book_nba.json")
START_UNITS = 100.0
MAX_UNITS_PER_BET = 2.0
MIN_UNITS_PER_BET = 0.5
KELLY_FRAC = 0.25
MIN_EDGE = 0.04
GATE_BETS = 200
GATE_CLV = 2.0
GATE_ROI = 5.0


def load(path=None):
    state = path or STATE
    if os.path.exists(state):
        with open(state) as f:
            return json.load(f)
    return {"bankroll": START_UNITS, "bets": [], "started": str(datetime.date.today())}


def save(book, path=None):
    state = path or STATE
    tmp = state + ".tmp"
    with open(tmp, "w") as f:
        json.dump(book, f, indent=1)
    os.replace(tmp, state)


def settle(bet, hs, as_):
    """Resolve one NBA bet -> pnl in units. Mutates bet dict."""
    if bet.get("result") is not None:
        return 0.0
    mkt = bet["market"]
    line = bet.get("line")
    hs, as_ = int(hs), int(as_)
    margin = hs - as_
    total = hs + as_
    result = None

    if mkt == "spread_home":
        v = margin + line
        result = "push" if v == 0 else ("win" if v > 0 else "loss")
    elif mkt == "spread_away":
        v = (-margin) + line
        result = "push" if v == 0 else ("win" if v > 0 else "loss")
    elif mkt == "total_over":
        v = total - line
        result = "push" if v == 0 else ("win" if v > 0 else "loss")
    elif mkt == "total_under":
        v = line - total
        result = "push" if v == 0 else ("win" if v > 0 else "loss")
    elif mkt == "h2h_home":
        result = "win" if margin > 0 else "loss"
    elif mkt == "h2h_away":
        result = "win" if margin < 0 else "loss"
    else:
        result = "loss"

    stake = bet["stake"]
    if result == "push":
        pnl = 0.0
    elif result == "win":
        pnl = round(stake * (bet["odds"] - 1.0), 2)
    else:
        pnl = -stake
    bet["result"] = result
    bet["pnl"] = pnl
    bet["settled"] = str(datetime.date.today())
    bet["home_score"] = hs
    bet["away_score"] = as_
    bet["margin"] = margin
    return pnl


def clv_pct(entry_odds, closing_odds):
    if not closing_odds:
        return None
    return round((entry_odds - closing_odds) / closing_odds * 100, 2)


def line_clv(bet):
    """Points of line value captured (positive = you got the better number).

    Spreads: a home bet at -3.5 closing -5.5 gains +2.0 points.
    Totals: an over bet at 224.5 closing 226.5 loses 2.0 points.
    """
    el, cl = bet.get("line"), bet.get("closing_line")
    if el is None or cl is None:
        return None
    m = bet["market"]
    if m == "spread_home":
        return round(el - cl, 2)
    if m == "spread_away":
        return round(-(el - cl), 2)
    if m == "total_over":
        return round(el - cl, 2)
    if m == "total_under":
        return round(cl - el, 2)
    return None


def metrics(book):
    bets = book["bets"]
    settled = [b for b in bets if b.get("result")]
    graded = [b for b in settled if b["result"] in ("win", "loss")]
    m = {"settled": len(settled), "total": len(bets), "wins": 0, "losses": 0,
         "pushes": len(settled) - len(graded), "pnl": 0.0, "stake": 0.0,
         "roi": 0.0, "wr": 0.0, "avg_clv": None, "avg_line_clv": None}
    if graded:
        m["wins"] = sum(1 for b in graded if b["result"] == "win")
        m["losses"] = len(graded) - m["wins"]
        m["wr"] = m["wins"] / len(graded) * 100
    if settled:
        m["pnl"] = round(sum(b["pnl"] for b in settled), 2)
        m["stake"] = round(sum(b["stake"] for b in settled), 2)
        if m["stake"]:
            m["roi"] = m["pnl"] / m["stake"] * 100
    clvs = [b["clv"] for b in settled if b.get("clv") is not None]
    if clvs:
        m["avg_clv"] = sum(clvs) / len(clvs)
    lclvs = [x for x in (line_clv(b) for b in settled) if x is not None]
    if lclvs:
        m["avg_line_clv"] = sum(lclvs) / len(lclvs)
    return m


def report(book, title="🏀 NBA PAPER BOOK"):
    bets = book["bets"]
    m = metrics(book)
    lines = [f"{title} — {m['settled']} settled / {m['total']} total | "
             f"bankroll {book['bankroll']:.1f} units (start {START_UNITS:.0f})"]
    if m["settled"]:
        clv = f"{m['avg_clv']:+.2f}%" if m["avg_clv"] is not None else "n/a"
        lclv = f"{m['avg_line_clv']:+.2f} pts" if m["avg_line_clv"] is not None else "n/a"
        lines.append(f"  record {m['wins']}-{m['losses']}"
                     + (f"-{m['pushes']}p" if m["pushes"] else "")
                     + f" | WR {m['wr']:.0f}% | P&L {m['pnl']:+.1f}u | ROI {m['roi']:+.1f}%"
                     + f" | CLV {clv} / line {lclv}")
        # per-market split
        for mkt, label in (("spread", "spreads"), ("total", "totals"), ("h2h", "moneyline")):
            sub = [b for b in bets if b.get("result") and b["market"].startswith(mkt)]
            if not sub:
                continue
            pnl = sum(b["pnl"] for b in sub)
            g = [b for b in sub if b["result"] in ("win", "loss")]
            wr = (sum(1 for b in g if b["result"] == "win") / len(g) * 100) if g else 0
            lines.append(f"  {label}: {len(g)} graded | WR {wr:.0f}% | {pnl:+.1f}u")
        for b in [x for x in bets if x.get("result")][-6:]:
            line = f"  {b['settled']} {b['home']} {b['home_score']}-{b['away_score']} {b['away']} "
            ln = f" ({b['line']:+g})" if b.get("line") is not None else ""
            lines.append(line + f"[{b['market']}{ln}] {b['result']} {b['pnl']:+.1f}u (odds {b['odds']:.2f})")
        if m["settled"] >= GATE_BETS:
            ok = (m["avg_clv"] or -99) >= GATE_CLV and m["roi"] >= GATE_ROI
            lines.append(f"  GATE ({GATE_BETS} bets): " + (
                "✅ PASSED — real money eligible" if ok else
                f"NOT passed (need CLV ≥{GATE_CLV}% + ROI ≥{GATE_ROI}%; "
                f"now {m['avg_clv'] if m['avg_clv'] is not None else 0:.2f}%/{m['roi']:.1f}%)"))
        else:
            lines.append(f"  GATE: {m['settled']}/{GATE_BETS} settled — paper season continues")
    else:
        lines.append("  no settled bets yet — first tip-off will feed the book")
    return "\n".join(lines)
