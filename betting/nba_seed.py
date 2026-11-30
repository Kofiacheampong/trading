#!/usr/bin/env python3
"""
Build seed_nba.json + ratings_nba.json from ESPN's public standings API.

Why ESPN: it is the only free, keyless source reachable from this host that
carries current-season points for/against per team (stats.nba.com 403s from
here). Standings are ~20 games into 2026-27 at seed time, which is enough to
rank teams, and the daily step updates ratings from actual results.

Usage:
  python3 nba_seed.py            # fetch, write seed + ratings
  python3 nba_seed.py --check    # only verify names vs the live odds feed
"""
import json, os, subprocess, sys, datetime

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import nba_model, nba_odds

ESPN = "https://site.api.espn.com/apis/v2/sports/basketball/nba/standings"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
SEED = os.path.join(BASE, "seed_nba.json")
RATS = os.path.join(BASE, "ratings_nba.json")

# ESPN display name -> canonical name used by the odds feed
ESPN_MAP = {
    "LA Clippers": "Los Angeles Clippers",
}


def fetch_standings():
    out = subprocess.run(["curl", "-s", "-m", "30", "-H", f"User-Agent: {UA}", ESPN],
                         capture_output=True, text=True)
    return json.loads(out.stdout)


def build(js):
    teams = {}
    for conf in js["children"]:
        for e in conf["standings"]["entries"]:
            st = {s["name"]: s.get("value") for s in e["stats"]}
            raw = e["team"]["displayName"]
            name = ESPN_MAP.get(raw, raw)
            ppg = st.get("avgPointsFor")
            opp = st.get("avgPointsAgainst")
            if not ppg or not opp:
                continue
            teams[name] = {
                "ppg": round(ppg, 2),
                "opp_ppg": round(opp, 2),
                "w": int(st.get("wins") or 0),
                "l": int(st.get("losses") or 0),
                "gp": int((st.get("wins") or 0) + (st.get("losses") or 0)),
                "conf": conf["abbreviation"],
            }
    lg = sum(t["ppg"] for t in teams.values()) / len(teams)
    return {
        "source": "ESPN standings API",
        "season": js["children"][0]["standings"].get("seasonDisplayName")
                  or js["children"][0]["standings"].get("season", {}).get("displayName"),
        "built": str(datetime.date.today()),
        "league": {"ppg": round(lg, 2), "teams": len(teams)},
        "teams": dict(sorted(teams.items())),
    }


def main():
    js = fetch_standings()
    seed = build(js)
    if len(seed["teams"]) < 30:
        print(f"WARN only {len(seed['teams'])} teams parsed — check ESPN payload")
    with open(SEED, "w") as f:
        json.dump(seed, f, indent=1)
    rats = nba_model.initial_ratings(seed)
    with open(RATS, "w") as f:
        json.dump(rats, f, indent=1)
    print(f"seed: {len(seed['teams'])} teams, league avg {seed['league']['ppg']} pts, "
          f"season {seed.get('season')}")

    # name cross-check against the live odds feed (1 API request)
    k = nba_odds.get_key()
    if k:
        fx = nba_odds.parse_events(nba_odds.fetch(k))
        unmatched = set()
        for f in fx:
            for t in (f["home"], f["away"]):
                if t not in rats:
                    unmatched.add(t)
        print(f"odds feed: {len(fx)} events; unmatched team names: "
              f"{sorted(unmatched) if unmatched else 'none'}")


if __name__ == "__main__":
    main()
