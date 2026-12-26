"""The frozen analysis. Every number in the post comes from this script.

python -m analysis.report            writes results/report.json and prints a summary (main data)

It uses finished main runs only. A cell needs at least 3 runs to be used; missing cells are listed.
"""
import argparse
import json
from pathlib import Path

import numpy as np

from .alarms import alarm1, alarm2, alarm3
from .stats import NS, OTHER, PRIMARY, by_n, contrast, doublings, load_runs, losses, ratio, safe_log, slope_difference, slope_interval, verdict

ROOT = Path(__file__).parent.parent
EXPECTED = {("C", "loose"): NS, ("C", "linked"): NS, ("B", "loose"): (1, 2, 4, 16, 32), ("B", "linked"): (1, 2, 4, 16, 32),
            ("A1", "loose"): (8, 32), ("A1", "linked"): (8, 32), ("A2", "loose"): (8, 32), ("A2", "linked"): (8, 32),
            ("NC", "loose"): (1, 8, 32), ("NC", "linked"): (8, 32), ("D", "loose"): (1, 8), ("D", "linked"): (1, 8), ("DC", "loose"): NS}


def cells(runs, block, level):
    return {n: y for n, y in by_n(runs, block=block, level=level).items() if len(y) >= 3}


def slope(groups, level):
    if len(groups) < 3:
        return None
    s = slope_interval(groups, level)
    return {**s, "verdict": verdict(s["lo"], s["hi"])}


def used(r, what):
    """What a run consumed: metered dollars, or tokens of every kind (input counted on every call)."""
    return r["spent_usd"] if what == "spend" else sum(r["tokens"][k] for k in ("new_input", "known_input", "output"))


def elasticity(runs, level_name, what, level=PRIMARY, B=10_000):
    """Slope of log mean output on log mean consumption, instead of on log N. Runs are resampled whole."""
    g = {}
    for r in runs:
        if r["block"] == "C" and r["level"] == level_name:
            g.setdefault(r["team_N"], []).append((r["Y"], used(r, what)))
    g = {n: np.array(v, float) for n, v in sorted(g.items()) if len(v) >= 3}
    if len(g) < 3:
        return None
    rng = np.random.default_rng(0)

    def fit(means):                       # means: (cells, draws, 2)
        y, x = safe_log(means[..., 0]), safe_log(means[..., 1])
        x = x - x.mean(0)
        return (x * y).sum(0) / (x * x).sum(0)
    est = float(fit(np.array([v.mean(0)[None] for v in g.values()]))[0])
    draws = fit(np.array([(v.mean(0) + (v - v.mean(0)) * np.sqrt(len(v) / (len(v) - 1)))[rng.integers(0, len(v), (B, len(v)))].mean(1) for v in g.values()]))
    lo, hi = np.quantile(draws, [(1 - level) / 2, (1 + level) / 2])
    from .stats import slope_weights, stretch
    k = stretch([v[:, 0] for v in g.values()], slope_weights(list(g)), level)
    lo, hi = est + (lo - est) * k, est + (hi - est) * k
    return {"slope": est, "lo": float(lo), "hi": float(hi), "level": level, "verdict": verdict(lo, hi)}


def analyse(runs):
    out = {"runs": len(runs), "missing cells": []}
    for (b, lv), ns in EXPECTED.items():
        have = cells(runs, b, lv)
        out["missing cells"] += [f"{b} {lv} N={n}" for n in ns if n not in have]
    out["alarms"] = {"known answer": alarm1(runs), "unstable scores": alarm2(runs), "same thing twice": alarm3(runs)}

    # 1. The two primary claims
    C = {lv: cells(runs, "C", lv) for lv in ("loose", "linked")}
    out["primary"] = {lv: slope(C[lv], PRIMARY) for lv in C}

    # 2. Key secondary result, and the bend of the curve
    if C["loose"].keys() == C["linked"].keys() and len(C["loose"]) >= 3:
        out["linked minus loose"] = slope_difference(C["linked"], C["loose"])
    out["doublings"] = {lv: doublings(C[lv]) for lv in C}
    out["means"] = {f"{b} {lv}": {n: {"runs": len(y), "mean": float(y.mean()), "sd": float(y.std(ddof=1)), "per agent": float(y.mean() / n)} for n, y in cells(runs, b, lv).items()} for b, lv in EXPECTED}

    # 3. Contrasts: B (N = 8 comes from C), A1, A2, no communication, double allowance, DeepSeek
    out["B"], out["B minus C"], out["teams against one agent"], out["organising themselves"], out["double allowance"] = {}, {}, {}, {}, {}
    for lv in C:
        b = cells(runs, "B", lv)
        if 8 in C[lv]:
            b = dict(sorted({**b, 8: C[lv][8]}.items()))
        out["B"][lv] = {"slope": slope(b, OTHER), "doublings": doublings(b)}
        if b.keys() == C[lv].keys() and len(b) >= 3:
            out["B minus C"][lv] = slope_difference(b, C[lv])
        for a in ("A1", "A2"):
            for n, y in cells(runs, a, lv).items():
                if n in C[lv]:
                    out["teams against one agent"][f"{lv} N={n} team / {a}"] = ratio(C[lv][n], y)
        for n, y in cells(runs, "NC", lv).items():
            if n > 1 and n in C[lv]:
                out["organising themselves"][f"{lv} N={n} team / work divided in advance, no communication"] = ratio(C[lv][n], y)
        d = cells(runs, "D", lv)
        for name, g in (("b", C[lv]), ("2b", d)):
            if 1 in g and 8 in g:
                w = 1 / np.log(8)
                out["double allowance"][f"{lv} slope N=1 to 8 at {name}"] = contrast([g[8], g[1]], [w, -w], OTHER)
    out["DeepSeek"] = {"loose": slope(cells(runs, "DC", "loose"), OTHER)}

    # 4. Does each primary verdict survive?
    out["robustness"] = {}
    for lv in C:
        checks = {f"without N={n}": slope({k: v for k, v in C[lv].items() if k != n}, PRIMARY) for n in C[lv]}
        checks["per dollar spent"] = elasticity(runs, lv, "spend")
        checks["per token used"] = elasticity(runs, lv, "tokens")
        out["robustness"][lv] = checks

    # 5. Losses, and runs in which files were generated in bulk and mostly failed
    out["losses"] = {" ".join(map(str, k)): v for k, v in losses(runs).items()}
    out["bulk generation"] = [{"run": r["id"], "written": r["written"], "passed": r["Y"]} for r in runs
                              if r["why"].get("wrong", 0) + r["why"].get("producer wrong", 0) + r["why"].get("crash", 0) > 0.25 * r["written"] > 0]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", default="main", choices=["main", "pilot"])
    ap.add_argument("--tag", default=None, help="only runs with this tag (to try the script on pilot data)")
    a = ap.parse_args()
    runs = [r for r in load_runs(ROOT / "results" / "raw", a.phase) if a.tag is None or r["tag"] == a.tag]
    out = analyse(runs)
    path = ROOT / "results" / ("report.json" if a.phase == "main" else "report_pilot.json")
    path.write_text(json.dumps(out, indent=1))
    print(f"{out['runs']} runs; missing cells: {len(out['missing cells'])}")
    for lv, s in out["primary"].items():
        print(f"{lv:7} slope", s and f"{s['slope']:.3f} ({s['lo']:.3f} to {s['hi']:.3f}, 97.5%): {s['verdict']}")
        print("        survives:", {k: v and v["verdict"] for k, v in out["robustness"][lv].items()})
    print("linked minus loose", out.get("linked minus loose"))


if __name__ == "__main__":
    main()
