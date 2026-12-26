"""The analysis that will be frozen: slopes, intervals, verdicts, known-answer check, losses."""
import json
from pathlib import Path

import numpy as np
from scipy.stats import norm, t as student

NS = (1, 2, 4, 8, 16, 32)
BAND = (0.9, 1.1)
PRIMARY, OTHER = 0.975, 0.95


def load_runs(raw_dir, phase):
    """phase is required: pilot runs never mix with the final data."""
    runs = [json.loads(p.read_text()) for p in sorted(Path(raw_dir).glob("*/result.json"))]
    return [r for r in runs if r["phase"] == phase]


def by_n(runs, **match):
    out = {}
    for r in runs:
        if all(r[k] == v for k, v in match.items()):
            out.setdefault(r["team_N"], []).append(r["Y"])
    return {n: np.array(v, float) for n, v in sorted(out.items())}


def safe_log(x):
    return np.log(np.maximum(x, 1e-9))


def slope_weights(ns):
    x = np.log(ns) - np.mean(np.log(ns))
    return x / (x @ x)


def stretch(groups, weights, level):
    """Student t over normal quantile, with Welch-Satterthwaite degrees of freedom."""
    v = np.array([(w * g.std(ddof=1) / max(g.mean(), 1e-9)) ** 2 / len(g) for w, g in zip(weights, groups)])
    if v.sum() == 0:
        return 1.0
    df = v.sum() ** 2 / sum(vj**2 / (len(g) - 1) for vj, g in zip(v, groups))
    q = (1 + level) / 2
    return float(student.ppf(q, df) / norm.ppf(q))


def contrast(groups, weights, level, B=10_000, rng=None):
    """Estimate and interval for sum(w * log(mean of group)). Every result in the study has this form.

    Bootstrap over whole projects. A plain percentile bootstrap is too narrow here, because some cells
    have only 6 to 14 runs. Two standard corrections: deviations inside each group are widened by
    sqrt(n/(n-1)), and the interval is stretched from normal to Student t (see `stretch`).
    """
    rng = rng or np.random.default_rng(0)
    groups = [np.asarray(g, float) for g in groups]
    est = sum(w * safe_log(g.mean()) for w, g in zip(weights, groups))
    draws = np.zeros(B)
    for w, g in zip(weights, groups):
        wide = g.mean() + (g - g.mean()) * np.sqrt(len(g) / (len(g) - 1))
        draws += w * safe_log(wide[rng.integers(0, len(g), (B, len(g)))].mean(1))
    a = (1 - level) / 2
    lo, hi = np.quantile(draws, [a, 1 - a])
    k = stretch(groups, weights, level)
    return float(est), float(est + (lo - est) * k), float(est + (hi - est) * k)


def slope_interval(groups, level=PRIMARY, B=10_000, rng=None):
    """Slope of log mean output on log N."""
    est, lo, hi = contrast(groups.values(), slope_weights(list(groups)), level, B, rng)
    return {"slope": est, "lo": lo, "hi": hi, "level": level}


def verdict(lo, hi):
    if BAND[0] <= lo and hi <= BAND[1]:
        return "approximately constant"
    if lo > 1:
        return "increasing"
    if hi < 1:
        return "decreasing"
    return "inconclusive"


def doublings(groups, level=OTHER, B=10_000, rng=None):
    """log2(Y(2N) / Y(N)) for each step on the grid (per doubling, if a step is larger)."""
    ns, out = list(groups), {}
    for a, b in zip(ns, ns[1:]):
        w = 1 / np.log(b / a)
        out[f"{a}->{b}"] = contrast([groups[b], groups[a]], [w, -w], level, B, rng)
    return out


def slope_difference(linked, loose, level=OTHER, B=10_000, rng=None):
    w = [*slope_weights(list(linked)), *-slope_weights(list(loose))]
    est, lo, hi = contrast([*linked.values(), *loose.values()], w, level, B, rng)
    return {"difference": est, "lo": lo, "hi": hi}


def ratio(y, z, level=OTHER, B=10_000, rng=None):
    """Mean(y) / mean(z), e.g. a team against one agent at equal money."""
    return [float(np.exp(v)) for v in contrast([y, z], [1, -1], level, B, rng)]


def known_constant(solo, teams, level=0.99):
    """Alarm 1. Loose work without communication must scale one for one.

    solo: outputs of N = 1 without communication; teams: {N: outputs}. Trips when output per agent
    relative to solo is clearly different from 1 (99% interval excludes 1).
    """
    out = {}
    for n, y in teams.items():
        r, lo, hi = ratio(np.asarray(y, float) / n, solo, level)
        out[n] = {"ratio": r, "lo": lo, "hi": hi, "tripped": not lo <= 1 <= hi}
    return out


def losses(runs):
    """Where the project went, as shares of all functions, by level and N."""
    out = {}
    for r in runs:
        d = out.setdefault((r["block"], r["level"], r["team_N"]), {"runs": 0})
        d["runs"] += 1
        for k, v in {**{f"fn: {w}": c / r["M"] for w, c in r["why"].items()}, "completed": r["share"], "unused budget": r["unused_usd"] / (r["budget_usd"] * r["N"]),
                     "written by several": r["written_by_several"] / r["M"],
                     **{f"spent on {p}": c / r["spent_usd"] for p, c in r["spend_by_purpose_usd"].items()}}.items():
            d[k] = d.get(k, 0) + v
    return {k: {m: (v if m == "runs" else v / d["runs"]) for m, v in d.items()} for k, d in out.items()}
