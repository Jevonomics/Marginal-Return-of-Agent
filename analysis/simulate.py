"""Phase 1: does the analysis reach the right verdict on fake teams with a known slope?

python -m analysis.simulate            table for the plan's grid
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from .stats import NS, PRIMARY, stretch, verdict

RUNS = dict(zip(NS, (60, 40, 30, 20, 14, 10)))
# Noise = (spread between projects/runs that hits a whole team, spread between agents that averages out), log scale.
# PLAN.md does not say what "low", "medium" and "high" meant. These are fitted to its table.
# They amount to a run-to-run spread of roughly 30%, 45% and 60%, even for teams of 32.
NOISE = {"low": (0.27, 0.15), "medium": (0.41, 0.20), "high": (0.58, 0.25)}
PLAN = {0.7: (100, 100, 100), 0.85: (100, 96, 82), 1.0: (96, 46, 2), 1.15: (100, 96, 66)}


def draw(rng, n, runs, gamma, noise, share=0.4, m=64):
    """Outputs of `runs` teams. Mean share * m * n**gamma before the ceiling at the project size m * n."""
    sp, sa = noise
    team = np.exp(rng.normal(-sp**2 / 2, sp, runs))
    agents = np.exp(rng.normal(-sa**2 / 2, sa, (runs, n)))
    y = (share * m * n ** (gamma - 1) * team[:, None] * agents)
    if n == 1:
        y = np.minimum(y, m)                 # a lucky solo run hits the ceiling
    total = np.minimum(y.sum(1), m * n)      # a team can use up slack left by weak members, but not exceed the project
    return np.round(total)


def one(args):
    gamma, noise, share, runs, sims, seed, level, B = args
    rng = np.random.default_rng(seed)
    ns = np.array(list(runs))
    x = np.log(ns) - np.log(ns).mean()
    w = x / (x @ x)
    res = []
    for _ in range(sims):
        lm = np.empty((B, len(ns)))
        est, groups = 0, []
        for j, (n, r) in enumerate(runs.items()):
            y = draw(rng, n, r, gamma, noise, share)
            y = np.maximum(y, 1e-9)
            groups.append(y)
            est += np.log(y.mean()) * w[j]
            y = y.mean() + (y - y.mean()) * np.sqrt(r / (r - 1))
            lm[:, j] = np.log(np.maximum(y[rng.integers(0, r, (B, r))].mean(1), 1e-9))
        lo, hi = np.quantile(lm @ w, [(1 - level) / 2, (1 + level) / 2])
        k = stretch(groups, w, level)
        lo, hi = est + (lo - est) * k, est + (hi - est) * k
        res.append((verdict(lo, hi), est, lo, hi))
    return res


def chance(gamma, noise, share=0.4, runs=None, sims=2000, seed=1, level=PRIMARY, B=1000, ex=None):
    runs = runs or RUNS
    k = 8
    jobs = [(gamma, noise, share, runs, sims // k, [seed, i], level, B) for i in range(k)]
    out = [r for part in (ex.map if ex else map)(one, jobs) for r in part]
    v = [o[0] for o in out]
    d = {name: v.count(name) / len(v) for name in ("approximately constant", "increasing", "decreasing", "inconclusive")}
    d["mean_slope"] = float(np.mean([o[1] for o in out]))
    d["sd_slope"] = float(np.std([o[1] for o in out]))
    return d


def right(gamma):
    return "approximately constant" if gamma == 1 else "increasing" if gamma > 1 else "decreasing"


def wrong_claim(gamma, d):
    """Chance of claiming a direction that is false."""
    return (d["increasing"] if gamma <= 1 else 0) + (d["decreasing"] if gamma >= 1 else 0)


def main():
    out = {"noise": NOISE, "grid": RUNS, "table": [], "ceiling": [], "agent_noise": []}
    with ProcessPoolExecutor(6) as ex:
        print("slope  noise    right verdict (plan)   false direction   mean slope")
        for g in PLAN:
            for i, (name, nz) in enumerate(NOISE.items()):
                d = chance(g, nz, ex=ex)
                row = {"slope": g, "noise": name, "right": d[right(g)], "plan": PLAN[g][i] / 100, "false": wrong_claim(g, d), **d}
                out["table"].append(row)
                print(f"{g:4}   {name:7}  {row['right']:6.1%} ({PLAN[g][i]}%)  {row['false']:14.1%}  {d['mean_slope']:12.3f}")
        print("\nTrue slope 1, by share a solo agent completes: chance of a false direction, mean slope")
        for share in (0.4, 0.5, 0.6, 0.7):
            for name, nz in NOISE.items():
                d = chance(1.0, nz, share=share, ex=ex)
                out["ceiling"].append({"share": share, "noise": name, "false": wrong_claim(1.0, d), **d})
                print(f"{share:4}  {name:7} {wrong_claim(1.0, d):6.1%}  {d['mean_slope']:.3f}")
        print("\nTrue slope 1, noise mostly between single agents (hits N = 1 hardest)")
        for share in (0.4, 0.5, 0.6):
            for nz in ((0.15, 0.4), (0.15, 0.6), (0.15, 0.8)):
                d = chance(1.0, nz, share=share, ex=ex)
                out["agent_noise"].append({"share": share, "team_noise": nz[0], "single_noise": nz[1], "false": wrong_claim(1.0, d), **d})
                print(f"{share:4}  {nz}  false {wrong_claim(1.0, d):6.1%}  constant {d['approximately constant']:.1%}  mean slope {d['mean_slope']:.3f}")
    Path(__file__).parent.parent.joinpath("results", "phase1_simulation.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    sys.exit(main())
