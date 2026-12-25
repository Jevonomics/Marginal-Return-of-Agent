"""Whole runs with a mock model."""
import json

import numpy as np
import pytest

import harness.run as R
from analysis.stats import known_constant, losses
from harness.mock import DoNothing, MockAPI, Worker
from tests.util import SMALL, go, projects, spec


def nocomm(seeds):
    solo = [spec(n=1, seed=s) for s in range(100, 100 + seeds)]
    return solo, [spec(n=8, seed=s, style="no communication", tag="-nc") for s in range(100, 103)]


def ratios(res, solo, team):
    return known_constant([res[s["id"]]["Y"] for s in solo], {8: [res[s["id"]]["Y"] for s in team]})[8]


def test_alarm1_quiet_on_a_sound_harness(tmp_path):
    solo, team = nocomm(8)
    res, err, *_ = go(tmp_path, solo + team, MockAPI("muse", Worker(projects(solo + team), skill=0.8)), workers=6)
    assert not err
    r = ratios(res, solo, team)
    assert not r["tripped"] and 0.85 < r["ratio"] < 1.15, r


def test_alarm1_trips_on_a_broken_harness(tmp_path, monkeypatch):
    """Planted bug: the split gives every agent the same modules, so their work overlaps."""
    solo, team = nocomm(8)
    monkeypatch.setattr(R, "split_modules", lambda M, n, seed: {f"m{i:03d}": (i // 4) // 2 * 2 for i in range(M // 8)})
    res, err, *_ = go(tmp_path, solo + team, MockAPI("muse", Worker(projects(solo + team), skill=0.8)), workers=6)
    r = ratios(res, solo, team)
    assert not err and r["tripped"] and r["ratio"] < 0.8, r


def test_alarm2_idle_agents_score_zero(tmp_path):
    specs = [spec(n=n, level=lv, seed=7) for n in (1, 8) for lv in ("loose", "linked")]
    res, err, *_ = go(tmp_path, specs, MockAPI("muse", DoNothing()))
    assert not err and all(r["Y"] == 0 and r["ended"] == {"quit": r["N"]} for r in res.values())
    assert all(r["rounds"] == 2 and r["unused_usd"] > 0.9 * r["budget_usd"] * r["N"] for r in res.values())  # asked once to go on


def test_linked_mismatch_shows_up_in_a_full_run(tmp_path):
    """Half the agents use one handover format, half another."""
    com = {**SMALL, "b_usd": {"muse": 0.012}}
    sp = [spec(n=4, level="linked", seed=s, com=com, tag=t) for s in (1, 2) for t in ("-agree", "-clash")]
    var = lambda meta: "dict" if meta["run"].endswith("clash") and meta["agent"] % 2 else "tuple"
    res, err, *_ = go(tmp_path, sp, MockAPI("muse", Worker(projects(sp), variant=var)))
    assert not err
    for s in (1, 2):
        ok, bad = (res[f"T-muse-linked-N04-s{s}-{t}"] for t in ("agree", "clash"))
        assert ok["why"].get("handover mismatch", 0) == 0 and bad["why"]["handover mismatch"] > 0.2 * bad["M"]
        assert bad["Y"] < 0.75 * ok["Y"]


def test_every_mode_runs_and_accounts_for_everything(tmp_path):
    sp = [spec(n=4, level="linked"), spec(n=4, style="no communication", tag="-nc"), spec(n=4, style="sessions", block="A2"),
          spec(n=4, style="one agent", block="A1"), spec(n=4, project=2, block="B"), spec(n=2, allowance=2, block="D")]
    sp[3]["compact_at"] = 6000
    api = MockAPI("muse", Worker(projects(sp), skill=0.9))
    res, err, led, spent = go(tmp_path, sp, api)
    assert not err and api.billed == spent                      # ledger equals the provider's own bill
    for r in res.values():
        d = tmp_path / "raw" / r["id"]
        total = r["budget_usd"] * r["N"]
        assert r["Y"] == r["Y2"] > 0 and r["spent_usd"] <= total and r["spent_usd"] > 0.85 * total or r["block"] == "B"
        assert sum(r["spend_by_purpose_usd"].values()) == pytest.approx(r["spent_usd"])
        st = json.loads((d / "state.json").read_text())
        assert all(a["meter"]["spent"] <= a["meter"]["budget"] for a in st["agents"])
        ev = R.read_log(d / "events.jsonl")
        reqs = R.rebuild_requests(ev)                           # every request can be rebuilt and matches its hash
        assert len(reqs) == r["calls"] == sum(e["type"] == "reply" for e in ev)
        assert sum(r["why"].values()) == r["M"]
    a1, a2 = res[sp[3]["id"]], res[sp[2]["id"]]
    assert a1["N"] == 1 and a1["compactions"] > 0 and "compaction" in a1["spend_by_purpose_usd"]
    assert a2["rounds"] >= a2["calls"]                          # one agent at a time
    assert losses(list(res.values()))


def test_boards_and_folders(tmp_path):
    """Shared folder and board with communication; neither without."""
    seen = {}
    class Spy:
        greedy = False
        def __call__(self, body, meta):
            seen.setdefault(meta["run"], {})[meta["round"], meta["agent"]] = json.loads(json.dumps(body))
            from harness.mock import tc
            me, r = meta["agent"], meta["round"]
            if r == 1:
                return {"tool_calls": [tc(1, "write_file", path=f"src/x{me}.py", content=str(me)), tc(2, "post_to_board", message=f"hello from {me}")]}, 50
            if r == 2:
                return {"tool_calls": [tc(1, "run_command", command="ls src"), tc(2, "read_board")]}, 50
            return {"content": "done"}, 5
    sp = [spec(n=4), spec(n=4, style="no communication", tag="-nc")]
    go(tmp_path, sp, MockAPI("muse", Spy()))
    shared, alone = (seen[s["id"]] for s in sp)
    res = lambda s, a: [m["content"] for m in s[3, a]["messages"][-2:]]
    assert "x0.py\nx1.py\nx2.py\nx3.py" in res(shared, 2)[0] and "hello from 3" in res(shared, 2)[1]
    assert "x2.py" in res(alone, 2)[0] and "x1.py" not in res(alone, 2)[0] and "no tool named" in res(alone, 2)[1]
    assert [t["function"]["name"] for t in alone[1, 0]["tools"]] == ["read_file", "write_file", "run_command"]
    assert "Team size: 4" in shared[1, 0]["messages"][0]["content"] and "Team size: 1." in alone[1, 0]["messages"][0]["content"]


def test_slow_replies_do_not_change_the_result(tmp_path):
    out = []
    for i, d in enumerate((0.0, 0.03)):
        (tmp_path / str(i)).mkdir()
        sp = [spec(n=8, level="linked", seed=3)]
        res, err, *_ = go(tmp_path / str(i), sp, MockAPI("muse", Worker(projects(sp), skill=0.9), delay=d, seed=i))
        r = res[sp[0]["id"]]
        out.append({k: v for k, v in r.items() if k != "real_usd"})
    assert out[0] == out[1]


def test_deepseek_reasoning_is_sent_back(tmp_path):
    bodies = []
    class P:
        greedy = False
        def __call__(self, body, meta):
            from harness.mock import tc
            bodies.append(json.loads(json.dumps(body)))
            if len(bodies) == 1:
                return {"reasoning_content": "hmm", "tool_calls": [tc(1, "read_file", path="INDEX.md")]}, 50
            return {"reasoning_content": "end", "content": "done"}, 50
    sp = [spec(provider="deepseek")]
    res, err, *_ = go(tmp_path, sp, MockAPI("deepseek", P()), provider="deepseek")
    assert not err and bodies[1]["messages"][2]["reasoning_content"] == "hmm"


def test_broken_tool_calls_do_not_crash(tmp_path):
    n = [0]
    class P:
        greedy = False
        def __call__(self, body, meta):
            n[0] += 1
            bad = [{"id": "a", "type": "function", "function": {"name": "write_file", "arguments": '{"path": "src/a'}},
                   {"id": "b", "type": "function", "function": {"name": "nonsense", "arguments": "{}"}},
                   {"id": "c", "type": "function", "function": {"name": "read_file", "arguments": '{"path": 5, "offset": "x"}'}},
                   {"id": "d", "type": "function", "function": {"name": "write_file", "arguments": '{"path": "src/a/../../../x", "content": "\\u0000"}'}}]
            return ({"tool_calls": bad}, 50) if n[0] == 1 else ({"content": ""}, 5)
    sp = [spec()]
    res, err, *_ = go(tmp_path, sp, MockAPI("muse", P()))
    assert not err and res[sp[0]["id"]]["Y"] == 0
