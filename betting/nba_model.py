#!/usr/bin/env python3
"""
NBA betting model — points-based (efficiency proxy) ratings -> normal distributions.

Why not Poisson: basketball is high-scoring and roughly symmetric, so team
strength is modelled on POINTS, not goals. Each team gets:
  off = points scored per game / league average      (>1 = better than avg offense)
  def = points allowed per game / league average     (>1 = worse than avg defense)

Expected score for a game (multiplicative, Poisson-style, which implicitly
handles pace: fast vs fast inflates the total):
  exp_home = LG * off_home * def_away + HCA/2
  exp_away = LG * off_away * def_home - HCA/2

Then:
  margin ~ Normal(exp_home - exp_away, SD_MARGIN)
  total  ~ Normal(exp_home + exp_away, SD_TOTAL)

Seeded from current-season ESPN standings (seed_nba.py) and updated from
results each run, same decay+damping idea as model.py for soccer.
"""
import json, math, os

BASE = os.path.dirname(os.path.abspath(__file__))
SEED_PATH = os.path.join(BASE, "seed_nba.json")

HCA = 2.7               # home-court advantage in points (NBA ~2.5-3.0)
SD_MARGIN = 13.0        # std dev of NBA game margin (~12.5-13.5)
SD_TOTAL = 19.0         # std dev of NBA game total (~18-20)
SHRINK = 0.75           # pull seeded ratings toward 1.0 (20 games is noisy)
DECAY = 0.995           # slow regression toward league mean each game
ADJ_K = 0.06            # how hard a single result moves a rating
MIN_EXP = 60.0          # sanity floor on expected team score


def load_seed(path=SEED_PATH):
    with open(path) as f:
        return json.load(f)


def initial_ratings(seed):
    lg = seed["league"]["ppg"]
    rats = {}
    for team, r in seed["teams"].items():
        off = (r["ppg"] / lg) if lg else 1.0
        deff = (r["opp_ppg"] / lg) if lg else 1.0
        rats[team] = {
            "off": round(1 + SHRINK * (off - 1), 4),
            "def": round(1 + SHRINK * (deff - 1), 4),
        }
    _norm(rats)
    return rats


def league_avg(rats, seed=None):
    if seed and seed.get("league", {}).get("ppg"):
        return seed["league"]["ppg"]
    return 115.0


def expected_scores(home, away, rats, lg=115.0):
    """(expected home points, expected away points)."""
    eh = lg * rats[home]["off"] * rats[away]["def"] + HCA / 2.0
    ea = lg * rats[away]["off"] * rats[home]["def"] - HCA / 2.0
    return max(MIN_EXP, eh), max(MIN_EXP, ea)


def _cdf(x, mu, sd):
    return 0.5 * (1.0 + math.erf((x - mu) / (sd * math.sqrt(2.0))))


def spread_probs(exp_h, exp_a, home_line):
    """P(home covers) / P(away covers) for a home line (e.g. -3.5).

    home covers if margin + home_line > 0  ->  margin > -home_line.
    Half-point lines dominate the NBA; continuous normal ignores pushes, which
    is fine at half-points and a tiny bias at whole numbers.
    """
    mu = exp_h - exp_a
    p_home = 1.0 - _cdf(-home_line, mu, SD_MARGIN)
    return {"spread_home": p_home, "spread_away": 1.0 - p_home}


def total_probs(exp_h, exp_a, line):
    mu = exp_h + exp_a
    p_over = 1.0 - _cdf(line, mu, SD_TOTAL)
    return {"total_over": p_over, "total_under": 1.0 - p_over}


def moneyline_probs(exp_h, exp_a):
    mu = exp_h - exp_a
    p_home = 1.0 - _cdf(0.0, mu, SD_MARGIN)
    return {"h2h_home": p_home, "h2h_away": 1.0 - p_home}


def update_ratings(rats, home, away, hs, as_, lg=115.0):
    """Damped ratio update after a result (attack + defense, both teams)."""
    eh, ea = expected_scores(home, away, rats, lg)
    r_h, r_a = rats[home], rats[away]
    # offense: actual scored vs expected scored
    r_h["off"] = DECAY * r_h["off"] + (1 - DECAY) * r_h["off"] * ((hs / eh) ** ADJ_K)
    r_a["off"] = DECAY * r_a["off"] + (1 - DECAY) * r_a["off"] * ((as_ / ea) ** ADJ_K)
    # defense: actual allowed vs expected allowed
    r_h["def"] = DECAY * r_h["def"] + (1 - DECAY) * r_h["def"] * ((as_ / ea) ** ADJ_K)
    r_a["def"] = DECAY * r_a["def"] + (1 - DECAY) * r_a["def"] * ((hs / eh) ** ADJ_K)
    _norm(rats)
    return rats


def _norm(rats):
    n = len(rats)
    mo = sum(v["off"] for v in rats.values()) / n
    md = sum(v["def"] for v in rats.values()) / n
    for v in rats.values():
        v["off"] = round(v["off"] / mo, 4)
        v["def"] = round(v["def"] / md, 4)


if __name__ == "__main__":
    seed = load_seed()
    rats = initial_ratings(seed)
    lg = league_avg(rats, seed)
    print(f"league avg {lg:.1f} pts | HCA {HCA} | SD margin {SD_MARGIN} / total {SD_TOTAL}")
    for t, v in sorted(rats.items(), key=lambda kv: -(kv[1]["off"] - kv[1]["def"])):
        print(f"{t:26s} off {v['off']:.3f} def {v['def']:.3f} net {v['off']-v['def']:+.3f}")
    if "Los Angeles Lakers" in rats and "Boston Celtics" in rats:
        eh, ea = expected_scores("Los Angeles Lakers", "Boston Celtics", rats, lg)
        print(f"\nLAL vs BOS: {eh:.1f} - {ea:.1f} | margin {eh-ea:+.1f} | total {eh+ea:.1f}")
        print("spread -4.5:", {k: round(p, 3) for k, p in spread_probs(eh, ea, -4.5).items()})
        print("total 228.5:", {k: round(p, 3) for k, p in total_probs(eh, ea, 228.5).items()})
