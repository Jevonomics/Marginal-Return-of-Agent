"""Meters, caps, alarms, approval gate. No containers."""
import datetime
import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from harness import agent as A
from harness.client import AlarmTripped, Client, InfraFailure
from harness.grid import batches, expand, common
from harness.mock import MockAPI, Worker
from harness.money import CAPS, PHASE_CAPS, USD, CapReached, Ledger, LedgerError, Meter, cost, deepseek_peak
from harness.providers import HTTPProvider, NotApproved, parse


@pytest.fixture(autouse=True)
def nothing_approved(tmp_path, monkeypatch):
    import harness.providers as pr
    (tmp_path / "approved.json").write_text("[]")
    monkeypatch.setattr(pr, "APPROVALS", tmp_path / "approved.json")


def policy(greedy=False, out=3000):
    f = lambda body, meta: ({"content": "x"}, out)
    class P:
        def __call__(self, b, m): return f(b, m)
    P.greedy = greedy
    return P()


def body(n=4000, out=4000):
    return {"model": "m", "messages": [{"role": "user", "content": "x" * n}], "tools": [], "max_tokens": out}


def hammer(cl, agents=32, rounds=200, size=20_000):
    """32 agents calling at once until money stops them."""
    stops = []
    def agent(i):
        for r in range(rounds):
            try:
                cl.call(body(size), {"run": "r", "round": r, "agent": i, "session": f"s{i}"}, size + 500, lambda c, r: None, lambda u: 1)
            except (CapReached, InfraFailure, AlarmTripped) as e:
                stops.append(e)
                return
    with ThreadPoolExecutor(agents) as ex:
        list(ex.map(agent, range(agents)))
    return stops


@pytest.mark.parametrize("provider", ["muse", "deepseek"])
@pytest.mark.parametrize("case", [dict(), dict(cache_rate=0), dict(cache_rate=0, timeout_rate=0.3, reject_rate=0.1, broken_rate=0.1)], ids=["cached", "no-cache", "no-cache+timeouts"])
def test_caps_hold_with_32_agents(tmp_path, provider, case):
    cap = USD // 4
    api = MockAPI(provider, policy(greedy=True), delay=0.05, **case)
    led = Ledger(tmp_path / "l.sqlite", caps={provider: cap}, phase_caps={})
    cl = Client(provider, api, led, "test", alarms=False, backoff=0.001)
    stops = hammer(cl)
    assert any(isinstance(s, CapReached) for s in stops) and api.max_in_flight >= 16
    assert api.billed <= led.spent(provider) <= cap      # what was really billed never passes the cap
    assert api.billed > cap * 0.5                        # and the cap is not trivially early
    assert not led.db.execute("SELECT 1 FROM calls WHERE status='reserved'").fetchone()


