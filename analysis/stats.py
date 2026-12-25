"""The analysis that will be frozen: slopes, intervals, verdicts, known-answer check, losses."""
import json
from pathlib import Path

import numpy as np
from scipy.stats import norm, t as student

NS = (1, 2, 4, 8, 16, 32)
BAND = (0.9, 1.1)
PRIMARY, OTHER = 0.975, 0.95


def load_runs(raw_dir):
    return [json.loads(p.read_text()) for p in sorted(Path(raw_dir).glob("*/result.json"))]


def by_n(runs, **match):
    out = {}
    for r in runs:
        if all(r[k] == v for k, v in match.items()):
            out.setdefault(team(r), []).append(r["Y"])
    return {n: np.array(v, float) for n, v in sorted(out.items())}


def team(r):
    """Team size used on the axis (A1 runs one agent with the money of several)."""
    return int(r["id"].split("-N")[1][:2])


def slope(means, ns):
    x = np.log(ns) - np.mean(np.log(ns))
    return np.log(means) @ x / (x @ x)


def boot_means(groups, B, rng):
    """Resample whole projects within each N. Returns {n: B means}."""
    return {n: y[rng.integers(0, len(y), (B, len(y)))].mean(1) for n, y in groups.items()}


def slope_interval(groups, level=PRIMARY, B=10_000, rng=None):
    """Slope of log mean output on log N, with a bootstrap interval.

    A plain percentile bootstrap is too narrow here, because large N has only 10
    to 14 runs. Two standard corrections: deviations inside each group are widened
    by sqrt(n/(n-1)), and the interval is stretched by the ratio of the Student t to
    the normal quantile, with Welch-Satterthwaite degrees of freedom (see `stretch`).
    """
    rng = rng or np.random.default_rng(0)
    ns = np.array(list(groups))
    est = slope(np.array([g.mean() for g in groups.values()]), ns)
    wide = {n: g.mean() + (g - g.mean()) * np.sqrt(len(g) / (len(g) - 1)) for n, g in groups.items()}
    m = np.stack([v for v in boot_means(wide, B, rng).values()], 1)
    s = slope(np.maximum(m, 1e-9), ns)
    a = (1 - level) / 2
    lo, hi = np.quantile(s, [a, 1 - a])
    k = stretch(groups, level)
    return {"slope": float(est), "lo": float(est + (lo - est) * k), "hi": float(est + (hi - est) * k), "level": level, "draws": s}


def stretch(groups, level):
    x = np.log(list(groups)) - np.mean(np.log(list(groups)))
    w = x / (x @ x)
    v = np.array([(wj * g.std(ddof=1) / g.mean()) ** 2 / len(g) for wj, g in zip(w, groups.values())])
    if v.sum() == 0:
        return 1.0
    df = v.sum() ** 2 / sum(vj**2 / (len(g) - 1) for vj, g in zip(v, groups.values()))
    q = (1 + level) / 2
    return float(student.ppf(q, df) / norm.ppf(q))


def verdict(lo, hi):
    if BAND[0] <= lo and hi <= BAND[1]:
        return "approximately constant"
    if lo > 1:
        return "increasing"
    if hi < 1:
        return "decreasing"
    return "inconclusive"


def doublings(groups, level=OTHER, B=10_000, rng=None):
    """log2(Y(2N) / Y(N)) for each step on the grid."""
    rng = rng or np.random.default_rng(0)
    m, out = boot_means(groups, B, rng), {}
    ns = list(groups)
    for a, b in zip(ns, ns[1:]):
        k = np.log2(b / a)
        d = np.log2(np.maximum(m[b], 1e-9) / np.maximum(m[a], 1e-9)) / k
        q = (1 - level) / 2
        out[f"{a}->{b}"] = [float(np.log2(groups[b].mean() / groups[a].mean()) / k), *map(float, np.quantile(d, [q, 1 - q]))]
    return out


def slope_difference(linked, loose, level=OTHER, B=10_000, rng=None):
    rng = rng or np.random.default_rng(0)
    a, b = slope_interval(linked, level, B, rng), slope_interval(loose, level, B, rng)
    d, q = a["draws"] - b["draws"], (1 - level) / 2
    lo, hi = np.quantile(d, [q, 1 - q])
    return {"difference": a["slope"] - b["slope"], "lo": float(lo), "hi": float(hi)}


def ratio(y, z, level=OTHER, B=10_000, rng=None):
    """Mean(y) / mean(z) with a bootstrap interval, e.g. team against solo at equal money."""
    rng = rng or np.random.default_rng(0)
    y, z = np.asarray(y, float), np.asarray(z, float)
    d = boot_means({0: y}, B, rng)[0] / np.maximum(boot_means({0: z}, B, rng)[0], 1e-9)
    q = (1 - level) / 2
    return [float(y.mean() / z.mean()), *map(float, np.quantile(d, [q, 1 - q]))]


def known_constant(solo, teams, level=0.99):
    """Alarm 1. Loose work without communication must scale one for one.

    solo: outputs at N = 1; teams: {N: outputs}. Trips when the output per agent
    relative to solo is clearly different from 1 (99% interval excludes 1).
    """
    out = {}
    for n, y in teams.items():
        r, lo, hi = ratio(np.asarray(y) / n, solo, level)
        out[n] = {"ratio": r, "lo": lo, "hi": hi, "tripped": not lo <= 1 <= hi}
    return out


def losses(runs):
    """Where the project went, as shares of all functions, by level and N."""
    out = {}
    for r in runs:
        d = out.setdefault((r["block"], r["level"], team(r)), {"runs": 0})
        d["runs"] += 1
        for k, v in {**{f"fn: {w}": c / r["M"] for w, c in r["why"].items()}, "completed": r["share"], "unused budget": r["unused_usd"] / (r["budget_usd"] * r["N"]),
                     "written by several": r["written_by_several"] / r["M"],
                     **{f"spent on {p}": c / r["spent_usd"] for p, c in r["spend_by_purpose_usd"].items()}}.items():
            d[k] = d.get(k, 0) + v
    return {k: {m: (v if m == "runs" else v / d["runs"]) for m, v in d.items()} for k, d in out.items()}
