#!/usr/bin/env python3
"""
NBA betting agent — daily step (lane #3, basketball).

Same architecture as the soccer lanes, different model:
  scores -> settle book_nba.json + update off/def ratings
        -> value scan vs FanDuel (moneyline, spread, total)
        -> quarter-Kelly 0.5-2u, CLV tracked on entry odds AND line
        -> gate: >=200 settled + avg CLV >=2% + ROI >=5% before real money

Guards carried over from the CL rebuild (2026-10-12): shrink model probs
toward the vig-free market (MARKET_BLEND) and reject implausible edges
(MAX_EDGE) — a crude points model on NBA spreads produces fake 15% edges.

Modes:
  python3 nba_step.py            daily step (settle + scan)
  python3 nba_step.py --closing  refresh closing odds/lines only (no new bets)
  python3 nba_step.py --report   book summary
"""
import json, os, sys, datetime

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import nba_model, nba_odds, nba_book
import book as bookmod

BOOK_PATH = os.path.join(BASE, "book_nba.json")
RATS_PATH = os.path.join(BASE, "ratings_nba.json")
SEED_PATH = os.path.join(BASE, "seed_nba.json")

HORIZON_HOURS = 48          # don't bet games more than 2 days out
MARKET_BLEND = 0.45         # weight on the model (rest = vig-free market)
MAX_EDGE = 0.08             # edges above this are model error, not value
MIN_EDGE = 0.04
MAX_NEW_BETS = 5            # per run, ranked by edge
MARKET_WEIGHT = {"spread": 1.0, "total": 1.0, "h2h": 0.8}  # ranking tie-break


def load_ratings(seed):
    if os.path.exists(RATS_PATH):
        with open(RATS_PATH) as f:
            return json.load(f)
    rats = nba_model.initial_ratings(seed)
    with open(RATS_PATH, "w") as f:
        json.dump(rats, f, indent=1)
    return rats


def save_ratings(rats):
    tmp = RATS_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(rats, f, indent=1)
    os.replace(tmp, RATS_PATH)


def _iso(dtstr):
    return datetime.datetime.fromisoformat(dtstr.replace("Z", "+00:00"))


def _open(bk, event_id, market):
    return any(b.get("event_id") == event_id and b["market"] == market
               and b.get("result") is None for b in bk["bets"])


def _add_bet(bk, f, market, price, line, p_model, edge):
    stake = bookmod.stake_for(p_model, price, bk["bankroll"])
    bk["bets"].append({
        "event_id": f["id"], "home": f["home"], "away": f["away"],
        "commence": f["commence"], "market": market, "line": line,
        "odds": price, "model_prob": p_model, "edge": edge, "stake": stake,
        "entered": str(datetime.date.today()), "entered_ts":
            datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "closing_odds": None, "closing_line": None, "closing_ts": None,
        "closing_hours_to_tip": None, "result": None, "pnl": None, "clv": None,
    })
    return stake


def settle_scores(bk, rats, scores, lg, events):
    for sc in scores:
        if not sc.get("completed"):
            continue
        home, away = nba_odds.norm(sc["home_team"]), nba_odds.norm(sc["away_team"])
        sm = {nba_odds.norm(s["name"]): s["score"] for s in sc.get("scores", [])}
        hs, as_ = sm.get(home), sm.get(away)
        if hs is None or as_ is None:
            stuck = [b for b in bk["bets"] if b.get("result") is None and
                     (b.get("event_id") == sc.get("id") or
                      (b["home"] == home and b["away"] == away))]
            if stuck:
                events.append(f"WARN completed game {home} vs {away} has no readable score "
                              f"(payload names: {list(sm)}; {len(stuck)} open bet(s)) "
                              f"— NOT settled, needs a look.")
            continue
        hs, as_ = int(hs), int(as_)
        for b in bk["bets"]:
            if b.get("result") is not None:
                continue
            if not (b.get("event_id") == sc.get("id") or
                    (b["home"] == home and b["away"] == away)):
                continue
            pnl = nba_book.settle(b, hs, as_)
            b["clv"] = nba_book.clv_pct(b["odds"], b.get("closing_odds"))
            bk["bankroll"] = round(bk["bankroll"] + pnl, 2)
            ln = f" ({b['line']:+g})" if b.get("line") is not None else ""
            events.append(f"SETTLE {home} {hs}-{as_} {away} [{b['market']}{ln}] "
                          f"{b['result']} {pnl:+.1f}u")
        # rating updates run ONCE per game: the scores feed looks back 3 days,
        # so without this a single result would be counted on 3 daily runs.
        seen = bk.setdefault("seen_games", [])
        gid = sc.get("id") or f"{home}|{away}|{sc.get('commence_time')}"
        if gid not in seen:
            if home in rats and away in rats:
                nba_model.update_ratings(rats, home, away, hs, as_, lg)
            seen.append(gid)
            bk["seen_games"] = seen[-600:]