def test_phase_cap(tmp_path):
    led = Ledger(tmp_path / "l.sqlite", caps={"muse": USD}, phase_caps={("muse", "pilot"): USD // 50})
    hammer(Client("muse", MockAPI("muse", policy(True), cache_rate=0), led, "pilot", alarms=False))
    assert led.spent("muse", "pilot") <= USD // 50
    led.reserve("other", "muse", "main", "r", 1000, 1000)   # another phase still has money


def test_plan_caps():
    assert CAPS == {"muse": 65 * USD, "deepseek": 15 * USD}
    assert PHASE_CAPS == {("muse", "pilot"): 9 * USD, ("muse", "main"): 14 * USD, ("deepseek", "pilot"): USD}


def test_ledger_survives_death_and_is_exclusive(tmp_path):
    f = tmp_path / "l.sqlite"
    led = Ledger(f, caps={"muse": USD}, phase_caps={})
    led.reserve("a", "muse", "t", "r", 1000, 1000)
    led.reserve("b", "muse", "t", "r", 1000, 1000)
    led.settle("b", "muse", 900, 800, 10, "m")
    with pytest.raises(LedgerError):
        Ledger(f)
    total = led.spent("muse")
    led.close()
    led = Ledger(f, caps={"muse": USD}, phase_caps={})
    assert led.status("a") == "kept" and led.spent("muse") == total == cost("muse", 1000, 0, 1000) + cost("muse", 900, 800, 10)
    with pytest.raises(LedgerError):
        led.settle("b", "muse", 900, 800, 10)      # nothing is counted twice
    led.settle("a", "muse", 900, 0, 10, late=True)  # reply was saved before the crash
    with pytest.raises(LedgerError):
        led.settle("a", "muse", 900, 0, 10, late=True)


def test_meter_ignores_cache_luck_and_never_overspends():
    m = Meter("muse", USD // 100)
    a = m.charge(1000, 500, 500)
    assert a["cost"] == 1000 * 70_000 + 500 * 350_000
    b = m.charge(2500, 100, 100)
    assert (b["known_input"], b["new_input"]) == (1500, 1000)
    assert b["cost"] == 1000 * 70_000 + 1500 * 2_000 + 100 * 350_000
    m.compacted()
    assert m.prior == 1000
    out = m.affordable_output(3000)
    m.charge(3000, out, 0)
    assert 0 <= m.left() < 350_000


def test_alarm_real_cost(tmp_path):
    led = Ledger(tmp_path / "l.sqlite", caps={"muse": 100 * USD}, phase_caps={})
    cl = Client("muse", MockAPI("muse", policy(out=10), cache_rate=0), led, "t")
    stops = []
    for r in range(80):
        try:   # meter believes half of what is billed
            cl.call(body(), {"run": "r", "round": r, "agent": 0, "session": "s"}, 9000, lambda c, r: None,
                    lambda u: cost("muse", u["prompt"], u["prompt"] // 2, u["output"]))
        except (AlarmTripped, InfraFailure) as e:
            stops.append((r, e))
    assert stops[0][0] == 50 and "times the meter" in str(cl.alarms.tripped("muse"))
    led.close()
    led = Ledger(tmp_path / "l.sqlite", caps={"muse": 100 * USD}, phase_caps={})
    cl = Client("muse", MockAPI("muse", policy()), led, "t")
    with pytest.raises(AlarmTripped):       # survives a restart
        cl.call(body(), {"run": "q", "round": 0, "agent": 0, "session": "s"}, 9000, lambda c, r: None, lambda u: 1)
    cl.alarms.clear("muse", "test")
    cl.stop.clear()
    cl.call(body(), {"run": "q", "round": 1, "agent": 0, "session": "s"}, 9000, lambda c, r: None, lambda u: 1)


def test_alarm_failed_calls_and_model_change(tmp_path):
    led = Ledger(tmp_path / "l.sqlite", caps={"muse": 100 * USD}, phase_caps={})
    cl = Client("muse", MockAPI("muse", policy(out=10), timeout_rate=0.1), led, "t", backoff=0)
    stops = hammer(cl, agents=4, size=2000)
    assert any("rejected or failed" in str(s) for s in stops) and led.seq < 80
    led2 = Ledger(tmp_path / "m.sqlite", caps={"muse": 100 * USD}, phase_caps={})
    api = MockAPI("muse", policy(out=10))
    cl = Client("muse", api, led2, "t")
    call = lambda r: cl.call(body(), {"run": "r", "round": r, "agent": 0, "session": "s"}, 9000, lambda c, r: None, lambda u: 10**9)
    call(0)
    api.model = "muse-ember-1.2"
    call(1)                                  # paid for, so it is kept
    assert "model changed" in cl.alarms.tripped("muse")
    with pytest.raises(InfraFailure):
        call(2)


def test_quiet_when_all_is_well(tmp_path):
    led = Ledger(tmp_path / "l.sqlite", caps={"muse": 100 * USD}, phase_caps={})
    cl = Client("muse", MockAPI("muse", policy(out=10)), led, "t")
    for r in range(120):
        cl.call(body(), {"run": "r", "round": r, "agent": 0, "session": "s"}, 9000, lambda c, r: None, lambda u: cost("muse", u["prompt"], u["prompt"], u["output"]) if r else cost("muse", u["prompt"], 0, u["output"]))
    assert cl.alarms.tripped("muse") is None


def test_no_paid_calls_without_approval(monkeypatch):
    monkeypatch.setenv("META_API_KEY", "not-a-key")
    for name in ("muse", "deepseek"):
        for phase in ("pilot", "main", "test"):
            with pytest.raises(NotApproved):
                HTTPProvider(name, phase)


def test_deepseek_peak_hours():
    t = lambda *a: datetime.datetime(*a, tzinfo=datetime.timezone.utc).timestamp()
    peak = {(28, 0, 50), (28, 1, 0), (28, 3, 59), (28, 6, 0), (28, 9, 59)}      # Monday 2026-12-28
    off = {(28, 0, 30), (28, 4, 0), (28, 5, 30), (28, 10, 0), (27, 2, 0), (26, 7, 0)}  # incl. weekend
    assert all(deepseek_peak(t(2026, 12, *x)) for x in peak) and not any(deepseek_peak(t(2026, 12, *x)) for x in off)


def test_parse_replies():
    muse = {"model": "muse-ember-1.1", "choices": [{"message": {"content": "a"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "prompt_tokens_details": {"cached_tokens": 8}, "completion_tokens_details": {"reasoning_tokens": 3}}}
    assert parse("muse", muse)["usage"] == {"prompt": 10, "cached": 8, "output": 5, "reasoning": 3}
    ds = {**muse, "usage": {"prompt_tokens": 10, "completion_tokens": 5, "prompt_cache_hit_tokens": 7, "prompt_cache_miss_tokens": 3}}
    assert parse("deepseek", ds)["usage"]["cached"] == 7
    assert parse("deepseek", {**ds, "system_fingerprint": "fp1"})["model"] != parse("deepseek", {**ds, "system_fingerprint": "fp2"})["model"]


def test_prompt_is_the_same_for_everyone():
    cfg = dict(provider="muse", budget=USD // 100, board=True, team=1, max_output=6000)
    strip = lambda a: a["messages"][0]["content"].replace(a["session"], "S")
    one = strip(A.new_agent("r", 0, cfg))
    many = strip(A.new_agent("q", 17, {**cfg, "team": 32}))
    assert one.replace("Team size: 1.", "") == many.replace("Team size: 32.", "")
    assert A.new_agent("r", 0, cfg)["messages"][0]["content"].startswith("Session ")
    ids = {A.new_agent("r", i, cfg)["session"] for i in range(32)} | {A.new_agent("q", i, cfg)["session"] for i in range(32)}
    assert len(ids) == 64
    for word in ("faster", "coordinat", "duplicate", "better together", "scale"):
        assert word not in one.lower()


def test_grid_matches_plan():
    n = {b: len(expand(b, "main")) for b in ("C", "B", "A1", "A2", "NC", "D", "DC")}
    assert n == {"C": 348, "B": 104, "A1": 32, "A2": 32, "NC": 42, "D": 48, "DC": 85}
    allowance = lambda b: sum(s["budget"] * s["N"] for s in expand(b, "main")) / USD
    assert [s["level"] for s in expand("NC", "main") if s["team_N"] == 1] == ["loose"] * 10
    # the plan's cost column assumes that every agent spends its whole allowance
    assert {b: round(allowance(b), 2) for b in n} == {"C": 19.28, "B": 8.0, "A1": 5.44, "A2": 5.44, "NC": 5.54, "D": 3.2, "DC": 13.02}
    c8 = {s["seed"]: s for s in expand("C", "main") if s["team_N"] == 8}
    for s in expand("B", "main"):
        assert s["M"] == 8 * common()["m"][s["level"]] and (s["seed"] not in c8 or c8[s["seed"]]["M"] == s["M"])
    main = {s["seed"] for b in n for s in expand(b, "main")}
    assert not main & {s["seed"] for b in n for s in expand(b, "pilot")}


def test_batches_are_balanced():
    specs = [s for b in ("C", "B", "A1", "A2", "NC", "D") for s in expand(b, "main")]
    bs = batches(specs, 5)
    assert sorted(s["id"] for b in bs for s in b) == sorted(s["id"] for s in specs)
    for cell in {(s["block"], s["level"], s["team_N"]) for s in specs}:
        k = [sum((s["block"], s["level"], s["team_N"]) == cell for s in b) for b in bs]
        assert max(k) - min(k) <= 1 and min(k) >= 1, cell
    money = [sum(s["budget"] * s["N"] for s in b) for b in bs]
    assert max(money) < 1.25 * min(money)


def http(monkeypatch, tmp_path, name, handler):
    """The real provider class against a fake server; no network."""
    import httpx
    import harness.providers as pr
    (tmp_path / "ok.json").write_text(json.dumps([f"{name}:test"]))
    monkeypatch.setattr(pr, "APPROVALS", tmp_path / "ok.json")
    monkeypatch.setenv(pr.KEY_VARS[name], "k")
    monkeypatch.setattr(pr, "deepseek_peak", lambda: False)
    p = HTTPProvider(name, "test")
    p.http = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://test")
    return p


def test_http_errors_are_classified(monkeypatch, tmp_path):
    import httpx
    from harness.providers import Fatal, Interrupted, MaybeBilled, NotBilled
    ok = {"model": "deepseek-flash", "choices": [{"message": {"content": "a"}, "finish_reason": "aborted"}],
          "usage": {"prompt_tokens": 10, "completion_tokens": 5, "prompt_cache_hit_tokens": 7}}
    cases = [(lambda r: httpx.Response(429, headers={"retry-after": "7"}), NotBilled, 7), (lambda r: httpx.Response(503, headers={"retry-after": "60"}), MaybeBilled, 60),
             (lambda r: httpx.Response(504), MaybeBilled, 60), (lambda r: httpx.Response(400, text="bad"), Fatal, None),
             (lambda r: httpx.Response(200, text="{"), MaybeBilled, None), (lambda r: httpx.Response(200, json=ok), Interrupted, None)]
    for handler, exc, wait in cases:
        p = http(monkeypatch, tmp_path, "deepseek", handler)
        with pytest.raises(exc) as e:
            p.call(body(), {"session": "s"})
        assert getattr(e.value, "wait", None) == wait
    def slow(r):
        raise httpx.ReadTimeout("t")
    with pytest.raises(MaybeBilled):
        http(monkeypatch, tmp_path, "muse", slow).call(body(), {"session": "s"})


def test_requests_carry_only_documented_fields(monkeypatch, tmp_path):
    import httpx
    from harness.grid import common
    sent = []
    def handler(r):
        sent.append(json.loads(r.content))
        return httpx.Response(200, json={"model": "m", "choices": [{"message": {"content": "a"}, "finish_reason": "stop"}],
                                         "usage": {"prompt_tokens": 10, "completion_tokens": 5, "prompt_cache_hit_tokens": 7}})
    for name in ("muse", "deepseek"):
        cfg = dict(provider=name, budget=USD // 100, board=True, team=1, params=common()["params"][name], max_output=100, min_output=10, compact_at=10**6)
        http(monkeypatch, tmp_path, name, handler).call(A.next_body(A.new_agent("r", 0, cfg), cfg, "x"), {"session": "s"})
    base = {"model", "messages", "tools", "max_tokens"}
    assert set(sent[0]) == base | {"reasoning_effort", "prompt_cache_key"} and set(sent[1]) == base | {"thinking", "user_id"}


def test_reading_does_not_retire_agents_early():
    """After reading several pages an agent must still be able to spend nearly everything."""
    cfg = dict(provider="muse", budget=USD // 100, board=True, team=1, params={}, max_output=6000, min_output=800, compact_at=10**6)
    for pages in (1, 4, 8):
        a = A.new_agent("r", 0, cfg)
        left = None
        while A.next_body(a, cfg, "m") is not None:
            a["logged"] = len(a["messages"])
            A.account(a, {"prompt": len(json.dumps(a["messages"])) // 4 + 400, "output": 300, "reasoning": 0}, False, {"spec": 1})
            a["messages"] += [{"role": "assistant", "content": "x" * 1200}] + [{"role": "tool", "tool_call_id": "c", "content": "word " * 1600}] * pages
            left = 1 - a["meter"]["spent"] / a["meter"]["budget"]
        need = (pages * 2000 * 70_000 + 800 * 350_000) / cfg["budget"]
        assert 0 <= left < need * 1.5 + 0.03, (pages, left, need)


def test_rate_limiter_serves_in_order():
    """A large request must not be overtaken for ever by small ones."""
    import threading
    import time
    from harness.providers import RateLimiter
    lim, done, threads = RateLimiter(60_000, 600_000), [], []
    lim.level["t"] = 0
    for i in range(12):
        t = threading.Thread(target=lambda i=i: (lim.wait(5000 if i == 2 else 500), done.append(i)))
        t.start(); threads.append(t); time.sleep(0.01)
    for t in threads:
        t.join(10)
    assert sorted(done) == list(range(12)) and done.index(2) <= 3
