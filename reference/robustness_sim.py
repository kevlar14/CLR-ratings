#!/usr/bin/env python3
"""Robustness simulation: how much can one bad-faith voter distort Elo?

Replays the real Matchups history, then appends synthetic votes under
several attack scenarios and measures the distortion vs baseline.
"""
import json, random, statistics
from collections import defaultdict

SKILLS = ["Serving", "Passing", "Setting", "Hitting", "Blocking",
          "Digging", "Communication", "Chemistry"]
ALIASES = {"Vibes": "Chemistry"}
K, START = 32, 1000

def load(fn):
    with open(fn) as f:
        return json.load(f).get("values", [])

men = [r[0] for r in load("men_snapshot.json") if r]
women = [r[0] for r in load("women_snapshot.json") if r]
pools = {"Men": men, "Women": women}
pool_of = {p: pool for pool, ps in pools.items() for p in ps}

real = []
for row in load("matchups_snapshot.json"):
    row = row + [""] * (8 - len(row))
    real.append({"Timestamp": row[1], "Skill": ALIASES.get(row[3], row[3]),
                 "Player A": row[4], "Player B": row[5], "Winner": row[6]})
real.sort(key=lambda m: m["Timestamp"])

def compute(matchups):
    elo = {pool: {p: {s: START for s in SKILLS} for p in ps}
           for pool, ps in pools.items()}
    played = {pool: {p: {s: 0 for s in SKILLS} for p in ps}
              for pool, ps in pools.items()}
    for m in matchups:
        a, b, skill = m["Player A"], m["Player B"], m["Skill"]
        if skill not in SKILLS or a not in pool_of or b not in pool_of:
            continue
        if pool_of[a] != pool_of[b]:
            continue
        pool = pool_of[a]
        ea, eb = elo[pool][a][skill], elo[pool][b][skill]
        exp_a = 1.0 / (1.0 + 10 ** ((eb - ea) / 400.0))
        sa = 1.0 if m["Winner"] == "Player A" else 0.0 if m["Winner"] == "Player B" else 0.5
        elo[pool][a][skill] = ea + K * (sa - exp_a)
        elo[pool][b][skill] = eb + K * ((1 - sa) - (1 - exp_a))
        played[pool][a][skill] += 1
        played[pool][b][skill] += 1
    overall = {}
    for pool, ps in pools.items():
        for p in ps:
            vals = [elo[pool][p][s] for s in SKILLS if played[pool][p][s] > 0]
            overall[p] = sum(vals) / len(vals) if vals else START
    return elo, overall

def ranks(overall, pool):
    ordered = sorted(pools[pool], key=lambda p: -overall[p])
    return {p: i + 1 for i, p in enumerate(ordered)}

base_elo, base_overall = compute(real)
base_rank = {**ranks(base_overall, "Men"), **ranks(base_overall, "Women")}
print(f"Baseline: {len(real)} real matchups")
for p in ["Harrison", "Jeremy", "Neil"]:
    print(f"  {p}: Overall {base_overall[p]:.0f}, Men rank #{base_rank[p]}")

def weakest(pool, skill, exclude=None):
    cands = [p for p in pools[pool] if p != exclude]
    return min(cands, key=lambda p: base_elo[pool][p][skill])

def report(label, matchups, target):
    _, overall = compute(matchups)
    rk = {**ranks(overall, "Men"), **ranks(overall, "Women")}
    collateral = max((abs(overall[p] - base_overall[p]), p)
                     for p in overall if p != target)
    print(f"{label}: {target} Overall {base_overall[target]:.0f} -> "
          f"{overall[target]:.0f} ({overall[target]-base_overall[target]:+.0f}), "
          f"rank #{base_rank[target]} -> #{rk[target]}; "
          f"biggest collateral {collateral[1]} {collateral[0]:.0f} pts")
    return overall

# A/B: form-direct boost of Jeremy vs weakest-in-skill
for n in (40, 160):
    atk = []
    for i in range(n):
        skill = SKILLS[i % 8]
        atk.append({"Timestamp": "9999", "Skill": skill, "Player A": "Jeremy",
                    "Player B": weakest("Men", skill, "Jeremy"),
                    "Winner": "Player A"})
    report(f"A{n}: boost Jeremy, {n} fake wins vs weakest", real + atk, "Jeremy")

# C: tank Harrison
atk = []
for i in range(40):
    skill = SKILLS[i % 8]
    atk.append({"Timestamp": "9999", "Skill": skill, "Player A": "Harrison",
                "Player B": weakest("Men", skill, "Harrison"),
                "Winner": "Player B"})
report("C40: tank Harrison, 40 fake losses vs weakest", real + atk, "Harrison")

# D: 36 honest voters x30 picks, with/without one bad actor
def honest_picks(rng, n):
    picks = []
    for _ in range(n):
        pool = rng.choice(["Men", "Women"])
        a, b = rng.sample(pools[pool], 2)
        skill = rng.choice(SKILLS)
        ea, eb = base_elo[pool][a][skill], base_elo[pool][b][skill]
        p_a = 1.0 / (1.0 + 10 ** ((eb - ea) / 400.0))
        r = rng.random()
        winner = "About equal" if r < 0.05 else "Player A" if r < 0.05 + 0.95 * p_a else "Player B"
        picks.append({"Timestamp": "9999", "Skill": skill, "Player A": a,
                      "Player B": b, "Winner": winner})
    return picks

for atk_n in (40, 150):
    deltas, rank_deltas, collaterals = [], [], []
    for seed in range(20):
        rng = random.Random(seed)
        honest = honest_picks(rng, 36 * 30)
        atk = []
        for i in range(atk_n):
            skill = SKILLS[i % 8]
            atk.append({"Timestamp": "9999", "Skill": skill, "Player A": "Jeremy",
                        "Player B": weakest("Men", skill, "Jeremy"),
                        "Winner": "Player A"})
        _, honest_overall = compute(real + honest)
        _, attacked_overall = compute(real + honest + atk)
        deltas.append(attacked_overall["Jeremy"] - honest_overall["Jeremy"])
        hr = ranks(honest_overall, "Men")["Jeremy"]
        ar = ranks(attacked_overall, "Men")["Jeremy"]
        rank_deltas.append(hr - ar)
        collaterals.append(max(abs(attacked_overall[p] - honest_overall[p])
                               for p in attacked_overall if p != "Jeremy"))
    print(f"D{atk_n}: 36 honest voters (1080 picks) + 1 bad actor ({atk_n} fake "
          f"boosts): Jeremy {statistics.mean(deltas):+.0f} pts avg, "
          f"rank +{statistics.mean(rank_deltas):.1f} avg, "
          f"max collateral {statistics.mean(collaterals):.0f} pts avg")

# E: dealer-constrained: bad actor dealt random pairs, always votes
# against Jeremy when he appears; 300 picks of effort
rng = random.Random(7)
atk, jeremy_seen = [], 0
for _ in range(300):
    pool = rng.choice(["Men", "Women"])
    a, b = rng.sample(pools[pool], 2)
    skill = rng.choice(SKILLS)
    if "Jeremy" in (a, b):
        jeremy_seen += 1
        winner = "Player B" if a == "Jeremy" else "Player A"
    else:
        winner = rng.choice(["Player A", "Player B"])
    atk.append({"Timestamp": "9999", "Skill": skill, "Player A": a,
                "Player B": b, "Winner": winner})
print(f"(dealer attack: Jeremy appeared in {jeremy_seen} of 300 dealt pairs)")
report("E300: dealer-only anti-Jeremy, 300 picks", real + atk, "Jeremy")
