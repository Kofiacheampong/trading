#!/usr/bin/env python3
"""Weeklies Scanner — week of Dec 21, 2026 (expiry Thu Dec 24 / Fri Dec 25 holiday)."""
import json, sys, warnings, datetime as dt
import yfinance as yf

warnings.filterwarnings("ignore")

TICKERS = """MLYS PRAX COGT VTRS KBH RFIL HIMS RKLB SOXS USAR UUUU UEC LUNR RGTI QBTS QUBT IONQ
MARA RIOT CLSK ACHR ONDS JOBY LAES ASTS AMPX QS PLUG LCID SOFI TEM CRSP NTLA BEAM RXRX ARWR
VKTX SANA LEGN SRRK IMVT XENE APPS ZETA PCT NBIS OKLO SMR UMAC RCAT KTOS AVAV""".split()

TODAY = dt.date(2026, 12, 20)


def implied_move(calls, puts, px):
    try:
        c = calls.iloc[(calls["strike"] - px).abs().argsort()[:1]]
        p = puts.iloc[(puts["strike"] - px).abs().argsort()[:1]]
        cm = float(c["lastPrice"].iloc[0])
        pm = float(p["lastPrice"].iloc[0])
        return (cm + pm) / px * 100
    except Exception:
        return None


def scan(sym):
    t = yf.Ticker(sym)
    fi = t.fast_info
    px = fi.get("lastPrice") or 0
    px = float(px)
    if not (2.5 <= px <= 50):
        return {"sym": sym, "skip": f"price {px:.2f}"}
    exps = t.options
    if not exps:
        return {"sym": sym, "skip": "no options"}
    good = []
    for e in exps:
        ed = dt.datetime.strptime(e, "%Y-%m-%d").date()
        d = (ed - TODAY).days
        if 2 <= d <= 21:
            good.append((d, e))
    if not good:
        return {"sym": sym, "px": px, "skip": f"no near expiry (next {exps[0]})"}
    good.sort()
    d, exp = good[0]
    ch = t.option_chain(exp)
    calls, puts = ch.calls, ch.puts
    if calls is None or len(calls) == 0:
        return {"sym": sym, "px": px, "skip": f"empty chain {exp}"}
    liq = calls[(calls["volume"].fillna(0) > 0) | (calls["openInterest"].fillna(0) > 20)]
    if len(liq) < 3:
        return {"sym": sym, "px": px, "exp": exp, "skip": "illiquid"}
    cl = calls.sort_values("strike").reset_index(drop=True)
    best = None
    for a in range(len(cl)):
        for b in range(a + 1, len(cl)):
            ka, kb = float(cl.loc[a, "strike"]), float(cl.loc[b, "strike"])
            width = kb - ka
            if width <= 0 or width > 3.01:
                continue
            if ka < px * 0.88 or ka > px * 1.30:
                continue
            ask = float(cl.loc[a, "ask"] or 0)
            bid = float(cl.loc[b, "bid"] or 0)
            if ask <= 0 or bid < 0:
                continue
            debit = ask - bid
            if debit <= 0:
                continue
            cost = debit * 100
            if not (35 <= cost <= 160):
                continue
            maxp = (width - debit) * 100
            if maxp <= 0:
                continue
            rr = maxp / cost
            be = ka + debit
            move = (be - px) / px * 100
            if rr < 0.35 or move > 25:
                continue
            oi = float(cl.loc[a, "openInterest"] or 0) + float(cl.loc[b, "openInterest"] or 0)
            if oi < 25:
                continue
            score = rr * 100 - move * 3
            if best is None or score > best["score"]:
                best = dict(score=score, long=ka, short=kb, cost=round(cost), maxp=round(maxp),
                            rr=round(rr, 2), be=round(be, 2), move=round(move, 1), oi=int(oi),
                            vol=int(float(cl.loc[a, "volume"] or 0) + float(cl.loc[b, "volume"] or 0)),
                            long_oi=int(float(cl.loc[a, "openInterest"] or 0)),
                            short_oi=int(float(cl.loc[b, "openInterest"] or 0)))
    out = {"sym": sym, "px": round(px, 2), "exp": exp, "dte": d,
           "ivmove": implied_move(calls, puts, px)}
    if best:
        out.update(best)
    else:
        out["skip"] = "no qualifying spread"
    return out


if __name__ == "__main__":
    res = []
    for s in TICKERS:
        try:
            r = scan(s)
        except Exception as e:
            r = {"sym": s, "skip": f"err {type(e).__name__}"}
        res.append(r)
        print(json.dumps(r), flush=True)
    json.dump(res, open("/home/kofi/clawd/projects/weeklies-dec20.json", "w"), indent=1)
