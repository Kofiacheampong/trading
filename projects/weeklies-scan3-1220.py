#!/usr/bin/env python3
"""Pass 2 — tighter: width 1-2, liquid legs, breakeven inside implied move."""
import json, sys, warnings, datetime as dt
import yfinance as yf

warnings.filterwarnings("ignore")
TICKERS = """HIMS SOFI IONQ RIOT QBTS QUBT RGTI LUNR LAES MARA CLSK ASTS OKLO ZETA VKTX
UMAC UEC UUUU USAR JOBY QS AMPX CRSP SOXS""".split()
TODAY = dt.date(2026, 12, 20)


def atm_iv_move(calls, puts, px):
    try:
        c = calls.iloc[(calls["strike"] - px).abs().argsort()[:1]]
        p = puts.iloc[(puts["strike"] - px).abs().argsort()[:1]]
        return (float(c["lastPrice"].iloc[0]) + float(p["lastPrice"].iloc[0])) / px * 100
    except Exception:
        return 0.0


def run(sym):
    t = yf.Ticker(sym)
    px = float(t.fast_info.get("lastPrice") or 0)
    exps = [e for e in t.options if 2 <= (dt.datetime.strptime(e, "%Y-%m-%d").date() - TODAY).days <= 21]
    if not exps or not (2.5 <= px <= 50):
        return None
    exp = sorted(exps)[0]
    ch = t.option_chain(exp)
    calls, puts = ch.calls, ch.puts
    ivm = atm_iv_move(calls, puts, px)
    cl = calls.sort_values("strike").reset_index(drop=True)
    out = []
    for a in range(len(cl)):
        for b in range(a + 1, len(cl)):
            ka, kb = float(cl.loc[a, "strike"]), float(cl.loc[b, "strike"])
            w = kb - ka
            if not (0 < w <= 2.01):
                continue
            if ka < px * 0.85 or ka > px * 1.2:
                continue
            ask = float(cl.loc[a, "ask"] or 0)
            bid = float(cl.loc[b, "bid"] or 0)
            if ask <= 0 or bid <= 0:
                continue
            d = ask - bid
            if d <= 0:
                continue
            cost = d * 100
            if not (40 <= cost <= 150):
                continue
            mx = (w - d) * 100
            rr = mx / cost
            be = ka + d
            mv = (be - px) / px * 100
            oi_a = float(cl.loc[a, "openInterest"] or 0)
            oi_b = float(cl.loc[b, "openInterest"] or 0)
            v_a = float(cl.loc[a, "volume"] or 0)
            v_b = float(cl.loc[b, "volume"] or 0)
            if min(oi_a, oi_b) < 60 or bid < 0.12:
                continue
            if ivm and mv > ivm * 0.85:
                continue
            if rr < 0.5:
                continue
            out.append(dict(long=ka, short=kb, cost=round(cost), maxp=round(mx), rr=round(rr, 2),
                            be=round(be, 2), move=round(mv, 1), ivmove=round(ivm, 1),
                            oi=int(oi_a + oi_b), vol=int(v_a + v_b),
                            oi_long=int(oi_a), oi_short=int(oi_b), short_bid=bid, long_ask=ask,
                            score=round(rr * 100 - mv * 4 + (v_a + v_b) / 1000, 1)))
    out.sort(key=lambda x: -x["score"])
    return dict(sym=sym, px=round(px, 2), exp=exp, ivmove=round(ivm, 1), spreads=out[:3])


if __name__ == "__main__":
    allr = []
    for s in TICKERS:
        try:
            r = run(s)
        except Exception as e:
            r = None
            print(f"{s} ERR {e}", file=sys.stderr)
        if r:
            allr.append(r)
            for sp in r["spreads"][:2]:
                print(f"{s:5s} ${r['px']:>5.2f} {r['exp']} {sp['long']:.1f}/{sp['short']:.1f}C "
                      f"cost=${sp['cost']} max=${sp['maxp']} rr={sp['rr']} be={sp['be']} "
                      f"need={sp['move']}% ivm=±{r['ivmove']}% oi={sp['oi']} vol={sp['vol']}", flush=True)
    json.dump(allr, open("/home/kofi/clawd/projects/weeklies-dec20b.json", "w"), indent=1)
