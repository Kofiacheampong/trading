#!/usr/bin/env python3
"""
NBA odds layer (The Odds API) — FanDuel moneyline + spread + total.

Same key/pattern as odds.py (soccer). NBA needs a different parser because
spreads and totals carry POINTS and both sides of a spread share one market.
"""
import json, os, subprocess

BASE = os.path.dirname(os.path.abspath(__file__))
SPORT = "basketball_nba"
REGIONS = "us"
BOOK = "fanduel"
MARKETS = "h2h,spreads,totals"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"

# Feed name drift -> canonical (odds feed + ESPN seed share most names)
NAME_MAP = {
    "LA Clippers": "Los Angeles Clippers",
    "Los Angeles Clippers": "Los Angeles Clippers",
    "NY Knicks": "New York Knicks",
    "New York Knicks": "New York Knicks",
    "GS Warriors": "Golden State Warriors",
    "Golden State Warriors": "Golden State Warriors",
    "NOP": "New Orleans Pelicans",
    "NO Pelicans": "New Orleans Pelicans",
    "New Orleans Pelicans": "New Orleans Pelicans",
    "OKC": "Oklahoma City Thunder",
    "Oklahoma City Thunder": "Oklahoma City Thunder",
    "Brooklyn": "Brooklyn Nets",
    "Brooklyn Nets": "Brooklyn Nets",
}


def get_key():
    k = os.environ.get("ODDS_API_KEY")
    if not k:
        env = os.path.join(BASE, ".env")
        if os.path.exists(env):
            for line in open(env):
                if line.startswith("ODDS_API_KEY="):
                    k = line.strip().split("=", 1)[1]
    return k or None


def norm(name):
    return NAME_MAP.get(name, name)


def _curl(url):
    out = subprocess.run(["curl", "-s", "-m", "25", "-H", f"User-Agent: {UA}", url],
                         capture_output=True, text=True)
    return out.stdout


LAST_ERROR = None


def _parse(payload):
    """The Odds API returns a dict (not a list) on errors such as exhausted
    quota. Surface that as LAST_ERROR instead of crashing the step."""
    global LAST_ERROR
    if isinstance(payload, dict):
        LAST_ERROR = (f"{payload.get('error_code', 'API_ERROR')} — "
                      f"{payload.get('message', 'unexpected response')}")
        return []
    return payload if isinstance(payload, list) else []


def fetch(api_key, sport=SPORT, markets=None):
    """Upcoming events. markets defaults to all three; pass a subset (e.g.
    'spreads,totals') to spend fewer credits on closing snapshots — The Odds
    API bills per market per region."""
    if not api_key:
        return []
    url = (f"https://api.the-odds-api.com/v4/sports/{sport}/odds/"
           f"?apiKey={api_key}&regions={REGIONS}&markets={markets or MARKETS}"
           f"&bookmakers={BOOK}&oddsFormat=decimal")
    try:
        return _parse(json.loads(_curl(url)))
    except Exception as e:
        global LAST_ERROR
        LAST_ERROR = f"FETCH_FAILED — {e}"
        return []


def fetch_scores(api_key, days=3, sport=SPORT):
    if not api_key:
        return []
    url = (f"https://api.the-odds-api.com/v4/sports/{sport}/scores/"
           f"?apiKey={api_key}&daysFrom={days}")
    try:
        return _parse(json.loads(_curl(url)))
    except Exception as e:
        global LAST_ERROR
        LAST_ERROR = f"FETCH_FAILED — {e}"
        return []


def parse_events(events):
    """-> [{id, commence, home, away,
           h2h:{home,away},
           spreads:{home:{point,price}, away:{point,price}},
           totals:{point, over, under}}]"""
    out = []
    for e in events:
        home, away = norm(e["home_team"]), norm(e["away_team"])
        rec = {"id": e["id"], "commence": e["commence_time"],
               "home": home, "away": away,
               "h2h": {}, "spreads": {}, "totals": {}}
        for bm in e.get("bookmakers", []):
            if bm.get("key") != BOOK:
                continue
            for m in bm.get("markets", []):
                if m["key"] == "h2h":
                    for o in m["outcomes"]:
                        nm = norm(o["name"])
                        if nm == home:
                            rec["h2h"]["home"] = o["price"]
                        elif nm == away:
                            rec["h2h"]["away"] = o["price"]
                elif m["key"] == "spreads":
                    for o in m["outcomes"]:
                        nm, pt = norm(o["name"]), o.get("point")
                        if nm == home:
                            rec["spreads"]["home"] = {"point": pt, "price": o["price"]}
                        elif nm == away:
                            rec["spreads"]["away"] = {"point": pt, "price": o["price"]}
                elif m["key"] == "totals":
                    pt = o.get("point")
                    if pt is None:
                        continue
                    rec["totals"].setdefault("point", pt)
                    if o["name"].lower().startswith("over"):
                        rec["totals"]["over"] = o["price"]
                    else:
                        rec["totals"]["under"] = o["price"]
        out.append(rec)
    return out


if __name__ == "__main__":
    k = get_key()
    if not k:
        print("NO_KEY — set ODDS_API_KEY in betting/.env")
    else:
        fx = parse_events(fetch(k))
        print(f"events: {len(fx)}")
        for f in fx[:6]:
            print(f"  {f['home']} vs {f['away']} | h2h {f['h2h']} "
                  f"| spread {f['spreads']} | total {f['totals']}")
