"""The frozen analysis of the four team types (loose work). Every number in the post comes from this script.

python -m analysis.dice      writes results/dice.json and prints a summary (main data only)

Team types: E as they are, ET told they are copies, ED dice, EK king. Solo agents are E with N = 1.
"""
import json
from pathlib import Path

from .alarms import alarm2
from .stats import OTHER, by_n, load_runs, losses, ratio, slope_interval

ROOT = Path(__file__).parent.parent
ARMS = {"E": "as they are", "ET": "told", "ED": "dice", "EK": "king"}
PLANNED = {("E", 1): 10, ("E", 8): 5, ("E", 32): 6, ("ET", 8): 5, ("ET", 32): 4, ("ED", 8): 5, ("ED", 32): 10, ("EK", 8): 5, ("EK", 32): 10}
USEFUL, SIMILAR = 1.15, 1.15      # smallest gain worth a story; largest lead of the king that still counts as "no better"


def dice_verdict(est, lo, hi):
    if lo > 1:
        return "dice help" if est >= USEFUL else "dice help, but too little to matter"
    return "dice hurt" if hi < 1 else "not shown"


def king_verdict(est, lo, hi):
    """King over dice."""
    if lo > 1:
        return "the king does better"
    if hi < 1:
        return "dice do better"
    return "the king is not meaningfully better" if hi < SIMILAR else "cannot tell"


def analyse(runs):
    runs = [r for r in runs if r["block"] in ARMS and r["level"] == "loose"]
    g = {b: {n: y for n, y in by_n(runs, block=b).items() if len(y) >= 3} for b in ARMS}
    out = {"runs": len(runs), "incomplete cells": {f"{ARMS[b]} N={n}": f"{sum(r['block'] == b and r['team_N'] == n for r in runs)} of {k}"
                                                  for (b, n), k in PLANNED.items() if sum(r["block"] == b and r["team_N"] == n for r in runs) < k}}
    out["unstable scores"] = alarm2(runs)

    def compare(a, b, n, rule=None):
        if n not in g[a] or n not in g[b]:
            return None
        est, lo, hi = ratio(g[a][n], g[b][n], OTHER)
        return {"ratio": est, "lo": lo, "hi": hi, **({"verdict": rule(est, lo, hi)} if rule else {})}
    out["primary: dice / as they are, N=32"] = compare("ED", "E", 32, dice_verdict)
    out["key secondary: king / dice, N=32"] = compare("EK", "ED", 32, king_verdict)
    out["other comparisons"] = {f"{ARMS[a]} / {ARMS[b]}, N={n}": compare(a, b, n)
                                for a, b, n in [("EK", "E", 32), ("ET", "E", 32), ("ED", "E", 8), ("EK", "ED", 8), ("EK", "E", 8), ("ET", "E", 8)]}

    solo = g["E"].get(1)
    out["cells"], out["share of constant returns"], out["slopes"] = {}, {}, {}
    for b in ARMS:
        for n, y in g[b].items():
            mine = [r for r in runs if r["block"] == b and r["team_N"] == n]
            mean = lambda f: sum(map(f, mine)) / len(mine)
            out["cells"][f"{ARMS[b]} N={n}"] = {
                "runs": len(y), "mean": float(y.mean()), "sd": float(y.std(ddof=1)), "per agent": float(y.mean() / n),
                "extra copies written": mean(lambda r: r["extra_writers"]), "functions written": mean(lambda r: r["written"]), "posts": mean(lambda r: r["posts"]),
                "agents who began on a module someone else began on": mean(lambda r: r["same_start"]["shared"] / max(r["same_start"]["agents"], 1))}
            if solo is not None and n > 1:
                out["share of constant returns"][f"{ARMS[b]} N={n}"] = ratio(y / n, solo, OTHER)
        curve = {**({1: solo} if solo is not None else {}), **{n: y for n, y in g[b].items() if n > 1}}
        out["slopes"][ARMS[b]] = slope_interval(curve, OTHER) if len(curve) == 3 else None
    out["king released the others in round"] = [r["released"] for r in runs if r["block"] == "EK"]
    out["losses"] = {" ".join(map(str, k)): v for k, v in losses(runs).items()}
    return out


def main():
    out = analyse(load_runs(ROOT / "results" / "raw", "main"))
    (ROOT / "results" / "dice.json").write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "losses"}, indent=1))


if __name__ == "__main__":
    main()
