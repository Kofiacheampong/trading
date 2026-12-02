#!/usr/bin/env python3
"""chainvet.py — pre-trade options chain vetting (deterministic data, no guessing).

Reuses trading_sim/options_data.py for the Yahoo crumb/auth flow + Cboe fallback,
so it behaves like the live scanners do.

Usage:
  chainvet.py TICKER [--exp YYYY-MM-DD] [--type C|P] [--strike N] [--range PCT] [--judge]

Prints spot, listed expiries, and strikes near spot with bid/ask/mid/spread%/OI/vol
plus a per-strike liquidity verdict and an overall TRADEABLE / CAUTION call.
--judge adds a 3-line read from Sharpguy; all numbers stay deterministic.
"""
import argparse, datetime as dt, json, os, subprocess, sys
from zoneinfo import ZoneInfo

sys.path.insert(0, "/home/kofi/clawd/trading_sim")
import options_data as od  # noqa: E402

ET = ZoneInfo("America/New_York")


def fetch_spot(t):
    ts, closes, _ = od.fetch_history(t, rng="1d")
    if not closes:
        return None, None
    return closes[-1], (ts[-1] if ts else None)


def fetch_side(t, expiry_ts, side, crumb):
    """Return list of raw option dicts for calls/puts at expiry_ts."""
    url = (f"https://query1.finance.yahoo.com/v7/finance/options/{t}"
           f"?date={expiry_ts}&crumb={crumb}")
    ok, out = od._curl(url, cookie=True)
    if not ok:
        return []
    try:
        d = json.loads(out)
        return d["optionChain"]["result"][0]["options"][0].get(side) or []
    except Exception:
        return []


def cboe_side(t, expiry_ts, side, gap_days=3):
    """Cboe delayed fallback for one expiry + side."""
    import re
    cua = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
           "(KHTML, like Gecko) Chrome/120 Safari/537.36")
    import subprocess as sp
    out = sp.run(["curl", "-s", "-m", "20", "-H", f"User-Agent: {cua}",
                  f"https://cdn.cboe.com/api/global/delayed_quotes/options/{t}.json"],
                 capture_output=True, text=True)
    try:
        d = json.loads(out.stdout)
        want = dt.datetime.fromtimestamp(expiry_ts, ET).date()
        pat = re.compile(r"^[A-Z]+\d{6}([CP])(\d{8})$")
        recs = []
        for o in d["data"]["options"]:
            m = pat.match(o["option"])
            if not m or ("calls" if m.group(1) == "C" else "puts") != side:
                continue
            ymd = o["option"][len(t):len(t) + 6]
            exp = dt.date(2000 + int(ymd[:2]), int(ymd[2:4]), int(ymd[4:6]))
            if abs((exp - want).days) > gap_days:
                continue
            recs.append({"strike": int(m.group(2)) / 1000.0,
                         "bid": o.get("bid") or 0, "ask": o.get("ask") or 0,
                         "openInterest": o.get("open_interest") or 0,
                         "volume": o.get("volume") or 0,
                         "impliedVolatility": o.get("iv")})
        return recs
    except Exception:
        return []


