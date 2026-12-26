"""Whole runs with a mock model."""
import json

import numpy as np
import pytest

import harness.run as R
from analysis.stats import known_constant, losses
from harness.mock import DoNothing, MockAPI, Worker
from tests.util import SMALL, go, projects, spec


def nocomm(seeds):
    solo = [spec(n=1, seed=s, style="no communication", block="NC") for s in range(100, 100 + seeds)]
    return solo, [spec(n=8, seed=s, style="no communication", block="NC") for s in range(100, 103)]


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
    sp = [spec(n=4, level="linked", seed=s, com=com, tag=t) for s in (1, 2) for t in ("agree", "clash")]
    var = lambda meta: "dict" if meta["run"].endswith("clash") and meta["agent"] % 2 else "tuple"
    res, err, *_ = go(tmp_path, sp, MockAPI("muse", Worker(projects(sp), variant=var)))
    assert not err
    lost = lambda r: r["why"].get("handover misread", 0) + r["why"].get("crash", 0)
    for s in (1, 2):
        ok, bad = (res[f"T-muse-linked-N04-s{s}-{t}"] for t in ("agree", "clash"))
        assert lost(ok) == 0 and lost(bad) > 0.2 * bad["M"]
        assert bad["Y"] < 0.75 * ok["Y"]


