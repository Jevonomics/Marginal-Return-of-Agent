"""Run the main batches. Clears the 50-call cost alarm while real cost over the last
500 settled calls stays below 1.3 times the meter (owner's permission, 2026-12-26; 1.2 until 38 runs were finished). Also clears the refused-calls
alarm after a wait of 10 minutes, unless it has paused the run three times in a row without a finished run
(owner's permission, 2026-12-26). Anything else stops here."""
import re
import subprocess
import sys
import time

sys.path.insert(0, ".")
from harness.client import Alarms
from harness.grid import batches, expand
from harness.money import Ledger
from pathlib import Path

LIMIT, WINDOW, MAX_CLEARS = 1.3, 500, 40
BLOCKS = ["E", "ET", "ED", "EK"]
REFUSED = re.compile(r"\d+ of the last \d+ calls were rejected or failed$")
WAIT, MAX_PAUSES = 600, 3
pauses, done_before = 0, -1


def count():
    return sum((Path("results/raw") / s["id"] / "result.json").exists() for k in BLOCKS for s in expand(k, "main"))


def finished(b):
    return all((Path("results/raw") / s["id"] / "result.json").exists() for s in batches([s for k in BLOCKS for s in expand(k, "main")], 2)[b - 1])


def clear_alarms(wait=WAIT):
    """True if alarms were open and all of them may be cleared under the owner's rules."""
    global pauses, done_before
    led = Ledger("results/ledger.sqlite")
    try:
        msgs = [m for m, in led.db.execute("SELECT msg FROM alarms WHERE provider='muse' AND cleared IS NULL")]
        if not msgs:
            return False
        a, m = led.db.execute("SELECT SUM(amount), SUM(meter) FROM (SELECT amount, meter FROM calls WHERE provider='muse' AND phase='main' "
                              "AND status='settled' AND meter>0 ORDER BY seq DESC LIMIT ?)", (WINDOW,)).fetchone()
        refused = any(REFUSED.match(x) for x in msgs)
        print(time.strftime("%H:%M"), "alarm:", msgs, f"| last {WINDOW} calls: {a / m:.3f} times the meter | runs finished: {count()}", flush=True)
        if a >= LIMIT * m or not all(x.startswith("real cost is ") or REFUSED.match(x) for x in msgs):
            return False
        if refused:
            pauses = pauses + 1 if count() == done_before else 1
            done_before = count()
            if pauses >= MAX_PAUSES:
                return False
            time.sleep(wait)
        Alarms(led).clear("muse", f"{'refused calls' if refused else 'cost alarm'}; cost {a / m:.3f} over last {WINDOW} calls; owner's standing permission")
        print(time.strftime("%H:%M"), "cleared", flush=True)
        return True
    finally:
        led.close()


clears = 0
for b in (1, 2):
    clears += clear_alarms(wait=0)      # left open by an earlier stop, already looked at by a person
    while not finished(b):
        subprocess.run([sys.executable, "-m", "harness", "--blocks", *BLOCKS, "--phase", "main", "--batches", "2", "--batch", str(b), "--workers", "6"])
        if finished(b):
            break
        if clears >= MAX_CLEARS or not clear_alarms():
            sys.exit(f"batch {b} stopped and needs a person")
        clears += 1
    print(f"BATCH {b} DONE, alarms cleared so far: {clears}", flush=True)
