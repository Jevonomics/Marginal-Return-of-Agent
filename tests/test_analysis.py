import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pytest

from analysis.simulate import NOISE, RUNS, chance, draw, right, wrong_claim
from analysis.stats import known_constant, ratio, slope_difference, slope_interval, doublings, verdict


def test_verdict_rules():
    assert verdict(0.91, 1.09) == "approximately constant"
    assert verdict(0.95, 0.99) == "approximately constant"    # the order of the rules matters
    assert verdict(1.01, 1.2) == "increasing"
    assert verdict(0.7, 0.99) == "decreasing"
    assert verdict(0.85, 1.05) == "inconclusive"


def test_exact_slopes():
    for g in (0.7, 1.0, 1.15):
        r = slope_interval({n: np.full(5, 100 * n**g) for n in RUNS})
        assert r["slope"] == pytest.approx(g) == r["lo"] == r["hi"]
    d = doublings({n: np.full(5, 100 * n**0.8) for n in RUNS})
    assert all(v[0] == pytest.approx(0.8) for v in d.values())


def test_interval_function_agrees_with_simulation():
    """stats.slope_interval (used on real data) and the fast copy in simulate give the same intervals."""
    rng = np.random.default_rng(3)
    g = {n: draw(rng, n, r, 0.85, NOISE["medium"]) for n, r in RUNS.items()}
    a = slope_interval(g, B=40_000, rng=np.random.default_rng(1))
    from analysis import simulate
    old, simulate.draw = simulate.draw, lambda r_, n, *a_: g[n]
    try:
        (_, est, lo, hi), = simulate.one((0.85, None, 0.4, RUNS, 1, 5, 0.975, 40_000))
    finally:
        simulate.draw = old
    assert (est, lo, hi) == pytest.approx((a["slope"], a["lo"], a["hi"]), abs=0.004)


@pytest.fixture(scope="module")
def pool():
    with ProcessPoolExecutor(4) as ex:
        yield ex


@pytest.mark.parametrize("gamma", [0.7, 0.85, 1.0, 1.15])
def test_right_verdict_and_few_false_claims(pool, gamma):
    plan = {0.7: (1, 1, 1), 0.85: (1, .96, .82), 1.0: (.96, .46, .02), 1.15: (1, .96, .66)}[gamma]
    for name, want in zip(NOISE, plan):
        d = chance(gamma, NOISE[name], sims=2000, ex=pool)
        assert wrong_claim(gamma, d) <= 0.05, (name, d)
        assert abs(d[right(gamma)] - want) < 0.10, (name, want, d)


def test_difference_and_ratio():
    rng = np.random.default_rng(0)
    a = {n: draw(rng, n, r, 0.8, (0.1, 0.1)) for n, r in RUNS.items()}
    b = {n: draw(rng, n, r, 1.0, (0.1, 0.1)) for n, r in RUNS.items()}
    d = slope_difference(a, b)
    assert d["hi"] < 0 and d["difference"] == pytest.approx(-0.2, abs=0.05)
    assert ratio([10, 11, 9], [5, 5, 5])[0] == pytest.approx(2)


def lognormal(rng, n, cv=0.3):
    return 25 * np.exp(rng.normal(0, cv, n))


def test_small_sample_error_rates():
    """Alarm 1 (nominal 1%) and the 95% intervals at the smallest cell sizes the plan uses."""
    rng, S = np.random.default_rng(1), 1500
    trip = {(a, b): np.mean([known_constant(lognormal(rng, a), {8: 8 * lognormal(rng, b)})[8]["tripped"] for _ in range(S)]) for a, b in ((8, 3), (10, 4), (60, 10))}
    miss = np.mean([not (lambda r: r[1] <= 1 <= r[2])(ratio(lognormal(rng, 6), lognormal(rng, 6), B=2000)) for _ in range(S)])
    diff = []
    for _ in range(600):
        g = [{n: n * lognormal(rng, r, 0.4) for n, r in RUNS.items()} for _ in range(2)]
        d = slope_difference(*g, B=1000)
        diff.append(not d["lo"] <= 0 <= d["hi"])
    print("alarm 1 false trips", trip, "ratio misses", miss, "slope difference misses", np.mean(diff))
    assert all(v <= 0.035 for v in trip.values()) and miss <= 0.075 and np.mean(diff) <= 0.07