def test_every_mode_runs_and_accounts_for_everything(tmp_path):
    sp = [spec(n=4, level="linked"), spec(n=4, style="no communication", block="NC"), spec(n=4, style="sessions", block="A2"),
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
    sp = [spec(n=4), spec(n=4, style="no communication", block="NC")]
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
        out.append({k: v for k, v in r.items() if k not in ("real_usd", "finished")})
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


class Script:
    """Plays fixed replies, one per round."""
    greedy = False
    def __init__(self, *replies):
        self.replies = replies
    def __call__(self, body, meta):
        r = meta["round"] - 1
        return ({"tool_calls": self.replies[r]} if r < len(self.replies) else {"content": "done"}), 50


def raw(n, name, arguments):
    return {"id": f"c{n}", "type": "function", "function": {"name": name, "arguments": arguments}}


def test_no_agent_output_can_break_a_run(tmp_path):
    """An agent failing is a result, never a missing run."""
    from harness.mock import tc
    wipe = "find src scratch -mindepth 1 -delete; mkdir -p src/m000/fn_0000.py; echo ok"
    bad = Script(
        [raw(1, "write_file", '{"path": "src/a'), raw(2, "nonsense", "{}"), raw(3, "read_file", '{"path": 5, "offset": "x"}'),
         raw(4, "write_file", '{"path": "src/a/../../../x", "content": "\\u0000"}'), raw(5, "run_command", '{"command": "echo \\u0000"}'),
         raw(6, "post_to_board", '{"message": "\\ud83d"}'), raw(7, "write_file", '{"path": "src/\\ud83d", "content": "\\ud83d"}'), raw(8, "run_command", "[]")],
        [tc(1, "run_command", command="mkfifo scratch/p src/p; ln -s /dev/zero scratch/z"), tc(2, "read_file", path="scratch/p"), tc(3, "read_file", path="scratch/z"),
         tc(4, "read_file", path="src"), tc(5, "write_file", path="scratch/p", content="x"), tc(6, "run_command", command="echo " + "x" * 200_000)],
        [tc(1, "run_command", command="for i in $(seq 60); do head -c 4000000 /dev/urandom > scratch/big$i; done; ls scratch | wc -l")],
        [tc(1, "write_file", path="src/after.py", content="x" * 100_000), tc(2, "run_command", command=wipe)])
    com = {**SMALL, "b_usd": {"muse": 0.2}}     # enough for its 200 kB command
    sp = [spec(com=com), spec(com=com, style="no communication", block="NC")]
    for s in sp:
        s["compact_at"] = 10**7      # a compaction turn would swallow one of the scripted steps
    res, err, *_ = go(tmp_path, sp, MockAPI("muse", bad))
    assert not err and all(r["Y"] == 0 for r in res.values())
    ev = R.read_log(tmp_path / "raw" / sp[0]["id"] / "events.jsonl")
    acts = [e["results"] for e in ev if e["type"] == "action"]
    assert res[sp[0]["id"]]["ended"] == {"quit": 1} and len(acts) == 4 and "not a regular file" in acts[1][1] and "Error" in acts[1][2]


@pytest.mark.parametrize("provider", ["muse", "deepseek"])
def test_compaction_when_the_model_calls_a_tool_instead(tmp_path, provider):
    from harness.agent import COMPACT, NOTES
    from harness.mock import tc
    asked, notes = [0], []
    class P:
        greedy = False
        def __call__(self, body, meta):
            last = body["messages"][-1]["content"]
            if last == COMPACT:
                asked[0] += 1
                return ({"content": "", "tool_calls": [tc(1, "read_file", path="INDEX.md")]} if asked[0] == 1 else {"content": "NOTES-HERE"}), 50
            if last.startswith(NOTES):
                notes.append(last)
            return {"content": "", "tool_calls": [tc(1, "read_file", path="spec/m000.md")]}, 50
    s = spec(provider=provider)
    s["compact_at"] = 3000
    res, err, *_ = go(tmp_path, [s], MockAPI(provider, P()), provider=provider)
    assert not err and res[s["id"]]["compactions"] >= 1 and "NOTES-HERE" in notes[0]


def test_service_failures_are_retried_and_not_charged_to_the_agent(tmp_path):
    out = []
    for i, rate in enumerate((0.0, 0.2)):
        (tmp_path / str(i)).mkdir()
        sp = [spec(n=2, seed=4)]
        api = MockAPI("muse", Worker(projects(sp)), broken_rate=rate, timeout_rate=rate / 2)
        res, err, led, spent = go(tmp_path / str(i), sp, api, alarms=False)
        assert not err and api.billed <= spent
        out.append({k: v for k, v in res[sp[0]["id"]].items() if k not in ("real_usd", "finished")})
    assert out[0] == out[1] and "quit" not in out[1]["ended"] and led["muse/test/failed"]["calls"] > 0


def test_files_written_through_the_shell_are_counted(tmp_path):
    from harness.mock import tc
    sp = [spec(n=2)]
    path = next(iter(projects(sp)[sp[0]["id"]].fns.values())).path
    cmd = f"mkdir -p $(dirname {path}); echo 'x = 1' > {path}"
    res, err, *_ = go(tmp_path, sp, MockAPI("muse", Script([tc(1, "run_command", command=cmd)])))
    assert not err and res[sp[0]["id"]]["written_by_several"] == 1


def test_pilot_and_main_never_mix(tmp_path):
    from analysis.stats import load_runs
    from harness.grid import expand, make_spec
    for phase in ("pilot", "main"):
        s = make_spec("C", "muse", "loose", 1, 1, SMALL, phase)
        (tmp_path / s["id"]).mkdir()
        (tmp_path / s["id"] / "result.json").write_text(json.dumps({**s, "Y": 1}))
    assert len(list(tmp_path.iterdir())) == 2
    assert [len(load_runs(tmp_path, ph)) for ph in ("pilot", "main")] == [1, 1]
    part = expand("NC", "pilot", ns=[1, 8], levels=["loose"], runs=3)
    assert [s["team_N"] for s in part] == [1, 1, 1, 8, 8, 8] and len(expand("R", "main", tag="start")) == 8
    assert make_spec("C", "muse", "loose", 1, 1, SMALL, "pilot")["id"] != make_spec("C", "muse", "loose", 1, 1, {**SMALL, "min_output": 700}, "pilot")["id"]


def test_agents_are_told_about_the_reply_limit(tmp_path):
    from harness.agent import CUT_OFF
    from harness.mock import tc
    seen = []
    class P:
        greedy = False
        def __call__(self, body, meta):
            seen.append(json.loads(json.dumps(body)))
            return {"content": "", "tool_calls": [tc(1, "read_file", path="spec/m000.md")]}, 900
    sp = [spec()]
    res, err, *_ = go(tmp_path, sp, MockAPI("muse", P()))
    assert not err and "at most 6000 tokens" in seen[0]["messages"][0]["content"] and "lost" in CUT_OFF
    for body in seen[1:]:       # what the agent was told is what it really gets (never less than 85% of it)
        told = int(body["messages"][-1]["content"].split("longest possible reply: ")[1].split(" ")[0])
        assert told * 0.85 <= body["max_tokens"] <= told + 100 or body["max_tokens"] == 6000 == told
