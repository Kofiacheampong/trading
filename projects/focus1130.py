import warnings, datetime as dt, json, yfinance as yf
warnings.filterwarnings("ignore")
TODAY = dt.date(2026, 11, 29)

NAMES = ["PATH","ASAN","S","AI","AEO","BOX","GTLB","NCNO","CXM","PHR","SWBI","NIO",
         "NNE","M","VSXY","ZUMZ","CRNC","OOMA","PD","RBRK","SIG","CBRL","FIVE","HL","MP"]

for s in NAMES:
    try:
        t = yf.Ticker(s)
        fi = t.fast_info
        px = float(fi.get("lastPrice"))
        ed = None
        try:
            cal = t.calendar or {}
            ed = cal.get("Earnings Date")
        except Exception:
            pass
        try:
            av = float(fi.get("threeMonthAverageVolume") or 0)
        except Exception:
            av = 0
        print(f"\n=== {s}  ${px:.2f}  avgvol {av/1e6:.1f}M  earnings {ed}")
        exps = [e for e in t.options if 1 <= (dt.datetime.strptime(e, "%Y-%m-%d").date() - TODAY).days <= 32]
        exps.sort(key=lambda e: dt.datetime.strptime(e, "%Y-%m-%d").date())
        for exp in exps[:2]:
            ch = t.option_chain(exp)
            c = ch.calls.dropna(subset=["strike"]).sort_values("strike")
            print(f"  -- exp {exp}")
            for _, r in c.iterrows():
                k = r["strike"]
                if not (px * 0.95 <= k <= px * 1.18):
                    continue
                mid = (r["bid"] + r["ask"]) / 2 if r["ask"] > 0 else 0
                w = (r["ask"] - r["bid"]) / mid * 100 if mid > 0 else 999
                print(f"     {k:>7.1f}  bid {r['bid']:>5.2f} ask {r['ask']:>5.2f} mid {mid:>5.2f}"
                      f"  w{w:>5.1f}%  vol {r['volume']:>6.0f} OI {r['openInterest']:>7.0f}  IV {r['impliedVolatility']*100:>5.1f}%")
    except Exception as e:
        print(f"\n=== {s} FAIL {type(e).__name__}")