def test_drift_alarm():
    from analysis.alarms import alarm1, alarm3
    rng = np.random.default_rng(2)
    def runs(end):
        return [dict(block="R", level=l, seed=s, tag=t, Y=25 * f + rng.normal(0, 2)) for l in ("loose", "linked") for s in range(4) for t, f in (("start", 1), ("middle", 1), ("end", end))]
    assert not any(v["tripped"] for v in alarm3(runs(1)).values())
    assert alarm3(runs(0.6))["end"]["tripped"]
    nc = lambda f: [dict(block="NC", level="loose", team_N=n, Y=25 * n * (f if n > 1 else 1) + rng.normal(0, 2 * n)) for n in (1, 8) for _ in range(6)]
    assert not alarm1(nc(1))[8]["tripped"] and alarm1(nc(0.6))[8]["tripped"]


def fake_runs(slope, seed=0):
    """Result records for the whole main grid, with known slopes in block C and DC."""
    from harness.grid import expand
    rng, out = np.random.default_rng(seed), []
    for b in ("C", "B", "A1", "A2", "NC", "D", "DC"):
        for s in expand(b, "main"):
            n = s["team_N"]
            g = {"loose": slope[0], "linked": slope[1]}[s["level"]] if b in ("C", "DC") else 1.0 if b == "NC" else 0.6
            y = int((80 if s["level"] == "loose" else 32) * n**g * np.exp(rng.normal(0, 0.15)) * (2 if b == "D" else 1))
            y = min(y, s["M"])
            spent = s["budget"] * s["N"] / 10**12
            out.append({**{k: s[k] for k in ("id", "block", "phase", "provider", "level", "N", "team_N", "M", "seed", "tag")}, "Y": y, "Y2": y, "unstable": False,
                        "share": y / s["M"], "why": {"pass": y, "not written": s["M"] - y}, "written": y, "written_by_several": 0, "budget_usd": s["budget"] / 10**12,
                        "unused_usd": 0.0, "spent_usd": spent, "spend_by_purpose_usd": {"code": spent}, "tokens": {"new_input": 1000 * n, "known_input": 0, "output": 0}})
    return out


def test_report_on_a_full_fake_experiment():
    """Every planned result appears, and known slopes come back."""
    from analysis.report import analyse
    r = analyse(fake_runs((1.0, 0.75)))
    assert not r["missing cells"] and not r["bulk generation"]
    assert r["primary"]["loose"]["verdict"] == "approximately constant" and r["primary"]["linked"]["verdict"] == "decreasing"
    assert abs(r["linked minus loose"]["difference"] + 0.25) < 0.05
    for lv, want in (("loose", 1.0), ("linked", 0.75)):
        assert len(r["robustness"][lv]) == 8
        assert all(abs(v["slope"] - want) < 0.06 for v in r["robustness"][lv].values())
    assert len(r["teams against one agent"]) == 8 and len(r["organising themselves"]) == 4 and len(r["double allowance"]) == 4
    assert abs(r["DeepSeek"]["loose"]["slope"] - 1) < 0.08 and set(r["B"]) == {"loose", "linked"}
    json.dumps(r)


def test_report_with_missing_batches():
    """An experiment stopped early still gives a report."""
    from analysis.report import analyse
    runs = [r for r in fake_runs((1.0, 0.75)) if r["block"] == "C" and r["team_N"] < 16]
    r = analyse(runs)
    assert r["primary"]["loose"] and "C loose N=32" in r["missing cells"] and r["DeepSeek"]["loose"] is None
    assert analyse([])["primary"]["loose"] is None
