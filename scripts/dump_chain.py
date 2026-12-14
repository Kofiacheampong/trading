import sys, datetime as dt
sys.path.insert(0,"/home/kofi/clawd/trading_sim")
import options_data as od
t=sys.argv[1].upper(); want=sys.argv[2]
crumb=od.get_crumb()
exps=od.expirations(t,crumb)
ts=None
for e in exps:
    v=e[0] if isinstance(e,(list,tuple)) else e
    if dt.datetime.fromtimestamp(int(v),dt.timezone.utc).strftime("%Y-%m-%d")==want: ts=int(v)
if ts is None: sys.exit("not listed")
_,c,_=od.fetch_history(t,rng="1d"); spot=c[-1]
print(f"== {t} spot {spot:.2f} exp {want}")
print(f"{'K':>7} {'bid':>6} {'ask':>6} {'mid':>6} {'iv%':>5} {'OI':>7} {'vol':>6}")
for o in od.fetch_best_chain(t,ts,crumb):
    K=o["strike"]
    if K is None or not (spot*0.88<=K<=spot*1.20): continue
    print(f"{K:>7} {o['bid']:>6.2f} {o['ask']:>6.2f} {o['mid']:>6.2f} {(o['iv'] or 0)*100:>5.0f} {o['oi']:>7} {o['volume']:>6}")
