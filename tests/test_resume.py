"""Kill the program at random moments. Nothing may be lost or counted twice."""
import json
import random
import signal
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from harness.run import read_log, rebuild_requests

HERE = Path(__file__).parent


def start(out, timeouts, seed):
    return subprocess.Popen([sys.executable, HERE / "kill_target.py", str(out), str(timeouts), str(seed)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def outcome(d):
    r = json.loads((d / "result.json").read_text())
    s = json.loads((d / "state.json").read_text())
    return {k: v for k, v in r.items() if k not in ("real_usd", "finished")}, s


@pytest.mark.parametrize("timeouts", [0.0, 0.1])
def test_kill_and_resume(tmp_path, timeouts):
    a, b = tmp_path / "whole", tmp_path / "killed"
    a.mkdir(), b.mkdir()
    p = start(a, 0.0, 0)
    assert p.wait(120) == 0, p.stdout.read().decode()
    rng, kills = random.Random(4), 0
    for i in range(60):
        p = start(b, timeouts, i)
        try:
            code = p.wait(rng.uniform(3, 9))   # start-up takes 1 to 3 s
            assert code == 0, p.stdout.read().decode()
            break
        except subprocess.TimeoutExpired:
            p.send_signal(signal.SIGKILL)
            p.wait()
            kills += 1
            time.sleep(0.1)
    else:
        pytest.fail("never finished")
    assert kills >= 2
    db = sqlite3.connect(b / "ledger.sqlite")
    settled, held = (db.execute(f"SELECT COALESCE(SUM(amount),0) FROM calls WHERE status {c}").fetchone()[0] for c in ("='settled'", "!='settled'"))
    bill = [l.split() for l in (b / "bill.txt").read_text().splitlines()]
    billed = sum(int(x[3]) for x in bill)
    assert settled <= billed <= settled + held                         # the ledger never understates the bill
    replies = 0
    for d in sorted((a / "raw").iterdir()):
        ra, sa = outcome(d)
        rb, sb = outcome(b / "raw" / d.name)
        assert ra == rb and sa == sb                                   # same work, same score, same allowance used
        ev = read_log(b / "raw" / d.name / "events.jsonl")
        got = [(e["round"], e["agent"]) for e in ev if e["type"] == "reply"]
        assert len(got) == len(set(got)) == rb["calls"]                # each turn paid for and used exactly once
        rebuild_requests(ev)
        replies += len(got)
        n = db.execute("SELECT COUNT(*) FROM calls WHERE run=? AND status='settled'", (d.name,)).fetchone()[0]
        assert n == len(got)
    print("kills", kills, "replies", replies, "billed calls", len(bill))
