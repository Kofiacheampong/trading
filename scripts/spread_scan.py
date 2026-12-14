#!/usr/bin/env python3
"""spread_scan.py — find best bull call spreads within a debit budget.

Usage: spread_scan.py TICK --exp YYYY-MM-DD [--maxdebit 150] [--minde 50]
Prints candidate 1-wide / 2-wide / 2.5-wide / 5-wide verticals ranked by
payoff ratio, using bid on long leg (buy at ask) and bid on short leg.
"""
import argparse, json, sys

sys.path.insert(0, "/home/kofi/clawd/trading_sim")
import options_data as od  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ticker")
    ap.add_argument("--exp", required=True)
    ap.add_argument("--maxdebit", type=float, default=150.0)
    ap.add_argument("--minde", type=float, default=40.0)
    a = ap.parse_args()
    t = a.ticker.upper()

    crumb = od.get_crumb()
    if not crumb:
        sys.exit("no crumb")
    exps = od.expirations(t, crumb)
    if not exps:
        sys.exit(f"{t}: no expiries")
    import datetime as _dt
    iso_map = {}
    for e in exps:
        tsv = e[0] if isinstance(e, (list, tuple)) else e
        iso = _dt.datetime.utcfromtimestamp(int(tsv)).strftime("%Y-%m-%d")
        iso_map[iso] = int(tsv)
    target = None
    for iso, tsv in iso_map.items():
        if iso == a.exp:
            target = tsv
            break
    if not target:
        print(f"{t}: exp {a.exp} not listed -> {sorted(iso_map)}")
        sys.exit(0)
    ts = target

    px, ts_hist, closes = od.fetch_quote(t), None, None
    if isinstance(px, dict):
        spot = px.get("price") or px.get("regularMarketPrice")
    else:
        spot = px
    if not spot:
        _, closes, _ = od.fetch_history(t, rng="1d")
        spot = closes[-1] if closes else None

    chain_calls = od.fetch_best_chain(t, ts, crumb)
    if isinstance(chain_calls, tuple):
        calls = chain_calls[0] if chain_calls else []
    else:
        calls = chain_calls or []
    # some versions return dict with 'calls'
    if isinstance(calls, dict):
        calls = calls.get("calls") or []

    rows = []
    for c in calls:
        try:
            K = float(c.get("strike"))
            if K < spot * 0.85 or K > spot * 1.30:
                continue
            rows.append({
                "K": K,
                "bid": float(c.get("bid") or 0),
                "ask": float(c.get("ask") or 0),
                "oi": int(c.get("oi") or 0),
                "vol": int(c.get("volume") or 0),
                "iv": float(c.get("iv") or 0),
            })
        except Exception:
            continue
    rows.sort(key=lambda r: r["K"])

    print(f"== {t} spot {spot} | exp {a.exp} | {len(rows)} strikes in window")
    print(f"{'long':>6} {'short':>6} {'w':>4} {'debit':>6} {'max':>6} {'ret%':>6} {'BE':>7} {'mv%':>6} {'OI l/s':>12} {'spr%':>6}")
    out = []
    for i, lo in enumerate(rows):
        if lo["ask"] <= 0:
            continue
        for hi in rows[i + 1:]:
            w = hi["K"] - lo["K"]
            if w > 5.01 or w < 0.99:
                continue
            debit = lo["ask"] - hi["bid"]
            if debit <= 0.05:
                continue
            cost = debit * 100
            if cost < a.minde or cost > a.maxdebit:
                continue
            maxp = (w - debit) * 100
            ret = maxp / cost * 100
            be = lo["K"] + debit
            mv = (be - spot) / spot * 100
            spr = (lo["ask"] - lo["bid"]) / ((lo["ask"] + lo["bid"]) / 2) * 100 if lo["ask"] + lo["bid"] else 999
            out.append({
                "lo": lo["K"], "hi": hi["K"], "w": w, "debit": debit, "cost": cost,
                "max": maxp, "ret": ret, "be": be, "mv": mv,
                "oi": f"{lo['oi']}/{hi['oi']}", "spr": spr,
                "iv": lo["iv"], "vol": lo["vol"],
            })
    out.sort(key=lambda r: -r["ret"])
    for r in out[:14]:
        print(f"{r['lo']:>6} {r['hi']:>6} {r['w']:>4} {r['debit']:>6.2f} {r['max']:>6.0f} "
              f"{r['ret']:>5.0f}% {r['be']:>7.2f} {r['mv']:>5.1f}% {r['oi']:>12} {r['spr']:>5.0f}%")
    if not out:
        print("  no spreads in budget")


if __name__ == "__main__":
    main()