def flag_unresolved(bk, events):
    now = datetime.datetime.now(datetime.timezone.utc)
    for b in bk["bets"]:
        if b.get("result") is not None:
            continue
        try:
            tip = _iso(b["commence"])
        except Exception:
            continue
        if tip >= now:
            continue
        age_h = (now - tip).total_seconds() / 3600
        if age_h > 6:
            events.append(f"UNRESOLVED {b['away']} @ {b['home']} [{b['market']}] — "
                          f"tipped {b['commence']}, no result after {age_h:.0f}h. "
                          f"VERIFY vs ESPN/NBA before any void.")


def void_stale(bk, events, horizon_days=3):
    now = datetime.datetime.now(datetime.timezone.utc)
    for b in bk["bets"]:
        if b.get("result") is not None:
            continue
        try:
            tip = _iso(b["commence"])
        except Exception:
            continue
        if (now - tip).days > horizon_days:
            b["result"] = "void"
            b["pnl"] = 0.0
            b["settled"] = str(datetime.date.today())
            b["note"] = "no result within %dd — voided UNVERIFIED" % horizon_days
            events.append(f"⚠️ VOID {b['away']} @ {b['home']} [{b['market']}] "
                          f"(no result, stake refunded) — UNVERIFIED")


def line_for(f, market):
    if market == "spread_home":
        return f["spreads"].get("home", {}).get("point")
    if market == "spread_away":
        return f["spreads"].get("away", {}).get("point")
    if market in ("total_over", "total_under"):
        return f["totals"].get("point")
    return None


def price_for(f, market):
    if market == "spread_home":
        return f["spreads"].get("home", {}).get("price")
    if market == "spread_away":
        return f["spreads"].get("away", {}).get("price")
    if market == "total_over":
        return f["totals"].get("over")
    if market == "total_under":
        return f["totals"].get("under")
    if market == "h2h_home":
        return f["h2h"].get("home")
    if market == "h2h_away":
        return f["h2h"].get("away")
    return None


def update_closing(bk, fixtures, allow_same_run=False):
    """Snapshot the latest pre-tip odds/line for every open bet.

    allow_same_run=False (main step): bets placed TODAY are skipped — the price
    we just bet at is not a closing line. Seeding closing_odds from the entry
    snapshot is the exact bug that made CLV read a fake 0.0 in the soccer lanes
    (2026-10-12 audit). allow_same_run=True (--closing cron) lets an evening
    snapshot mark a bet placed that morning, because that IS closer to tip.
    """
    now = datetime.datetime.now(datetime.timezone.utc)
    stamp = now.isoformat(timespec="seconds")
    today = str(datetime.date.today())
    by_id = {f["id"]: f for f in fixtures}
    updated = 0
    for b in bk["bets"]:
        if b.get("result") is not None or b["event_id"] not in by_id:
            continue
        if not allow_same_run and b.get("entered") == today:
            continue
        f = by_id[b["event_id"]]
        try:
            tip = _iso(f["commence"])
        except Exception:
            continue
        if tip <= now:
            continue  # already started — not a closing line
        price = price_for(f, b["market"])
        line = line_for(f, b["market"])
        if price is None:
            continue
        b["closing_odds"] = price
        if line is not None:
            b["closing_line"] = line
        b["closing_ts"] = stamp
        b["closing_hours_to_tip"] = round((tip - now).total_seconds() / 3600, 2)
        updated += 1
    return updated


