import warnings, datetime as dt, json, yfinance as yf
warnings.filterwarnings("ignore")
TODAY = dt.date(2026, 11, 29)

er = json.load(open("/tmp/er_all.json"))
CAT = {}
for sym, tm, nm in er:
    when = "BMO" if "pre" in tm else ("AMC" if "after" in tm else "TBD")
    CAT[sym] = when

CUR = {"SOFI":"mom","HIMS":"mom","RIVN":"mom","LCID":"mom","NIO":"mom","MARA":"mom",
"RIOT":"mom","CLSK":"mom","SNAP":"mom","SOUN":"mom","ACHR":"mom","JOBY":"mom",
"SMR":"mom","NNE":"mom","PLUG":"mom","RUN":"mom","GRAB":"mom","CHWY":"mom",
"TEVA":"mom","VALE":"mom","HL":"mom","EXK":"mom","AG":"mom","UUUU":"mom",
"REMX":"etf","LIT":"etf","URA":"etf","GDX":"etf","KWEB":"etf","FXI":"etf",
"SOXS":"etf","TNA":"etf","BITO":"etf","AI":"mom","BBAI":"mom","IONQ":"mom",
"MP":"rareearth","USAR":"rareearth","WOLF":"mom","CRCL":"crypto","IREN":"crypto",
"NBIS":"mom","INTC":"mom","PATH":"mom","ASAN":"mom","BOX":"mom","GTLB":"mom"}

UNIV = {**{k: v for k, v in CAT.items()}, **CUR}
rows, skipped = [], []

for s, cat in UNIV.items():
    try:
        t = yf.Ticker(s)
        fi = t.fast_info
        px = float(fi.get("lastPrice"))
        if not (2.5 <= px <= 50):
            skipped.append((s, "px", round(px, 2))); continue
        prev = float(fi.get("previousClose") or px)
        exps = [e for e in t.options
                if 2 <= (dt.datetime.strptime(e, "%Y-%m-%d").date() - TODAY).days <= 40]
        if not exps:
            skipped.append((s, "noexp", round(px, 2))); continue
        exps.sort(key=lambda e: dt.datetime.strptime(e, "%Y-%m-%d").date())
        best = None
        for exp in exps[:3]:
            c = t.option_chain(exp).calls
            if c is None or c.empty: continue
            c = c.dropna(subset=["strike"]).assign(oi=lambda d: d.openInterest.fillna(0))
            c = c.sort_values("oi", ascending=False).drop_duplicates("strike").sort_values("strike")
            for i in range(len(c)):
                a = c.iloc[i]
                if not (px * 0.97 <= a.strike <= px * 1.07): continue
                if a.ask <= 0 or a.oi < 120: continue
                for j in range(i + 1, len(c)):
                    b = c.iloc[j]
                    w = b.strike - a.strike
                    if w <= 0 or w > 5.01: continue
                    if b.strike > px * 1.32: continue
                    if b.bid <= 0 or b.oi < 120: continue
                    deb = a.ask - b.bid
                    if deb <= 0: continue
                    cost = deb * 100
                    if not (45 <= cost <= 160): continue
                    maxp = (w - deb) * 100
                    if maxp <= 0: continue
                    mid = ((a.bid + a.ask) / 2 - (b.bid + b.ask) / 2) * 100
                    be = a.strike + deb
                    mv = (be - px) / px * 100
                    sp = max((a.ask - a.bid) / a.ask, (b.ask - b.bid) / b.ask)
                    rr = maxp / cost
                    score = rr * 100 - mv * 4 - sp * 60
                    if best is None or score > best["score"]:
                        best = dict(score=round(score, 1), exp=exp, k1=float(a.strike),
                                    k2=float(b.strike), cost=round(cost, 0), mid=round(mid, 0),
                                    maxp=round(maxp, 0), rr=round(rr, 2), be=round(be, 2),
                                    mv=round(mv, 1), oi1=int(a.oi), oi2=int(b.oi),
                                    sp=round(sp * 100, 1))
        if best:
            best.update(sym=s, px=round(px, 2), chg=round(100 * (px - prev) / prev, 1), cat=cat)
            rows.append(best)
    except Exception:
        pass

rows.sort(key=lambda r: -r["score"])
json.dump(rows, open("/tmp/wk1130.json", "w"), indent=1)
print(f"{len(rows)} candidates with qualifying spreads\n")
for r in rows[:28]:
    print(f"{r['sym']:6} ${r['px']:>6.2f} {r['chg']:>+6.1f}%  {r['exp']} {r['k1']:g}/{r['k2']:g}C"
          f"  cost ${r['cost']:>4.0f} max ${r['maxp']:>4.0f} ({r['rr']:>4.1f}x)"
          f"  B/E {r['be']:>6.2f} ({r['mv']:>+5.1f}%)  OI {r['oi1']}/{r['oi2']} spr {r['sp']}%  [{r['cat']}]")
