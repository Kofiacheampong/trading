#!/usr/bin/env python3
"""earnings.py — next earnings dates for a list of tickers (Yahoo, crumb-auth).

Usage: earnings.py TICK1 TICK2 ... | earnings.py --file tickers.txt
Output: one line per ticker: TICKER YYYY-MM-DD (in N days) | unknown
Reuses trading_sim/options_data.py so auth matches the live scanners.
"""
import sys, datetime as dt

sys.path.insert(0, "/home/kofi/clawd/trading_sim")
import options_data as od  # noqa: E402

def main():
    args = sys.argv[1:]
    if args and args[0] == "--file":
        args = [l.strip().upper() for l in open(args[1]) if l.strip() and not l.startswith("#")]
    if not args:
        sys.exit("usage: earnings.py TICK1 TICK2 ... | --file tickers.txt")

    crumb = od.get_crumb()
    if not crumb:
        sys.exit("earnings: no Yahoo crumb (auth failed) — retry shortly")

    today = dt.date.today()
    for t in args:
        t = t.upper()
        try:
            d = od.next_earnings(t, crumb)
        except Exception:
            d = None
        if not d:
            print(f"{t:6s} unknown")
            continue
        delta = (d - today).days
        when = "today" if delta == 0 else (f"in {delta}d" if delta > 0 else f"{-delta}d ago")
        print(f"{t:6s} {d.isoformat()} ({when})")

if __name__ == "__main__":
    main()