def scan(bk, rats, fixtures, lg, events):
    now = datetime.datetime.now(datetime.timezone.utc)
    cands = []
    for f in fixtures:
        if f["home"] not in rats or f["away"] not in rats:
            continue
        try:
            tip = _iso(f["commence"])
        except Exception:
            continue
        if tip <= now + datetime.timedelta(minutes=20):
            continue
        if tip > now + datetime.timedelta(hours=HORIZON_HOURS):
            continue
        eh, ea = nba_model.expected_scores(f["home"], f["away"], rats, lg)

        groups = []
        # spreads
        sh, sa = f["spreads"].get("home"), f["spreads"].get("away")
        if sh and sa and sh.get("point") is not None and sa.get("point") is not None:
            probs = nba_model.spread_probs(eh, ea, sh["point"])
            books = {"spread_home": sh["price"], "spread_away": sa["price"]}
            groups.append(("spread", probs, books))
        # totals
        t = f["totals"]
        if t.get("point") is not None and t.get("over") and t.get("under"):
            probs = nba_model.total_probs(eh, ea, t["point"])
            groups.append(("total", probs, {"total_over": t["over"], "total_under": t["under"]}))
        # moneyline
        if f["h2h"].get("home") and f["h2h"].get("away"):
            groups.append(("h2h", nba_model.moneyline_probs(eh, ea),
                           {"h2h_home": f["h2h"]["home"], "h2h_away": f["h2h"]["away"]}))

        for kind, probs, books in groups:
            blended = bookmod.blend_with_market(probs, books, MARKET_BLEND)
            for side, price, pmod, edge in bookmod.find_value(
                    blended, books, min_edge=MIN_EDGE, max_edge=MAX_EDGE):
                if _open(bk, f["id"], side):
                    continue
                cands.append({"f": f, "market": side, "price": price,
                              "line": line_for(f, side), "p": pmod, "edge": edge,
                              "tip": tip})

    cands.sort(key=lambda c: -c["edge"])
    placed = []
    for c in cands[:MAX_NEW_BETS]:
        f = c["f"]
        stake = _add_bet(bk, f, c["market"], c["price"], c["line"], c["p"], c["edge"])
        ln = f" ({c['line']:+g})" if c["line"] is not None else ""
        placed.append(f"BET {f['away']} @ {f['home']} [{c['market']}{ln}] @ {c['price']:.2f} "
                      f"(model {c['p']:.3f}, edge {c['edge']*100:.1f}%) stake {stake}u")
    events.extend(placed)
    if len(cands) > MAX_NEW_BETS and placed:
        events.append(f"NOTE {len(cands)-MAX_NEW_BETS} more qualifying edges skipped "
                      f"(cap {MAX_NEW_BETS}/run)")
    return len(placed)


def main(mode="step"):
    api_key = nba_odds.get_key()
    seed = nba_model.load_seed(SEED_PATH)
    lg = nba_model.league_avg(None, seed)
    rats = load_ratings(seed)
    bk = nba_book.load(BOOK_PATH)
    events = []

    fixtures = []
    if api_key:
        fixtures = nba_odds.parse_events(nba_odds.fetch(api_key))
        if nba_odds.LAST_ERROR:
            events.append(f"WARN odds feed unavailable: {nba_odds.LAST_ERROR}")

    if not api_key:
        # model-only preview so the lane is useful without a key
        print("MODEL_ONLY — add ODDS_API_KEY to betting/.env")
        for f in fixtures:
            if f["home"] in rats and f["away"] in rats:
                eh, ea = nba_model.expected_scores(f["home"], f["away"], rats, lg)
                print(f"  {f['away']} @ {f['home']}: {ea:.1f}-{eh:.1f} "
                      f"(total {eh+ea:.1f})")
        print("DONE")
        return

    if mode == "closing":
        # Only request the markets we actually hold open bets in — The Odds API
        # bills per market, and most nights we only need spreads and totals.
        open_mkts = set()
        for b in bk["bets"]:
            if b.get("result") is not None:
                continue
            if b["market"].startswith("spread"):
                open_mkts.add("spreads")
            elif b["market"].startswith("total"):
                open_mkts.add("totals")
            elif b["market"].startswith("h2h"):
                open_mkts.add("h2h")
        if not open_mkts:
            print("CLOSING no open bets")
            print("DONE")
            return
        fixtures = nba_odds.parse_events(
            nba_odds.fetch(api_key, markets=",".join(sorted(open_mkts))))
        n = update_closing(bk, fixtures, allow_same_run=True)
        nba_book.save(bk, BOOK_PATH)
        if n:
            print(f"CLOSING updated {n} open bet(s)")
        else:
            print("CLOSING no open bets matched")
        print("DONE")
        return

    # --- settle + ratings ---
    scores = nba_odds.fetch_scores(api_key)
    if nba_odds.LAST_ERROR:
        msg = f"WARN scores feed unavailable: {nba_odds.LAST_ERROR}"
        if msg not in events:
            events.append(msg)
    if scores:
        settle_scores(bk, rats, scores, lg, events)
        flag_unresolved(bk, events)
        void_stale(bk, events)
    save_ratings(rats)

    # --- value scan ---
    n_new = scan(bk, rats, fixtures, lg, events)
    # refresh closing marks on older open bets from this same snapshot
    update_closing(bk, fixtures)

    nba_book.save(bk, BOOK_PATH)

    for ev in events:
        print("EVENT", ev)
    if not events:
        print("NO_EVENTS")
    print("DONE")


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg == "--report":
        print(nba_book.report(nba_book.load(BOOK_PATH)))
    elif arg == "--closing":
        main("closing")
    else:
        main("step")
