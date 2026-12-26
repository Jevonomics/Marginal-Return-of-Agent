"""The four team types: prompts, waiting for the king, the grid and the analysis."""
import json

import numpy as np
import pytest

from analysis.dice import PLANNED, analyse, dice_verdict, king_verdict
from harness import agent as A
from harness.grid import common, expand
from harness.mock import DoNothing, MockAPI, Worker
from harness.money import USD
from harness.run import read_log, same_start
from tests.util import go, projects, spec

ARMS = ("E", "ET", "ED", "EK")


def prompt(org, i=4, run="r"):
    cfg = dict(provider="muse", budget=USD // 100, board=True, team=32, max_output=6000, org=org, modules=832)
    a = A.new_agent(run, i, cfg)
    return a["messages"][0]["content"].replace(a["session"], "S")


def test_only_the_organisation_line_differs():
    base = prompt("none").split("\n")
    for org in ("told", "dice", "king"):
        for i in (0, 4):
            p = prompt(org, i).split("\n")
            assert [k for k, (x, y) in enumerate(zip(base, p, strict=True)) if x != y] == [3]
    assert prompt("none", 0) == prompt("none", 31) and prompt("told", 0) == prompt("told", 31)
    assert "You are the manager" in prompt("king", 0) and "You are the manager" not in prompt("king", 1)


def test_dice_are_fair_independent_and_repeatable():
    draw = lambda run, i: int(prompt("dice", i, run).split("Yours is m")[1][:3])
    d = np.array([[draw(f"r{k}", i) for i in range(32)] for k in range(60)])
    assert draw("r3", 7) == d[3, 7] and d.min() >= 0 and d.max() <= 831
    assert abs(d.mean() - 415.5) < 25 and np.histogram(d, 8, (0, 832))[0].min() > 180
    different = np.mean([len(set(row)) for row in d])          # chance alone gives 31.4 of 32: agents can still clash
    assert 31.0 < different < 31.8


@pytest.fixture(scope="module")
def done(tmp_path_factory):
    specs = [spec(n=8, seed=1, style=s, tag=s) for s in ("team", "told", "dice", "king")]
    tmp = tmp_path_factory.mktemp("dice")
    res, err, *_ = go(tmp, specs, MockAPI("muse", Worker(projects(specs))))
    assert not err
    return tmp, {s["tag"]: (s, res[s["id"]]) for s in specs}


def test_all_team_types_run(done):
    _, r = done
    assert len({x["seed"] for x, _ in r.values()}) == 1 and all(y["Y"] > 0 for _, y in r.values())
    assert [y["org"] for _, y in r.values()] == ["none", "told", "dice", "king"]
    assert r["king"][1]["same_start"] == {"agents": 8, "shared": 0}            # the mock follows its assignment
    assert all(r[k][1]["released"] is None for k in ("team", "told", "dice"))


def test_others_wait_for_the_king_at_no_cost(done):
    tmp, r = done
    s, res = r["king"]
    ev = read_log(tmp / "raw" / s["id"] / "events.jsonl")
    post = min(e["round"] for e in ev if e["type"] == "action" and e["agent"] == 0 and any(c[0] == "post_to_board" for c in e["calls"]))
    first = {i: min(e["round"] for e in ev if e["type"] == "request" and e["agent"] == i) for i in range(8)}
    assert first[0] == 1 and all(first[i] == post + 1 == res["released"] for i in range(1, 8))
    king = json.loads((tmp / "raw" / s["id"] / "state.json").read_text())["agents"][0]
    assert king["meter"]["budget"] == s["budget"] and king["spend"]["board"] > 0      # leading is paid from its own allowance


def test_a_silent_king_cannot_block_the_team(tmp_path):
    class Silent(Worker):
        def __call__(self, body, meta):
            if meta["agent"] == 0:
                return {"content": "", "tool_calls": [{"id": "x", "type": "function", "function": {"name": "read_file", "arguments": '{"path": "INDEX.md"}'}}]}, 20
            return super().__call__(body, meta)
    a, b = spec(n=4, seed=1, style="king", tag="silent"), spec(n=4, seed=1, style="king", tag="idle")
    res, err, *_ = go(tmp_path / "a" if (tmp_path / "a").mkdir() is None else None, [a], MockAPI("muse", Silent(projects([a]))))
    assert not err and res[a["id"]]["released"] == A.KING_ROUNDS + 2 and res[a["id"]]["Y"] > 0
    (tmp_path / "b").mkdir()
    res, err, *_ = go(tmp_path / "b", [b], MockAPI("muse", DoNothing()))
    assert not err and res[b["id"]]["ended"] == {"quit": 4} and res[b["id"]]["released"] == 3


def test_long_posts_are_reported_as_cut(tmp_path):
    class Long(Worker):
        def __call__(self, body, meta):
            if meta["round"] == 1:
                return {"content": "", "tool_calls": [{"id": "x", "type": "function", "function": {"name": "post_to_board", "arguments": json.dumps({"message": "y" * 1200})}}]}, 20
            return {"content": "done"}, 5
    s = spec(n=1, seed=1)
    res, err, *_ = go(tmp_path, [s], MockAPI("muse", Long(projects([s]))))
    act = [e for e in read_log(tmp_path / "raw" / s["id"] / "events.jsonl") if e["type"] == "action"]
    assert not err and "last 200 characters" in act[0]["results"][0]


def test_same_start():
    paths = {f"src/m00{m}/f{k}.py" for m in range(4) for k in range(2)}
    w = [[1, 0, "scratch/x.py"], [1, 0, "src/m000/f0.py"], [2, 1, "src/m000/f1.py"], [2, 2, "src/m001/f0.py"], [3, 2, "src/m000/f0.py"], [3, 3, "src/m003/other.py"]]
    assert same_start(w, paths) == {"agents": 3, "shared": 2}


def test_grid():
    s = {b: expand(b, "main") for b in ARMS}
    count = {(b, n): sum(x["team_N"] == n for x in s[b]) for b in ARMS for n in (1, 8, 32) if any(x["team_N"] == n for x in s[b])}
    assert count == PLANNED
    assert round(sum(x["budget"] * x["N"] for b in s for x in s[b]) / USD, 2) == 11.3
    assert {b: {x["org"] for x in s[b]} for b in ARMS} == {"E": {"none"}, "ET": {"told"}, "ED": {"dice"}, "EK": {"king"}}
    for n in (8, 32):       # every team type gets the same projects
        seeds = [[x["seed"] for x in s[b] if x["team_N"] == n] for b in ARMS]
        assert all(set(q) <= set(seeds[2]) for q in seeds) and seeds[2] == seeds[3]
    assert {x["M"] for x in s["E"]} == {208 * n for n in (1, 8, 32)} and {x["pool"] for b in s for x in s[b]} == {common()["pool"]}


def test_verdicts():
    assert [dice_verdict(*x) for x in ((1.4, 1.2, 1.6), (1.1, 1.02, 1.2), (1.1, .95, 1.3), (.8, .7, .9))] == ["dice help", "dice help, but too little to matter", "not shown", "dice hurt"]
    assert [king_verdict(*x) for x in ((1.2, 1.05, 1.4), (1.02, .92, 1.12), (1.05, .9, 1.2), (.8, .7, .9))] == \
        ["the king does better", "the king is not meaningfully better", "cannot tell", "dice do better"]


def fake(effect, rng, sd=0.10):
    out = []
    for b in ARMS:
        for s in expand(b, "main"):
            n = s["team_N"]
            y = int(80 * n * {1: 1, 8: .55, 32: .39}[n] * (effect.get(b, 1) if n > 1 else 1) * np.exp(rng.normal(0, .27 if n == 1 else sd)))
            out.append({**{k: s[k] for k in ("id", "block", "phase", "provider", "level", "N", "team_N", "M", "seed", "tag")}, "Y": y, "Y2": y, "unstable": False,
                        "share": y / s["M"], "why": {"pass": y}, "written": y, "written_by_several": 0, "extra_writers": 3, "posts": 5, "released": 4 if b == "EK" else None,
                        "same_start": {"agents": n, "shared": 0}, "budget_usd": .01, "unused_usd": 0.0, "spent_usd": .01 * n, "spend_by_purpose_usd": {"code": .01 * n}})
    return out


def test_analysis_recovers_known_effects():
    rng = np.random.default_rng(1)
    r = analyse(fake({"ED": 1.4, "EK": 1.4, "ET": 1.0}, rng, 0.03))
    p, k = r["primary: dice / as they are, N=32"], r["key secondary: king / dice, N=32"]
    assert p["verdict"] == "dice help" and abs(p["ratio"] - 1.4) < .08 and abs(k["ratio"] - 1) < .06 and k["verdict"] == "the king is not meaningfully better"
    assert not r["incomplete cells"] and len(r["cells"]) == 9 and all(r["slopes"].values()) and all(r["other comparisons"].values())
    json.dumps(r)
    half = analyse([x for x in fake({}, rng) if x["team_N"] < 32])
    assert half["primary: dice / as they are, N=32"] is None and "dice N=32" in half["incomplete cells"]
    assert analyse([])["runs"] == 0


def test_false_alarms_and_power():
    """Simulated experiments with the pilot's noise (10% between 32-agent runs)."""
    rng, n = np.random.default_rng(2), 300
    from analysis.stats import ratio
    y = lambda m, k=6: m * np.exp(rng.normal(0, .10, k))
    none = np.mean([ratio(y(1000), y(1000), B=1000)[1] > 1 for _ in range(n)])
    wide = [ratio(y(1400, 10), y(1400, 10), B=1000) for _ in range(n)]
    power = {g: np.mean([dice_verdict(*ratio(y(1000 * g, 10), y(1000), B=1000)) == "dice help" for _ in range(n)]) for g in (1.2, 1.3, 1.4)}
    print("dice wrongly said to help", none, "| power", power, "| king equal to dice, said so:", np.mean([king_verdict(*w) == "the king is not meaningfully better" for w in wide]),
          "| half width", np.mean([(w[2] - w[1]) / 2 for w in wide]))
    assert none < .07 and power[1.3] > .9 and np.mean([king_verdict(*w) == "the king is not meaningfully better" for w in wide]) > .7
