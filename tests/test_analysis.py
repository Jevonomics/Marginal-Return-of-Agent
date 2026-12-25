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
    assert ratio([10, 11, 9], [5, 5, 5])[0] == 2


def test_known_constant_false_alarm_rate():
    rng = np.random.default_rng(1)
    trips = [any(v["tripped"] for v in known_constant(draw(rng, 1, 60, 1.0, (0.2, 0.2)), {8: draw(rng, 8, 10, 1.0, (0.2, 0.2))}).values()) for _ in range(150)]
    assert np.mean(trips) < 0.07
