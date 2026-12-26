"""Known-answer and drift alarms on finished runs. Prints only whether an alarm is quiet, never results by N.

python -m analysis.alarms --phase pilot
"""
import argparse
from pathlib import Path

import numpy as np

from .stats import by_n, known_constant, load_runs


def alarm1(runs):
    """Loose work without communication: N = 8 and 32 against N = 1, all without communication."""
    g = by_n(runs, block="NC", level="loose")
    if 1 not in g or len(g) < 2 or min(map(len, g.values())) < 3:
        return None
    return known_constant(g.pop(1), g)


def alarm2(runs):
    """Repeated scoring must agree."""
    return [r["id"] for r in runs if r["unstable"]]


def alarm3(runs, limit=3.0):
    """The same projects at the start, middle and end. Trips when a mean paired change is large for its spread and above 15%."""
    d = {}
    for r in runs:
        if r["block"] == "R":
            d.setdefault((r["level"], r["seed"]), {})[r["tag"]] = r["Y"]
    out = {}
    for later in ("middle", "end"):
        x = np.array([v[later] / max(v["start"], 1) - 1 for v in d.values() if {"start", later} <= set(v)])
        if len(x) >= 4:
            t = x.mean() / max(x.std(ddof=1) / np.sqrt(len(x)), 1e-9)
            out[later] = {"change": float(x.mean()), "tripped": bool(abs(t) > limit and abs(x.mean()) > 0.15)}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", required=True, choices=["pilot", "main"])
    runs = load_runs(Path(__file__).parent.parent / "results" / "raw", ap.parse_args().phase)
    a1, a2, a3 = alarm1(runs), alarm2(runs), alarm3(runs)
    say = lambda bad: "TRIPPED: stop spending" if bad else "quiet"
    print("alarm 1, known answer constant:", "not enough runs" if a1 is None else say(any(v["tripped"] for v in a1.values())))
    print("scores that differ when repeated:", a2 or "none")
    print("alarm 3, same thing twice:", say(any(v["tripped"] for v in a3.values())) if a3 else "not enough runs")
    print("alarms 4 and 5 are checked on every call; see the ledger")


if __name__ == "__main__":
    main()