def label(e):
    return dt.datetime.fromtimestamp(e, ET).strftime("%Y-%m-%d")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ticker")
    ap.add_argument("--exp", help="expiry YYYY-MM-DD (ET)")
    ap.add_argument("--type", default="C", choices=["C", "P", "c", "p"])
    ap.add_argument("--strike", type=float)
    ap.add_argument("--range", type=float, default=0.12, help="strike window, fraction of spot")
    ap.add_argument("--width", type=int, default=8, help="max rows")
    ap.add_argument("--judge", action="store_true")
    a = ap.parse_args()
    t = a.ticker.upper()
    side = "calls" if a.type.upper() == "C" else "puts"

    crumb = od.get_crumb()
    if not crumb:
        sys.exit(f"{t}: Yahoo auth failed (no crumb) — retry in a minute")

    px, pts = fetch_spot(t)
    if not px:
        sys.exit(f"{t}: no spot price")

    exps = od.expirations(t, crumb)
    if not exps:
        sys.exit(f"{t}: no options expirations (no listed chain or feed blocked)")

    if a.exp:
        want = dt.datetime.strptime(a.exp, "%Y-%m-%d").date()
        match = [e for e in exps if dt.datetime.fromtimestamp(e, ET).date() == want]
        if not match:
            print(f"!! {a.exp} NOT LISTED for {t}. Listed expiries:")
            for e in exps[:12]:
                print(f"   {label(e)}  ({(dt.datetime.fromtimestamp(e, ET).date() - dt.date.today()).days} DTE)")
            sys.exit(2)
        exp = match[0]
    else:
        now = dt.datetime.now(ET)
        later = [e for e in exps if (dt.datetime.fromtimestamp(e, ET) - now).days >= 7]
        exp = (later or exps)[0]

    dte = (dt.datetime.fromtimestamp(exp, ET).date() - dt.datetime.now(ET).date()).days
    legs = fetch_side(t, exp, side, crumb)
    src = "yahoo"
    if not legs:
        legs = cboe_side(t, exp, side)
        src = "cboe-delayed"
    if not legs:
        sys.exit(f"{t} {label(exp)}: no {side} returned (feed empty)")

    strikes = sorted(l["strike"] for l in legs)
    print(f"== {t} chain vet == spot ${px:.2f} | {label(exp)} ({dte} DTE) | {side.upper()} | source {src}")
    print(f"expiries: {', '.join(label(e) for e in exps[:8])}{' ...' if len(exps) > 8 else ''}")
    print(f"strikes: {strikes[0]:g} … {strikes[-1]:g} ({len(strikes)} listed)")

    center = a.strike or px
    lo, hi = center * (1 - a.range), center * (1 + a.range)
    rows = [l for l in legs if lo <= l["strike"] <= hi]
    if not rows:
        sys.exit(f"!! no strikes in {lo:.2f}–{hi:.2f}; chain runs {strikes[0]:g}–{strikes[-1]:g}")

    if a.strike and a.strike not in strikes:
        near = min(strikes, key=lambda s: abs(s - a.strike))
        print(f"!! strike {a.strike:g} NOT in chain (nearest {near:g})")

    rows = sorted(sorted(rows, key=lambda l: abs(l["strike"] - center))[: a.width],
                  key=lambda l: l["strike"])

    print(f"{'strike':>7} {'bid':>7} {'ask':>7} {'mid':>7} {'spr%':>6} {'OI':>7} {'vol':>6}  verdict")
    flags = []
    for l in rows:
        bid, ask = l.get("bid") or 0, l.get("ask") or 0
        oi, vol = l.get("openInterest") or 0, l.get("volume") or 0
        mid = (bid + ask) / 2 if bid > 0 and ask > 0 else (ask or bid)
        spr = ((ask - bid) / mid * 100) if mid and ask > bid > 0 else None
        v = []
        if not bid: v.append("NO-BID")
        if spr is not None and spr > 10: v.append("WIDE")
        if spr is not None and spr > 25: v.append("VERY-WIDE")
        if oi < 100: v.append("THIN-OI")
        if vol == 0: v.append("NO-VOL")
        verdict = ",".join(v) or "ok"
        if verdict != "ok":
            flags.append(f"{l['strike']:g}:{verdict}")
        s = f"{spr:5.1f}%" if spr is not None else "  n/a"
        print(f"{l['strike']:>7.1f} {bid:>7.2f} {ask:>7.2f} {mid:>7.2f} {s:>6} {oi:>7} {vol:>6}  {verdict}")

    print(f"\nSUMMARY: {'TRADEABLE' if not flags else 'CAUTION'} — "
          + (f"{len(flags)} flagged ({'; '.join(flags[:6])})" if flags else "no liquidity flags in window"))
    print(f"spot time {dt.datetime.fromtimestamp(pts, ET).strftime('%Y-%m-%d %H:%M ET') if pts else 'n/a'}")

    if a.judge:
        cmd = ["python3", __file__, a.ticker, "--exp", label(exp), "--type", a.type, "--range", str(a.range)]
        if a.strike:
            cmd += ["--strike", str(a.strike)]
        facts = subprocess.run(cmd, capture_output=True, text=True).stdout
        prompt = ("Read this deterministic options-chain vetting output and give a 3-line trader read: "
                  "(1) can this leg fill without paying up, (2) biggest risk in this chain, (3) go/no-go. "
                  "Do not restate the table, no code fences.\n\n" + facts)
        r = subprocess.run(["bash", "/home/kofi/clawd/scripts/scout.sh", prompt], capture_output=True, text=True)
        print("\n-- Sharpguy --\n" + r.stdout.strip())


if __name__ == "__main__":
    main()
